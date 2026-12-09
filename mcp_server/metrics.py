"""Metric definitions: the one place where "km this week" or "open applications" is computed.

Both the MCP domain tools and the daily summary call these functions, so a number means the
same thing everywhere (a tiny semantic layer). Each function takes an open connection from
db.connect() and returns JSON-friendly dicts; none of them builds SQL from free text.
"""
from __future__ import annotations

from datetime import date

import duckdb

from mcp_server.db import as_dicts, fetch

# application_funnel(by=...) may only group by these columns: `by` goes into the SQL text,
# so it is checked against a closed list instead of being trusted.
FUNNEL_DIMENSIONS = ("status_group", "status", "track", "source")


def weekly_training(con: duckdb.DuckDBPyConnection, weeks: int = 8) -> list[dict]:
    """Running volume for the last `weeks` ISO weeks (Monday start), oldest first.

    Weeks without runs are included with runs = 0. The current week is partial.
    """
    if not 1 <= weeks <= 104:
        raise ValueError("weeks must be between 1 and 104")
    rows = as_dicts(fetch(con, """
        SELECT week_start, runs, distance_km, duration_min, longest_run_km, pace_min_km, avg_hr
        FROM marts.fct_weekly_training
        ORDER BY week_start DESC
        LIMIT ?
    """, [weeks]))
    return rows[::-1]


def running_summary(con: duckdb.DuckDBPyConnection, start_date: date, end_date: date) -> dict:
    """Totals for runs whose local date is in [start_date, end_date], plus the list of runs."""
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")
    params = [start_date, end_date]
    runs_filter = """
        FROM staging.stg_garmin__activities
        WHERE activity_type = 'running' AND activity_date BETWEEN ? AND ?
    """
    totals = as_dicts(fetch(con, f"""
        SELECT
            count(*)                                        AS runs,
            round(coalesce(sum(distance_km), 0), 2)         AS distance_km,
            round(coalesce(sum(duration_s), 0) / 60, 1)     AS duration_min,
            round(max(distance_km), 2)                      AS longest_run_km,
            CASE WHEN sum(distance_km) > 0 THEN
                printf('%d:%02d', CAST(floor(sum(duration_s) / sum(distance_km) / 60) AS INTEGER),
                                  CAST(round(sum(duration_s) / sum(distance_km)) % 60 AS INTEGER))
            END                                             AS avg_pace_min_km,
            CAST(round(sum(avg_hr * duration_s) / nullif(sum(duration_s), 0)) AS INTEGER) AS avg_hr
        {runs_filter}
    """, params))[0]
    runs = as_dicts(fetch(con, f"""
        SELECT activity_date AS date, round(distance_km, 2) AS distance_km,
               round(duration_s / 60, 1) AS duration_min,
               printf('%d:%02d', CAST(floor(pace_s_per_km / 60) AS INTEGER),
                                 CAST(round(pace_s_per_km) % 60 AS INTEGER)) AS pace_min_km,
               avg_hr
        {runs_filter}
        ORDER BY activity_date
    """, params))
    return {"start_date": str(start_date), "end_date": str(end_date), **totals, "runs_list": runs}


def application_funnel(con: duckdb.DuckDBPyConnection, by: str = "status_group") -> dict:
    """Applications counted per value of `by`, split into the four status groups.

    Also returns `data_as_of`: the newest `last_update` in the tracker, i.e. when its content
    last changed. Not the snapshot date: the pipeline lands a snapshot every day even when the
    export file was not refreshed, so the snapshot date would hide a stale export.
    """
    if by not in FUNNEL_DIMENSIONS:
        raise ValueError(f"by must be one of {', '.join(FUNNEL_DIMENSIONS)}")
    rows = as_dicts(fetch(con, f"""
        SELECT
            coalesce(CAST({by} AS VARCHAR), '(unknown)')          AS {by},
            count(*)                                              AS total,
            count(*) FILTER (WHERE status_group = 'not_applied')  AS not_applied,
            count(*) FILTER (WHERE status_group = 'open')         AS open,
            count(*) FILTER (WHERE status_group = 'offer')        AS offer,
            count(*) FILTER (WHERE status_group = 'closed')       AS closed
        FROM marts.fct_applications
        GROUP BY 1
        ORDER BY total DESC, 1
    """))
    as_of = fetch(con, "SELECT max(last_update) FROM marts.fct_applications")["rows"][0][0]
    return {"by": by, "data_as_of": as_of, "rows": rows}


def applications_submitted(con: duckdb.DuckDBPyConnection, start_date: date, end_date: date) -> int:
    """Number of applications whose applied_date is in [start_date, end_date] (not_applied excluded)."""
    return fetch(con, """
        SELECT count(*) FROM marts.fct_applications
        WHERE status_group <> 'not_applied' AND applied_date BETWEEN ? AND ?
    """, [start_date, end_date])["rows"][0][0]


def source_freshness(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Latest landed day (dt) per raw table, so a stale source is visible next to its numbers."""
    tables = fetch(con, """
        SELECT table_name FROM information_schema.columns
        WHERE table_schema = 'raw' AND column_name = 'dt'
        ORDER BY table_name
    """)["rows"]
    # Table names come from the catalog itself, not from user input.
    return [
        {"table": f"raw.{name}", "last_dt": fetch(con, f"SELECT max(dt) FROM raw.{name}")["rows"][0][0]}
        for (name,) in tables
    ]


def build_hours(con: duckdb.DuckDBPyConnection, start_date: date, end_date: date) -> dict:
    """Estimated hours working on this repo in [start_date, end_date], from commit times.

    Sessions come from marts.fct_build_sessions (commits < 2 h apart = one session, +1 h lead).
    An estimate: work that ends without a commit is not counted.
    """
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")
    row = fetch(con, """
        SELECT count(*) AS sessions, coalesce(sum(est_hours), 0) AS est_hours, coalesce(sum(commits), 0) AS commits
        FROM marts.fct_build_sessions
        WHERE session_date BETWEEN ? AND ?
    """, [start_date, end_date])["rows"][0]
    return {"start_date": str(start_date), "end_date": str(end_date),
            "sessions": row[0], "est_hours": float(row[1]), "commits": row[2]}
