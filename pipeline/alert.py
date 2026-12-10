"""Alert: create a Todoist task when the daily pipeline fails (called by the DAG's watcher)."""
from __future__ import annotations

import argparse
import logging

from ingestion.todoist import BASE_URL, get_session

log = logging.getLogger("pipeline.alert")


def send(day: str, run_id: str) -> None:
    session = get_session()
    resp = session.post(
        f"{BASE_URL}/tasks",
        json={
            "content": f"PDP pipeline failed ({day})",
            "description": f"http://localhost:8080/dags/pdp_daily/runs/{run_id}",
            "due_string": "today",
            "priority": 4,
        },
        timeout=30,
    )
    resp.raise_for_status()
    log.info("Alert task created in Todoist for %s", day)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--run-id", required=True)
    a = p.parse_args()
    send(a.date, a.run_id)