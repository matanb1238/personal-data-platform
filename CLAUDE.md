# Personal Data Platform — context for Claude

## What this is
My (Matan's) single data-engineering portfolio project. Pipeline from my own data
(Garmin, Todoist, job-application tracker) → raw layer → DuckDB → dbt → orchestration → dashboard.
Goal: close the DE gaps interviewers ask about (dbt, orchestration, cloud) and have one
end-to-end story to present. Time cap: 5–6 h/week; job search always comes first.

## How to work with me (most important)
- I'm learning. **Do not write or edit code unless I explicitly ask** ("write it", "fix it").
- Default mode: explain concepts, give me a small task + hints, then review the code I wrote.
- Ask me questions that test understanding (why, trade-offs, what breaks).
- You may run read-only / verification commands freely (git status, running the pipeline,
  querying DuckDB, tests). Ask before installing packages or deleting files.
- Point out interview angles: how I'd explain a decision to an interviewer.
- Explanations in Hebrew; code, comments, commit messages and technical terms in English.
- Keep answers short and concrete.

## Environment
- Windows + PowerShell, PyCharm.
- Python 3.13 in `.venv` (created with `py -3.13 -m venv .venv`).
  ⚠️ Plain `python` outside the venv points to 3.9 — always activate first:
  `.venv\Scripts\Activate.ps1` (prompt must show `(.venv)`).
- Secrets in `.env` (gitignored). Template: `.env.example`.
- PyCharm 2023.1 predates Python 3.13: it labels the venv "Python 3.10" (cosmetic) and its package
  list needs `setuptools<81` in the venv (for `pkg_resources`). Not a project dependency.

## Architecture & conventions
- `mcp_server/metrics.py` — the one definition of each metric (used by MCP tools + daily summary);
  `mcp_server/db.py` — short-lived read-only connections.
- `pipeline/summary.py` — last step of `pipeline.daily`: counts-only `daily-summary.md` at `DAILY_SUMMARY_PATH`
  (outside the repo). dbt runs as a child process (dbt-duckdb holds its connection until process exit).
- `mcp_server/server.py` — read-only MCP server over the warehouse; run by file path (no cwd needed):
  `.venv\Scripts\python.exe <repo>\mcp_server\server.py`. Never print() there (stdout = protocol).
- `ingestion/git_activity.py` — this repo's commits (hash + times) → build-hours estimate.
- `ingestion/<source>.py` — one extractor per source, run as `python -m ingestion.<source> --days N`.
- Raw layer is immutable: `data/raw/<source>/<entity>/dt=YYYY-MM-DD.json` (Hive-style partitions).
- Loads are idempotent: re-running a day overwrites that day's file.
- Entrypoints take the run date (`--end` for events, `--date` for snapshots/summary; default today). Snapshots
  can't be backfilled: a past date logs a warning and skips (never write today's state under an old dt).
- One failing day/entity must not kill the run (log a warning, continue).
- Always write files with `encoding="utf-8"` (Hebrew activity names; Windows default is cp1252).
- `data/raw/` and `*.duckdb` are gitignored.
- Warehouse: DuckDB file **outside the repo**, path in `WAREHOUSE_PATH` (`.env`) — the repo is public and
  the tables hold private data (decided 2026-12-08).
- `airflow/` — Docker Compose (LocalExecutor, Postgres), `dags/`; secrets + host folders in `airflow/.env`
  (gitignored, template `.env.example`). Image `pdp-airflow` (`airflow/Dockerfile`, context = repo root) adds
  the project venv at `/opt/pdp-venv`; repo mounted at `/opt/pdp`, warehouse `/data/warehouse`, exports
  `/data/exports`; Linux paths set in compose `environment` (win over `.env`: load_dotenv no override).
  Run from `airflow/`: `docker compose build airflow-scheduler` (one service: avoids a parallel-tag race),
  `docker compose up -d`, UI http://localhost:8080. Containers run in UTC.
- Scheduling: Airflow DAG `pdp_daily` is the only scheduler (since 2026-12-11; Task Scheduler task removed
  12-13): daily 07:30 Asia/Jerusalem, each step = one module entrypoint, retries, Todoist alert on failure.
  Docker Desktop auto-starts with Windows. Check: `docker compose exec -T airflow-scheduler airflow dags
  list-runs pdp_daily` (from `airflow/`); fix a failed run with `airflow tasks clear` on the failed tasks.
  ⚠️ The warehouse has a single writer: close DuckDB UI / other sessions before 07:30, or `load_raw` fails
  with "Permission denied" (happened 12-13). `python -m pipeline.daily` = manual fallback (all steps, one process).
- Tasks are tracked in Jira (matanb.atlassian.net, project SCRUM): epic A = SCRUM-5, epic B = SCRUM-6.

## Sources
- **Garmin**: `garminconnect` >= 0.3 (unofficial, breaks when Garmin changes auth).
  `Garmin(email, pw, prompt_mfa=...).login(TOKEN_DIR)` loads cached tokens or logs in and saves
  them to `~/.garminconnect/garmin_tokens.json`. Entities: activities, daily_stats, sleep + fitness (12-11):
  training_readiness, hrv, training_status, max_metrics, endurance_score (one call/day), body_battery,
  race_predictions, hill_score, lactate_threshold (ranged calls in 28-day windows, split by day). All date-keyed
  → backfillable; 0.5 s pause between calls. History from 2026-09-30; HRV from 10-08, VO2max/LT from 11-01.
  Fallback: official Garmin bulk export.
- **Todoist**: API v1 (`https://api.todoist.com/api/v1`), token in `TODOIST_TOKEN`.
  Cursor pagination (`next_cursor`). Entities: projects + tasks (snapshots, dt = extraction day),
  completed_tasks (events, dt = completion date in UTC; endpoint returns `items`, max 3-month range).
- **Application tracker**: source of truth is the claude.ai project "Matan's Company"
  (`claude/application-tracker.md`, updated by a Gmail-scanner task + chats). A scheduled Claude task (PC on; time TBD,
  see Status) exports it to `TRACKER_EXPORT_PATH` (outside the repo) per `claude/tracker-export-contract.md`:
  `# | Company | Role | Track | Channel | Applied | Stage | Next action`, Stage = `**<status> YYYY-MM-DD** text`.
  Headers normalized to snake_case at landing; staging parses Stage and unions the v1 format (to 12-08).

## Status (2026-12-13)
- Done: M0–M4. M4 (SCRUM-29, closed 12-13): Airflow `pdp_daily` is the only scheduler; Task Scheduler task,
  `run_daily.cmd` and `.last_success` removed. Garmin fitness → 9 stg models + `fct_daily_fitness` (12-11).
- 12-13 07:30 run failed at load_raw (DuckDB UI held the warehouse file); cleared + re-run green.
- Next: SCRUM-16 skill (needs CV + 2–3 JDs + where it lives). SCRUM-17..19 open. Then M5 (dashboard + cloud).

## End of session (always)
Before we finish a session: update the "## Status" section (dated, max 6 lines:
done / current milestone / next step / blockers), then commit and push.
Unpushed status is invisible to the rest of my system (other agents read this file from GitHub).

## Roadmap
Re-ordered 2026-12-08 to match the Jira build sprint (MCP moved up from optional M5).
- M0 Repo + Garmin raw landing
- M1 Todoist + application tracker; DuckDB raw tables + `pipeline.daily` + Task Scheduler (SCRUM-10/11, due 12-17)
- M2 dbt staging/marts (fct_workouts, fct_tasks, fct_applications, dim_date) + tests (SCRUM-13, due 12-28)
- M3 MCP server over the warehouse + daily summary file (SCRUM-12/14, due 2027-01-08)
- M4 Orchestration — Airflow (decided 2026-11-02; more common in Israeli DE job postings), replaces Task Scheduler (done 2026-12-13)
- M5 Dashboard + one cloud (BigQuery likely)
- M6 (optional) weekly-review agent
