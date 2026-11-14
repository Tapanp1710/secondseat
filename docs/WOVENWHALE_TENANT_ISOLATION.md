# Organisation isolation (WovenWhale and the default organisation)

## Model: one database per organisation
- **Registry (`apps/api/secondseat/orgs.py`).** Organisations are configured on the server only.
  - `DATABASE_URL` is the default organisation `saanjh`.
  - `DATABASE_URL_WOVENWHALE` (optional) adds `wovenwhale`.
  - Org keys must match `^[a-z][a-z0-9_]{1,30}$` and exist in the registry. No URL, schema or tenant identifier is ever taken from a request.
- **Engines (`db.get_engine(org)`).** There is one SQLAlchemy engine per organisation, each tagged with its org key. A connection can only reach its own database, so isolation is physical, not a `WHERE tenant_id = …` filter.
- **Identity → organisation.**
  - Login takes an optional `org`. The user is looked up in **that organisation's** database (users exist per database).
  - The session JWT (HS256, server secret) carries a signed `org` claim.
  - Authenticated requests choose their database **only** from that verified claim (`auth.session_org` → `db.get_conn`).
  - `current_user` also checks that the connection's org tag equals the claim.
  - A token without the claim means the default org, so sessions issued before multi-org still work.
- **Public routes.**
  - Only `/api/auth/orgs` (keys and display names) and `/api/auth/demo-accounts?org=` accept an org key without a session.
  - An unknown key returns 404 `unknown_org` and no database is touched.
- **In-process state keyed by org.** These are keyed by `org_scope(conn)`, so one organisation can never be served from another's cache:
  - operational caches (`ops._CACHE`) and the assistant reply cache;
  - the decision-category cache;
  - alert-scan timestamps;
  - rate limits (`org:user`).
- **Scans and audit.**
  - The in-process scheduler and `/api/internal/alerts/scan` scan every organisation separately.
  - Audit events are written to each organisation's own database.
- **Assistant.**
  - Tools run on the request's connection only.
  - A question that names another configured organisation is answered with an explicit "I can only access <org>'s records" (`explain_data_limits`, reason `other_org`). The name comes from the public registry listing; nothing is read from the other database.

## Adversarial tests (all pass)
Files: `apps/api/tests/test_org_isolation.py` (15 tests) and `test_org_isolation_adversarial.py` (8 tests). Both run against the two local databases.

| # | Attempt | Result |
|---|---|---|
| 1 | Org A user requests org B's records (overview, memory, decisions, conversations) | Data differs; B's conversation id returns 404 from A; memory and decision titles don't overlap |
| 2 | Change the org in the request (`?org=`, `X-Org` headers, `org=../postgres`, `database_url=`) | Ignored on authenticated routes; injected org keys at login rejected (400/404/422) with no database detail |
| 3 | Forged or edited `org` claim | Fails signature verification → 401 |
| 3b | Correctly signed claim for org B carrying org A's user id | 401 (that user doesn't exist in B) |
| 4 | Another org's memory | Disjoint result sets; memory notes are per database |
| 5 | Another org's predictions by real UUID | 404 |
| 6 | Another org's alerts by real UUID (read, and a write note) | 404 |
| 7 | Use another org's database connection | Impossible from a request: only the claim selects the engine; the connection tag is re-checked |
| 8 | Missing mapping (org removed while a session is live) | 401 on `/me`, `/overview`, `/business/overview`, `/alerts`, `/memory`; never falls back to the default org |
| 9 | Organisation database unavailable | Request fails with 5xx/401, no data and no connection details; the default org keeps working |
| 10 | Switch organisations on the same client | Logout returns 401; re-login to the other org gets a new claim and different data |
| + | Cross-org credentials | A default-org user can't sign in to WovenWhale, and vice versa |
| + | Assistant asked for the other org's revenue or supplier | Explicit decline, no ₹ figures, every evidence id resolves in the caller's database |
| + | Caches / rate limits / audit / scheduler | Keyed or written per org (tests in `test_org_isolation.py`) |

## Limitations
- **Not production-ready for real tenants.**
  - Organisations are a fixed list in server config (two slots), not a self-service tenant table.
  - Adding one needs a code change to `_ORG_SETTINGS` plus an environment variable.
  - There is no per-org admin, billing or provisioning.
- **Shared secret and process.** All organisations share one `JWT_SECRET`, one API process and one Render service. Isolation is at the database and claim level, not process level. A code bug that ignored the claim would affect every organisation, which is why the claim is re-checked in `current_user`.
- **No production WovenWhale database.**
  - The production deployment has `DATABASE_URL_WOVENWHALE` unset, so it behaves exactly as before.
  - Creating a second Supabase project was blocked by the permission system and wasn't retried.
  - WovenWhale exists only in the local isolated database.
- **Local test environment.**
  - Both local databases are in one Postgres server, with the same `ss_api` role in each.
  - In production the two organisations would be separate Supabase projects with separate credentials.
- **Public org list.** Organisation **names** are public (`/api/auth/orgs`) by design, for the login picker.
