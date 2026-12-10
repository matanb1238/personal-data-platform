"""Daily summary: this week's numbers as a small markdown file other agents and chats can read.

Usage:
    python -m pipeline.summary          # also the last step of pipeline.daily

Counts only, no personal detail (no company names, no task titles), and written OUTSIDE the
repo (DAILY_SUMMARY_PATH in .env), because even counts describe Matan's job search.
Every number comes from mcp_server.metrics, the same definitions the MCP tools use.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from ingestion import tracker
from mcp_server import metrics
from mcp_server.db import connect

log = logging.getLogger("pipeline.summary")


def get_summary_path() -> Path:
    path = os.getenv("DAILY_SUMMARY_PATH")
    if not path:
        raise SystemExit("DAILY_SUMMARY_PATH is not set (.env)")
    return Path(path)


def build(today: date) -> str:
    week_start = today - timedelta(days=today.weekday())  # Monday
    last_week_start = week_start - timedelta(days=7)
    month_start = today.replace(day=1)

    with connect() as con:
        this_week = metrics.running_summary(con, week_start, today)
        last_week = metrics.running_summary(con, last_week_start, week_start - timedelta(days=1))
        this_month = metrics.running_summary(con, month_start, today)
        funnel = metrics.application_funnel(con, "status_group")
        applied_this_week = metrics.applications_submitted(con, week_start, today)
        applied_last_week = metrics.applications_submitted(con, last_week_start, week_start - timedelta(days=1))
        freshness = metrics.source_freshness(con)
        build_week = metrics.build_hours(con, week_start, today)
        build_last_week = metrics.build_hours(con, last_week_start, week_start - timedelta(days=1))

    groups = {row["status_group"]: row["total"] for row in funnel["rows"]}

    def run_line(label: str, s: dict) -> str:
        pace = f", avg pace {s['avg_pace_min_km']}/km" if s["avg_pace_min_km"] else ""
        runs = f"{s['runs']} run" + ("" if s["runs"] == 1 else "s")
        return f"- {label}: {runs}, {s['distance_km']} km{pace}"

    lines = [
        f"# Daily summary — {today.isoformat()}",
        f"_Generated {datetime.now():%Y-%m-%d %H:%M} by pipeline.summary. Weeks start on Monday ({week_start})._",
        "",
        "## Running",
        run_line("This week (so far)", this_week),
        run_line("Last week", last_week),
        run_line(f"This month (from {month_start})", this_month),
        "",
        "## Job search",
        f"- Applications submitted this week: {applied_this_week} (last week: {applied_last_week})",
        f"- Open: {groups.get('open', 0)} · Offers: {groups.get('offer', 0)} · "
        f"Closed: {groups.get('closed', 0)} · Not yet applied: {groups.get('not_applied', 0)}",
        f"- Latest status change in the tracker: {funnel['data_as_of']}",
        _export_line(),
        "",
        "## Building (this repo; estimated from commit times)",
        f"- This week: ~{build_week['est_hours']} h in {build_week['sessions']} sessions "
        f"(last week: ~{build_last_week['est_hours']} h)",
        "",
        "## Data freshness (latest dt per raw table: snapshots = day landed, events = day of latest event)",
        *[f"- {f['table']}: {f['last_dt']}" for f in freshness],
        "",
    ]
    counters = {  # read by the status panel (Claude mod); same numbers as the markdown above
        "generated_at": datetime.now().isoformat(timespec="minutes"),
        "week_start": str(week_start),
        "applications": {"this_week": applied_this_week, "last_week": applied_last_week,
                         "open": groups.get("open", 0), "tracker_stale": tracker.export_is_stale()},
        "runs": {"this_week": this_week["runs"], "km": this_week["distance_km"],
                 "last_week": last_week["runs"], "last_week_km": last_week["distance_km"]},
        "build": {"hours": build_week["est_hours"], "sessions": build_week["sessions"],
                  "last_week_hours": build_last_week["est_hours"]},
    }
    return "\n".join(lines), counters


def _export_line() -> str:
    written = tracker.export_written_at()
    line = f"- Tracker export written: {written:%Y-%m-%d %H:%M}" if written else "- Tracker export: file not found"
    if tracker.export_is_stale():
        line += f" — WARNING: older than {tracker.STALE_AFTER_HOURS} h, job-search numbers may be out of date"
    return line


def write(today: date | None = None) -> Path:
    path = get_summary_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    markdown, counters = build(today or date.today())
    path.write_text(markdown, encoding="utf-8")
    path.with_suffix(".json").write_text(json.dumps(counters, indent=2), encoding="utf-8")
    log.info("Wrote daily summary -> %s (+ .json counters)", path)
    return path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=date.fromisoformat, help="day of the run (default: today)")
    day = p.parse_args().date or date.today()
    if day != date.today():
        # The summary describes "now" and has one file; a backfill must not overwrite it.
        log.warning("Skipping summary for %s: not today", day)
    else:
        write(day)
