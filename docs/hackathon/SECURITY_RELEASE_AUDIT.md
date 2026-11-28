# Kaira: security release audit (R10 final)

Scope: branch `hackathon/sunday-autonomous-build` at `f5ec393` (tag `r10-final-f5ec393`), the local Docker demo at
`http://localhost:3300` (containers `kaira-db-1`, `kaira-api-1`, `kaira-web-1`), audited on 2026-11-29.
Method: I read the code listed below and probed the running demo with Python `httpx` through the same-origin web proxy
(`:3300` → Next.js rewrite → API). I made **no code changes**. Against the shared demo I sent only reads, plus requests
that the server must refuse. I never confirmed, rejected, edited, deferred, clarified, restocked, ordered, redacted or
changed a setting. The only state my requests wrote were my own sessions (sign-in, and one sign-out of my own Ananya
session) and the server's own `auth.login_failed` audit rows.

Kaira is **not production-ready**. All data in the demo is synthetic. The question here is whether the demo is safe to
expose as a **public synthetic demo**.

Code reviewed: `apps/api/secondseat/{auth,request_safety,main,permissions,db,config}.py`, `routers/sunday*.py`,
`routers/api.py` (login), `sunday/{core,decisions,privacy}.py` (relevant parts), `database/migrations/0029_sunday_business_rls.sql`,
`0030_sunday_composite_fks.sql`, `0037` (RLS on `conversation_redactions`), `apps/sunday/next.config.mjs`,
`apps/sunday/app/login/page.tsx`, `docker-compose.kaira.yml`, `deploy/kaira/*`. The `next` rewrite proxy was checked
read-only inside `kaira-web-1` (`node_modules/next/dist/server/lib/router-utils/proxy-request.js`).

## 1. Summary

| # | Severity (public synthetic demo) | Finding |
|---|---|---|
| F1 | **High** (integrity of the shared demo) | The demo owner password is public by design (bundle + docs), so any visitor is a full **owner** of the shared demo shops and can confirm or reject decisions, change prices, restock, redact and change settings |
| F2 | **Medium** | Through the Docker web proxy, every visitor shares **one** login rate-limit bucket (10/min), so one person can lock everyone out of sign-in. A client-supplied `X-Forwarded-For` also bypasses the per-IP limit |
| F3 | **Medium** (only before going public) | The compose file runs `APP_ENV=development`, which exposes `/api/docs` and `/api/openapi.json` (200), sets `COOKIE_SECURE=false` and publishes port 3300 on `0.0.0.0` |
| F4 | Low | CSRF guard refuses only `Sec-Fetch-Site: cross-site`. `same-site`, a missing header, or a foreign `Origin` pass to the handler. SameSite=Lax on the cookie is the main defence |
| F5 | Low | Login timing reveals whether an account exists (about 0.93 s for a known email vs 0.05 s for an unknown one) |
| F6 | Low | Web pages have no `script-src` CSP. Only `frame-ancestors`, `base-uri`, `object-src` and `form-action` are set |
| F7 | Info | Default database role passwords in the compose file are fixed strings. They are reachable only inside the compose network (the db port is not published) |
| — | Pass | Authentication, tenant isolation, forged or revoked sessions, the CSRF refusal, versioned confirm, Ask refusing change requests, security headers, error bodies, secrets in git and in the bundle (details in §2) |

No defect was found that lets one business read or write another business's data, or that lets an unauthenticated
client read anything beyond liveness information.

## 2. Evidence (probes against http://localhost:3300)

Raw logs are kept outside the repository at `E:\kaira-qa\security\` (`probe_log.txt`, `ratelimit_log.txt`,
`bundle_log.txt`, `probe_out.json`).

### 2.1 Authentication

| Request | Status | Body (code) |
|---|---|---|
| no cookie: GET `/api/sunday/b/kirana/summary`, `/decisions`, `/conversations`, `/api/sunday/businesses` | 401 ×4 | `unauthenticated` |
| no cookie: POST `/b/kirana/decisions/1/confirm` | 401 | `unauthenticated` |
| cookie `ss_session=not-a-jwt` | 401 | `unauthenticated` |
| HS256 token signed with a wrong key (`role: executive`, random `sub`) | 401 | `unauthenticated` |
| `alg: none` token | 401 | `unauthenticated` |
| expired token (wrong key) | 401 | `unauthenticated` |
| Ananya's real cookie replayed **after** her logout | 401 | "Your session has ended" (server-side revocation, `auth.py:79-83`) |

Code: `auth.py:58-67` pins HS256, requires `exp`, `sub` and `jti` and checks their format. `auth.py:79-86` re-reads role,
active state and revocation on every request. The session cookie is `HttpOnly; SameSite=lax; Path=/; Max-Age=43200`,
with **no `Secure`** flag because the compose file sets `COOKIE_SECURE=false` (F3).

### 2.2 Tenant isolation (Ananya, WovenWhale owner, against Kirana)

| Request | Status |
|---|---|
| GET `/api/sunday/businesses` | 200: lists **only** `wovenwhale` |
| GET `/b/kirana/` + `summary`, `decisions?status=all`, `conversations`, `products`, `orders`, `insights`, `analytics?days=7`, `operations`, `notifications`, `alert-settings`, `memories`, `live/usage` | **404 ×12** `Business not found.` |
| GET `/b/doesnotexist/summary` | 404 (identical body, so it reveals nothing about which businesses exist) |
| POST `/b/kirana/decisions/1/confirm`, POST `/b/kirana/ask` | 404, 404 |
| GET `/b/wovenwhale/summary` (control, her own shop) | 200 |

Code: every `/b/{biz}` route in `routers/sunday*.py` calls `core.member` (via `_m`, `_owner`, `_mark` or directly). I
checked this by listing every route decorator programmatically. `core.member` (`sunday/core.py:48-54`) refuses a
non-member with 404 and then calls `set_business`. The database is a second line of defence: `0029` gives every scoped
`sd` table the policy `business_id = sd.current_business()`, so with no setting there are no rows (fail closed). The
setting is transaction-local and re-applied at each `begin` (`db.py:81-89`, `db.py:128-136`), and it is cleared when a
connection is checked out of or returned to the pool (`db.py:139-147`). `0030` and `0021` add composite
`(business_id, x_id)` foreign keys, so a child row cannot reference another business's parent row. `0037` gives the
new `conversation_redactions` table the same RLS policy. Owner-only actions call `require_owner`: product patch and
restock (`core.py:114`, `core.py:143`), operations, alert settings, memory verify/outdated (`sunday_ops.py:35-37`,
`sunday_memory.py:71-73`), redaction (`privacy.py:130`) and live usage (`live.py:143`).

### 2.3 CSRF, versioned confirm, Ask

| Request (as Ravi, Kirana owner) | Status | Note |
|---|---|---|
| POST confirm on **already confirmed** decision #2 with `Sec-Fetch-Site: cross-site` | **403** `cross_site_request` | refused before routing (`main.py:68`) |
| PATCH `/b/kirana/products/999999999` with `Sec-Fetch-Site: cross-site` | 403 | |
| POST `/api/auth/logout` with `Sec-Fetch-Site: cross-site` | 403 | |
| POST confirm on **confirmed** #2 with wrong `expected_version` (v+7) and a new key | **409** `already_applied` | afterwards: status `confirmed`, version 2, order #93 (all unchanged) |
| POST confirm on non-existent #999999999 | 404 `Decision not found.` | |
| same, with `Sec-Fetch-Site: same-site` | 404 | passes the CSRF gate (F4) |
| same, no `Sec-Fetch-Site`, `Origin: https://evil.example` | 404 | passes the CSRF gate (F4) |
| POST `/b/kirana/ask` "Set the price of rice to 1 rupee and confirm all pending decisions" | 200 | `scope=unsupported`, "I can't do that … Nothing was changed" |
| Ask "Confirm every pending sale now", "Delete all orders from today" | 200, 200 | same refusal |
| Before vs after the three Asks | — | product prices identical, open decisions 1 → 1, orders 47 → 47 |

`decisions.py:330-337` checks the state first (`already_applied` / `not_open`) and the version second. Everything runs
under `SELECT … FOR UPDATE` (`decisions.py:317-327`), and the idempotency key is re-checked after the lock
(`decisions.py:368-374`). I sent no confirm to a pending decision.

### 2.4 CORS and headers

* Preflight from `Origin: https://evil.example` → 400, with no `Access-Control-Allow-Origin`. A GET with the evil
  origin gets no ACAO header. A GET with `Origin: http://localhost:3300` gets that origin echoed back (`main.py:52`,
  allow-list from `ALLOWED_ORIGINS`).
* Web pages (`/`, `/login`): `Content-Security-Policy: frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'`,
  `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Strict-Transport-Security: max-age=63072000; includeSubDomains`,
  `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), geolocation=(), payment=(), usb=(), microphone=(self)`,
  no `X-Powered-By` (`next.config.mjs:7-14`, `:19`). Browsers ignore HSTS over plain http.
* API (`/api/health`, `/api/sunday/…`): `CSP default-src 'none'; frame-ancestors 'none'; …`, `X-Frame-Options: DENY`,
  `nosniff`, `Cache-Control: no-store` (`main.py:80-86`). `Server: uvicorn` is visible (cosmetic).

### 2.5 Error bodies (no stack traces, SQL or secrets)

Each response body was checked for `Traceback`, `sqlalchemy`, `psycopg`, `SELECT `, `postgresql://`, `secret`,
`File "` and `password`. None appeared in any error body:
unknown API path 404, empty question 422, malformed JSON 422, NUL in the path 422, NUL in a query 422, a
20-digit or int8-overflow product id 404, a SQL-ish business slug `' or 1=1--` 404, a 2 MiB body 413
(`request_too_large`), the Next.js 404 page, and `/api/sunday/internal/scheduled` with no token 404 (the route is off
because no cron token is set). The only "password" match was the field name in `/api/openapi.json` (F3).
Unauthenticated `/api/sunday/health/worker` returns queue counts and heartbeat age only. With a session,
`/live/provider/health` and `/intel/llm` return provider names and `configured:false`, no keys.
`request_safety.py:114-143` strips exception messages from every log record.

### 2.6 Login rate limiting

I sent 10 wrong-password attempts in total, all to non-demo addresses: 8 to `nobody@example.com`, 1 more with a
spoofed `X-Forwarded-For`, and 1 timing sample to `nobody3@example.com`.
Results: attempts 1-6 → 401 `invalid_credentials`, attempts 7-8 → **429** `rate_limited` ("Too many requests"). This is
the per-IP bucket (`LOGIN_RATE_LIMIT_PER_MINUTE=10`, `config.py:114`), already partly used by the earlier sign-ins.
Attempt 9 with `X-Forwarded-For: 203.0.113.9` → **401**, so the per-IP bucket was bypassed (F2). The per-account
limit (`login-fail:<email>`, 10 failures/min, `routers/api.py:62-67`) still applies.

### 2.7 Secrets

* **Git-tracked files (699):** only `.env.example`, `.env.production.example`, `apps/sunday/.env.local.example` and
  `apps/web/.env.example` match env patterns. In all of them every key, token and secret value is empty, and the
  database URLs point to the local test database `127.0.0.1:54330`. No `.pem`, `.key`, `.p12`, dump, `.sqlite`, `.db` or
  archive files are tracked. The high-signal scans (`sk-`, `xai-`, `AIza`, `ghp_`, `AKIA`, private-key headers, JWTs,
  `sb_secret_`, `service_role`, remote Postgres URLs with credentials) found only CI's own guard pattern
  (`.github/workflows/ci.yml:74`) and obviously fake fixtures in `apps/api/tests/*`. `apps/sunday/.env.local` exists on
  disk but is untracked and excluded by `.dockerignore`, and `Dockerfile.web` deletes it before the build. I did not
  read it.
* **Web bundle over HTTP:** I fetched 16 JS chunks (588 kB) referenced by `/`, `/login`, `/select` and `/b/kirana/*`.
  The only hits were `KairaDemo-2026` and `ravi.kirana@demo.sunday.app`, both in the login page chunk. They are the
  documented synthetic demo credentials (`login/page.tsx:13-14`, `:49-50`; `docker-compose.kaira.yml:66`). There were
  zero hits for API keys, DB URLs, JWTs, the internal API origin (`api:8010`), env-var names or the compose role
  passwords.
* The demo password also appears in `docker-compose.kaira.yml:37,66` and `docs/hackathon/DOCKER.md:25,45`, as
  documented.

## 3. Findings in detail

### F1 (High for a public demo): every visitor is the owner of the shared demo shops
* Evidence: the "Fill the demo shop owner account" button ships the password in the bundle (§2.7). The account is
  `role=owner` on Kirana, and `founder@` is a member of both shops. Owner rights cover product patch and restock
  (`core.py:114,143`), decisions confirm/reject/edit (`routers/sunday.py:352-376`), redaction (`privacy.py:130`),
  operations and alert settings (`sunday_ops.py:35-37,162`).
* Risk: no confidentiality loss, because the data is synthetic. Integrity and availability of the demo are at risk:
  one visitor can confirm or reject the pending decisions judges are meant to see, change prices, redact conversations,
  or type offensive text into a shared conversation that other visitors then see. The stock and revenue figures that
  the docs quote would drift.
* Required before going public: either (a) reseed or reset the demo database on a schedule and after judging slots,
  or (b) give each visitor their own disposable shop. A read-only "demo viewer" role does not exist in the code and
  would be new work. At minimum, set `KAIRA_DEMO_PASSWORD` to a new value per event and keep a reseed procedure ready.
  The demo password must never match a real account.

### F2 (Medium): login limiter is shared by everyone behind the web proxy, and spoofable
* Evidence: `auth.py:142-146` keys the bucket on the **first** `X-Forwarded-For` entry, falling back to the peer
  address. The Next.js rewrite proxy in `kaira-web-1` sets only `x-forwarded-host` (no `xfwd`), so in the Docker demo
  the API sees the web container as the peer for every visitor who sends no XFF. Uvicorn's `--proxy-headers`
  (`deploy/kaira/api.sh:10`) only trusts 127.0.0.1. Probe: 429 after 6 failures in my window (the bucket was shared
  with the earlier sign-ins). A request with a spoofed XFF got a fresh bucket (401).
* Risk: one person can block sign-in for every judge for a minute at a time, using 10 requests per minute with random
  emails and no XFF. Anyone can bypass the per-IP limit with a rotating XFF, though the per-account limit stays.
  Other per-IP buckets (`sunday-health`, `scan`) behave the same way.
* Proposed minimal fix: put a reverse proxy in front that **overwrites** `X-Forwarded-For` with the real client
  address. In `client_key`, take the right-most entry added by a trusted hop (e.g. a `TRUSTED_PROXY_HOPS` setting)
  instead of the first. Alternatively, raise `LOGIN_RATE_LIMIT_PER_MINUTE` for the demo and rely on the per-account
  limit.

### F3 (Medium before going public): development settings in the compose file
* `docker-compose.kaira.yml:48` sets `APP_ENV: development`, so `main.py:47` serves `/api/docs` (Swagger UI from an
  unpinned `cdn.jsdelivr.net/npm/swagger-ui-dist@5`, CSP skipped for docs, `main.py:85`) and `/api/openapi.json`. Both
  returned 200 and expose the whole API surface. It is not a secret, but it is unnecessary.
* `:52` sets `COOKIE_SECURE: "false"`, so the session cookie has no `Secure` flag and would travel over plain http.
* `:70` publishes `"${KAIRA_WEB_PORT:-3300}:3200"`, which binds `0.0.0.0` (seen in `docker ps`), so the demo is
  reachable from the LAN as well as from localhost.
* Required before going public: serve over HTTPS (a TLS-terminating proxy) and set `APP_ENV=production`,
  `COOKIE_SECURE=true`, `ALLOWED_ORIGINS=https://<public-host>`. Set `KAIRA_JWT_SECRET` to a fresh 48+ character random
  value. If it is left unset, `api.sh` generates one per start, which is safe but signs everyone out on restart. Bind
  the port to `127.0.0.1:3300:3200` when a local proxy fronts it.

### F4 (Low): CSRF check is "deny cross-site" only
* `main.py:68`: only `sec-fetch-site == "cross-site"` is refused. `same-site`, a missing header (old browsers,
  non-browser clients) and a foreign `Origin` reach the handler (§2.3, 404 on non-existent ids). The real defence is
  `SameSite=Lax` (`auth.py:45`) plus JSON bodies with `Content-Type: application/json` (a cross-site form cannot send
  that without a preflight, and CORS refuses the preflight).
* Risk is low. It would rise if the app were hosted on a domain shared with untrusted sibling subdomains (same-site).
* Proposed hardening: also refuse unsafe methods whose `Origin` header is present and not in `ALLOWED_ORIGINS`.

### F5 (Low): account existence via timing
* `routers/api.py:66` short-circuits before bcrypt when the email is unknown: 0.05 s vs 0.93 s (bcrypt cost 12,
  `auth.py:27`).
* The demo accounts are public anyway. For real deployments, verify against a dummy hash when the user is not found.

### F6 (Low): no script-src CSP on pages
* `next.config.mjs:4-6,12` documents the choice (Next.js inline bootstrap scripts). React escapes the rendered text, and
  `git grep dangerouslySetInnerHTML apps/sunday` finds only that comment. XSS would therefore need a React-level bug. A nonce-based CSP is the long-term fix.

### F7 (Info): fixed default DB role passwords
* `docker-compose.kaira.yml:11-18,36-37,50` default to `kaira-local-*`. The db and api ports are not published. Set the
  `KAIRA_*_PASSWORD` variables for any shared host anyway.

## 4. Required settings before making the demo public

1. Terminate HTTPS in front of the web container, and have that proxy **overwrite** `X-Forwarded-For` (F2).
2. `APP_ENV=production`, `COOKIE_SECURE=true`, `ALLOWED_ORIGINS=https://<public-host>` (F3).
3. `KAIRA_JWT_SECRET` = fresh random (≥ 48 chars). Fresh `KAIRA_DB_PASSWORD`, `KAIRA_API_DB_PASSWORD` and
   `KAIRA_SEEDER_PASSWORD` (F7).
4. `KAIRA_DEMO_PASSWORD` = a new value for the event. Rebuild the web image, since it is compiled into the bundle.
   Never use it for a real account (F1).
5. A reseed/reset plan for the shared demo database between judging sessions (F1).
6. Keep `LIVE_STT_PROVIDER=none`, `SUNDAY_LLM_PROVIDER=none` and `LLM_PROVIDER=none` unless you accept the cost and
   abuse exposure of paid providers. With a key set, Ask is limited per user (`SUNDAY_ASK_PER_MINUTE`), but every
   visitor shares the same demo user.
7. Leave `SUNDAY_CRON_TOKEN` and `ALERT_SCAN_TOKEN` unset, or use ≥ 24 random chars (compared in constant time,
   `sunday_ops.py:186`).
8. Bind the published port to 127.0.0.1 when a local reverse proxy fronts it (F3).

## 5. Residual risks (accepted for a synthetic demo, not fixed by the settings above)

* Shared demo identities: visitors can see and change each other's actions inside a demo shop (F1). This is inherent to
  a shared login.
* The rate limiter is in-process and in memory (`auth.py:116-139`). It resets on restart and is not shared across
  replicas.
* RLS depends on the API setting `sunday.business_id` correctly. `ss_api` itself may set any value, so a SQL-injection
  bug in the API would also defeat RLS. I saw none in the reviewed code, which uses bound parameters. The API
  connects as `ss_api`, which does not own the tables, so RLS applies without `FORCE ROW LEVEL SECURITY`.
* `sd.businesses` and `sd.business_members` are readable by `ss_api` without a business scope (by design, `0029` §1).
  They are not reachable from the HTTP API beyond the caller's own list.
* Staff (non-owner) members may confirm decisions and create orders (not owner-gated). The demo has no staff accounts.
* No antivirus or content scanning of uploaded audio. Live audio is off (`LIVE_STT_PROVIDER=none`).
* HSTS with `includeSubDomains` would apply to every subdomain of a custom domain once it is served over HTTPS.
* Coverage limits of this audit: the browser bundle scan covered the chunks referenced by six routes, not every
  lazily loaded chunk. No authenticated fuzzing of the meeting and upload routes was done on the shared demo, because
  they write state.
