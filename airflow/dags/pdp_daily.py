from datetime import datetime

from airflow.sdk import DAG
from airflow.providers.standard.operators.bash import BashOperator

PYTHON = "/opt/pdp-venv/bin/python"
PROJECT_DIR = "/opt/pdp"
# The run's day. A run started without a logical date (e.g. CLI/API trigger) has no {{ ds }};
# fall back to when the run was due, so the template still renders.
RUN_DATE = "{{ (dag_run.logical_date or dag_run.run_after) | ds }}"

with DAG(
    dag_id="pdp_daily",
    start_date=datetime(2026, 11, 1),  # earliest day a run (or backfill) may cover
    schedule=None,      # manual only while Task Scheduler still owns the daily run
    catchup=False,
    max_active_runs=1,  # DuckDB has one writer: never two runs loading at once
) as dag:
    garmin = BashOperator(
        task_id="garmin",
        bash_command=f"{PYTHON} -m ingestion.garmin --days 3 --end {RUN_DATE}",
        cwd=PROJECT_DIR,
    )

    todoist = BashOperator(
        task_id="todoist",
        bash_command=f"{PYTHON} -m ingestion.todoist --days 3 --end {RUN_DATE}",
        cwd=PROJECT_DIR,
    )

    tracker = BashOperator(
        task_id="tracker",
        bash_command=f"{PYTHON} -m ingestion.tracker --date {RUN_DATE}",
        cwd=PROJECT_DIR,
    )

    git = BashOperator(
        task_id="git",
        bash_command=f"{PYTHON} -m ingestion.git_activity --days 3 --end {RUN_DATE}",
        cwd=PROJECT_DIR,
    )

    load_raw = BashOperator(
        task_id="load_raw",
        bash_command=f"{PYTHON} -m ingestion.load_raw",
        cwd=PROJECT_DIR,
        trigger_rule="all_done",
    )

    dbt = BashOperator(
        task_id="dbt",
        bash_command=f"{PYTHON} -m pipeline.transform build --no-use-colors",
        cwd=PROJECT_DIR,
    )

    summary = BashOperator(
        task_id="summary",
        bash_command=f"{PYTHON} -m pipeline.summary --date {RUN_DATE}",
        cwd=PROJECT_DIR,
        trigger_rule="all_done",
    )

    watcher = BashOperator(
        task_id="watcher",
        bash_command="echo One of the tasks has failed; exit 1",
        trigger_rule="one_failed",
    )

    [garmin, todoist, tracker, git] >> load_raw >> dbt >> summary
    [garmin, todoist, tracker, git, load_raw, dbt, summary] >> watcher
