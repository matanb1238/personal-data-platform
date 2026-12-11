"""Garmin Connect extractor → raw JSON landing.

Entities (all keyed by day, so any past range can be re-pulled):
- activities, daily_stats, sleep
- fitness: training_readiness, hrv, training_status, max_metrics (VO2max), endurance_score,
  body_battery, race_predictions, hill_score, lactate_threshold

Usage:
    python -m ingestion.garmin --days 30
    python -m ingestion.garmin --start 2026-09-01 --end 2026-10-21

First run logs in with email/password from .env (prompts for an MFA code if the
account has 2FA) and caches tokens in GARMIN_TOKEN_DIR. Later runs reuse the
cached tokens, so the password is only needed once.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv
from garminconnect import Garmin

load_dotenv()
log = logging.getLogger("garmin")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Relative RAW_DIR values resolve against the project root, not the cwd; absolute ones win as-is.
RAW_DIR = PROJECT_ROOT / os.getenv("RAW_DIR", "data/raw") / "garmin"
TOKEN_DIR = os.path.expanduser(os.getenv("GARMIN_TOKEN_DIR", "~/.garminconnect"))
PAUSE_S = 0.5      # between API calls: the API is unofficial, so stay gentle
RANGE_DAYS = 28    # range endpoints are called in windows of at most this many days


def lactate_changes(client: Garmin, start: str, end: str) -> list[dict]:
    """The endpoint groups threshold updates by metric; flatten to one row per update."""
    resp = client.get_lactate_threshold(latest=False, start_date=start, end_date=end) or {}
    return [{"metric": metric, **row} for metric, rows in resp.items() for row in (rows or [])]


# One call per day; the payload is landed as returned (None → no rows).
DAILY = {
    "daily_stats": lambda c, d: c.get_stats(d),
    "sleep": lambda c, d: c.get_sleep_data(d),
    "training_readiness": lambda c, d: c.get_training_readiness(d),  # several readings per day
    "hrv": lambda c, d: c.get_hrv_data(d),
    "training_status": lambda c, d: c.get_training_status(d),  # status/load as of that day
    "max_metrics": lambda c, d: c.get_max_metrics(d),  # VO2max, only on days it was measured
    "endurance_score": lambda c, d: c.get_endurance_score(d, d, "daily"),
}

# One call per window of days, split back into days by the row's date key (first 10 chars).
RANGED = {
    "body_battery": (lambda c, s, e: c.get_body_battery(s, e), "date"),
    "race_predictions": (lambda c, s, e: c.get_race_predictions(s, e, "daily"), "calendarDate"),
    "hill_score": (lambda c, s, e: (c.get_hill_score(s, e) or {}).get("hillScoreDTOList") or [], "calendarDate"),
    "lactate_threshold": (lactate_changes, "from"),  # rows only on days the threshold changed
}


def get_client() -> Garmin:
    """garminconnect>=0.3 handles the cascade itself: load cached tokens from
    TOKEN_DIR, else log in with credentials (+MFA) and dump tokens there."""
    Path(TOKEN_DIR).mkdir(parents=True, exist_ok=True)
    client = Garmin(
        os.getenv("GARMIN_EMAIL"),
        os.getenv("GARMIN_PASSWORD"),
        prompt_mfa=lambda: input("Garmin MFA code: "),
    )
    client.login(TOKEN_DIR)
    saved = any(Path(TOKEN_DIR).iterdir())
    log.info("Logged in; token cache %s", "present" if saved else "MISSING")
    return client


def land(entity: str, day: date, payload) -> Path:
    """Write one day's raw payload. Overwrites → idempotent re-runs."""
    out = RAW_DIR / entity / f"dt={day.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return out


def days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def land_by_day(entity: str, start: date, end: date, rows: list, key: str) -> None:
    """Split a range's rows by their date key and land every day in the range, empty days as []."""
    by_day: dict[str, list] = {}
    for row in rows:
        by_day.setdefault(str(row[key])[:10], []).append(row)
    for day in days(start, end):
        land(entity, day, by_day.get(day.isoformat(), []))


def extract(client: Garmin, start: date, end: date) -> None:
    # Activities: one call for the whole range, then split by start date.
    activities = client.get_activities_by_date(start.isoformat(), end.isoformat())
    land_by_day("activities", start, end, activities, "startTimeLocal")
    log.info("Landed %d activities for %s..%s", len(activities), start, end)

    for entity, (fetch, key) in RANGED.items():
        window = start
        while window <= end:
            window_end = min(window + timedelta(days=RANGE_DAYS - 1), end)
            try:
                land_by_day(entity, window, window_end, fetch(client, window.isoformat(), window_end.isoformat()), key)
            except Exception as exc:  # one failing entity must not kill the run
                log.warning("%s %s..%s failed: %s", entity, window, window_end, exc)
            time.sleep(PAUSE_S)
            window = window_end + timedelta(days=1)

    for day in days(start, end):
        d = day.isoformat()
        for entity, fetch in DAILY.items():
            try:
                payload = fetch(client, d)
                land(entity, day, payload if payload is not None else [])
            except Exception as exc:  # one bad day must not kill the run
                log.warning("%s %s failed: %s", entity, d, exc)
            time.sleep(PAUSE_S)
    log.info("Landed %d daily + %d ranged entities for %s..%s", len(DAILY), len(RANGED), start, end)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    a = p.parse_args()
    end = a.end or date.today()
    start = a.start or end - timedelta(days=a.days - 1)
    extract(get_client(), start, end)


if __name__ == "__main__":
    main()