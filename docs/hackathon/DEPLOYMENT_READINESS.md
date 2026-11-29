# Kaira: deployment readiness (public synthetic demo)

Re-checked 2026-11-29 on worktree `E:\Kaira-R10-Hardening`, branch `r10-final-hardening` (HEAD `6287416` plus the
round-10 security changes still being made in the working tree). Step-by-step procedure: `DEPLOYMENT_RUNBOOK.md`.

> **Verdict: PUBLIC_DEMO_NOT_READY.** Kaira is not deployed anywhere. The only running copy is the local Docker demo
> (`docker-compose.kaira.yml`, http://localhost:3300), which uses a shared demo login and development settings and must
> not be exposed. The code-side controls for a public demo are in place or in progress (§6). The verdict stays
> NOT READY until the owner (1) authorises a host account (Render, optionally Vercel) and (2) provides a **dedicated,
> new, synthetic-only database**, and then the acceptance gate in §6 passes against the hosted URL.

Code identifiers still say `sunday` (`apps/sunday`, `/api/sunday`, `SUNDAY_*`). Only the product name changed.

---

## 1. Host state (all checks read-only; no secret values were read or printed)

| Host | How it was checked | Result |
|---|---|---|
| GitHub `Tapanp1710/secondseat` | `git ls-remote --heads origin` | `main` = `e0d2880`; `hackathon/sunday-autonomous-build` = `c81f365` (local `hackathon/...` is at `6287416`, a fast-forward). **`r10-final-hardening` does not exist on origin.** `gh` is not installed, so Actions run history, secrets, visibility and branch protection were **not** read. |
| GitHub Actions | `.github/workflows/*.yml` read | `ci.yml` (tests and builds only), `sunday-scheduler.yml` and `alert-scan.yml` (schedule / manual only). No workflow deploys. See §2. |
| Vercel (connector) | `list_teams`, `list_projects` (all, and filtered by repo URL) | One visible team, `vikramdevunuri6's projects` (`team_DZmkZeOxWYOkWADuf0UYpAIP`), 13 projects, all unrelated (hospital, fintech, maargh, mtc, ...). **No project is linked to `Tapanp1710/secondseat`; no Kaira project.** This team appears to belong to someone else: do not create anything in it without that account holder's explicit approval. The `tapanp1710s-projects` team named in `docs/DEPLOYMENT_RUNBOOK.md` is not visible to the connector (unverified). There is no `vercel.json` in the repository. |
| Supabase (connector) | `list_projects` (names and status only) | One organisation, `ap-south-1`, Postgres 17: `callkaro-production` ACTIVE_HEALTHY (**never touch**), `wovenwhale-demo` INACTIVE, `kaira` ACTIVE_HEALTHY (created 2026-11-22, **purpose unconfirmed: not to be used**). Two active free projects already exist, so **no new free Supabase project can be created** by this login, and un-pausing `wovenwhale-demo` would exceed the limit. |
| Render | Render MCP plugin | **Unavailable: needs authorisation** (non-interactive session). No Render service, database or deploy setting could be listed. Whether `secondseat-api` / `sunday-api` exist, and which branch they track, is **unknown**. |

## 2. Does a push trigger a deployment?

| Push | `ci.yml` (`push: [main, feature/**, feat/**, hackathon/**]`) | Render | Vercel | Net effect |
|---|---|---|---|---|
| `hackathon/sunday-autonomous-build` | **Runs** (api tests on a throwaway Postgres 17, web/sunday builds, secret grep). Deploys nothing. | `render.yaml` `secondseat-api` (`autoDeploy: true`, no `branch:`) tracks the **default branch** (`main`) if it exists. `deploy/render.sunday.yaml` `sunday-api` tracks this branch but has `autoDeploy: false`. Hand-made services: **unverified**. | No linked project in the visible team. A linked project in an invisible account would build a **Preview** (not production). | CI only, as far as can be verified. |
| `r10-final-hardening` (new branch) | **Does not run on push** (branch matches none of the patterns). It runs only if a pull request is opened. | Same as above: no Blueprint here names this branch. | Same as above. | Nothing, as far as can be verified. |
| `main` | Runs | `secondseat-api` would **auto-deploy** if it exists (SecondSeat, not Kaira) | Possible Preview/Production in an invisible account | **Do not push to `main`** without the owner. |

`sunday-scheduler.yml` and `alert-scan.yml` run only on schedule from the default branch or by hand, and exit cleanly
without their secrets. Two owner checks close the unverified rows: Render → each service → Settings → branch and
auto-deploy; Vercel → each account → Projects → Git → any project linked to `Tapanp1710/secondseat`.

## 3. Free-tier feasibility and cost

**Expected cost: 0.** No paid API is needed: `LLM_PROVIDER=none`, `SUNDAY_LLM_PROVIDER=none` and
`LIVE_STT_PROVIDER=none` give deterministic answers from SQL, and the browser's own Speak button (Web Speech API) still
works. Required secrets are only `DATABASE_URL` and `JWT_SECRET`.

| Item | Free-tier limit (provider docs, 2026-11) | Effect |
|---|---|---|
| Render free web service ×2 (API, web) | 512 MB / 0.1 CPU; **spins down after 15 min without inbound traffic, about 1 min to wake**; 750 instance-hours per workspace per month (sleeping services use none; when exhausted, all free services are suspended until next month); no persistent disk | First visit after idle is slow, and web and API can both be cold. Warm both about 2 minutes before judging. Two always-awake services would need 1,440 h, so do not keep them awake artificially all month. |
| Render free web service networking | Free web services **can send but cannot receive** private-network traffic | The web must call the API through its **public** `onrender.com` URL. This sets the proxy-hop count (§5). |
| Render free Postgres | 1 GB, **expires 30 days after creation** (deleted 14 days later), one per workspace, no backups | Fine for a judging window; recreate afterwards. |
| Neon free (alternative) | Small storage (about 0.5 GB per project), compute scales to zero (cold start of seconds) | Fine; role creation must be trial-tested (runbook §3). |
| Vercel Hobby (optional web host) | Free, non-commercial | No secrets go there. |
| GitHub Actions | Free minutes | CI only. |

Do not upgrade any plan. Do not add a Render background worker (no free plan).

## 4. Scheduled jobs and availability

- `SUNDAY_WORKER_MODE=inline`: the job worker (proactive scans, daily report, memory sweep, proposal expiry) runs
  inside the API **only while it is awake**. On a sleeping free instance nothing runs; due jobs are picked up after wake.
- `sunday-scheduler.yml` (every 30 min) could wake the API and call `/api/sunday/internal/scheduled`, but only from the
  default branch and only with the repository secrets `SUNDAY_API_URL` and `SUNDAY_CRON_TOKEN`. **Not needed for a
  judging demo; leave it unwired** (route stays 404 without `SUNDAY_CRON_TOKEN`).
- Availability: best effort. Cold starts of about 1 minute per sleeping service; the Next.js rewrite may time out once
  while the API wakes, so a retry succeeds. The in-memory rate limiter resets on every restart or spin-down.

## 5. Client address for rate limits (`TRUSTED_PROXY_HOPS`)

Facts checked here:
- Next.js 15.5 (`next start`, `base-server.js:565`) does `x-forwarded-for ??= socket.remoteAddress`: it sets the header
  **only when absent** and never appends. Its rewrite proxy (`proxy-request.js`) forwards the incoming header as is and
  sets `Host` to the API host (`changeOrigin: true`). So the Next.js hop never counts.
- Vercel documents that it **overwrites** `X-Forwarded-For` with the client address ("do not forward external IPs").
- Render does **not** document whether its edge appends or overwrites `X-Forwarded-For`, or how many entries it adds.
  Health checks use the service's `onrender.com` host as `Host`.
- uvicorn 0.54 with `--forwarded-allow-ips='*'` replaces the TCP peer with the **left-most** `X-Forwarded-For` entry,
  which the client chooses. With that flag, `TRUSTED_PROXY_HOPS=0` ("use the TCP peer") and the code's fallback to the
  peer would be spoofable. The start command in `render.yaml`, `deploy/render.sunday.yaml` and the earlier version of
  this document has that flag. `deploy/kaira/api.sh` does not (it trusts only 127.0.0.1), so the **Docker API image is
  safe as is**; a native-Python Render service must drop `--forwarded-allow-ips='*'`.

| Topology | Header the API receives (S = client-forged part, C = real client, W/V = web egress address) | Recommended value |
|---|---|---|
| (a) Render web (Docker, free) → Render API via its public URL | client → Render edge appends C → Next.js keeps it → Render edge appends W: `S, C, W` | **`TRUSTED_PROXY_HOPS=2`**, if the Render edge appends exactly one entry per pass |
| (b) Vercel web → Render API via its public URL | Vercel overwrites with `C` → rewrite forwards it (assumed) → Render edge appends V: `C, V` | **`TRUSTED_PROXY_HOPS=2`**, if Vercel's external rewrite forwards its `X-Forwarded-For` |
| (c) Paid only: web → API as a Render private service | `S, C` (no second edge) | `1` |

Uncertainty: both recommended values rest on undocumented edge behaviour. If the edge overwrites, or Vercel does not
forward the header, the left part is missing; the code then falls back to the TCP peer (fewer entries than hops), so
every visitor shares one bucket: safe against forgery, but a lock-out risk. **The value must be calibrated after the
first deploy** with the two-network probe in runbook §8.4 (forged headers must not get fresh buckets; a second network
must). If calibration shows a shared bucket, raise `LOGIN_ATTEMPTS_PER_MINUTE` and `LOGIN_RATE_LIMIT_PER_MINUTE` for the
event; the per-account limit (`LOGIN_ACCOUNT_FAILURES_PER_MINUTE`) still holds.

Residual risk on the free tier: the API must be public (free services cannot receive private traffic), so a client that
calls `https://<api>.onrender.com` directly sends `S, C` and, with hops = 2, chooses its own per-address key. Per-account
failure limits still apply; per-address limits do not bind such a caller. Only a paid private API service (row c)
removes this.

## 6. PUBLIC DEMO ACCEPTANCE GATE

Legend: **Code** = enforced by the code on this branch (some items are the round-10 changes in progress; confirm after
they are committed). **Operator** = needs an action or a hosted check. Every row must be ticked against the hosted URL
before the demo is called public.

| # | Gate item | Satisfied by | How it is met / checked |
|---|---|---|---|
| 1 | Synthetic data only | Code + Operator | Seed and visitor scripts write only the synthetic kirana catalogue and `@demo.sunday.app` accounts. Operator: the database is new and holds nothing else. |
| 2 | No shared owner login | Code + Operator | `KAIRA_PUBLIC_DEMO=1` in `setup.sh` skips `create_demo_users.py` and the shared seed accounts. Operator: never run `create_demo_users.py` or plain `seed_sunday.py` on the demo DB; build the web **without** `NEXT_PUBLIC_DEMO_EMAIL` / `NEXT_PUBLIC_DEMO_PASSWORD` (bundle check, runbook §8.6). |
| 3 | Per-visitor isolation | Code | `provision_demo_visitors.py`: one shop `v_<batch>_<nn>` and one owner account with a unique random password per visitor, passwords written once to a file outside the repo. |
| 4 | Fair throttling | Code + Operator | Failed sign-ins per address (`LOGIN_RATE_LIMIT_PER_MINUTE`, 10), all attempts per address (`LOGIN_ATTEMPTS_PER_MINUTE`, 30), failures per account (`LOGIN_ACCOUNT_FAILURES_PER_MINUTE`, 10). Operator: calibrate hops (row 7). |
| 5 | HTTPS | Operator | Render and Vercel terminate TLS on their default domains. Check `https://` works and the web sends HSTS. |
| 6 | Secure cookies | Code + Operator | `APP_ENV=production` with `COOKIE_SECURE=false` refuses to start. Probe: `Set-Cookie` has `Secure; HttpOnly; SameSite=lax`. |
| 7 | Proxy hops correct | Operator | `TRUSTED_PROXY_HOPS=2` (§5), then the calibration probe. The API start command must not use `--forwarded-allow-ips='*'`. |
| 8 | API docs disabled | Code | `APP_ENV=production` sets `docs_url` / `openapi_url` to `None`. Probe: `/api/docs` and `/api/openapi.json` → 404. |
| 9 | Debug off | Code + Operator | No debug flag exists; production hides docs, refuses `dev_fixture` STT, and error bodies carry no traces (audit §2.5). Operator: `APP_ENV=production`. |
| 10 | Host header checked | Code + Operator | `ALLOWED_HOSTS` set → another `Host` gets 400. Operator: include the `onrender.com` host (Render health checks and the web proxy use it). |
| 11 | No frontend secrets | Code + Operator | The web reads only `API_ORIGIN` (server side, build time). Operator: no `NEXT_PUBLIC_*` set; bundle grep. |
| 12 | No cross-tenant access | Code | `core.member` 404 for non-members plus RLS on every `sd` table and composite foreign keys (audit §2.2). Probe with two visitor accounts (runbook §8.5). |
| 13 | No production database | Operator | Only a new Render PG / Neon database. Never `callkaro-production`, the SecondSeat production project, `wovenwhale-demo` or the unconfirmed `kaira` Supabase project. |
| 14 | Safe reset | Code + Operator | `retire_demo_visitors.py --batch X` deactivates that batch only (no deletes; sessions end on the next request), then provision a new batch. |
| 15 | Duplicate approvals prevented | Code | Confirm is versioned, row-locked (`FOR UPDATE`) and idempotency-keyed; a second confirm returns 409 `already_applied` (audit §2.3). |
| 16 | Owner approval kept | Code | Changes are proposals until a member confirms; Ask refuses change requests (audit §2.3). Visitors are owners of their own shop only. |
| 17 | Audit kept | Code | `ss.audit_events` records sign-ins and failures; retirement deactivates, never deletes. |
| 18 | Health checks | Code + Operator | `/api/health` checks the database; set it as Render's health check path. |
| 19 | Rollback | Operator | Render → Deploys → Rollback, or Suspend; Vercel → Promote previous. Runbook §10. |
| 20 | Paid providers off | Code + Operator | Defaults are off; set no `*_API_KEY`. |

## 7. Owner actions still required

1. **Hosting authorisation**: name the Render workspace (authorise the Render MCP or use the dashboard) and approve two
   free web services; optionally name a Vercel account **that is the owner's own** (the visible team is not).
2. **Dedicated database**: approve a new Render free Postgres or a new Neon free project, used for nothing else.
3. Confirm no existing Render service or Vercel project auto-deploys from this repository (§2).
4. Approve the branch or tag to deploy (`r10-final-hardening` after the coordinator commits; it is not on origin yet) and
   push it. Pushing it triggers nothing (§2).
5. Generate the secrets locally (runbook §4); no agent sees them.
6. Decide how many visitors per batch and how the per-visitor logins are handed out (privately, one per judge).
7. Production for real data remains **NOT APPROVED**. This plan is for synthetic data only.
