"""Build a clean local demo database from the repository's migrations and synthetic seed (the same steps CI runs).

Usage (local docker-compose Postgres only):
    python scripts/build_local_demo_db.py --name secondseat_demo [--host localhost --port 54330]

Safety:
* Refuses any host other than localhost / 127.0.0.1 / ::1. It never connects to Supabase or any hosted database.
* Never drops, truncates or resets anything. If the database already exists it stops; pick a new name.
* Data is the synthetic Saanjh Threads organisation (database/seed/generate.py) plus the demo people/work seed.
Environment: LOCAL_PG_PASSWORD (default 'localdev', the docker-compose password) and DEMO_USER_PASSWORD (required).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
LOCAL = {"localhost", "127.0.0.1", "::1"}


def run(cmd: list[str], env: dict) -> None:
    print("+", " ".join(c if "localdev" not in c and "Demo" not in c else "<redacted>" for c in cmd), flush=True)
    subprocess.run(cmd, check=True, env={**os.environ, **env}, cwd=ROOT)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=54330)
    a = ap.parse_args()
    if a.host not in LOCAL:
        print("Refusing: only a local Postgres (localhost) may be used for the demo database.", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", a.name) or a.name in ("postgres", "template0", "template1"):
        print("Refusing: use a new lowercase database name such as secondseat_demo.", file=sys.stderr)
        return 2
    demo_pw = os.environ.get("DEMO_USER_PASSWORD")
    if not demo_pw:
        print("Set DEMO_USER_PASSWORD (the local demo password).", file=sys.stderr)
        return 2
    pw = os.environ.get("LOCAL_PG_PASSWORD", "localdev")
    admin = f"postgresql://postgres:{pw}@{a.host}:{a.port}/postgres"
    with psycopg.connect(admin, autocommit=True) as c:
        if c.execute("select 1 from pg_database where datname = %s", (a.name,)).fetchone():
            print(f"Database {a.name} already exists; nothing was changed. Choose a new name.", file=sys.stderr)
            return 3
        c.execute(f'create database "{a.name}"')
    owner = f"postgresql://postgres:{pw}@{a.host}:{a.port}/{a.name}"
    seeder = f"postgresql://ss_seeder:{pw}@{a.host}:{a.port}/{a.name}"
    with psycopg.connect(owner, autocommit=True) as c:
        c.execute((ROOT / "database/local/00_supabase_shim.sql").read_text(encoding="utf-8"))
    py = sys.executable
    run([py, "scripts/migrate.py"], {"MIGRATE_DATABASE_URL": owner})
    run([py, "database/seed/generate.py", "--database-url", seeder], {})
    run([py, "scripts/create_demo_users.py"], {"SEED_DATABASE_URL": seeder, "DEMO_USER_PASSWORD": demo_pw})
    run([py, "scripts/replay_predictions.py", "--database-url", f"postgresql+psycopg://ss_api:{pw}@{a.host}:{a.port}/{a.name}", "--live"], {})
    run([py, "scripts/seed_people_work.py"], {"SEED_DATABASE_URL": seeder, "DEMO_USER_PASSWORD": demo_pw})
    print(f"Ready: DATABASE_URL=postgresql://ss_api:<password>@{a.host}:{a.port}/{a.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
