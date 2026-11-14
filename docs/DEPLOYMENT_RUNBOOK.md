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

Pooler connection strings (user `<role>.<project-ref>`; this project is on **aws-0** — aws-1 returns "tenant not found"):
`postgresql://ss_api.ybioomxfgbqxbteuukyw:<pw>@aws-0-ap-northeast-1.pooler.supabase.com:6543/postgres?sslmode=require`
`scripts/with_remote_env.py <cmd>` builds MIGRATE/SEED/API URLs from `.secrets/local.env` and runs `<cmd>` with them in
its environment, so credentials never appear on a command line or in logs.

## 2. Migrate, seed, replay (from a developer machine)
```bash
MIGRATE_DATABASE_URL=<ss_owner url, session pooler 5432> python scripts/migrate.py
python database/seed/generate.py --database-url <ss_seeder url>
SEED_DATABASE_URL=<ss_seeder url> DEMO_USER_PASSWORD=<pw> python scripts/create_demo_users.py
python scripts/replay_predictions.py --database-url <ss_api url as postgresql+psycopg://> --live
```
Verify: `select * from ss.verify_ledger();` returns no rows; row counts match docs/SYNTHETIC_DATA_PROVENANCE.md.

**Upgrading an existing database to v1.3** (production has 0001–0004): run only `scripts/migrate.py` as `ss_owner`.
It applies `0005_alerts_notes_memory.sql` (new tables only), `0006_scenario_shock_kind.sql` (widens one CHECK) and
`0007_revenue_forecasts_and_scenarios.sql` (widens three CHECKs). None of them touches existing rows, grants on existing
tables, or RLS on existing tables; do **not** re-run the seed or the full replay. Then re-run the Supabase security advisor.
Optionally add revenue forecasts to the existing replay history (append-only, point-in-time):
`python scripts/replay_predictions.py --database-url <ss_api url> --backfill-domain revenue --live`.

## 3. Render (Account A only — the older, GitHub-connected account)
Use **only Account A**. Before any change, confirm the workspace owner (`list_workspaces` via the Render MCP, or the
dashboard's account menu). Account A may hold unrelated services: touch only `secondseat-api`.

1. Create a **free** web service from this repo, branch `main` (or apply `render.yaml` as a Blueprint):
   root `apps/api`, build `pip install -r requirements.txt`, start
   `uvicorn secondseat.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`,
   health check `/api/health`, region Singapore, name `secondseat-api` (the Vercel proxy already points at
   `https://secondseat-api.onrender.com`; if the name is taken, update Vercel's `API_ORIGIN` to the actual URL).
2. Environment (secrets only in Render's Environment tab; run `python scripts/render_env.py` locally to print the two
   secret values for pasting — never commit or share them):
   `DATABASE_URL` (ss_api via the transaction pooler, port 6543), `JWT_SECRET` (48+ random chars),
   `ALLOWED_ORIGINS=https://secondseat-web.vercel.app`, `APP_ENV=production`, `COOKIE_SECURE=true`,
   `LLM_PROVIDER=none`, `PYTHON_VERSION=3.11.9`, `DATABASE_POOL_SIZE=4`, optional `ALERT_SCAN_TOKEN` (24+ chars).
   Do **not** add `GEMINI_API_KEY` or `XAI_API_KEY`.
3. Verify: `curl https://secondseat-api.onrender.com/api/health` → `{"status":"ok","database":"ok"}`, then
   `SMOKE_BASE_URL=https://secondseat-web.vercel.app DEMO_USER_PASSWORD=… python scripts/smoke_api.py`.
4. Optional scheduler: add repository secrets `SECONDSEAT_API_URL` and `ALERT_SCAN_TOKEN` (same value as on Render) in
   GitHub → Settings → Secrets and variables → Actions. Until then the `Scheduled early-warning scan` workflow exits cleanly.

Free-plan limits: the instance sleeps after ~15 minutes idle and takes up to ~1 minute to wake; the in-process alert
loop only runs while awake. No paid instance is required or used.

**Rollback:** redeploy the previous Render deploy from the dashboard (Deploys → Rollback) and, on Vercel, promote the
previous production deployment. Database migrations 0005–0007 are additive and compatible with the previous API, so no
database rollback is needed; `database/rollback/down_0007_0005.sql` exists for manual recovery only.

## 4. Vercel (done: project `secondseat-web`, https://secondseat-web.vercel.app)
New project from the GitHub repo, root directory `apps/web`, **framework Next.js must be set explicitly** (otherwise a
static build fails with "No Output Directory named public"), **Node 24.x** (20.x is discontinued), functions region `sin1`.
Env: `API_ORIGIN=https://<service>.onrender.com` (server-side rewrite target), optional `NEXT_PUBLIC_DEMO_PASSWORD_HINT`.
Then set Render `ALLOWED_ORIGINS` to the Vercel production URL.

## 5. Smoke test
In-process against the production DB (no server needed):
`python scripts/with_remote_env.py sh -c 'DATABASE_URL="$API_DATABASE_URL" python scripts/smoke_api.py'`
Deployed:
```bash
E2E_BASE_URL=https://<vercel-url> E2E_PASSWORD=<demo pw> npx playwright test   # in apps/web
```
Note: Render free instances sleep after inactivity; the first request can take ~50 s.

## Reset procedure
Operational data: rerun the generator with `--reset` (ss_seeder). The ledger can only be reset by the owner by dropping
and recreating the `ss` schema (deliberately; the application can never do it).
