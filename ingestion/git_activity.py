"""This repo's git commits → raw JSON landing (source for the "build hours" estimate).

Usage:
    python -m ingestion.git_activity --days 7

Events: one file per day under the commit's local author date, holding that day's commits
(an empty list for a day without commits, so a re-run also clears a day). Only the hash and
timestamps are landed: enough to estimate working sessions, nothing else about the work.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("git_activity")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / os.getenv("RAW_DIR", "data/raw") / "git"


def read_commits(start: date, end: date) -> list[dict]:
    """Commits on HEAD authored in [start, end] (local dates), oldest first."""
    try:
        out = subprocess.run(
            ["git", "log", "--reverse", f"--since={start.isoformat()} 00:00",
             f"--until={end.isoformat()} 23:59:59", "--format=%H|%aI|%cI"],
            cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
    except subprocess.CalledProcessError as exc:
        log.error("git log failed: %s", exc.stderr.strip())  # the real reason; stderr is captured
        raise
    commits = []
    for line in out.splitlines():
        sha, authored_at, committed_at = line.split("|")
        commits.append({"sha": sha, "authored_at": authored_at, "committed_at": committed_at})
    return commits


def land(entity: str, day: date, payload) -> Path:
    """Write one day's raw payload. Overwrites → idempotent re-runs."""
    out = RAW_DIR / entity / f"dt={day.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def extract(start: date, end: date) -> None:
    by_day: dict[str, list[dict]] = {}
    for c in read_commits(start, end):
        by_day.setdefault(datetime.fromisoformat(c["authored_at"]).date().isoformat(), []).append(c)
    day = start
    while day <= end:
        land("commits", day, by_day.get(day.isoformat(), []))
        day += timedelta(days=1)
    log.info("Landed %d commits for %s..%s", sum(map(len, by_day.values())), start, end)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--end", type=date.fromisoformat, help="last day (default: today); the orchestrator passes its logical date")
    a = p.parse_args()
    end = a.end or date.today()
    extract(end - timedelta(days=a.days - 1), end)


if __name__ == "__main__":
    main()
