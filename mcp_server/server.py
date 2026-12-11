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

import sys
from datetime import date
from pathlib import Path
from typing import Literal

# Claude Desktop runs this file by path, which puts mcp_server/ (not the repo) on sys.path;
# add the repo root so `from mcp_server import ...` works either way.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from mcp_server import metrics
from mcp_server.db import check_select, connect, fetch

# Sent to the client when it connects: tells Claude WHEN to reach for this server, so the
# user can ask "how much did I run in November?" without naming it.
INSTRUCTIONS = """\
Matan's own personal data, refreshed daily from his accounts. Use these tools for any question
about Matan himself in these areas, instead of memory, notes or files:
- Running and training (Garmin): runs, distance (km), pace, duration, heart rate, weekly volume,
  longest run, training effect, VO2max.
- Sleep and daily health (Garmin): sleep, steps, daily stats.
- Readiness, recovery and fitness (Garmin), one row per day in marts.fct_daily_fitness: training
  readiness, HRV, body battery, training status and load (acute/chronic, ACWR), VO2max, lactate
  threshold, endurance and hill score, race predictions.
- Tasks and productivity (Todoist): projects, open tasks, completed tasks.
- Job search (application tracker): companies applied to, status, funnel, days since applying.
For running questions use running_summary (any date range, e.g. a month) or weekly_training;
for the job-search funnel use application_funnel. For anything else: list_tables /
describe_table, then run_query (prefer the marts and staging schemas)."""

mcp = MCPServer("pdp-warehouse", instructions=INSTRUCTIONS)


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


# ---------------------------------------------------------------- Domain tools (SCRUM-14)
# Ready-made answers for the common questions. The numbers come from metrics.py, the same
# definitions the daily summary uses, so Claude does not have to get the SQL right each time.

def _answer(metric, *args):
    """Run one metric on a fresh read-only connection; expected failures become ToolError."""
    try:
        with connect() as con:
            return metric(con, *args)
    except (ValueError, duckdb.Error) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=READ_ONLY)
def running_summary(start_date: date, end_date: date) -> dict:
    """Matan's running between two dates (inclusive): total runs, km, minutes, longest run,
    average pace (min/km) and heart rate, plus every run in the range.

    Use this for "how much did I run in November / this month / since <date>". Prefer it over
    summing weekly_training, whose Monday-start weeks cross month boundaries.
    """
    return _answer(metrics.running_summary, start_date, end_date)


@mcp.tool(annotations=READ_ONLY)
def weekly_training(weeks: int = 8) -> list[dict]:
    """Matan's running volume per ISO week (Monday start) for the last `weeks` weeks, oldest first:
    runs, km, minutes, longest run, pace (min/km), average heart rate.

    Use it for trends and "how was this week / last week". Weeks with no runs show runs = 0;
    the current week is partial.
    """
    return _answer(metrics.weekly_training, weeks)


@mcp.tool(annotations=READ_ONLY)
def application_funnel(
    by: Literal["status_group", "status", "track", "source"] = "status_group",
) -> dict:
    """Matan's job applications counted per `by` value, split into not_applied / open / offer / closed.

    by: status_group (overview), status (detailed stage), track (DA, DE, ...) or source
    (LinkedIn, Comeet, ...). `data_as_of` is when the tracker content last changed: the tracker
    is exported by hand, so if it is old, say so instead of presenting the numbers as current.
    """
    return _answer(metrics.application_funnel, by)


if __name__ == "__main__":
    mcp.run()  # stdio: the client starts this process and talks to it over stdin/stdout
