"""Application-tracker export → raw JSON landing.

Usage:
    python -m ingestion.tracker

The export is a markdown table that lives outside the repo (path in TRACKER_EXPORT_PATH;
the repo is public, so the file is never committed). It only holds current state, so each
run lands a snapshot under today's dt; history builds up one file per day and cannot be
backfilled. Values are kept as strings exactly as in the file (header names are normalized to snake_case);
cleaning and parsing happen in staging.

Export versions: until 2026-12-08 the columns were id, company, role, track, source, applied_date,
status, last_update, notes. From 2026-12-09 (export contract): # (-> id), company, role, track,
channel, applied, stage, next_action, where stage is '**<status> YYYY-MM-DD** free text'.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("tracker")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / os.getenv("RAW_DIR", "data/raw") / "tracker"


def read_export() -> str:
    """Return the export's full text. Fails fast if the path is unset or missing."""
    tracker_path = os.getenv("TRACKER_EXPORT_PATH")
    if not tracker_path:
        raise SystemExit("TRACKER_EXPORT_PATH is not set (see .env.example)")

    file_path = Path(tracker_path)
    if not file_path.exists():
        raise SystemExit(f"Tracker export not found: {file_path}")

    # Read the file with UTF-8 encoding
    content = file_path.read_text(encoding="utf-8")
    return content



# The export task runs once a day; a file older than this means at least one export was missed.
STALE_AFTER_HOURS = 36


def export_written_at() -> datetime | None:
    """When the export file was last written (its mtime), or None if the path is unset/missing."""
    path = Path(os.getenv("TRACKER_EXPORT_PATH", ""))
    return datetime.fromtimestamp(path.stat().st_mtime) if path.is_file() else None


def export_is_stale(now: datetime | None = None) -> bool:
    written = export_written_at()
    return written is None or ((now or datetime.now()) - written).total_seconds() > STALE_AFTER_HOURS * 3600


def land(entity: str, day: date, payload) -> Path:
    """Write one day's raw payload. Overwrites → idempotent re-runs."""
    out = RAW_DIR / entity / f"dt={day.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out

def split_row(line: str) -> list[str]:
    """'| a | b |' → ['a', 'b']: drop the empty pieces outside the outer pipes, trim spaces."""
    return [cell.strip() for cell in line.strip().split("|")[1:-1]]


HEADER_ALIASES = {"#": "id"}


def normalize_header(name: str) -> str:
    """'Next action' -> 'next_action', '#' -> 'id'. DuckDB names are case-insensitive, so
    'Company' and 'company' from two export versions would collide when raw days are unioned."""
    name = HEADER_ALIASES.get(name.strip(), name)
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def parse_table(text: str) -> list[dict]:
    """Turn the markdown table into one dict per row (header → cell). No I/O, no cleaning.

    Assumes no cell contains a literal '|' (it would shift the columns).
    """
    table_lines = [line for line in text.splitlines() if line.startswith("|")]
    headers = [normalize_header(h) for h in split_row(table_lines[0])]
    rows = []
    for line in table_lines[2:]:  # [1] is the |---|---| separator
        # strict=True: a row with a missing/extra cell raises instead of silently dropping data
        rows.append(dict(zip(headers, split_row(line), strict=True)))
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=date.fromisoformat, help="day of the run (default: today)")
    day = p.parse_args().date or date.today()
    if day != date.today():
        # A snapshot is the export's state now; labelling it with a past day would be wrong
        # and would overwrite that day's real snapshot. Past snapshots can't be re-extracted.
        log.warning("Snapshot source: skipping run for %s (not today, can't capture the past)", day)
        return
    table = parse_table(read_export())
    out = land("applications", day, table)
    log.info("Landed %d applications (snapshot) → %s", len(table), out)


if __name__ == "__main__":
    main()
