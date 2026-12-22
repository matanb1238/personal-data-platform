"""Publish the public weekly running totals to the Wix CMS (race site).

Usage:
    python -m export.wix_publish --setup      # once: create the two CMS collections (safe to re-run)
    python -m export.wix_publish --dry-run    # print what would be sent, send nothing
    python -m export.wix_publish              # push marts.pub_race_weekly + RaceInfo

Reads the warehouse read-only (mcp_server.db.connect), so it never holds the writer lock.
Writes with Wix's Bulk Save Data Items REST endpoint, which inserts or replaces items by id;
ids are week dates, so re-running a day updates instead of duplicating (idempotent, like the loads).

Only the columns in CONTRACT are sent (see race-site/wix/collections.md). Secrets come from .env:
    WIX_API_KEY   API key with CMS "Manage Data Items" (+ "Manage Data Collections" for --setup)
    WIX_SITE_ID   the race site's ID
Race details (public, typed once in .env):
    RACE_NAME, RACE_START (ISO with offset, e.g. 2027-02-26T07:00:00+02:00),
    RACE_BLOCK_START (Monday, same as dbt var race_block_start), RACE_GOAL_TIME (optional)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timezone
from decimal import Decimal

import requests

from mcp_server.db import connect

log = logging.getLogger("export.wix_publish")

API = "https://www.wixapis.com/wix-data/v2"
WEEKS = "TrainingWeeks"
RACE = "RaceInfo"
TIMEOUT_S = 30

# The public contract: warehouse column -> Wix field. Nothing outside this map is sent.
CONTRACT = {
    "week_start": "weekStart",
    "runs": "runs",
    "distance_km": "distanceKm",
    "duration_min": "durationMin",
    "longest_run_km": "longestRunKm",
    "pace_min_km": "paceMinKm",
    # v2 (Dec 22): weekly split by run kind, easy-run pace, Garmin's predicted half time.
    "easy_km": "easyKm",
    "quality_km": "qualityKm",
    "long_km": "longKm",
    "easy_pace_min_km": "easyPaceMinKm",
    "pred_half_s": "predHalfS",
}

COLLECTIONS = [
    {
        "id": WEEKS,
        "displayName": "Training Weeks",
        "fields": [
            {"key": "weekStart", "displayName": "Week start", "type": "DATE"},
            {"key": "runs", "displayName": "Runs", "type": "NUMBER"},
            {"key": "distanceKm", "displayName": "Distance (km)", "type": "NUMBER"},
            {"key": "durationMin", "displayName": "Duration (min)", "type": "NUMBER"},
            {"key": "longestRunKm", "displayName": "Longest run (km)", "type": "NUMBER"},
            {"key": "paceMinKm", "displayName": "Pace (min/km)", "type": "TEXT"},
            {"key": "easyKm", "displayName": "Easy km", "type": "NUMBER"},
            {"key": "qualityKm", "displayName": "Quality km", "type": "NUMBER"},
            {"key": "longKm", "displayName": "Long-run km", "type": "NUMBER"},
            {"key": "easyPaceMinKm", "displayName": "Easy pace (min/km)", "type": "TEXT"},
            {"key": "predHalfS", "displayName": "Predicted half (s)", "type": "NUMBER"},
        ],
    },
    {
        "id": RACE,
        "displayName": "Race Info",
        "fields": [
            {"key": "raceName", "displayName": "Race name", "type": "TEXT"},
            {"key": "raceStart", "displayName": "Race start", "type": "DATETIME"},
            {"key": "blockStart", "displayName": "Block start", "type": "DATE"},
            {"key": "goalTime", "displayName": "Goal time", "type": "TEXT"},
            {"key": "lastSync", "displayName": "Last sync", "type": "DATETIME"},
        ],
    },
]
PUBLIC_READ = {"insert": "ADMIN", "update": "ADMIN", "remove": "ADMIN", "read": "ANYONE"}

# Health data for the site's health page. Dec 22: at Matan's request these collections are
# readable by ANYONE (no login). publish_private() checks the read permission matches
# HEALTH_READ before every write and stops if it differs, so a change on Wix is noticed.
# To make them owner-only again: set HEALTH_READ = "SITE_MEMBER_AUTHOR", change the collections
# on Wix to match, and set WIX_PRIVATE_MEMBER_ID so every item is owned by his member id.
PRIVATE_READ = "SITE_MEMBER_AUTHOR"
HEALTH_READ = "ANYONE"
PRIVATE = {
    "HealthDaily": ("marts.pvt_race_health_daily", [
        "day", "run_km", "resting_hr", "hrv_ms", "hrv_week_avg_ms", "hrv_status", "sleep_score",
        "readiness_score", "body_battery_high", "body_battery_low", "acute_load", "chronic_load", "acwr", "vo2max"]),
    "HealthWeekly": ("marts.pvt_race_health_weekly", [
        "week_start", "avg_hr", "cadence_spm", "z1_min", "z2_min", "z3_min", "z4_min", "z5_min",
        "easy_avg_hr", "easy_pace_s"]),
}


def camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w.capitalize() for w in rest)


def private_read_permission(collection: str) -> str | None:
    r = requests.get(f"{API}/collections/{collection}", headers=headers(), timeout=TIMEOUT_S)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return (r.json().get("collection", {}).get("permissions") or {}).get("read")


def publish_private(dry_run: bool) -> None:
    """Push the health marts. Items are owned by WIX_PRIVATE_MEMBER_ID when it is set."""
    member = os.getenv("WIX_PRIVATE_MEMBER_ID")
    if HEALTH_READ == PRIVATE_READ and not member:
        log.info("WIX_PRIVATE_MEMBER_ID not set: owner-only health collections skipped")
        return
    for collection, (table, cols) in PRIVATE.items():
        with connect() as con:
            cur = con.execute(f"SELECT wix_id, {', '.join(cols)} FROM {table} ORDER BY 1")
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, row)) for row in cur.fetchall()]
        items = [{"id": row["wix_id"],
                  "data": {**{camel(c): to_json_value(row[c]) for c in cols}, **({"_owner": member} if member else {})}} for row in rows]
        if dry_run:
            log.info("%s: %d private items (not printed)", collection, len(items))
            continue
        read = private_read_permission(collection)
        if read != HEALTH_READ:
            raise RuntimeError(f"{collection}: read permission is {read!r}, expected {HEALTH_READ}; refusing to publish health data")
        bulk_save(collection, items)


def headers() -> dict:
    key, site = os.getenv("WIX_API_KEY"), os.getenv("WIX_SITE_ID")
    if not key or not site:
        raise SystemExit("WIX_API_KEY and WIX_SITE_ID must be set (.env)")
    return {"Authorization": key, "wix-site-id": site, "Content-Type": "application/json"}


def read_weeks() -> list[dict]:
    cols = ", ".join(["wix_id", *CONTRACT])
    with connect() as con:
        cur = con.execute(f"SELECT {cols} FROM marts.pub_race_weekly ORDER BY week_start")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]


def to_json_value(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def to_wix_items(rows: list[dict]) -> list[dict]:
    items = []
    for row in rows:
        data = {wix: to_json_value(row[col]) for col, wix in CONTRACT.items()}
        if isinstance(data["weekStart"], str):
            data["weekStart"] = data["weekStart"][:10]  # date only
        items.append({"id": row["wix_id"], "data": data})
    return items


def race_item(now: datetime) -> dict:
    name, start, block = os.getenv("RACE_NAME"), os.getenv("RACE_START"), os.getenv("RACE_BLOCK_START")
    if not (name and start and block):
        raise SystemExit("RACE_NAME, RACE_START and RACE_BLOCK_START must be set (.env)")
    # Bulk save replaces the whole item, so RaceInfo is fully owned by this script (values from .env).
    return {"id": "race", "data": {
        "raceName": name,
        "raceStart": wix_datetime(datetime.fromisoformat(start)),
        "blockStart": block,
        "goalTime": os.getenv("RACE_GOAL_TIME", ""),
        "lastSync": wix_datetime(now),
    }}


def wix_datetime(dt: datetime) -> dict:
    """DATETIME fields take {"$date": UTC ISO}; a plain string is stored as text (checked Dec 22)."""
    if dt.tzinfo is None:
        raise SystemExit(f"datetime needs an offset, e.g. +02:00: {dt}")
    return {"$date": dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def bulk_save(collection: str, items: list[dict]) -> None:
    for i in range(0, len(items), 1000):  # API limit: 1000 items per call
        chunk = items[i:i + 1000]
        r = requests.post(f"{API}/bulk/items/save", headers=headers(), timeout=TIMEOUT_S,
                          json={"dataCollectionId": collection, "dataItems": chunk})
        if r.status_code >= 400:
            raise RuntimeError(f"{collection}: HTTP {r.status_code}: {r.text[:500]}")
        meta = r.json().get("bulkActionMetadata", {})
        if meta.get("totalFailures"):
            failed = [x["itemMetadata"] for x in r.json().get("results", [])
                      if not x.get("itemMetadata", {}).get("success")]
            raise RuntimeError(f"{collection}: {meta['totalFailures']} items failed: {failed[:3]}")
        log.info("%s: saved %s items", collection, meta.get("totalSuccesses", len(chunk)))


def setup() -> None:
    """Create the collections. An existing collection is left as is (re-run safe)."""
    for c in COLLECTIONS:
        body = {"collection": {**c, "permissions": PUBLIC_READ}}
        r = requests.post(f"{API}/collections", headers=headers(), json=body, timeout=TIMEOUT_S)
        if r.status_code == 409 or "ALREADY_EXISTS" in r.text:
            log.info("%s: already exists, left as is", c["id"])
        elif r.status_code >= 400:
            raise RuntimeError(f"create {c['id']}: HTTP {r.status_code}: {r.text[:500]}")
        else:
            log.info("%s: created", c["id"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--setup", action="store_true", help="create the CMS collections, then exit")
    parser.add_argument("--dry-run", action="store_true", help="print the payload, send nothing")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if args.setup:
        setup()
        return 0

    weeks = to_wix_items(read_weeks())
    race = race_item(datetime.now(timezone.utc))
    if args.dry_run:
        print(json.dumps({WEEKS: weeks, RACE: [race]}, ensure_ascii=False, indent=2))
        publish_private(dry_run=True)
        return 0

    bulk_save(WEEKS, weeks)
    bulk_save(RACE, [race])
    publish_private(dry_run=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
