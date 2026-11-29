# Kaira: public synthetic demo runbook (Render free, Docker)

Status and gate: `DEPLOYMENT_READINESS.md` (**PUBLIC_DEMO_NOT_READY** until the owner authorises hosting and a dedicated
database). Nothing here has been run against a hosted service. Every command is for the owner (or an agent the owner
explicitly authorises) to run. **Never paste secret values into chat, docs, commits or tickets; this file names
variables only.**

Hard rules:
- Synthetic data only. The database is **new and dedicated**: a Render free Postgres or a Neon free project.
  **Never** `callkaro-production`, the SecondSeat production project, `wovenwhale-demo`, or the Supabase project
  `kaira` (purpose unconfirmed).
- No shared logins: never run `scripts/create_demo_users.py` or plain `scripts/seed_sunday.py` against the demo
  database; never set `NEXT_PUBLIC_DEMO_EMAIL` / `NEXT_PUBLIC_DEMO_PASSWORD`.
- No paid providers: set no `*_API_KEY`; keep `LLM_PROVIDER`, `SUNDAY_LLM_PROVIDER`, `LIVE_STT_PROVIDER` = `none`.

## 1. Architecture

```
Browser ─https─> Render edge ─> kaira-demo-web (Docker: deploy/kaira/Dockerfile.web, Next.js 15, port 3200)
                                   │  /api/* rewrite, server side (API_ORIGIN baked in at build time)
                                   ▼  public URL (free services cannot receive private-network traffic)
                 Render edge ─> kaira-demo-api (Docker: deploy/kaira/Dockerfile.api, FastAPI, port 8010)
                                   │  ss_api role (RLS applies), TLS / internal URL, same region
                                   ▼
                 Dedicated demo Postgres (Render free PG or Neon free): synthetic visitor shops only
```

The browser only talks to the web origin, so the `ss_session` cookie is first-party (HttpOnly, Secure, SameSite=Lax).
Alternative web host: Vercel Hobby (root `apps/sunday`, env `API_ORIGIN`), only in an account the owner owns.

| Service | Source | Health check | Plan |
|---|---|---|---|
| `kaira-demo-api` | `deploy/kaira/Dockerfile.api`, context `.` | `/api/health` → `{"status":"ok","database":"ok"}` | Free, Singapore |
| `kaira-demo-web` | `deploy/kaira/Dockerfile.web`, context `apps/sunday` | `/login` | Free, Singapore |
| demo database | Render PG free (Singapore) or Neon free (ap-southeast-1) | n/a | Free |

## 2. Environment variables (names only)

**API (`kaira-demo-api`)**

| Name | Setting |
|---|---|
| `APP_ENV` | `production` (docs off; with `COOKIE_SECURE=false` or a non-https origin the API refuses to start) |
| `COOKIE_SECURE` | `true` |
| `DATABASE_URL` | secret: `ss_api` role, Render PG **internal** URL (or Neon pooled URL with `sslmode=require`). Never the owner or seeder role. |
| `JWT_SECRET` | secret, ≥ 32 chars (`generateValue: true` in the Blueprint, or `python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `ALLOWED_ORIGINS` | the web origin, e.g. `https://kaira-demo-web.onrender.com` (https only, no trailing slash) |
| `ALLOWED_HOSTS` | the API host(s) as seen in `Host`: `kaira-demo-api.onrender.com` (plus any custom domain). Render health checks and the web proxy both send this host. |
| `TRUSTED_PROXY_HOPS` | `2` (Render web → public Render API, and Vercel → Render API). Calibrate with §8.4. `1` only for a paid private API service. |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | `10` (failed sign-ins per client address) |
| `LOGIN_ATTEMPTS_PER_MINUTE` | `30` (all sign-in attempts per client address) |
| `LOGIN_ACCOUNT_FAILURES_PER_MINUTE` | `10` (failed sign-ins per account) |
| `DATABASE_POOL_SIZE` | `4` |
| `LLM_PROVIDER`, `SUNDAY_LLM_PROVIDER`, `LIVE_STT_PROVIDER` | `none` |
| `SUNDAY_WORKER_MODE` | `inline` |
| `PORT` | `8010` (`api.sh` binds `${PORT:-8010}`) |
| Must **not** be set | `XAI_API_KEY`, `GEMINI_API_KEY`, `SUNDAY_LLM_API_KEY`, `SARVAM_API_KEY`, `MIGRATE_DATABASE_URL`, `SEED_DATABASE_URL`, `DEMO_USER_PASSWORD`, `SUNDAY_CRON_TOKEN`, `ALERT_SCAN_TOKEN` |

**Web (`kaira-demo-web`)**: `API_ORIGIN` = `https://kaira-demo-api.onrender.com` (read at **build** time; changing it
needs a rebuild), `PORT` = `3200`. Must **not** be set: `NEXT_PUBLIC_DEMO_EMAIL`, `NEXT_PUBLIC_DEMO_PASSWORD`, or any
other `NEXT_PUBLIC_*`. Render passes service env vars to Docker builds as build args, so a `NEXT_PUBLIC_*` value set on
the service would be compiled into the public bundle.

**Operator workstation only** (a git-ignored file outside the repo, e.g. `..\kaira-demo-secrets\demo.env`):
`MIGRATE_DATABASE_URL` (database owner, external URL), `SEED_DATABASE_URL` (`ss_seeder`, external URL),
`SS_API_PASSWORD`, `SS_SEEDER_PASSWORD`. Generate each password with
`python -c "import secrets;print(secrets.token_urlsafe(24))"`.

## 3. Dedicated demo database

Option R (simplest): Render → New → Postgres → name `kaira-demo-db`, Postgres 17, region **Singapore**, plan **Free**.
It expires 30 days after creation and has no backups; that is acceptable for synthetic data.
Option N: Neon → new project `kaira-demo`, Postgres 17, region `ap-southeast-1`.

The migrations create the roles `ss_api` and `ss_seeder` (`0002_roles_and_security.sql`), and the shim creates
`anon` / `authenticated`, so the database owner needs `CREATEROLE`. Whether Render's or Neon's default owner has it is
**unverified**: step 5.1 is the trial; if it fails with a permission error, stop and choose the other option.

## 4. Secrets and role passwords (workstation)

```bash
git rev-parse HEAD                                 # must equal the approved commit
python -m venv ../kaira-venv && ../kaira-venv/Scripts/pip install -r apps/api/requirements.txt   # (bin/ on Linux/macOS)
# Put MIGRATE_DATABASE_URL, SEED_DATABASE_URL, SS_API_PASSWORD, SS_SEEDER_PASSWORD in ../kaira-demo-secrets/demo.env
set -a; . ../kaira-demo-secrets/demo.env; set +a  # load into this shell only; never echo them
DBHOST=$(python -c "import os,urllib.parse as u;print(u.urlsplit(os.environ['MIGRATE_DATABASE_URL']).hostname)")
```

`SEED_DATABASE_URL` uses the `ss_seeder` role and `SS_SEEDER_PASSWORD`; it works only after §5.2.

## 5. Migrations, role passwords, public-demo seeding, visitors

```bash
# 5.1 Supabase compatibility shim (plain Postgres only), then checksummed forward-only migrations (database owner)
psql "$MIGRATE_DATABASE_URL" -v ON_ERROR_STOP=1 -f database/local/00_supabase_shim.sql
python scripts/migrate.py                                        # ends with "migrations up to date"

# 5.2 ss_api / ss_seeder passwords (only SCRAM verifiers are sent)
python scripts/set_role_passwords.py ../kaira-demo-secrets/demo.env

# 5.3 Visitor shops: one isolated synthetic kirana shop + one owner login per visitor (ss_seeder role).
#     Passwords are random, stored as bcrypt hashes, and written ONCE to --out (a new file outside the repo).
python scripts/provision_demo_visitors.py --batch a --count 10 \
  --out ../kaira-demo-secrets/visitors-a.txt --allow-remote-host "$DBHOST"
```

Alternative to 5.1-5.2 in one step: the API image's setup script in public mode (it skips `create_demo_users.py` and
the shared seed accounts), run from the workstation against the demo database:

```bash
docker build -f deploy/kaira/Dockerfile.api -t kaira-api:demo .
docker run --rm -e KAIRA_PUBLIC_DEMO=1 -e MIGRATE_DATABASE_URL -e SEED_DATABASE_URL -e SS_API_PASSWORD \
  -e SS_SEEDER_PASSWORD -e SEED_DB_HOST="$DBHOST" kaira-api:demo /app/deploy/kaira/setup.sh
```

(`-e NAME` without a value passes the variable from the shell, so values never appear on the command line.) Then run
5.3 from the workstation (the visitor scripts are also in the image, but `--out` must be a file on your workstation,
never inside a container or its logs).

Hand each line of `visitors-a.txt` (`shop<TAB>email<TAB>password`) to one visitor, privately. Never commit, paste
publicly or reuse the file. Unset the variables afterwards: `unset MIGRATE_DATABASE_URL SEED_DATABASE_URL SS_API_PASSWORD SS_SEEDER_PASSWORD`.

## 6. Deploy on Render (Docker)

Prerequisites: the approved branch is on origin; the owner has confirmed no existing service auto-deploys from it.

Blueprint (the coordinator may commit it as `deploy/render.kaira-demo.yaml`; otherwise enter the same settings by hand
under New → Web Service → Docker):

```yaml
services:
  - type: web
    name: kaira-demo-api
    runtime: docker
    plan: free
    region: singapore
    branch: r10-final-hardening          # the approved branch
    autoDeploy: false                    # deploy deliberately
    dockerfilePath: ./deploy/kaira/Dockerfile.api
    dockerContext: .
    healthCheckPath: /api/health
    envVars:
      - { key: APP_ENV, value: production }
      - { key: COOKIE_SECURE, value: "true" }
      - { key: PORT, value: "8010" }
      - { key: TRUSTED_PROXY_HOPS, value: "2" }
      - { key: LOGIN_RATE_LIMIT_PER_MINUTE, value: "10" }
      - { key: LOGIN_ATTEMPTS_PER_MINUTE, value: "30" }
      - { key: LOGIN_ACCOUNT_FAILURES_PER_MINUTE, value: "10" }
      - { key: DATABASE_POOL_SIZE, value: "4" }
      - { key: LLM_PROVIDER, value: none }
      - { key: SUNDAY_LLM_PROVIDER, value: none }
      - { key: LIVE_STT_PROVIDER, value: none }
      - { key: SUNDAY_WORKER_MODE, value: inline }
      - { key: JWT_SECRET, generateValue: true }
      - { key: DATABASE_URL, sync: false }
      - { key: ALLOWED_ORIGINS, sync: false }   # https://kaira-demo-web.onrender.com
      - { key: ALLOWED_HOSTS, sync: false }     # kaira-demo-api.onrender.com (+ any name the web proxy or a health check uses)
  - type: web
    name: kaira-demo-web
    runtime: docker
    plan: free
    region: singapore
    branch: r10-final-hardening
    autoDeploy: false
    dockerfilePath: ./deploy/kaira/Dockerfile.web
    dockerContext: ./apps/sunday
    healthCheckPath: /login
    envVars:
      - { key: PORT, value: "3200" }
      - { key: API_ORIGIN, sync: false }        # https://kaira-demo-api.onrender.com
```

Steps:
1. Render → New → Blueprint → `Tapanp1710/secondseat`, branch as above, Blueprint path. Enter the `sync: false`
   values when asked. If Render assigns different hostnames (suffixes), use the real ones.
2. Deploy the API first. Watch the log for `production_config_warning` lines; none should remain once
   `ALLOWED_HOSTS` and `TRUSTED_PROXY_HOPS` are set. `curl https://<api>/api/health` must return `"database":"ok"`.
3. Deploy the web (after `API_ORIGIN` is final; it is baked in at build). Check the build log has no `NEXT_PUBLIC_`.
4. If a hostname changed: fix `ALLOWED_ORIGINS` / `ALLOWED_HOSTS` (API, Manual Deploy) and `API_ORIGIN` (web, rebuild).
5. Run §8. Record results in `docs/hackathon/TEST_RESULTS.md` as **hosted**.

Native Python runtime instead of Docker: allowed, but the start command must be
`uvicorn secondseat.main:app --host 0.0.0.0 --port $PORT --proxy-headers` **without** `--forwarded-allow-ips='*'`
(with it, uvicorn replaces the peer with the client-chosen left-most `X-Forwarded-For` entry).

## 7. Health checks and warm-up

`/api/health` is the API health check (checks the database); `/login` for the web. Free services sleep after 15 minutes
idle and take about a minute to wake: two minutes before judging run
`curl -fsS https://<api>/api/health; curl -fsS https://<web>/api/health`.

## 8. Verification probes (against the hosted URLs)

Set `API=https://kaira-demo-api.onrender.com` and `WEB=https://kaira-demo-web.onrender.com` (real hostnames).

```bash
# 8.1 health (direct and through the web rewrite)
curl -fsS $API/api/health; echo; curl -fsS $WEB/api/health; echo

# 8.2 docs off: both 404
curl -s -o /dev/null -w "%{http_code}\n" $API/api/docs
curl -s -o /dev/null -w "%{http_code}\n" $API/api/openapi.json

# 8.3 wrong Host: expect 400 from the API, or Render's own 404 (its edge routes by Host); never 200.
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: evil.example" $API/api/health
#     Definitive local check: run kaira-api:demo with APP_ENV=production, ALLOWED_HOSTS=localhost and a local
#     DATABASE_URL, then `curl -H "Host: evil.example" http://127.0.0.1:<port>/api/health` → 400.

# 8.3b security headers on the web
curl -sI $WEB/login | grep -iE "strict-transport|x-frame|content-security|x-content-type"
```

**8.4 Login throttling and proxy-hop calibration.** Uses random non-existent emails (writes only `auth.login_failed`
audit rows). Wait 60 s before each run.

```bash
# A: one machine, 11 failures, each with a different forged X-Forwarded-For → expect 401 x10, then 429
for i in $(seq 1 11); do curl -s -o /dev/null -w "%{http_code} " -X POST $WEB/api/auth/login \
  -H 'Content-Type: application/json' -H "X-Forwarded-For: 198.51.100.$i" \
  -d "{\"email\":\"probe$i-$RANDOM@example.com\",\"password\":\"wrong-password\"}"; done; echo
# B: immediately after, from a SECOND network (phone hotspot), one failure → expect 401 (not 429)
```

| A | B | Meaning | Action |
|---|---|---|---|
| 429 on 11th | 401 | Correct: forged entries ignored, real clients separated | Keep `TRUSTED_PROXY_HOPS` |
| no 429 | – | Key follows the forged entry: hops too large | Lower by 1, redeploy, repeat |
| 429 on 11th | 429 | All visitors share one bucket: hops too small, or the edge drops the client address | Raise by 1 and repeat; if still shared, set hops back to the value that passed A and raise `LOGIN_ATTEMPTS_PER_MINUTE` (e.g. 120) and `LOGIN_RATE_LIMIT_PER_MINUTE` (e.g. 40) for the event |

Also: 11 failures for one email from varying networks → 429 (per-account limit). Direct calls to `$API` bypass the
web hop and are not limited per real address (free-tier residual risk, readiness §5).

**8.5 Secure cookie and cross-tenant isolation** (reads two visitor logins from the file; prints no password):

```bash
python - "$WEB" ../kaira-demo-secrets/visitors-a.txt <<'PY'
import sys, httpx
web, path = sys.argv[1], sys.argv[2]
rows = [l.rstrip("\n").split("\t") for l in open(path, encoding="utf-8") if l.strip() and not l.startswith("#")]
(shop1, email1, pw1), (shop2, _, _) = rows[0], rows[1]
c = httpx.Client(base_url=web, timeout=90)
r = c.post("/api/auth/login", json={"email": email1, "password": pw1})
sc = r.headers.get("set-cookie", "")
print("login", r.status_code, "| Secure", "secure" in sc.lower(), "| HttpOnly", "httponly" in sc.lower())
print("businesses", [b.get("id") for b in c.get("/api/sunday/businesses").json()["items"]], "(expect only", shop1, ")")
print("own shop", c.get(f"/api/sunday/b/{shop1}/summary").status_code, "(expect 200)")
print("other shop", c.get(f"/api/sunday/b/{shop2}/summary").status_code, "(expect 404)")
print("other confirm", c.post(f"/api/sunday/b/{shop2}/decisions/1/confirm", json={}).status_code, "(expect 404)")
print("legacy shared shop", c.get("/api/sunday/b/kirana/summary").status_code, "(expect 404)")
PY
```

Expected: login 200, Secure True, HttpOnly True, the business list (`items`) contains only `shop1`, other-shop routes
404.

**8.6 No credentials in the web bundle:**

```bash
for js in $(curl -s $WEB/login | grep -oE '/_next/static/[^"]+\.js' | sort -u); do curl -s "$WEB$js"; done \
  | grep -cE 'demo\.sunday\.app|KairaDemo|NEXT_PUBLIC_DEMO'      # expect 0
```

**8.7 Retired login refused** (after §9): sign in with a retired batch's line → 401.

## 9. Demo reset (tenant-scoped)

```bash
set -a; . ../kaira-demo-secrets/demo.env; set +a
python scripts/retire_demo_visitors.py --batch a --allow-remote-host "$DBHOST" --dry-run   # lists what would change
python scripts/retire_demo_visitors.py --batch a --allow-remote-host "$DBHOST"             # deactivates batch a only
python scripts/provision_demo_visitors.py --batch b --count 10 \
  --out ../kaira-demo-secrets/visitors-b.txt --allow-remote-host "$DBHOST"
```

Retirement deactivates the accounts (sessions end on their next request); shops, ledger and audit rows stay. No other
account or business can match the batch pattern. Delete the old `visitors-a.txt` securely once handed-out logins are
retired. Emergency stop for everyone: rotate `JWT_SECRET` (signs out all sessions) or Suspend the API service.

## 10. Rollback and teardown

- API / web: Render → service → Deploys → previous deploy → Rollback; or Suspend (stops at once, costs 0).
- Vercel variant: Deployments → previous → Promote; or delete the Kaira project only.
- Database: migrations are forward-only; roll back code, not schema. A broken demo database is replaced, not repaired:
  create a new one (§3) and rerun §5, then update `DATABASE_URL`.
- Teardown after judging: retire all batches, suspend or delete both services, delete the demo database, delete the
  local `visitors-*.txt` and `demo.env`.

## 11. Cost

0. Two Render free web services + one free Postgres (or Neon free). No paid API, no worker, no upgrade. Free instance
hours (750 per workspace per month) are used only while the services are awake.

## 12. Remaining owner permissions

1. Authorise a Render workspace (Render MCP needs authorisation; it was unavailable) and approve two free web services.
2. Approve a new dedicated demo database (Render free PG or Neon free).
3. Confirm no existing Render service or Vercel project auto-deploys from `Tapanp1710/secondseat`.
4. Approve and push the deploy branch (`r10-final-hardening` is not on origin; pushing it triggers no CI or deploy).
5. Optional: a Vercel account the owner owns (the connector's only team is someone else's).
6. Batch size and private hand-out of visitor logins.

## 13. Resolved after review (29 Nov 2026)

- Both visitor scripts are now copied into the API image (`deploy/kaira/Dockerfile.api`).
- `--forwarded-allow-ips='*'` is removed from `render.yaml` and `deploy/render.sunday.yaml`; both now set
  `TRUSTED_PROXY_HOPS=2` (Vercel → Render edge). Calibrate with §8 after the first deploy.
- `client_key` joins all `X-Forwarded-For` header lines, strips ports and ignores entries that are not IP addresses.
- Visitor e-mails carry a random suffix (not guessable); the password file is created exclusively, owner-only.
- Still open (SECURITY_RELEASE_AUDIT.md §6.4, R2): with a publicly reachable API and hops ≥ 1, a client calling the API
  directly can choose its per-address bucket. Use a private API service where available; otherwise the per-account limit
  is the firm protection.
- `docker-compose.kaira.yml` still builds the web with `NEXT_PUBLIC_DEMO_*` and creates shared logins: local only, never
  for a public host (`Dockerfile.web` refuses this combination when `KAIRA_PUBLIC_DEMO=1`).
