"""MCP server over the PDP warehouse: lets Claude explore and query DuckDB, read-only.

Usage:
    python -m mcp_server.server        # stdio; Claude Desktop / Claude Code start it for you

Safety, in layers (least privilege, not trust in the prompt):
  1. The DuckDB connection is read-only and has external access off (no reading files/URLs).
  2. Only one SELECT/WITH statement per call is accepted.
  3. Results are capped at MAX_ROWS.
Each call opens its own connection and closes it at once, so the server never holds the
file lock that the 07:30 pipeline run needs to write.

stdout is the MCP protocol channel: never print() here; log to stderr.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import duckdb
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_ROWS = 200

# Claude starts this process from its own folder, so load .env by full path.
load_dotenv(PROJECT_ROOT / ".env")

# Sent to the client when it connects: tells Claude WHEN to reach for this server, so the
# user can ask "how much did I run in November?" without naming it.
INSTRUCTIONS = """\
Matan's own personal data, refreshed daily from his accounts. Use these tools for any question
about Matan himself in these areas, instead of memory, notes or files:
- Running and training (Garmin): runs, distance (km), pace, duration, heart rate, weekly volume,
  longest run, training effect, VO2max.
- Sleep and daily health (Garmin): sleep, steps, daily stats.
- Tasks and productivity (Todoist): projects, open tasks, completed tasks.
- Job search (application tracker): companies applied to, status, funnel, days since applying.
Start with list_tables / describe_table, then run_query. Prefer the marts and staging schemas."""

mcp = MCPServer("pdp-warehouse", instructions=INSTRUCTIONS)


# ---------------------------------------------------------------- DB helpers (done)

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


# ---------------------------------------------------------------- MCP tools
# Claude sees only each tool's name, docstring and parameter types, so the docstrings are
# written for Claude: what the tool returns, when to use it, what it can't guess.
# read_only_hint tells the client these tools change nothing.
READ_ONLY = ToolAnnotations(read_only_hint=True)


@mcp.tool(annotations=READ_ONLY)
def list_tables() -> list[dict]:
    """List the tables in Matan's personal data: Garmin runs/sleep/daily stats, Todoist tasks, job applications.

    Schemas, from raw to clean:
      - raw:     source data as landed (Garmin, Todoist, job-application tracker); messy, nested.
      - staging: cleaned and typed views, one per source entity (stg_<source>__<entity>).
      - marts:   analysis-ready tables (fct_*). Prefer these for answers.
    Call this first, then describe_table on the tables you need.
    """
    with connect() as con:
        result = fetch(con, """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            ORDER BY table_schema, table_name
        """)
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


@mcp.tool(annotations=READ_ONLY)
def describe_table(table: str) -> list[dict]:
    """Return the columns and data types of one table, in order.

    `table` is "schema.name" (e.g. "marts.fct_weekly_training"); a bare name also works.
    Use it before writing SQL so column names and units are right (units are in the
    column names, e.g. distance_km, duration_s).
    """
    schema, _, name = table.rpartition(".")
    with connect() as con:
        result = fetch(con, """
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_name = ? AND (? = '' OR table_schema = ?)
            ORDER BY ordinal_position
        """, [name, schema, schema])
    if not result["rows"]:
        raise ToolError(f"no such table: {table} (use list_tables)")
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


@mcp.tool(annotations=READ_ONLY)
def run_query(sql: str) -> dict:
    """Answer questions about Matan's runs, sleep, tasks or job applications with one SQL query.

    Read-only, DuckDB dialect; returns {columns, rows, truncated}.
    Examples: km run in a month, runs per week, pace trend, open applications by status.

    Only a single SELECT (or WITH ... SELECT) is accepted; anything else is rejected.
    At most 200 rows come back; truncated=true means there were more, so aggregate
    (GROUP BY, sum, count) instead of pulling raw rows. Reading files or URLs is disabled.
    Always use schema-qualified names, e.g. marts.fct_weekly_training.
    """
    try:
        with connect() as con:
            check_select(con, sql)
            return fetch(con, sql)
    except (ValueError, duckdb.Error) as exc:
        # ToolError = an expected failure: Claude sees the message (e.g. a typo in a column
        # name) and can fix its query. Any other exception shows only "Error executing tool".
        raise ToolError(str(exc)) from exc


if __name__ == "__main__":
    mcp.run()  # stdio: the client starts this process and talks to it over stdin/stdout
