"""Boot step for the Kaira public demo on Render (Dockerfile.render), then hand over to public.sh.

On every start (all steps are idempotent):
  1. Supabase compatibility shim (plain Postgres), checksummed migrations, ss_api / ss_seeder passwords
     (as the database owner, from MIGRATE_DATABASE_URL = the Render Postgres internal connection string);
  2. visitor shops: one synthetic shop + one viewer login per entry in KAIRA_VISITORS ("email:password,email:password").
     The logins are chosen by the operator and kept outside the repository; they are never printed here.
     An existing shop is left unchanged;
  3. DATABASE_URL = the same database as the ss_api role; ALLOWED_ORIGINS defaults to RENDER_EXTERNAL_URL;
  4. exec deploy/kaira/public.sh (API on 127.0.0.1:8010, web on $PORT).
The owner URL is removed from the environment before the app starts.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg

APP = Path("/app")
# database/local/00_supabase_shim.sql (that folder is excluded from the Docker build context)
SHIM = """
create schema if not exists extensions;
do $$ begin
  if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if;
end $$;
"""


def run(*args: str, env: dict | None = None) -> None:
    subprocess.run([sys.executable, *args], cwd=APP, env=env or os.environ.copy(), check=True)


def with_user(url: str, user: str, password: str) -> str:
    u = urlsplit(url)
    host = u.hostname + (f":{u.port}" if u.port else "")
    # Supabase's pooler names the tenant in the user ("ss_owner.<project-ref>"); keep that suffix for the other roles.
    if u.username and "." in u.username:
        user = f"{user}.{u.username.split('.', 1)[1]}"
    return urlunsplit((u.scheme, f"{quote(user)}:{quote(password, safe='')}@{host}", u.path, u.query, u.fragment))


def main() -> None:
    owner = os.environ["MIGRATE_DATABASE_URL"]
    api_pw, seeder_pw = os.environ["SS_API_PASSWORD"], os.environ["SS_SEEDER_PASSWORD"]

    print("boot: shim", flush=True)
    with psycopg.connect(owner, autocommit=True) as conn:
        conn.execute(SHIM)
    print("boot: migrations", flush=True)
    run("scripts/migrate.py")
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".env") as f:
        f.write(f"SS_API_PASSWORD={api_pw}\nSS_SEEDER_PASSWORD={seeder_pw}\n")
    try:
        run("scripts/set_role_passwords.py", f.name)
    finally:
        os.unlink(f.name)

    visitors = [v.split(":", 1) for v in os.environ.get("KAIRA_VISITORS", "").split(",") if ":" in v]
    if visitors:
        print(f"boot: visitor shops ({len(visitors)})", flush=True)
        sys.path.insert(0, str(APP / "scripts"))
        import provision_demo_visitors as pdv  # noqa: E402

        emails = [e for e, _ in visitors]
        pws = iter(p for _, p in visitors)

        class _Secrets:  # the operator's chosen passwords instead of random ones
            @staticmethod
            def token_urlsafe(_n=None):
                return next(pws)

        pdv.visitor_email = lambda batch, n: emails[n - 1]
        pdv.secrets = _Secrets
        seed = with_user(owner, "ss_seeder", seeder_pw)
        os.environ["SEED_DATABASE_URL"] = seed
        out = Path(tempfile.mkdtemp()) / "visitors.txt"
        try:
            pdv.main(["--batch", "r", "--count", str(len(visitors)), "--out", str(out),
                      "--allow-remote-host", urlsplit(seed).hostname])
        finally:
            out.unlink(missing_ok=True)
            os.environ.pop("SEED_DATABASE_URL", None)

    env = {k: v for k, v in os.environ.items()
           if k not in ("MIGRATE_DATABASE_URL", "SS_API_PASSWORD", "SS_SEEDER_PASSWORD", "KAIRA_VISITORS")}
    env["DATABASE_URL"] = with_user(owner, "ss_api", api_pw)
    if not env.get("ALLOWED_ORIGINS") and env.get("RENDER_EXTERNAL_URL"):
        env["ALLOWED_ORIGINS"] = env["RENDER_EXTERNAL_URL"].rstrip("/")
    print("boot: database ready; starting the app", flush=True)
    os.execve("/app/deploy/kaira/public.sh", ["/app/deploy/kaira/public.sh"], env)


if __name__ == "__main__":
    main()
