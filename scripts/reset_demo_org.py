"""Rebuild the local, disposable WovenWhale demo database from scratch (reproducible demo reset).

Steps: drop + recreate the database, Supabase shim, migrations 0001-0009, deterministic generator (seed 20261110),
demo users, point-in-time ledger replay (--live), validator. Everything is synthetic.

Safety: refuses any non-localhost server and refuses database names other than an allow-listed disposable demo
name, so it can never touch the Saanjh copy (`postgres`) or any shared/production database.

Usage: DEMO_USER_PASSWORD=<local password> python scripts/reset_demo_org.py [--db wovenwhale]
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
HOST, PORT = "localhost", 54330
ALLOWED = {"wovenwhale", "wovenwhale_demo", "saanjh_clean_disposable"}


def run(cmd, env=None):
    print("->", " ".join(c if "@" not in c else c.split("@")[0].rsplit(":", 1)[0] + ":***@" + c.split("@")[1] for c in cmd), flush=True)
    r = subprocess.run(cmd, env={**os.environ, **(env or {})}, cwd=ROOT)
    if r.returncode:
        raise SystemExit(f"step failed ({r.returncode})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="wovenwhale")
    a = ap.parse_args()
    if a.db not in ALLOWED:
        raise SystemExit(f"refusing: {a.db!r} is not an allow-listed disposable demo database")
    pw = os.environ.get("DEMO_USER_PASSWORD")
    if not pw or len(pw) < 12:
        raise SystemExit("set DEMO_USER_PASSWORD (12+ chars) for the local demo users")
    owner = f"postgresql://postgres:localdev@{HOST}:{PORT}"
    with psycopg.connect(f"{owner}/postgres", autocommit=True) as c:
        c.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname = %s and pid <> pg_backend_pid()", (a.db,))
        c.execute(f'drop database if exists "{a.db}"')
        c.execute(f'create database "{a.db}"')
    with psycopg.connect(f"{owner}/{a.db}", autocommit=True) as c:
        c.execute((ROOT / "database" / "local" / "00_supabase_shim.sql").read_text(encoding="utf-8"))
    py = sys.executable
    run([py, "scripts/migrate.py"], {"MIGRATE_DATABASE_URL": f"{owner}/{a.db}"})
    seeder, api = f"postgresql://ss_seeder:localdev@{HOST}:{PORT}/{a.db}", f"postgresql://ss_api:localdev@{HOST}:{PORT}/{a.db}"
    if a.db.startswith("wovenwhale"):
        run([py, "-m", "database.seed.wovenwhale", "--database-url", seeder, "--reset"])
        run([py, "scripts/create_demo_users.py", "--org", "wovenwhale"], {"SEED_DATABASE_URL": seeder, "DEMO_USER_PASSWORD": pw})
    else:
        run([py, "database/seed/generate.py", "--database-url", seeder])
        run([py, "scripts/create_demo_users.py"], {"SEED_DATABASE_URL": seeder, "DEMO_USER_PASSWORD": pw})
    run([py, "scripts/replay_predictions.py", "--database-url", api.replace("postgresql://", "postgresql+psycopg://"), "--live"])
    if a.db.startswith("wovenwhale"):
        run([py, "scripts/validate_dataset.py", "--database-url", api])
    else:
        # The Saanjh generator predates validate_dataset.py; its known chronology quirk (same-day shipments timestamped
        # before the order) is documented in docs/WOVENWHALE_LIMITATIONS.md. Its own tests cover it instead.
        print("validator skipped for the Saanjh dataset (see docs/WOVENWHALE_LIMITATIONS.md)")
    print(f"reset complete: {a.db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
