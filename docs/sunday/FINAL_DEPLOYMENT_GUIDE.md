# Kaira: deployment guide

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Nothing in this guide has been executed against any hosted service. It is the procedure for the owner. Each step says
what it costs: everything runs on free tiers except Sarvam usage (billed per request) and an optional LLM.

## Target topology (no laptop required)
| Piece | Where | Plan | Notes |
|---|---|---|---|
| Web (`apps/sunday`) | Vercel | Hobby (free) | Next.js; `/api/*` is rewritten server-side to the API |
| API + inline job worker | Render web service `sunday-api` | Free | Sleeps after 15 min idle (cold start ≈ 30–60 s) |
| Database | Supabase (a **new** project, not SecondSeat's) | Free | Postgres 17, transaction pooler, daily backups on paid plans only |
| Scheduler | GitHub Actions `sunday-scheduler.yml` | Free minutes | Every 30 min: wakes the API, runs due jobs |
| Speech | Sarvam API | Billed | Required for live audio in production |
| LLM | Optional provider | Billed or self-hosted | Off by default |

Why not serverless for the API: live audio uses a long-lived per-stream worker and an in-process segmenter; Vercel
functions cannot hold that state. Render web services are long-running processes and support it.

## 1. Database (Supabase)
**Choose where the database lives first (owner decision; verified 2026-11-16).** Supabase allows **two active free
projects per user, counted across every organisation where that user is Owner or Admin** (Supabase billing docs). The
connected account already runs `wovenwhale-demo` and `callkaro-production`, so a new free Supabase project, even in a new
organisation, cannot be created by the same login. Options:
| Option | Cost | Notes |
|---|---|---|
| A. New organisation on Supabase **Pro** with only the Kaira project | about $25/month (Pro includes $10 compute credit, which covers one Micro project) | daily backups included; existing projects untouched. Do not upgrade the existing organisation: its other projects would then be billed compute too |
| B. A Supabase account owned by someone else (their free slots), you invited with a role below Admin | free | the owner of that account controls the database |
| C. Any other managed Postgres 17 with `pgcrypto` and `pg_trgm`, e.g. Neon free (1 GB, 100 CU-hours) | free | Kaira needs only `database/local/00_supabase_shim.sql` (7 lines: `extensions` schema, `anon`/`authenticated` roles); CI runs every migration on plain Postgres 17. **Unverified on Neon**: the migrations create roles; do a trial migration first |
| D. Pause `wovenwhale-demo` | free | excluded by the owner |
| (not suitable) Render free Postgres | free | expires after 30 days, deleted 14 days later, no backups |

The steps below assume Supabase (A or B).
1. Create a new Supabase project (region close to Render Singapore, e.g. ap-south-1 Mumbai or ap-southeast-1).
   Do **not** use the SecondSeat production project.
2. In the SQL editor (as `postgres`), create the migration owner from a locally computed verifier, exactly as in
   `docs/DEPLOYMENT_RUNBOOK.md` §1 (`ss_owner`, `pgcrypto`, `pg_trgm` available in `extensions`).
3. From your machine (owner connection on the **session** pooler, port 5432):
   ```
   MIGRATE_DATABASE_URL=<ss_owner url> python scripts/migrate.py          # applies the 27 files 0001…0030 (0008, 0009, 0023 do not exist); checksums recorded
   MIGRATE_DATABASE_URL=<ss_owner url> python scripts/set_role_passwords.py .secrets/local.env
   ```
4. Choose data:
   - **Demo** (synthetic, labelled; optional, **not recommended on the production database**: it adds three demo logins):
     `SEED_DATABASE_URL=<ss_seeder url> DEMO_USER_PASSWORD=<12+ chars> python scripts/seed_sunday.py --allow-remote-host <db host>`
     (the script refuses any non-local host unless that exact host is named)
   - **Real shop** (validation): `SEED_DATABASE_URL=<ss_seeder url> OWNER_PASSWORD=<12+ chars> python scripts/create_sunday_business.py --id <id> --name "<Shop>" --kind kirana --owner-email <email> --owner-name <name> [--catalogue products.csv]`
     (`demo_data=false`, so every screen and answer is labelled as live data). Both can coexist; tenants are isolated.
5. Never put the owner or seeder URLs on Render. The API uses `ss_api` only.

## 2. API (Render)
1. Render → New → Blueprint → this repository → Blueprint path `deploy/render.sunday.yaml` (branch
   `hackathon/sunday-autonomous-build`, or `main` after you merge). SecondSeat's `render.yaml` is not used and not changed.
2. Enter the secrets Render asks for (values from `.env.production.example`): `DATABASE_URL` (ss_api, pooler 6543,
   `sslmode=require`), `JWT_SECRET`, `ALLOWED_ORIGINS` (your Vercel URL), `SARVAM_API_KEY`, `SUNDAY_CRON_TOKEN`,
   optional `SUNDAY_LLM_API_KEY`. Add any optional variable from the template under Environment.
3. Deploy (auto-deploy is off on purpose: migrate first, then deploy).
4. Check: `https://<api>/api/health` → ok; `https://<api>/api/sunday/health/worker` → mode inline, recent heartbeat.

**Request-body limits at the proxy (owner decision 4).** The API itself refuses bodies above 1 MiB (`MAX_REQUEST_BYTES`)
on every route except the validated audio routes: recording upload `POST /api/sunday/b/{biz}/conversations/{cid}/upload`
(25 MiB, transport cap 32 MiB), voice samples (≈1.9 MB, cap 4 MiB) and live chunks (64 kB). Its answer is always a JSON
413 in the API error shape (`request_too_large` or the route's own `too_large`), and nothing is ever truncated. Every
proxy in front of the API (the Vercel rewrite, Render's edge, or nginx/Caddy if self-hosted) must therefore accept **at
least 32 MiB on the upload route and at least 1 MiB on all other routes**, and must not buffer-and-truncate: e.g. nginx
`client_max_body_size 32m;` on `/api/sunday/b/` (1m elsewhere is fine), Caddy `request_body { max_size 32MB }`. A proxy
with a lower cap refuses the request with its own, usually non-JSON, 413 before the API sees it, which the web app can
only show as "Request failed (413)". **Unverified:** Vercel documents a 4.5 MB request-body limit for Functions; whether it
also applies to an external rewrite like ours must be checked on the account before relying on uploads above 4.5 MB through
the web origin (calling the API origin directly does not help: the session cookie is SameSite=Lax on the web origin). Do not
add a Next.js `middleware.ts` to `apps/sunday` without checking its request-body limit (Next.js buffers bodies for middleware
up to a fixed size). The start command passes `--forwarded-allow-ips='*'`, so per-address rate limits use a client-chosen
`X-Forwarded-For`; sign-in is therefore also limited per account (`LOGIN_ACCOUNT_FAILURES_PER_MINUTE`, default 10).

## 3. Web (Vercel)
1. Vercel → Add New Project → import the repository → **Root Directory `apps/sunday`** → Framework Next.js.
2. Environment variable `API_ORIGIN = https://<api>.onrender.com` (Production and Preview). No other variable; no
   secret ever goes to the web project.
3. Deploy. Add the resulting URL to the API's `ALLOWED_ORIGINS` and redeploy the API.
   Note: pushing a branch creates a Vercel *preview*; promoting to production is a deliberate step in Vercel.

## 4. Scheduler (GitHub Actions)
Repository → Settings → Secrets and variables → Actions: `SUNDAY_API_URL = https://<api>.onrender.com`,
`SUNDAY_CRON_TOKEN = <same as the API>`. GitHub runs scheduled workflows only from the **default branch**, and the
"Run workflow" button also appears only for workflow files present on the default branch. Until
`.github/workflows/sunday-scheduler.yml` is on `main` (a merge, or a one-file PR the owner approves), **no scheduled job
runs on a sleeping free instance**: daily reports, proactive scans and memory sweeps happen only while someone is using
the app (the inline worker runs while the instance is awake). Owner options, in order of preference: (a) merge the workflow
file to `main`; (b) a paid always-on instance; (c) an external cron service calling the endpoint (this hands the cron token
to that third party — not recommended). Corrected in Phase 2 (PHASE_2_DEFECT_REGISTER.md D-02).

## 5. Verify the deployment
```
python scripts/env_check.py --env-file .env.production --production          # before entering values in Render
SMOKE_EMAIL=<owner> SMOKE_PASSWORD=<pw> python scripts/smoke_sunday.py https://<vercel-url>
```
Then by hand: sign in on a phone, select the business, enrol the shopkeeper's voice (counter page), run a short consented
counter conversation, confirm the pending decision, check stock and today's revenue, ask "what needs my attention today",
open Operations and approve a daily report. Live speech is verified only when a real Sarvam transcription appears.

## 6. Operations
- **Logs**: Render → sunday-api → Logs (JSON lines with request id; secrets and transcripts are not logged).
- **Health/monitoring**: Render health check `/api/health` (restarts on failure); `/api/sunday/health/worker` for the
  queue (dead jobs, heartbeat age); optional external uptime monitor on both URLs (free tiers exist).
- **Error tracking**: unhandled errors are logged with a request id and returned as `internal_error` with that id.
  No third-party error tracker is integrated (adding one needs a DSN; not justified before validation).
- **Backups**: Supabase free has no point-in-time recovery. Before validation with real data, either upgrade or take a
  daily `pg_dump` with the owner connection (store it outside the repository). Restore = `pg_restore` into a new project
  and point `DATABASE_URL` at it.
- **Capacity**: see FINAL_CAPACITY_AND_COST_ANALYSIS.md (free instance: about 4 concurrent live streams).

## 7. Rollback
- **API**: Render → Deploys → previous deploy → Rollback. Code rollbacks are safe because migrations only add.
- **Web**: Vercel → Deployments → previous → Promote to production.
- **Database**: migrations are forward-only (the runner refuses edited files). To undo a feature, roll back code; the
  extra tables are unused. Never drop tables holding real data without a backup.
- **Scheduler**: disable the workflow in GitHub → Actions, or unset `SUNDAY_CRON_TOKEN` (the endpoint becomes 404).
- **Speech provider**: set `LIVE_STT_PROVIDER=none` to refuse live audio immediately (typed input keeps working).

## 8. Local development (no cloud)
See `docs/DEMO_GUIDE.md`: local Postgres (docker-compose), migrate, `seed_sunday.py`, API on 8010
(`LIVE_STT_PROVIDER=faster_whisper` for English speech), web on 3200, `npm run env:check`.
Preview deployments: any pushed branch builds a Vercel preview of the web app; point a preview at a staging API through
the Preview-scoped `API_ORIGIN`.
