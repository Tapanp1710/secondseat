"""Run a command with SecondSeat's remote database URLs in its environment.

Builds MIGRATE_DATABASE_URL (ss_owner, session pooler :5432), SEED_DATABASE_URL (ss_seeder)
and API_DATABASE_URL (ss_api, transaction pooler :6543) from .secrets/local.env plus
SUPABASE_PROJECT_REF / SUPABASE_POOLER_HOST, so credentials never appear on a command line
or in output. Usage: python scripts/with_remote_env.py <command> [args...]
"""
import os
import subprocess
import sys
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env = dict(l.strip().split("=", 1) for l in open(os.path.join(ROOT, ".secrets", "local.env")) if "=" in l)
ref = os.environ.get("SUPABASE_PROJECT_REF", env.get("SUPABASE_PROJECT_REF", "ybioomxfgbqxbteuukyw"))
host = os.environ.get("SUPABASE_POOLER_HOST", env.get("SUPABASE_POOLER_HOST", "aws-0-ap-northeast-1.pooler.supabase.com"))


def url(role: str, key: str, port: int, driver: str = "postgresql") -> str:
    return f"{driver}://{role}.{ref}:{quote(env[key], safe='')}@{host}:{port}/postgres?sslmode=require"


child = dict(os.environ)
child["MIGRATE_DATABASE_URL"] = url("ss_owner", "SS_OWNER_PASSWORD", 5432)
child["SEED_DATABASE_URL"] = url("ss_seeder", "SS_SEEDER_PASSWORD", 5432)
child["API_DATABASE_URL"] = url("ss_api", "SS_API_PASSWORD", 6543)
child["API_SESSION_DATABASE_URL"] = url("ss_api", "SS_API_PASSWORD", 5432, "postgresql+psycopg")
if "DEMO_USER_PASSWORD" in env:
    child["DEMO_USER_PASSWORD"] = env["DEMO_USER_PASSWORD"]
sys.exit(subprocess.call(sys.argv[1:], env=child))
