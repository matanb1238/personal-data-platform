"""Read-only access to the warehouse, shared by the MCP server and the daily summary.

Every connection is short-lived (open, query, close) so nothing ever holds the file lock the
daily pipeline needs to write, and it is read-only with external access off (no files/URLs).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import duckdb
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_ROWS = 200

# Claude starts the server from its own folder, so load .env by full path.
load_dotenv(PROJECT_ROOT / ".env")


@contextmanager
def connect() -> Iterator[duckdb.DuckDBPyConnection]:
    """Short-lived read-only connection; closed when the `with` block ends."""
    path = os.getenv("WAREHOUSE_PATH")
    if not path:
        raise RuntimeError("WAREHOUSE_PATH is not set (.env)")
    con = duckdb.connect(path, read_only=True, config={"enable_external_access": False})
    try:
        yield con
    finally:
        con.close()


def fetch(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None,
          limit: int = MAX_ROWS) -> dict:
    """Run a query and return {columns, rows, truncated} (rows as lists, JSON-friendly)."""
    cur = con.execute(sql, params or [])
    columns = [d[0] for d in cur.description]
    rows = cur.fetchmany(limit + 1)  # one extra row tells us whether there was more
    return {
        "columns": columns,
        "rows": [[v if isinstance(v, (int, float, str, bool, type(None))) else str(v) for v in r]
                 for r in rows[:limit]],
        "truncated": len(rows) > limit,
    }


def check_select(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    """Raise ValueError unless `sql` is exactly one SELECT (WITH ... SELECT counts)."""
    statements = con.extract_statements(sql)  # DuckDB's own parser, not a regex
    if len(statements) != 1:
        raise ValueError(f"expected exactly 1 statement, got {len(statements)}")
    if statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError(f"only SELECT queries are allowed, got {statements[0].type.name}")


def as_dicts(result: dict) -> list[dict]:
    """{columns, rows} from fetch() → [{column: value}, ...]."""
    return [dict(zip(result["columns"], row)) for row in result["rows"]]
