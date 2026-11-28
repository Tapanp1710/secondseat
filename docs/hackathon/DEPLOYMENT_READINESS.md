# Kaira: deployment readiness (hosted staging)

Status on 2026-11-29, for branch `hackathon/sunday-autonomous-build`, local HEAD `f5ec393` (tag `r10-final-f5ec393`).

**Kaira is not deployed anywhere.** The only running copy is the local Docker demo (`docker-compose.kaira.yml`,
http://localhost:3300). Nothing in this document was run against a hosted service. The provider checks were read-only:
connector listings, `git ls-remote`, and reading files in the repository. This document is the plan and the list of
approvals still needed. It is not a record of a deployment.

Code identifiers still say `sunday` (`apps/sunday`, `/api/sunday`, `SUNDAY_*`). Only the product name changed.

---

## 1. Current state per provider

| Provider | What was checked (read-only) | Result | Verifiable here? |
|---|---|---|---|
| GitHub (`origin` = `github.com/Tapanp1710/secondseat`) | `git ls-remote --heads origin` | `hackathon/sunday-autonomous-build` **exists** on origin at `c81f365` (2026-11-18). Local HEAD `f5ec393` is 38 commits ahead and is a fast-forward (`c81f365` is an ancestor). `main` is at `e0d2880`. | Yes (refs only). `gh` is not installed, so Actions run history, repository secrets, visibility and branch protection were **not** read. |
| GitHub Actions | `.github/workflows/*.yml` read | See §2. No workflow deploys anything. | Workflow files: yes. Run results and secrets: no. |
| Vercel (connector, team `team_DZmkZeOxWYOkWADuf0UYpAIP`) | `list_projects` (13 projects); `list_projects` filtered by repoUrl `https://github.com/Tapanp1710/secondseat` | **No Kaira project. No project in this team is linked to this repository.** The team holds unrelated projects (incl. `maargh`, `maargh-website`, `themaargh`). They were not opened. | Only for this team. `docs/DEPLOYMENT_RUNBOOK.md` names a different Vercel team (`tapanp1710s-projects`, project `secondseat-web`) that the connector cannot see. Whether that project exists or is Git-linked is **unverified**. |
| Supabase (connector) | `list_projects` (metadata only) | One organisation, 3 projects, all `ap-south-1`, Postgres 17: `callkaro-production` ACTIVE_HEALTHY (**never touch**); `wovenwhale-demo` INACTIVE (paused); `kaira` ACTIVE_HEALTHY, created 2026-11-22. The schema, data, roles and keys of `kaira` were **not** queried. | Metadata only. Whether `kaira` is empty, migrated or holds any non-synthetic data is **unknown**. |
| Render | Render MCP plugin requires authentication; it is unavailable in this session | Nothing could be listed. | **No.** The existence or state of `secondseat-api` and `sunday-api` is unknown. |

Free-tier consequence for Supabase: the free plan allows two *active* free projects per user across the organisations
that user owns or administers. `callkaro-production` and `kaira` are both active, so **no further free Supabase project
can be created** by this login. Un-pausing `wovenwhale-demo` would also exceed the limit.

## 2. Could pushing the branch trigger a deployment?

Pushing `f5ec393` to `origin/hackathon/sunday-autonomous-build` (a fast-forward):

| Mechanism | Triggered by this push? | Deploys? | Evidence |
|---|---|---|---|
| `.github/workflows/ci.yml` | **Yes.** `on: push: branches: [main, "feature/**", "feat/**", "hackathon/**"]` | **No.** Jobs: `api` (Postgres 17 service container, migrations, synthetic seed, pytest), `web` (apps/web lint/tsc/test/build), `sunday-web` (apps/sunday lint/tsc/test/build), `secrets` (committed-env and credential grep). No deploy step and no repository secrets are used. | file read |
| `.github/workflows/sunday-scheduler.yml` | No. Only `schedule` and `workflow_dispatch`; GitHub runs schedules from the default branch only. | It calls an already-running API. Without `SUNDAY_API_URL`/`SUNDAY_CRON_TOKEN` it exits cleanly. | file read |
| `.github/workflows/alert-scan.yml` | No. Same as above, for SecondSeat (`SECONDSEAT_API_URL`, `ALERT_SCAN_TOKEN`). | Same | file read |
| Render `render.yaml` (`secondseat-api`, `autoDeploy: true`, no `branch:`) | Only if a Render service built from it tracks this branch. Without `branch:`, a Blueprint service tracks the repository's default branch (`main`). Per the runbook it was created on `main`. | Possibly, but only for pushes to its tracked branch | **Unverified** (Render not readable) |
| Render `deploy/render.sunday.yaml` (`sunday-api`, `branch: hackathon/sunday-autonomous-build`, `autoDeploy: false`) | Even if this Blueprint was created, `autoDeploy: false` means a push does not deploy it. | No | file read; whether it exists is unverified |
| Vercel Git integration | In the visible team, no project is linked to the repository, so nothing would build there. A project in another Vercel account (e.g. `secondseat-web`) that is Git-linked would build a **Preview** of this branch. A Preview is not a production promotion. There is no `vercel.json` in the repository. | Preview only, if such a link exists | **Unverified** for other accounts |

**Conclusion:** the only certain effect of the push is a CI run. No production deployment is triggered by any file in the
repository. Two things are possible but cannot be checked from here: a Vercel Preview build in a Vercel account this
connector cannot see, and a Render service someone configured by hand to track this branch with auto-deploy on. The
owner can close both in about two minutes. In Render → Services, check each service's branch and auto-deploy setting. In
Vercel → each account, open Projects → Git, and look for any project linked to `Tapanp1710/secondseat`.

## 3. Does the app run without paid API keys? Yes (verified by reading code; also how the local Docker demo runs)

- **Assistant LLM**: `assistant/providers.py:95-104`. `get_llm()` returns `None` unless `XAI_API_KEY` / `GEMINI_API_KEY`
  are set, or `LLM_PROVIDER=local` with `LOCAL_LLM_BASE_URL`. With `LLM_PROVIDER=none`, `provider_chain()` is empty and
  the deterministic planner answers.
- **Kaira LLM**: `sunday/llm.py:234-247, 262-272`. `SUNDAY_LLM_PROVIDER` unset or `none` means `_build` returns `None`.
  An incomplete configuration also counts as "not configured", never as a half-configured call. Answers are then
  deterministic, computed from SQL.
- **Live speech-to-text**: `live/stt.py:513-520`. The default is `none`, which refuses live audio and captures nothing.
  `sarvam` without `SARVAM_API_KEY` also returns `None` (fails closed). `dev_fixture` is refused when
  `APP_ENV=production`. With server STT off, the web app's **browser** Speak button (Web Speech API, Chrome/Edge) and
  typed input still work. That is how the local demo runs (`docker-compose.kaira.yml`: `LIVE_STT_PROVIDER=none`,
  `SUNDAY_LLM_PROVIDER=none`, `LLM_PROVIDER=none`).
- `apps/api/requirements.txt` has no ML or LLM SDKs: FastAPI, SQLAlchemy, psycopg, numpy, bcrypt and httpx.
  faster-whisper is in the optional `requirements-stt.txt`.
- **Required secrets** (`config.py:13-15`): only `DATABASE_URL` and `JWT_SECRET` (at least 32 characters). Every other
  variable has a default.

## 4. Isolated staging plan (zero cost, synthetic data only)

```
Browser ──https──> Vercel Hobby: apps/sunday (Next.js)  ──/api/* rewrite (server side)──> Render free web service: API
                                                                                              │ ss_api role, TLS
                                                                                              ▼
                                                                         Dedicated synthetic-only Postgres 17
```

The design follows `docs/sunday/FINAL_DEPLOYMENT_GUIDE.md`, but with no Sarvam and no LLM, a database that holds only
synthetic data, and new service names that collide with nothing (`kaira-staging-api`, `kaira-staging-web`).

### 4.1 Database: choose one (owner decision)

| Option | Cost | Notes |
|---|---|---|
| **S1. The existing Supabase project `kaira`** (ap-south-1) | 0 | Use it only if the owner confirms it is dedicated to Kaira, holds nothing else, and will hold only synthetic data. Its contents were not inspected. Pauses after about 7 days without activity (free plan); 500 MB database limit. Supabase already has `extensions`, `anon`, `authenticated`, so the local shim is not needed. |
| S2. Neon free | 0 | Run `database/local/00_supabase_shim.sql` first. The migrations create roles (`0002_roles_and_security.sql`); whether Neon's owner role may do this is **unverified**, so do a trial migration first. Compute scales to zero (cold start of a few seconds). |
| S3. Render free Postgres | 0 | Expires 30 days after creation (deleted 14 days later), no backups. That is acceptable for a short judging window, nothing more. Role creation by the Render database user is **unverified**. |
| Not allowed | | `callkaro-production`; un-pausing `wovenwhale-demo`; the SecondSeat production project (`ybioomxfgbqxbteuukyw`); any database with real data. |

### 4.2 API: Render free web service (recommended: native Python runtime, created manually)

Create the service manually in the dashboard (New → Web Service), **not** from `deploy/render.sunday.yaml`. That
Blueprint sets `LIVE_STT_PROVIDER=sarvam` and asks for `SARVAM_API_KEY`, which this zero-cost demo does not use. Use the
same commands that Blueprint uses:

| Setting | Value |
|---|---|
| Name | `kaira-staging-api` |
| Repository / branch | `Tapanp1710/secondseat` / `hackathon/sunday-autonomous-build` (or a tag-pinned branch the owner pushes) |
| Root directory | `apps/api` |
| Runtime / region / plan | Python / Singapore / **Free** |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn secondseat.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'` |
| Health check path | `/api/health` |
| Auto-deploy | **Off** (deploy manually after the database is migrated) |

Alternative: a Render Docker service from `deploy/kaira/Dockerfile.api` (build context = repository root). Note two
things. `deploy/kaira/api.sh` binds port **8010**, not `$PORT`, so set the env var `PORT=8010`. It also starts uvicorn
without `--forwarded-allow-ips`. That does not affect the rate limits, which read `X-Forwarded-For` directly
(`auth.py:145`), but the Python runtime above matches the documented production command more closely.

### 4.3 Web: Vercel Hobby project (alternative: Render free Docker service from `deploy/kaira/Dockerfile.web`)

| Setting | Value |
|---|---|
| Account | The owner's chosen Vercel account. If it is team `team_DZmkZeOxWYOkWADuf0UYpAIP`, create a **new** project and do not modify any existing one. |
| Project name | `kaira-staging-web` |
| Root directory | `apps/sunday`; Framework: Next.js |
| Production branch | the staging branch; disable automatic Preview deployments if not wanted |

`API_ORIGIN` is read inside `next.config.mjs` `rewrites()`, which is evaluated at **build** time. Changing it needs a
redeploy. The `/api/*` rewrite keeps the browser same-origin, so the `ss_session` cookie (HttpOnly, SameSite=Lax) is
first-party on the Vercel domain.

If Vercel is not approved: use a Render free Docker service from `Dockerfile.web` (context `apps/sunday`,
Dockerfile path `../../deploy/kaira/Dockerfile.web`). Pass the build args `API_ORIGIN=https://<api>.onrender.com` and
`PORT=3200`. Two free services then sleep independently, so cold starts can stack.

## 5. Environment variables (names only, never commit values)

### API (`kaira-staging-api`, Render → Environment)

| Name | Value / how to generate |
|---|---|
| `PYTHON_VERSION` | `3.11.9` |
| `APP_ENV` | `production` (hides `/api/docs` and `/api/openapi.json`, refuses `dev_fixture`) |
| `COOKIE_SECURE` | `true` |
| `DATABASE_URL` | the `ss_api` role. Supabase: transaction pooler, `postgresql://ss_api.<project-ref>:<SS_API_PASSWORD>@<pooler-host>:6543/postgres?sslmode=require`. Copy the pooler host from the dashboard's Connect panel; the cluster prefix (`aws-0`/`aws-1`) differs per project. `db.py` disables prepared statements (`prepare_threshold=None`) and uses only transaction-local settings, so the transaction pooler is safe. Never the owner or seeder role. |
| `JWT_SECRET` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` (at least 32 characters) |
| `ALLOWED_ORIGINS` | `https://kaira-staging-web.vercel.app` (the exact production web origin, https, no trailing slash) |
| `DATABASE_POOL_SIZE` | `4` |
| `LLM_PROVIDER` | `none` |
| `SUNDAY_LLM_PROVIDER` | `none` |
| `LIVE_STT_PROVIDER` | `none` |
| `SUNDAY_WORKER_MODE` | `inline` |
| `SUNDAY_CRON_TOKEN` | optional: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Only needed if the scheduler workflow is wired. Leave unset for a judging demo; the route is then 404. |
| `PORT` | `8010`, **only** for the Docker variant |
| Must **not** be set | `XAI_API_KEY`, `GEMINI_API_KEY`, `SUNDAY_LLM_API_KEY`, `SARVAM_API_KEY`, `MIGRATE_DATABASE_URL`, `SEED_DATABASE_URL`, `DEMO_USER_PASSWORD` |

### Web (`kaira-staging-web`, Vercel → Environment Variables, Production)

| Name | Value |
|---|---|
| `API_ORIGIN` | `https://kaira-staging-api.onrender.com` (the actual Render URL) |
| `NEXT_PUBLIC_DEMO_EMAIL`, `NEXT_PUBLIC_DEMO_PASSWORD` | **leave unset** (see §7, demo-fill decision) |

No secret goes into the web project.

### Owner workstation only (one-time database setup; in `.secrets/staging.env`, which is git-ignored)

`SS_OWNER_PASSWORD`, `SS_API_PASSWORD`, `SS_SEEDER_PASSWORD`, `DEMO_USER_PASSWORD`. Generate each with
`python -c "import secrets; print(secrets.token_urlsafe(24))"`. For `DEMO_USER_PASSWORD`, choose a new value of at
least 12 characters, **not** `KairaDemo-2026`: that value is public in this repository.
`MIGRATE_DATABASE_URL` (ss_owner, **session** pooler port 5432) and `SEED_DATABASE_URL` (ss_seeder) are set only in
the shell for these commands.

## 6. Exact commands (owner runs these after approval; none have been run)

```bash
# 0. From the repository root, at the approved commit
git rev-parse HEAD                       # must equal the approved commit (f5ec393 or later)
python -m venv .venv && .venv/Scripts/pip install -r apps/api/requirements.txt

# 1. Database owner role (Supabase S1: SQL editor as postgres), per docs/DEPLOYMENT_RUNBOOK.md §1
python scripts/scram_verifier.py .secrets/staging.env SS_OWNER_PASSWORD     # prints a SCRAM verifier, not the password
#   SQL: create role ss_owner login createrole password '<verifier>';
#        grant create on database postgres to ss_owner;
#        create extension if not exists pgcrypto with schema extensions;
#        create extension if not exists pg_trgm with schema extensions;
#        grant usage on schema extensions to ss_owner with grant option;
#        grant execute on all functions in schema extensions to ss_owner with grant option;
# (S2/S3: run database/local/00_supabase_shim.sql as the database owner first)

# 2. Migrations (checksummed, forward-only), then application role passwords
MIGRATE_DATABASE_URL='postgresql://ss_owner.<ref>:<pw>@<pooler-host>:5432/postgres?sslmode=require' python scripts/migrate.py
MIGRATE_DATABASE_URL='…same…' python scripts/set_role_passwords.py .secrets/staging.env

# 3. Synthetic demo accounts and shops (seed_sunday refuses a remote host unless it is named exactly)
export SEED_DATABASE_URL='postgresql://ss_seeder.<ref>:<pw>@<pooler-host>:5432/postgres?sslmode=require'
export DEMO_USER_PASSWORD='<new staging demo password>'
python scripts/create_demo_users.py
python scripts/seed_sunday.py --allow-remote-host <pooler-host>
unset SEED_DATABASE_URL DEMO_USER_PASSWORD

# 4. Check the API env file before typing it into Render (prints names/status, never values)
python scripts/env_check.py --env-file .secrets/staging-api.env --production
#   expected: one problem only if SUNDAY_CRON_TOKEN is deliberately unset (the production rule asks for it)

# 5. Render: create the service (§4.2), enter env (§5), Manual Deploy. Vercel: create the project (§4.3), set API_ORIGIN, deploy.
# 6. Set ALLOWED_ORIGINS to the final Vercel production URL, then Manual Deploy the API again.
```

`create_demo_users.py` also creates four synthetic SecondSeat demo logins (`*@demo.secondseat.app`) with the same
password. The local Docker demo has them too. They are synthetic, but they are extra public logins: include them in the
judges' scope or disable them.

## 7. Security settings for a public synthetic demo

- `APP_ENV=production`, `COOKIE_SECURE=true`, `ALLOWED_ORIGINS` = the one https web origin. These match what
  `scripts/env_check.py --production` enforces.
- **CSRF**: SameSite=Lax cookie, plus the middleware refuses unsafe methods carrying `Sec-Fetch-Site: cross-site`
  (`main.py:68-72`).
- **Demo-fill button: recommend OFF** (leave `NEXT_PUBLIC_DEMO_*` unset). Any `NEXT_PUBLIC_*` value is compiled into
  the public JS bundle. Turning it on publishes the staging demo password to everyone, and any visitor can then sign in
  and change the shared demo state (confirm, reject, restock, settings, redaction). Give judges the credentials in the
  private submission form instead. If the owner prefers convenience, turn it on only for `ravi.kirana@demo.sunday.app`.
  Accept that the demo state is public and plan a reset (§9).
- Use a **new** staging `DEMO_USER_PASSWORD`. `KairaDemo-2026` is in `docker-compose.kaira.yml` and the docs.
- Rate limits keep their defaults: login 10/min per address and 10 failed attempts/min per account, ask 20/min. No
  public sign-up or password-change route was found (grep of the routers), so visitors cannot create accounts.
- Every screen labels the data as synthetic. No real customer, employee or payment data goes in this database.

## 8. Free-tier limits and cost

| Item | Limit | Effect on the demo |
|---|---|---|
| Render free web service | 512 MB RAM, 0.1 CPU; **sleeps after 15 min idle**; cold start about 30-60 s; 750 instance-hours/month per workspace | The first request after idle is slow. Through the Vercel rewrite it may time out once. Warm it with `curl https://<api>/api/health` about 2 minutes before judging. The inline worker and scheduled jobs run only while awake. |
| Vercel Hobby | Free, for non-commercial use; generous bandwidth for a demo | No secrets; build about 1-2 min |
| Supabase free (S1) | 500 MB DB; **paused after about 7 days of inactivity** (manual restore); no backups/PITR; 2 active free projects (already full) | Open the app at least weekly, or restore before judging |
| Neon free (S2) / Render PG (S3) | Neon: scale-to-zero, small storage. Render PG: expires after 30 days | See §4.1 |
| Sarvam / LLM | Not used | 0 |
| GitHub Actions | CI runs on push | Free tier minutes; no deploy |

**Expected cost: 0.** Do not upgrade any plan. Do not add a Render worker: `render.sunday.yaml` marks it as paid.

## 9. Acceptance test (after deploy)

```bash
curl -fsS https://<api>.onrender.com/api/health                          # {"status":"ok","database":"ok"} (may take ~60 s cold)
curl -fsS https://<web>.vercel.app/api/health                            # same, through the rewrite
curl -sI  https://<web>.vercel.app/ | grep -iE "strict-transport|x-frame|content-security"
curl -s -o /dev/null -w "%{http_code}\n" https://<api>.onrender.com/api/docs   # 404 (APP_ENV=production)
SMOKE_EMAIL=ravi.kirana@demo.sunday.app SMOKE_PASSWORD='<staging pw>' python scripts/smoke_sunday.py https://<web>.vercel.app
#   read-only: health, worker heartbeat, speech status ("off"), sign-in, businesses, summary, analytics, ask
#   (deterministic), notifications, operations, memories, unknown business → 404. Exit 0 required.
```

Then check by hand on a phone over https:
- Sign in, choose Sharma Kirana Store, start a counter conversation, and type a line.
- A pending decision appears. Confirm it; stock and today's revenue change.
- Sign in as `ananya.wovenwhale@demo.sunday.app` and confirm the Kirana business is not listed and its URL returns 404.
- The browser Speak button works in Chrome. The live server transcription shows "not available" (expected).

Record the results in `docs/hackathon/TEST_RESULTS.md` as **hosted**, separately from the local results.

## 10. Rollback and teardown

- **API**: Render → Deploys → previous → Rollback. Or Suspend the service, which stops it immediately and costs 0.
- **Web**: Vercel → Deployments → previous → Promote. Or delete the `kaira-staging-web` project (touches nothing else
  in the team).
- **Database**: migrations are forward-only, so roll back code, not schema. To reset demo state: running the seed again
  does **not** reset it (existing rows are kept). Reset means recreating the database: a new Neon branch or Render PG
  instance, or for S1 dropping and recreating the schemas, which needs explicit owner approval.
- **Kill switches**: `LIVE_STT_PROVIDER=none` (already), unset `SUNDAY_CRON_TOKEN` (cron route becomes 404), rotate
  `JWT_SECRET` (signs out every session).
- **Teardown after judging**: suspend or delete both services and pause or delete the database. Remove any GitHub secrets
  that were added.

## 11. Missing permissions and approvals (precise list)

1. **Push approval**: the coordinator or owner pushes `f5ec393` to `origin/hackathon/sunday-autonomous-build`. Effect:
   CI only (§2).
2. **Render**: an authenticated Render account and workspace chosen by the owner (the MCP is not authenticated here).
   The owner must confirm that no existing service tracks this branch with auto-deploy on. The owner then approves
   creating `kaira-staging-api` on the free plan.
3. **Vercel**: the owner names the account. The connector sees only `team_DZmkZeOxWYOkWADuf0UYpAIP`, which holds
   unrelated projects. The runbook's `tapanp1710s-projects` is not visible. The owner approves creating a new
   `kaira-staging-web` project and confirms whether any existing Vercel project is Git-linked to the repository.
4. **Database**: the owner chooses S1, S2 or S3. For S1, the owner confirms that the Supabase project `kaira` is
   dedicated, may be migrated, and will hold synthetic data only. Its contents were not inspected. `callkaro-production`
   and `wovenwhale-demo` stay untouched.
5. **Secrets**: the owner generates and enters the values in §5 locally. No agent sees or prints them.
6. **Demo-fill button**: off (recommended) or on (§7).
7. **Scheduler**: none needed for a judging demo. Wiring it needs the GitHub secrets `SUNDAY_API_URL` and
   `SUNDAY_CRON_TOKEN`, plus the workflow on `main`. Both are owner decisions.
8. **Production**: still **NOT APPROVED** (`docs/sunday/DEPLOYMENT_APPROVAL_CHECKLIST.md` §F). This staging plan is for
   synthetic data only and does not change that.
