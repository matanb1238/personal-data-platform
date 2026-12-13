"""Daily run: ingest the last few days from every source, rebuild the DuckDB raw tables, dbt build,
then write the daily summary file.

Usage:
    python -m pipeline.daily            # last 3 days (default)
    python -m pipeline.daily --days 7

Manual fallback that runs every step in one process; Airflow (pdp_daily) calls the same
module entrypoints one task at a time.
Each step runs on its own: a failing source is logged and the rest still run, and the load
always runs so the warehouse reflects whatever raw data exists. The exit code is 1 if any
step failed, so the scheduler can show the run as failed.

The log is appended to <warehouse folder>/logs/daily.log (outside the repo; it can hold
private details such as company names in error messages).
"""
from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from ingestion import garmin, git_activity, load_raw, todoist, tracker
from pipeline import summary

log = logging.getLogger("pipeline.daily")


def setup_logging() -> Path:
    log_file = load_raw.get_warehouse_path().parent / "logs" / "daily.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_file, encoding="utf-8")],
        force=True,  # replace any handlers a library added at import time, so basicConfig always applies
    )
    return log_file


def run_garmin(start: date, end: date) -> None:
    # A scheduled run has no one to type an MFA code: if the cached tokens expired,
    # the login prompt fails here and the step is reported as failed.
    garmin.extract(garmin.get_client(), start, end)


def run_todoist(start: date, end: date) -> None:
    session = todoist.get_session()
    todoist.extract_snapshots(session, date.today())
    todoist.extract_completed(session, start, end)



def run_git(start: date, end: date) -> None:
    git_activity.extract(start, end)


def run_tracker(start: date, end: date) -> None:
    if tracker.export_is_stale():
        log.warning("tracker export last written %s (over %d h ago); today's snapshot repeats that state",
                    tracker.export_written_at(), tracker.STALE_AFTER_HOURS)
    rows = tracker.parse_table(tracker.read_export())
    tracker.land("applications", date.today(), rows)
    log.info("Landed %d applications (snapshot %s)", len(rows), date.today())


def run_load(start: date, end: date) -> None:
    counts = load_raw.load_all()
    if len(counts) < len(load_raw.find_entities()):
        raise RuntimeError("some raw tables failed to load (see warnings above)")


def run_module(module: str, *args: str) -> None:
    """Run `python -m <module>` in a child process, log its output, raise if it fails."""
    out = subprocess.run([sys.executable, "-m", module, *args], capture_output=True,
                         text=True, encoding="utf-8", errors="replace")
    for line in (out.stdout + out.stderr).strip().splitlines():
        log.info("%s | %s", module, line)
    if out.returncode != 0:
        raise RuntimeError(f"{module} exited with {out.returncode} (see its output above)")


def run_dbt(start: date, end: date) -> None:
    # Own process: dbt-duckdb keeps its read-write connection open until the process exits,
    # which would lock the warehouse for every later step (summary) and reader (MCP server).
    run_module("pipeline.transform", "build", "--no-use-colors")


def run_summary(start: date, end: date) -> None:
    summary.write(end)


STEPS = [
    ("garmin", run_garmin),
    ("todoist", run_todoist),
    ("tracker", run_tracker),
    ("git", run_git),
    ("load_raw", run_load),
    ("dbt", run_dbt),
    ("summary", run_summary),
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=3)
    a = p.parse_args()
    end = date.today()
    start = end - timedelta(days=a.days - 1)

    log_file = setup_logging()
    log.info("=== daily run %s..%s ===", start, end)
    failed = []
    for name, step in STEPS:
        try:
            step(start, end)
            log.info("step %s: ok", name)
        except (Exception, SystemExit) as exc:  # SystemExit: missing env var / file in a source
            failed.append(name)
            log.error("step %s: FAILED: %s", name, exc)

    if failed:
        log.error("=== daily run FAILED (%s); log: %s ===", ", ".join(failed), log_file)
        sys.exit(1)
    log.info("=== daily run OK; log: %s ===", log_file)


if __name__ == "__main__":
    main()
