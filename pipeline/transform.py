"""Run dbt on the warehouse with the settings from .env.

Usage:
    python -m pipeline.transform build          # run models + tests (default)
    python -m pipeline.transform run -s fct_weekly_training

dbt does not read .env, so this loads it first (WAREHOUSE_PATH is used by dbt/profiles.yml),
then calls dbt in-process with the project and profile in dbt/.
"""
from __future__ import annotations

import sys
from pathlib import Path

from dbt.cli.main import dbtRunner
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = PROJECT_ROOT / "dbt"


def run_dbt(args: list[str]) -> bool:
    """Run one dbt command; True if it succeeded (all models built, all tests passed)."""
    load_dotenv(PROJECT_ROOT / ".env")
    result = dbtRunner().invoke([*args, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)])
    return result.success


def main() -> None:
    ok = run_dbt(sys.argv[1:] or ["build"])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
