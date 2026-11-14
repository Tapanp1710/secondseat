# Security

## Controls implemented
| Area | Control | Where |
|---|---|---|
| Authentication | bcrypt (12 rounds) password hashes; HS256-signed session JWT (12 h) in an `httpOnly`, `Secure`, `SameSite=Lax` cookie; role re-read from the DB on every request | `apps/api/secondseat/auth.py` |
| Authorisation | Role ranks viewer < analyst < manager < executive enforced per route (`require_role`) and per assistant tool (`min_role`) | `routers/api.py`, `assistant/tools.py` |
| Rate limiting | Login 10/min/IP, chat 60/min/user, reviews 20/min, scenarios 30/min | `auth.py` |
| Input validation | Pydantic models with bounds on every body/query; structured 422 errors | `routers/api.py` |
| Transport/session | Same-origin `/api` rewrite on Vercel; CORS limited to `ALLOWED_ORIGINS`, methods GET/POST; security headers (`nosniff`, `DENY` framing, `no-store`) | `main.py`, `apps/web/next.config.mjs` |
| Secrets | Server-only env vars; the browser receives no keys; `.env*` and `.secrets/` git-ignored; CI job greps for committed credentials | `.gitignore`, `.github/workflows/ci.yml` |
| DB least privilege | `ss_api`: SELECT + INSERT on ledger/audit/reviews/scenarios/conversations, UPDATE only on management columns of reviews. `ss_seeder`: local seeding only. Owner: migrations only. `anon`/`authenticated`: nothing | `0002_roles_and_security.sql` |
| RLS | Enabled on every `ss` table; policies admit only `ss_api`/`ss_seeder`; `ss` schema not exposed to PostgREST | `0002_roles_and_security.sql` |
| Ledger integrity | Trigger-assigned seq/hash/prev_hash/recorded_at under advisory lock; UPDATE/DELETE/TRUNCATE triggers; evaluation-before-target-end rejected; `ss.verify_ledger()` | `0001_core_schema.sql` |
| Audit | Append-only `ss.audit_events` (logins, failed logins, reviews, final decisions, outcomes, live forecast runs) | `auth.audit` |
| LLM safety | No SQL tool; thirteen schema-validated tools; bounded tool rounds/timeouts; tool failures returned as data; the model never executes business actions | `assistant/` |
| Passwords for DB roles | Created from locally computed SCRAM-SHA-256 verifiers so plaintext never leaves the operator machine | `scripts/scram_verifier.py` |

## Tests (apps/api/tests/test_api_security.py)
Unauthenticated access (9 endpoints) → 401 · wrong password → 401 · forged JWT → 401 · cookie flags ·
viewer read-only (403 on review/chat/scenario/admin) · analyst cannot create reviews · only executive reads admin ·
conversations private across users (404) · structured validation errors · scenarios don't change ledger/memory counts ·
`ss_api` cannot UPDATE/DELETE predictions, evaluations, audit, decisions, memory · decision-review analysis frozen and
final decision write-once · `anon`/`authenticated` have no access to `ss` · RLS on every table.
Ledger tests (forged seq/hash ignored, update/delete rejected, early evaluation rejected, tamper detection) are in
`tests/test_ledger.py`.

## Known limits
- The database owner (Supabase `postgres`) can disable triggers. That cannot be prevented inside Postgres, but any
  edit is detected by `ss.verify_ledger()` (hash mismatch / broken link), which the UI exposes as "Verify now".
- The rate limiter is in-process (fine for one Render instance; use a shared store if scaled out).
- Demo accounts share one password (stored only as bcrypt hashes) because this is a public demo.
- Voice uses the browser's Web Speech API in this deployment; on Chrome that sends audio to the browser vendor's
  speech service. No server STT/TTS keys are configured.

## Additions (v1.2)
| Area | Control |
|---|---|
| Tenancy model | **One database per organisation** (physical isolation). `DATABASE_URL` is the default org (`saanjh`); optional `DATABASE_URL_WOVENWHALE` adds `wovenwhale` (registry: `secondseat/orgs.py`, one engine per org). Login takes an optional `org` (validated against the registry; unknown → 404 `unknown_org`) and the session JWT carries a signed `org` claim (tokens without it mean the default org). Every authenticated request's connection is chosen **only** from that verified claim — no route, query parameter or header selects an org; `current_user` re-checks that the connection's org equals the claim, and a user id only exists in its own database. Only the public routes `/api/auth/orgs` and `/api/auth/demo-accounts?org=` accept an org key. In-process caches (ops aggregates, alert-scan timestamps, category list, assistant reply cache) and per-user rate limits are keyed by org; audit events are written to the org's own database; scheduled scans run per org. Tested in `test_org_isolation.py` and `test_single_tenant_boundary_ignores_client_supplied_org`. |
| New tables | `alerts`, `alert_events`, `memory_notes`, `decision_review_notes`: RLS on, `anon`/`authenticated` revoked, `ss_api` INSERT only (alerts: UPDATE on status/snapshot columns only; identity frozen by trigger; DELETE blocked). |
| Memory provenance | Notes are append-only; corrections supersede, never overwrite. Citations are verified against a whitelist of tables and must resolve to an existing row (no fabricated references). "Observed" requires evidence. Notes above the caller's role are invisible in search, detail, assistant tools and decision reviews (callers without a user context get viewer visibility). |
| Decision history | Outcomes are appended to `decision_review_notes`; the latest is mirrored on the review for display. |
| LLM cost/abuse | Secondary provider only if already configured; circuit breaker (120 s after an error, 15 min after 402/429); identical first-turn questions served from a 10-minute cache (only for read-only tool use); no retries inside a request. |
| Error leakage | Unhandled exceptions return `{"code":"internal_error","message":"Something went wrong.","request_id"}`; tested. |

Tests added: `test_new_tables_closed_to_supabase_client_roles`, `test_single_tenant_boundary_ignores_client_supplied_org`,
`test_viewer_cannot_write_notes_or_alerts`, `test_internal_errors_do_not_leak_details`, plus append-only and
permission tests in `tests/test_intelligence.py`.

## Additions (v1.3)
- **Conversations are private:** `GET /api/assistant/conversations` lists only the caller's own; linking a memory note to
  a conversation requires owning it (404 otherwise). Tested.
- **Local model tier:** `LOCAL_LLM_BASE_URL` points at a self-hosted OpenAI-compatible endpoint chosen by the operator; no
  key is sent (`Bearer local`). Treat that endpoint as trusted infrastructure: prompts include business data. It is off unless set.
- **Migration 0007** widens CHECK constraints on `ss.predictions` and `ss.scenario_runs` only; no grants, policies or rows change.
  The ledger's append-only triggers and hash payload are untouched (domain and entity_type were already hashed as text).
- **Ledger concurrency:** tests show a second writer blocks on the chain's advisory lock (lock timeout) while the first holds it,
  and that sequence numbers stay gap-free after rollbacks. Test rows are always rolled back.
