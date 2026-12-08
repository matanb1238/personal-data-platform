# Personal Data Platform

An end-to-end data platform over my own life data: fitness (Garmin), tasks (Todoist) and my job-search pipeline.
Built as a portfolio project to practice modern data engineering: ingestion → raw layer → dbt models → orchestration → dashboard.

## Architecture

```mermaid
flowchart LR
    G[Garmin Connect API] --> I[Python ingestion]
    GX[Garmin bulk export<br/>history + fallback] --> I
    T[Todoist API] --> I
    A[Application tracker<br/>markdown] --> I
    I --> R[(Raw layer<br/>JSON files, partitioned by date)]
    R --> D[(DuckDB raw tables)]
    D --> S[dbt staging]
    S --> M[dbt marts<br/>fct_workouts · fct_tasks<br/>fct_applications · dim_date]
    M --> B[Dashboard]
    M --> P[MCP server<br/>read-only SQL for Claude]
    O[Scheduler<br/>Task Scheduler → Airflow] -.schedules.-> I
    O -.schedules.-> S
```

## Stack
| Layer | Tool | Status |
|---|---|---|
| Ingestion | Python 3.12+ (developed on 3.13), `garminconnect` | M0 |
| Raw storage | JSON files → DuckDB | M0–M1 |
| Transformation | dbt (dbt-duckdb) | M2 |
| Scheduling | Windows Task Scheduler (interim) | M1 |
| Agent access | MCP server (official Python SDK) | M3 |
| Orchestration | Airflow | M4 |
| Dashboard + cloud | TBD | M5 |

## Design decisions
- **Local-first.** DuckDB on a laptop until the model is proven; one cloud provider in M5.
- **Private data stays out of the repo.** The repo is public; the warehouse file and the tracker export live outside it (paths in `.env`).
- **Schedule first, orchestrate later.** Task Scheduler runs the daily entrypoint now so snapshot days stop getting lost; Airflow takes over the same entrypoint once there are dependencies, retries and backfills to manage.
- **Raw is immutable.** Every API response lands as-is in `data/raw/<source>/<entity>/dt=YYYY-MM-DD.json`. Transformations never touch raw, so any model can be rebuilt from scratch.
- **Unstable source, planned fallback.** The Garmin API wrapper is unofficial and has broken before when Garmin changed auth. The official bulk export covers history and acts as a fallback.
- **LLM access with least privilege.** The MCP server opens a short-lived read-only DuckDB connection per call
  (never holding the lock the daily writer needs), turns off file/URL access, accepts one parsed `SELECT` only
  and caps rows. Safety lives in the engine and the code, not in the prompt.
- **Idempotent loads.** Re-running a day overwrites that day's partition; no duplicates.

## Repo layout
```
ingestion/      Python extractors, one module per source, + load_raw (raw JSON → DuckDB)
pipeline/       daily entrypoint the scheduler calls
mcp_server/     read-only MCP server so Claude can query the warehouse
data/raw/       landed raw JSON (gitignored)
dbt/            dbt project: staging (stg_*) and marts (fct_weekly_training, fct_applications) + tests
docs/           notes and diagrams
```

## Quickstart
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Garmin login, Todoist token, tracker export + warehouse paths
python -m ingestion.garmin --days 30                  # first run: interactive login (MFA if enabled)
python -m pipeline.daily                              # every day: last 3 days from all sources → DuckDB → dbt
python -m pipeline.transform build                    # dbt only: models + tests
claude mcp add pdp-warehouse -- <repo>/.venv/Scripts/python.exe <repo>/mcp_server/server.py
```
`pipeline.daily` runs each extractor (`ingestion.garmin`, `ingestion.todoist`, `ingestion.tracker`), then
`ingestion.load_raw`, which rebuilds one `raw.<source>_<entity>` table per raw folder, then `dbt build`
(`staging.*` views, `marts.*` tables, tests). Each step can also run on its own.

## Milestones
- [x] **M0** Repo, README, architecture; Garmin access; raw JSON landed
- [ ] **M1** Todoist + application-tracker ingestion; DuckDB raw tables; daily scheduled run
- [ ] **M2** dbt staging/marts + tests
- [ ] **M3** MCP server over the warehouse (read-only SQL) + daily summary
- [ ] **M4** Orchestration with Airflow
- [ ] **M5** Dashboard + cloud migration
- [ ] **M6** (optional) Scheduled weekly-review agent
