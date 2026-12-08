"""Raw JSON files → DuckDB raw tables (full refresh).

Usage:
    python -m ingestion.load_raw

Finds every data/raw/<source>/<entity>/ folder and rebuilds one table raw.<source>_<entity>
from all its dt=YYYY-MM-DD.json files, plus three lineage columns:
- dt:           the partition date, taken from the file name
- _source_file: the file the row came from
- _loaded_at:   when this load ran

The warehouse file lives outside the repo (WAREHOUSE_PATH; the repo is public).
Every run rebuilds the tables from raw, so re-runs give the same row counts.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import duckdb
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("load_raw")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / os.getenv("RAW_DIR", "data/raw")
SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")  # folder names become table names


def get_warehouse_path() -> Path:
    """Return the warehouse file path. The file itself is created by duckdb.connect on first run."""
    warehouse = os.getenv("WAREHOUSE_PATH")
    if not warehouse:
        raise SystemExit("WAREHOUSE_PATH is not set (see .env.example)")
    path = Path(warehouse)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def find_entities() -> list[tuple[str, Path]]:
    """data/raw/<source>/<entity>/ → [("<source>_<entity>", folder), ...]. Skips files like .gitkeep."""
    entities = []
    for source in sorted(p for p in RAW_DIR.iterdir() if p.is_dir()):
        for entity in sorted(p for p in source.iterdir() if p.is_dir()):
            entities.append((f"{source.name}_{entity.name}", entity))
    return entities


def load_entity(con: duckdb.DuckDBPyConnection, table: str, folder: Path) -> int:
    """Rebuild raw.<table> from all JSON files in folder. Returns the row count."""
    if not SAFE_NAME.match(table):
        raise ValueError(f"unsafe table name: {table!r}")
    # Forward slashes: backslashes in a Windows path can break inside a SQL string.
    pattern = (folder / "dt=*.json").as_posix()
    # format=auto: most files are a list of rows, but Garmin daily_stats/sleep are one object per day.
    # union_by_name: some days have keys other days lack (Garmin); columns are matched by name.
    # filename=true adds the source path, which becomes _source_file (and dt is parsed from it).
    con.execute(f"""
        CREATE OR REPLACE TABLE raw.{table} AS
        SELECT
            * EXCLUDE (filename),
            CAST(regexp_extract(filename, 'dt=(\\d{{4}}-\\d{{2}}-\\d{{2}})', 1) AS DATE) AS dt,
            filename AS _source_file,
            current_timestamp AS _loaded_at
        FROM read_json_auto('{pattern}', format = 'auto', union_by_name = true, filename = true)
    """)
    return con.execute(f"SELECT count(*) FROM raw.{table}").fetchall()[0][0]


def load_all() -> dict[str, int]:
    """Load every entity; one failing entity is logged and skipped. Returns {table: rows}."""
    counts: dict[str, int] = {}
    with duckdb.connect(str(get_warehouse_path())) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        for table, folder in find_entities():
            try:
                counts[table] = load_entity(con, table, folder)
                log.info("raw.%s: %d rows from %d files", table, counts[table], len(list(folder.glob("dt=*.json"))))
            except Exception as exc:  # one failing entity must not kill the run
                log.warning("raw.%s failed: %s", table, exc)
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    counts = load_all()
    log.info("Loaded %d tables into %s", len(counts), get_warehouse_path())


if __name__ == "__main__":
    main()
