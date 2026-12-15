# Personal Data Platform

An end-to-end data platform over my own life data: fitness (Garmin), tasks (Todoist) and my job-search pipeline.
Built as a portfolio project to practice modern data engineering: ingestion → raw layer → dbt models → orchestration → dashboard.

## Architecture

```mermaid
flowchart LR
    G[Garmin Connect API] --> I[Python ingestion]
    GX[Garmin bulk export<br/>history + fallback] -.planned.-> I
    T[Todoist API] --> I
    A[Application tracker<br/>markdown export] --> I
    GIT[This repo's git log] --> I
    I --> R[(Raw layer<br/>JSON, dt= partitions)]
    R --> D[(DuckDB raw.*)]
    D --> S[dbt staging.*<br/>views]
    S --> M[dbt marts.*<br/>fct_weekly_training<br/>fct_daily_fitness<br/>fct_applications]
    M --> MX[metrics.py<br/>one definition per metric]
    MX --> P[MCP server<br/>domain tools + read-only SQL]
    MX --> SUM[daily-summary.md<br/>counts only]
    P --> C[Claude Desktop / Code]
    SUM --> C
    SUM --> PAN[Status panel<br/>Claude mod]
    M -.M5.-> B[Dashboard]
    O[Airflow 3.4 DAG pdp_daily<br/>daily 07:30] -.runs each step.-> I
    O -.on failure.-> TD[Todoist alert task]
```

### How a day flows
The Airflow DAG `pdp_daily` (`airflow/dags/`) runs seven steps, one task each, daily at 07:30 Israel time:

```
garmin, todoist, tracker, git  (parallel)  ->  load_raw  ->  dbt  ->  summary
                                any task failed  ->  watcher: Todoist alert, run marked failed
```
- `load_raw` and `summary` run when their upstream is done, failed or not (`all_done`), so one failing source
  doesn't block the rest; the `watcher` (`one_failed`) keeps such a run from showing green.
- Every task gets 2 retries, 5 minutes apart (the watcher none); one run at a time (DuckDB has one writer).
- Each module takes the run's date. Events (runs, completed tasks, commits) can be backfilled for any day;
  snapshots (open tasks, the tracker) and the summary skip past days, since today's state must not be filed
  under an old date.

`python -m pipeline.daily` runs the same steps in one process, as a manual fallback when Airflow is down:
a failing step is logged, the rest still run, and the exit code is 1 if any failed.

| # | Step | What it does | Output |
|---|---|---|---|
| 1 | `garmin` | Activities, daily stats, sleep and fitness (readiness, HRV, body battery, training status, VO2max, lactate threshold, race predictions, endurance/hill score) for the last N days | `data/raw/garmin/<entity>/dt=…json` |
| 2 | `todoist` | Projects + tasks (snapshot of today), completed tasks (events by completion date) | `data/raw/todoist/…` |
| 3 | `tracker` | Parses the markdown application tracker into rows (snapshot of today) | `data/raw/tracker/applications/…` |
| 4 | `git` | This repo's commits (hash + timestamps) by local author date | `data/raw/git/commits/…` |
| 5 | `load_raw` | Rebuilds one DuckDB table per raw folder (full refresh + lineage: `dt`, `_source_file`, `_loaded_at`) | `raw.<source>_<entity>` |
| 6 | `dbt` | `dbt build`: staging views, mart tables and their tests; a failed test stops downstream models | `staging.*`, `marts.*` |
| 7 | `summary` | Writes this week's numbers from `metrics.py` | `daily-summary.md` + `.json` counters (outside the repo) |

### Layers
- **Raw (files, then `raw.*`)** – API responses as they came, never edited. Snapshots (state on a day) and events
  (things that happened on a day) are both partitioned by `dt`, so any model can be rebuilt from scratch.
- **Staging (`staging.*`, dbt views)** – one model per source entity: renamed, typed, units in column names
  (`distance_km`, `duration_s`), unknown values as `NULL`.
- **Marts (`marts.*`, dbt tables)** – the answers: weekly running volume (empty weeks filled), one row per
  day of fitness and recovery (VO2max and lactate threshold carried forward), one row per application with its
  latest status and status group, and estimated build sessions from commit times.
- **Metrics (`mcp_server/metrics.py`)** – the only place a number such as "km this month" or "open
  applications" is defined. The MCP tools and the daily summary both call it, so they can't disagree.

### Consumers
- **MCP server** (`mcp_server/server.py`, stdio) – domain tools (`running_summary`, `weekly_training`,
  `application_funnel`) for the common questions, plus `list_tables`, `describe_table` and a guarded
  `run_query` for anything else. Server instructions tell Claude when to use it without being asked.
- **Status panel** – a Claude mod (pane beside the chat) that reads the `.json` counters: applications,
  runs and estimated build hours this week vs last week.
- **Daily summary** – a small markdown file with counts and data freshness that any chat or agent can read,
  even when the laptop and the MCP server are off.

### Concurrency
DuckDB allows one writer per file. Every reader opens a short-lived read-only connection and closes it, and
dbt runs in its own process because dbt-duckdb keeps its connection open until the process exits — otherwise
the pipeline would lock the warehouse for the summary step and for Claude.

The limit works both ways: a reader that stays open, even a read-only one such as a DuckDB UI session, can block
the writer, and `load_raw` then fails with "Permission denied". Close such sessions before the 07:30 run; after a
failure, clear the failed tasks in Airflow (loads are idempotent, so a re-run is safe).

## Stack
| Layer | Tool | Status |
|---|---|---|
| Ingestion | Python 3.12+ (developed on 3.13), `garminconnect` | M0 |
| Raw storage | JSON files → DuckDB | M0–M1 |
| Transformation | dbt (dbt-duckdb) | M2 |
| Scheduling | Windows Task Scheduler (interim, M1), replaced by Airflow in M4 | M1–M4 |
| Agent access | MCP server (official Python SDK) | M3 |
| Status panel | Claude mod (TypeScript) reading the summary counters | M3 |
| Orchestration | Airflow 3.4 in Docker Compose (LocalExecutor, Postgres metadata DB), custom image with the project venv | M4 |
| Dashboard + cloud | TBD | M5 |

## Design decisions
- **Local-first.** DuckDB on a laptop until the model is proven; one cloud provider in M5.
- **Private data stays out of the repo.** The repo is public; the warehouse file and the tracker export live outside it (paths in `.env`).
- **Schedule first, orchestrate later.** Task Scheduler ran the daily entrypoint first so snapshot days stopped getting lost; Airflow (`airflow/`) took over once there were dependencies, retries and backfills to manage. The cutover kept Task Scheduler disabled (not deleted) as the rollback until the DAG's own scheduled runs were green, then removed it. Airflow only orchestrates: tasks call the same module entrypoints, in the project's own Python environment, so Airflow's and dbt's libraries never share one.
- **Raw is immutable.** Every API response lands as-is in `data/raw/<source>/<entity>/dt=YYYY-MM-DD.json`. Transformations never touch raw, so any model can be rebuilt from scratch.
- **Unstable source, planned fallback.** The Garmin API wrapper is unofficial and has broken before when Garmin changed auth. The official bulk export covers history and acts as a fallback.
- **LLM access with least privilege.** The MCP server opens a short-lived read-only DuckDB connection per call
  (never holding the lock the daily writer needs), turns off file/URL access, accepts one parsed `SELECT` only
  and caps rows. Safety lives in the engine and the code, not in the prompt.
- **One definition per metric.** Numbers are defined once in `metrics.py` and reused by every consumer
  (a minimal semantic layer), instead of each consumer writing its own SQL.
- **Estimate, labelled as one.** Build hours come from commit times (commits < 2 h apart = one session,
  +1 h lead): a sessionization in `fct_build_sessions`, shown with `~` everywhere it appears.
- **Fail loud, not silent.** Partial runs still load what arrived, but a watcher task marks the run failed and
  opens a Todoist task, so a green run means every step worked.
- **Idempotent loads.** Re-running a day overwrites that day's partition; no duplicates.

## Repo layout
```
ingestion/      Python extractors, one module per source, + load_raw (raw JSON → DuckDB)
pipeline/       dbt runner, daily summary, Todoist failure alert, and daily.py (manual run of all steps)
mcp_server/     read-only MCP server (server.py), metric definitions (metrics.py), DB access (db.py)
airflow/        Airflow in Docker Compose (docker-compose.yaml) and its DAGs (dags/)
data/raw/       landed raw JSON (gitignored)
dbt/            dbt project: staging (stg_*) and marts (fct_weekly_training, fct_daily_fitness, fct_applications, fct_build_sessions) + tests
docs/           notes and diagrams
```

## Quickstart
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Garmin login, Todoist token, tracker export + warehouse paths
python -m ingestion.garmin --days 30                  # first run: interactive login (MFA if enabled)
python -m pipeline.daily                              # manual full run: last 3 days from all sources → DuckDB → dbt → summary
python -m pipeline.transform build                    # dbt only: models + tests
python -m pipeline.summary                            # daily summary only
claude mcp add pdp-warehouse -- <repo>/.venv/Scripts/python.exe <repo>/mcp_server/server.py
```
Each step of `pipeline.daily` can also run on its own (see *How a day flows*).

Airflow (needs Docker):
```bash
cd airflow
cp .env.example .env                  # FERNET_KEY + host folders (warehouse, exports, Garmin tokens)
docker compose build airflow-scheduler   # image with the project's own venv (build one service: all share it)
docker compose up airflow-init        # first time: metadata DB + admin user
docker compose up -d                  # UI at http://localhost:8080; unpause pdp_daily to schedule it
```

## Milestones
- [x] **M0** Repo, README, architecture; Garmin access; raw JSON landed
- [x] **M1** Todoist + application-tracker ingestion; DuckDB raw tables; daily scheduled run
- [x] **M2** dbt staging/marts + tests
- [x] **M3** MCP server over the warehouse (read-only SQL + domain tools) + daily summary + status panel
- [x] **M4** Orchestration with Airflow (DAG `pdp_daily` in Docker is the only scheduler)
- [ ] **M5** Dashboard + cloud migration
- [ ] **M6** (optional) Scheduled weekly-review agent
