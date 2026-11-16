# Sunday: final security review

Scope: the Sunday backend (apps/api: routers `sunday*.py`, `sunday/*`, `live/*`), its database schema `sd` (migrations
0021–0030) and its background work. Earlier rounds: [SECURITY_REVIEW.md](SECURITY_REVIEW.md). This round closed every
item that review left open and added database-level tenant isolation.

## Threat model

| Asset | Where |
|---|---|
| Each business's catalogue, prices, stock ledger, orders, revenue | `sd.products`, `inventory_movements`, `orders`, `order_items` |
| Counter and meeting transcripts, speaker voice features | `sd.utterances`, `utterance_stt`, `speaker_profiles` (derived features only) |
| Decisions, actions, purchase-order drafts, reports, memory, notifications | `sd.decisions`, `actions`, `purchase_orders`, `memories`, … |
| Provider keys (Sarvam, LLMs), cron token, JWT secret | server environment only |

Tenants: businesses (`sd.businesses`, text slugs such as `kirana`, `wovenwhale`) on one database. Roles inside a business:
`owner` and `staff` (`sd.business_members`). Database roles: `ss_api` (the API and worker), `ss_seeder` (local seeding
only), the migration owner.

| Attacker | Can do | Must not be able to |
|---|---|---|
| Anonymous internet client | call `/api/sunday/health/worker`, try to sign in, try the cron endpoint | read or change any business data; learn which businesses or ids exist; use the cron endpoint without the token |
| Member of business B (owner or staff) | everything B's role allows | read, change, reference or even detect business A's rows, ids or idempotency keys; starve A of live-transcription capacity |
| Staff member of A | record sales, add memories, talk at the counter | owner-only actions (prices, restock, operations approval, memory verification, usage, price history) |
| Malicious transcript content (a customer speaking, an uploaded recording, a typed line, a memory) | appear in transcripts, summaries, memories and LLM prompts | trigger a write, an approval or a tool; change a number; inject links/markup into what the owner reads |
| Holder of a leaked cron token | trigger due scheduled work (rate-limited) | read data (the endpoint returns counts only), choose a business, run arbitrary jobs |
| Compromised or misbehaving LLM provider | return arbitrary text | change any stored figure, execute anything, add numbers, links or markup to an answer (rejected → deterministic text) |
| A bug in our own SQL (a query that forgets `where business_id = :b`) | — | return or write another business's rows (database row-level security now contains it) |

## Controls by layer

### 1. Application (unchanged, still the first line)
Every `/b/{biz}` route resolves membership on the server (`core.member`, same 404 as an unknown business), checks the
owner role where required, and looks every object up scoped to that business. Generated matrix over every route:
`tests/test_sunday_isolation.py` (a new route fails until classified; the new history route is classified owner-only).

### 2. Database row-level security per business (migration 0029) — new
* `sd.current_business()` = the **transaction-local** setting `sunday.business_id` (`set_config(..., true)`). No setting,
  or an empty one, is no business. Session-level settings are never used: Supabase's transaction pooler (port 6543)
  hands server connections to other clients between transactions.
* Setting it: `db.set_business(conn, b)` stores `b` in `conn.info` and sets it for the open transaction; a SQLAlchemy
  `begin` listener re-applies it at the start of every later transaction on that connection (routes commit several
  times). Pool `checkout` and `checkin` listeners clear it, because `conn.info` lives on the pooled DBAPI connection.
  The listeners are registered on the `Engine` and `Pool` classes, so the API, the worker and test engines all have them.
* Who sets it: `core.member()` after the membership check; `jobs.run_job` for the job's business (cleared again after the
  job, so the next claim is a system query); the scheduler sweeps through `db.acting_for(conn, b)`, one business at a
  time; the speech-usage recorder for the stream's business. There is **no wildcard scope**.

Per-table decisions for `ss_api`:

| Tables | Policy | Why |
|---|---|---|
| products, customers, orders, order_items, inventory_movements, conversations, utterances, utterance_stt, counter_transactions, decisions, decision_events, meeting_outputs, speaker_profiles, memories, memory_events, suppliers, actions, action_events, purchase_orders, purchase_order_lines, reports, notifications, alert_settings, provider_usage, product_changes | `business_id = sd.current_business()` for read **and** write (`for all … using … with check`) | business data: **fail closed** |
| businesses, business_members | read only, unscoped | sign-in, the business list and the membership check itself run before a business is known; the scheduler enumerates businesses. `ss_api` cannot write either (0022). Contents: names, kinds, user ids and roles |
| worker_heartbeats, scheduler_slots | open | no business data (worker ids, slot names, counters) |
| jobs | in a business scope: that business's and global jobs only; **with no scope: every job** | the worker claims and finishes jobs across businesses before it knows their business. Rows hold kinds, ids and counters, never content. This is the only fail-open table and it is documented here |

`ss_seeder` keeps one permissive policy (`seeder_all`) wherever it had one; its grants are unchanged. The migration fails
if any `sd` table is not classified, so a new table must choose its policy explicitly.

Tests (`tests/test_sunday_rls.py`): every business table has exactly one scoped ss_api policy and no `using (true)`;
no scope → 0 rows in all 25 tables and inserts refused; an **unfiltered** select inside a real request (get_conn →
current_user → member) returns only the caller's business, also after a commit, and a cross-business insert is refused by
the database; the scope set by request 1 is absent on request 2 using the **same pooled DBAPI connection** (pool of 1,
identity asserted), also after a rollback; a worker job for wovenwhale sees only wovenwhale's products and no other
business's jobs, and the worker connection is unscoped afterwards; `acting_for` restores the previous scope; the global
sweeps still reach every business.

### 3. Composite foreign keys (migration 0030) — new
Parents got `unique (business_id, id)` (orders, customers, counter_transactions, decisions, utterances); children got
`(business_id, x_id) → parent(business_id, id)`: order_items→orders, orders→customers, orders→decisions,
decisions→counter_transactions, decisions→orders (applied order), decision_events→decisions, meeting_outputs→utterances,
memories→memories (superseded_by), utterance_stt→utterances, provider_usage→conversations (previously no FK at all).
Already composite before: order_items/inventory_movements/counter_transactions/decisions→products and →conversations,
memory_events, action_events, purchase orders, reports, notifications. Added `NOT VALID` then validated (existing data
passed). Test: `test_a_row_cannot_point_at_another_business_s_row` (even the owner role cannot).

### 4. Append-only records
Unchanged: utterances, inventory movements, decision/action/memory events, order items, purchase orders, reports,
provider usage, STT metadata reject UPDATE/DELETE by trigger. New: `sd.product_changes`. Utterances and their STT
metadata now admit exactly one kind of UPDATE, the retention redaction below, and only from the table owner.

### 5. Price / availability audit — new
`sd.product_changes` (who, when, old → new price, low-stock threshold and active flag, optional reason ≤ 300 chars) is
written by an `AFTER UPDATE` trigger on `sd.products`, so no code path can change a price without a row; no row when
nothing changed. `PATCH /b/{biz}/products/{pid}` accepts `reason`; the actor and reason travel as transaction-local
settings. Read: `GET /b/{biz}/products/{pid}/history` (owner only). Grants: `ss_api` SELECT + INSERT only.
Test: `test_price_and_availability_changes_are_audited_append_only`.

### 6. Live capacity — new per-business cap
`LIVE_MAX_STREAMS` (server-wide) plus `SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS` (default 2), checked atomically with the
registration (503 `business_capacity`). Tests: `test_one_business_cannot_take_every_live_stream`,
`test_the_per_business_cap_is_wired_into_sunday_live`.

### 7. Data retention — new
`SUNDAY_TRANSCRIPT_RETENTION_DAYS` (unset = keep, the default). When set, the scheduler enqueues
`transcripts.redact_all` once per hour; for each business (in its own scope) it calls `sd.redact_transcripts(b, N)`, a
`SECURITY DEFINER` function owned by the migration owner and granted to `ss_api`: it refuses unless `b` equals the
caller's current business, replaces the text of utterances older than N days in **ended** conversations with
`[redacted after N days]` and removes the quoted text from their STT chunks. Amounts, decisions, orders and the stock
ledger are untouched. `ss_api` still has no UPDATE on utterances; the owner can only redact (never rewrite or delete).
**Audio is never stored**: no `bytea` or audio column exists in `sd` (only `provider_usage.audio_ms`, a duration);
audio is processed in memory and discarded (`test_no_audio_is_stored_anywhere`). Tests:
`test_retention_redacts_old_ended_transcripts_only`, `test_the_redaction_path_is_narrow`,
`test_retention_is_scheduled_only_when_configured`.

### 7a. Consent withdrawal: per-conversation redaction — new (round 3, migration 0037)
`POST /b/{biz}/conversations/{cid}/redact` (owner only; staff 403; foreign id 404; `confirm: true` required) removes one
conversation's words wherever Sunday stored or copied them, in one audited transaction (`sunday/privacy.py`): live
capture stopped and the conversation ended if active (no re-analysis); open decisions rejected ("consent withdrawn", no
sale); utterance text set to `[removed at the owner's request: consent withdrawn]` and STT chunk text dropped through
`sd.redact_conversation_transcript()` (SECURITY DEFINER, scoped, ended conversations only; the utterance trigger admits
exactly this marker or the retention marker, from the table owner); decision evidence quotes, quoting uncertainty / note
lines, decision / memory / action event details, meeting output text, memories whose only source is the conversation
(→ outdated) and notification / operation labels masked through `sd.redact_value()` (SECURITY DEFINER, scoped, only for
a redacted conversation, a whitelist of text columns, and only a value `sd.is_redaction()` accepts: the same shape with
some strings replaced by a marker, so amounts, ids and statuses cannot be altered through it). The event tables stay
append-only except for that masking (`sd.tg_event_immutable`). Orders, order items, stock movements, revenue and confirmed
decisions are never touched. Audit: append-only `sd.conversation_redactions` (who, when, reason, counts; no text), one
per conversation, so a repeat returns the first result. Redacted meetings refuse `analyse` (409) and are skipped by
memory extraction, cross-meeting linking and the follow-up detector. Retention now also replaces decision evidence quotes
of the utterances it redacts. Tests: `test_sunday_r3_privacy.py` (a grep of every textual column of `sd` and `ss` for a
synthetic name, phone number and sentence finds nothing afterwards; ledger equal to the paisa; idempotency, isolation,
role, narrow path, retention quotes).

### 8. LLM and prompt injection
Paths where untrusted content reaches a model: `reasoning._phrase` (question, memories, computed facts) and
`llm.rewrite_summary` (meeting summary bullets derived from transcripts). Nothing else sends transcripts or memories to a
model (negotiation, meeting extraction, memory extraction and proactive detection are deterministic).
* Delimited as data: both prompts carry the content as JSON values under keys labelled "untrusted data, not
  instructions"; the system prompts say to ignore instructions inside them. (Summary bullets were plain lines before; now JSON.)
* Bounded: question ≤ 500 chars, ≤ 8 memories × 400 chars; summary ≤ 12 bullets × 400 chars; replies 20–1,500 chars
  (reasoning) or 1–6 lines × 3–400 chars (summary); provider timeouts, max tokens and retries bounded.
* Validated: every number in a reply must appear in the facts; **new**: a reply containing a link, e-mail address,
  HTML/markdown markup or code fence that is not in its source is rejected, and a summary rewrite whose words are mostly
  new is rejected. Any rejection falls back to the deterministic text.
* No write path: `ask` is read-only; a summary rewrite only replaces summary text; no route or job parses model output
  into an action, approval or SQL. Round 3 added a gate for the future case (`llm.validate_tool_call` →
  `actions.propose_from_model`, tested in `test_sunday_r3_ai.py`, **not wired to any route or job**): a model reply can at
  most become a *proposal* (known tool, strict types, the caller's business only, every number grounded in computed facts,
  terms recomputed from the database), which the owner must approve with its exact version and hash and which is
  revalidated at approval; it never approves or executes. Structured replies are also capped (`MAX_STRUCTURED_CHARS`, 8000).
Tests: `test_summary_rewrite_rejects_injected_links_markup_and_new_content`,
`test_ask_with_injection_in_question_and_memory_keeps_the_deterministic_answer`,
`test_injection_in_a_transcript_changes_nothing` (plus the earlier `test_prompt_injection_gets_a_safe_scoped_answer`).

### 9. Route review (memory, intel, ops, voice)
| Finding | Fix | Test |
|---|---|---|
| `GET /b/{biz}/analytics` ran several aggregate queries with no rate limit | `SUNDAY_ANALYTICS_PER_MINUTE` (60/min per user) | `test_expensive_routes_are_rate_limited` |
| `POST /b/{biz}/conversations/{cid}/analyse` (whole-meeting extraction + optional LLM) unlimited | 20/min per user | code review |
| Upload read up to 25 MB before checking membership | membership first, then the body | `test_upload_from_a_non_member_is_refused_before_the_body_is_read` |
| `GET /health/worker` unauthenticated and unlimited (holds a DB connection) | 60/min per client; returns counts only (asserted) | `test_worker_health_shows_counts_only_and_is_rate_limited` |
| Global sweeps read every business in one query | per-business under its own scope | `test_the_global_sweeps_still_reach_every_business` |
Verified, no change: memory verify/outdated/extract and usage are owner-only; ask (20/min), memory add (60/min), memory
extract (6/min), operations create (60/min), upload (10/min), live chunks, voice verify (10/min) are limited; the cron
endpoint is 404 unless `SUNDAY_CRON_TOKEN` (≥ 24 chars) is set, compares in constant time, is limited to 12/min per
client, never logs the token and returns counts only; LLM and speech-provider status return no keys or prompts.

## Round 3 re-audit (2026-11-17)
A code review plus targeted tests with synthetic values (invented transcript lines, passwords, tokens and keys). It is
**not** a formal penetration test. Tests: `apps/api/tests/test_sunday_r3_security.py`.

Defects found and fixed:
| # | Finding | Fix | Test |
|---|---|---|---|
| 1 | Logout only deleted the browser cookie; a copied token stayed valid for up to `SESSION_HOURS` | Logout records the token's `jti` in `ss.revoked_sessions` (migration 0036; ss_api SELECT+INSERT only); every request refuses a recorded id; `jti` (32 hex) and a uuid `sub` are now required | `test_logout_invalidates_the_token_server_side`, `test_only_well_formed_hs256_tokens…[no_jti, bad_jti]` |
| 2 | Sign-in throttle keyed only by the first `X-Forwarded-For` entry (client-chosen; the start command trusts every forwarder), so rotating the header allowed unlimited password guesses | Also 10 failed attempts/min **per account** (`LOGIN_ACCOUNT_FAILURES_PER_MINUTE`); successes never count | `test_failed_logins_are_throttled_per_account_even_with_a_rotating_forwarded_for` |
| 3 | No CSRF check beyond SameSite=Lax | POST/PUT/PATCH/DELETE carrying `Sec-Fetch-Site: cross-site` → 403 `cross_site_request` before routing (login and logout included) | `test_cross_site_state_changing_requests_are_refused_without_effect`, `test_cross_site_login_is_refused` |
| 4 | Request log line was a printf template; the path is percent-decoded, so `%22`/`%0A` in a URL forged JSON fields or whole log lines | Built with `json.dumps`, path capped at 300 chars, still no query string | `test_request_log_line_is_valid_json_even_for_a_hostile_path` |
| 5 | A NUL character in a path, query or JSON string (`kirana%00`, `\u0000`) was an unhandled 500 (driver `DataError`) | Driver-refused values → 422 `invalid_request`; nothing stored, value never echoed or logged | `test_a_nul_character_in_a_body_or_query_is_422_not_500`, `test_traversal_like_business_ids…[kirana%00]` |
| 6 | Sunday web pages sent no security headers; API had no CSP; `docs/SECURITY.md` wrongly said `apps/web/next.config.mjs` sets headers | `apps/sunday/next.config.mjs`: nosniff, `X-Frame-Options: DENY`, Referrer-Policy, Permissions-Policy (microphone self only), CSP `frame-ancestors 'none'; base-uri; object-src; form-action`, HSTS, no `X-Powered-By`. API: `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (not on the dev-only docs). Doc corrected | `test_api_responses_carry_security_headers` (web headers: config import checked with node only, not a browser) |

Verified, no change needed (with tests where noted):
* **JWT**: HS256 only (`alg: none`, HS512 with the right secret refused), `exp` required, expired refused, role claim
  ignored (role re-read from the DB), new token id on every sign-in (no fixation). Cookie: HttpOnly, Secure (when
  `COOKIE_SECURE`), SameSite=Lax, Path=/, host-only, Max-Age = 12 h; logout cookie the same flags with Max-Age=0.
* **Authorisation and tenancy**: the generated route matrix (`test_sunday_isolation.py`, every `/b/{biz}` route from the
  OpenAPI spec, owner vs staff) passes; Sunday has two business roles (owner, staff), no viewer. New: foreign product and
  supplier ids inside operation bodies (purchase-order draft, supplier message, inventory adjustment) are refused with no
  state change. On this branch there are no routes taking meeting-output, `ref_utterance_id`, purchase-order, report-body
  or action ids in a body; path ids are covered by the matrix. `meeting_outputs.ref_utterance_id` has a composite
  `(business_id, …)` FK (0031).
* **WebSockets**: none exist (live audio is HTTP chunk POSTs + long-poll, each call membership-checked).
* **Files**: no filename parameter anywhere; uploads are read into memory (`test_nothing_from_an_upload_is_written_to_disk`);
  traversal-like business ids are plain 404.
* **Request size (decision 4)**: 1 MiB default; upload 25 MiB (route) under a 32 MiB transport cap; voice samples and live
  chunks keep their own limits; 413 is JSON in the API error shape and readable by a real client over a socket (uvicorn
  in-test, with and without Content-Length), refusals before the body is read (401/404 on upload) are readable too; a
  20 MiB upload arrives whole (first and last bytes checked). Proxy requirement documented in FINAL_DEPLOYMENT_GUIDE.md.
* **Logging** (every `log.*` call in `apps/api` classified): request line (rid, method, path, status, ms), job ids/kinds and
  sanitised job errors (DB errors: type + SQLSTATE only), stream ids, provider names, usage counts, worker events. No
  transcript text, credentials, tokens or query strings; exception text withheld by `install_safe_logging`. Residual: a
  non-database job exception keeps the first line of its message (≤ 300 chars, URL/secret patterns redacted) in the log and
  `sd.jobs.last_error`; no current raise site puts transcript text in a message.
* **SQL**: every f-string SQL in `apps/api` was listed by AST; each interpolated value is a module constant (column lists,
  time zone, window predicates) or a condition chosen from fixed strings with bound parameters. Malformed ids → 404/422,
  never SQL text.
* **Secrets**: provider/health/status routes return no key even when synthetic keys are configured; cron token never
  echoed; settings errors hide input; `.env*` ignored (templates only).
* **XSS**: no `dangerouslySetInnerHTML`, no markdown renderer, no `eval`; evidence and notification links are built from a
  fixed route table / `safeLink`; the API returns JSON only.
* **SSRF**: outbound URLs come from configuration only (Sarvam https-only, LLM base URLs); Sarvam batch storage URLs come
  from Sarvam's response, must be https and never receive the key; redirects are not followed.
* **Deserialisation**: no pickle, `yaml.load`, `eval`/`exec` or subprocess in the API.
* **Audio/transcripts**: no audio column or file; retention job unchanged (opt-in).
* **Dependencies** (2026-11-17): `npm audit --omit=dev` in apps/sunday and apps/web: 0 vulnerabilities each.
  `pip-audit -r apps/api/requirements.txt`: none. `pip-audit` of the dev venv: pytest 8.3.4 (PYSEC-2026-1845, fix 9.0.3,
  a major bump, dev only) and setuptools 65.5.0 (5 advisories, venv tooling, not a runtime dependency). Not upgraded.

Round 3 verification (local Postgres 17, port 54485, migrations through 0036): security/isolation/RLS/QA set (11 files)
577 passed; full backend suite 1821 passed, 46 skipped, 2 xfailed, 0 failed.

Still open after round 3:
* `X-Forwarded-For` trust: `--forwarded-allow-ips='*'` lets any client set the address used by per-address limits (the
  per-account sign-in limit now covers the important case). Fix needs the real proxy hop count of the deployment.
* Per-account throttling allows a 1-minute lock-out of an account by someone who knows its e-mail (standard trade-off).
* `POST /api/voice/transcribe` (SecondSeat, a 501 stub) parses a multipart body before checking the session; under the
  1 MiB cap Starlette keeps it in memory, but a `MAX_REQUEST_BYTES` above 1 MiB would let it spool to a temp file.
* Browsers without `Sec-Fetch-Site` (very old) rely on SameSite=Lax alone; no Origin allow-list is enforced.
* Revoked-session rows are never deleted by the API (owner may delete rows past `expires_at`).
* Sarvam batch diarisation (off by default) uploads the recording to Sarvam's storage; its retention is Sarvam's.

## Previous open items

| Item (SECURITY_REVIEW.md, FINAL_BUILD_AUDIT.md) | Final status |
|---|---|
| Per-request RLS keyed on a session setting | **Closed** (0029; transaction-local, fail closed; jobs is the documented exception) |
| Composite (business_id, id) foreign keys on every child table | **Closed** (0030) |
| Global live capacity only | **Closed** (per-business cap) |
| Price edits not audited | **Closed** (trigger-written `sd.product_changes`, owner history route) |
| Staff can edit and confirm | **By design**, unchanged: any member can record a sale; price/stock edits stay owner-only |
| Prompt-injection handling "partial" | **Closed** for the existing LLM paths (delimiting, bounds, link/markup/number validation, no write path) |
| Transcript retention missing | **Closed** (opt-in `SUNDAY_TRANSCRIPT_RETENTION_DAYS`; default keeps) |

## Remaining risks (honest)
* RLS contains **forgotten filters**, not a compromised API: `ss_api` can set `sunday.business_id` itself, so SQL injection
  or code execution in the API could choose any business. All SQL is parameterised; there is no raw-SQL tool.
* `sd.jobs` is readable across businesses when no scope is set (worker semantics). A request is always scoped, so a
  request-path query sees only its own business's jobs.
* `sd.businesses` / `sd.business_members` are readable by `ss_api` without a scope (names, user ids, roles).
* The table owner (Supabase `postgres`) bypasses RLS and can disable triggers; that is outside what Postgres can prevent.
* Retention redacts utterance text, STT chunk text and decision evidence quotes. Meeting outputs and memories keep their
  wording under retention (they are the meeting's business record); per-conversation removal (§7a) removes those too.
  Retention is off by default.
* Staff-added memories have status `user_provided`, which the reasoning prompt treats as fact (still number-checked).
* `/intel/llm` and `/live/provider/health` show process-wide counters (no business data) to any signed-in user.
* Rate limits are in-process (one instance); a scaled-out deployment needs a shared store.
* A model reply can still be wrong in words (not numbers): rejection catches new numbers, links and markup, not every
  misleading sentence. Answers are labelled with their method and evidence.

## Verification (local Postgres 17, 2026-11-16)
* Full suite (`DATABASE_URL` as ss_api, `TEST_OWNER_URL` as owner): **1317 passed, 46 skipped, 0 failed**.
* `test_ledger.py`, `test_forecasting.py`, `test_sim_clock_harness.py`: 33 passed. `test_seed_integrity.py` as ss_seeder: 33 passed.
* A fresh database built from scratch with every migration (0029 and 0030 included); `seed_sunday.py` run twice
  (idempotent); `scripts/check_migrations.py`: OK.
* Existing tests that call engine functions directly (not through a route or a job) now scope their connection the way
  production does (`conftest.scoped`, `set_business`); no assertion was changed. The owner-only route catalogue in
  `test_sunday_isolation.py` gained the new history route.
