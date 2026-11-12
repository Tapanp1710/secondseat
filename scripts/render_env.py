"""Print the secret environment variables for the Render service, for the account owner to paste
into the Render dashboard (Environment tab). Run it yourself in a private terminal:

    python scripts/render_env.py

Values come from .secrets/local.env (never committed). Nothing is sent anywhere.
"""
import os
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env = dict(l.strip().split("=", 1) for l in open(os.path.join(ROOT, ".secrets", "local.env")) if "=" in l)
ref = env.get("SUPABASE_PROJECT_REF", "ybioomxfgbqxbteuukyw")
host = env.get("SUPABASE_POOLER_HOST", "aws-0-ap-northeast-1.pooler.supabase.com")
print(f"DATABASE_URL=postgresql://ss_api.{ref}:{quote(env['SS_API_PASSWORD'], safe='')}@{host}:6543/postgres?sslmode=require")
print(f"JWT_SECRET={env['JWT_SECRET']}")
print("# Demo login password (for you, not for Render):")
print(f"# DEMO_USER_PASSWORD={env['DEMO_USER_PASSWORD']}")
