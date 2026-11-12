# Deployment runbook

Targets: Supabase project **SecondSeat** (`ybioomxfgbqxbteuukyw`, region ap-northeast-1 — the project already existed
when this build started; Mumbai was not chosen for it), Render web service `secondseat-api` (Singapore, free),
Vercel project `secondseat-web` (team `tapanp1710s-projects`). Nothing here touches WovenWhale.

## 1. Database roles (once, as the Supabase `postgres` user — SQL editor or MCP)
Only the migration owner is created by hand, from a locally computed SCRAM verifier:
```bash
python scripts/scram_verifier.py .secrets/local.env SS_OWNER_PASSWORD
```
```sql
create role ss_owner login createrole password '<SCRAM verifier>';
grant create on database postgres to ss_owner;
create extension if not exists pgcrypto with schema extensions;
grant usage on schema extensions to ss_owner with grant option;
grant execute on all functions in schema extensions to ss_owner with grant option;
```
Migration 0002 (run as `ss_owner`) creates `ss_api` and `ss_seeder`; then
`MIGRATE_DATABASE_URL=<owner url> python scripts/set_role_passwords.py .secrets/local.env` sets their passwords
(verifiers only).

Pooler connection strings (transaction pooler, port 6543, user `<role>.<project-ref>`):
`postgresql://ss_api.ybioomxfgbqxbteuukyw:<pw>@aws-1-ap-northeast-1.pooler.supabase.com:6543/postgres?sslmode=require`

## 2. Migrate, seed, replay (from a developer machine)
```bash
MIGRATE_DATABASE_URL=<ss_owner url, session pooler 5432> python scripts/migrate.py
python database/seed/generate.py --database-url <ss_seeder url>
SEED_DATABASE_URL=<ss_seeder url> DEMO_USER_PASSWORD=<pw> python scripts/create_demo_users.py
python scripts/replay_predictions.py --database-url <ss_api url as postgresql+psycopg://> --live
```
Verify: `select * from ss.verify_ledger();` returns no rows; row counts match docs/SYNTHETIC_DATA_PROVENANCE.md.

## 3. Render
Create from `render.yaml` (Blueprint) or a web service: root `apps/api`, build `pip install -r requirements.txt`,
start `uvicorn secondseat.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`,
health `/api/health`. Env: `DATABASE_URL` (ss_api, pooler 6543), `JWT_SECRET` (48+ random chars),
`ALLOWED_ORIGINS` (Vercel URL), `APP_ENV=production`, `COOKIE_SECURE=true`, optionally `XAI_API_KEY` / `GEMINI_API_KEY`.
Check: `curl https://<service>.onrender.com/api/health` → `{"status":"ok","database":"ok"}`.

## 4. Vercel
New project from the GitHub repo, root directory `apps/web`, framework Next.js.
Env: `API_ORIGIN=https://<service>.onrender.com` (server-side rewrite target), optional `NEXT_PUBLIC_DEMO_PASSWORD_HINT`.
Then set Render `ALLOWED_ORIGINS` to the Vercel production URL.

## 5. Smoke test
```bash
E2E_BASE_URL=https://<vercel-url> E2E_PASSWORD=<demo pw> npx playwright test   # in apps/web
```
Note: Render free instances sleep after inactivity; the first request can take ~50 s.

## Reset procedure
Operational data: rerun the generator with `--reset` (ss_seeder). The ledger can only be reset by the owner by dropping
and recreating the `ss` schema (deliberately; the application can never do it).
