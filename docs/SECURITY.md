# Security

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

## Controls implemented
| Area | Control | Where |
|---|---|---|
| Authentication | bcrypt (12 rounds) password hashes; HS256-signed session JWT (12 h; `exp`, `sub`, `jti` required; only HS256 accepted) in an `httpOnly`, `Secure`, `SameSite=Lax` cookie; role re-read from the DB on every request; logout revokes the token server-side (`ss.revoked_sessions`, migration 0036) | `apps/api/secondseat/auth.py` |
| Authorisation | Role ranks viewer < analyst < manager < executive enforced per route (`require_role`) and per assistant tool (`min_role`) | `routers/api.py`, `assistant/tools.py` |
| Rate limiting | Login 10/min/IP **and** 10 failed attempts/min per account (the IP key comes from `X-Forwarded-For` and can be spoofed; the account key cannot), chat 60/min/user, reviews 20/min, scenarios 30/min | `auth.py`, `routers/api.py` |
| Input validation | Pydantic models with bounds on every body/query; structured 422 errors | `routers/api.py` |
| Transport/session | Same-origin `/api` rewrite on Vercel; CORS limited to `ALLOWED_ORIGINS`, methods GET/POST; API security headers (`nosniff`, `DENY` framing, `no-store`, `Content-Security-Policy: default-src 'none'`); state-changing requests a browser marks `Sec-Fetch-Site: cross-site` are refused (403 `cross_site_request`, CSRF defence behind SameSite=Lax); request-body cap 1 MiB (audio routes their own, larger caps; JSON 413) | `main.py`, `request_safety.py`, `apps/sunday/next.config.mjs` (page headers). `apps/web/next.config.mjs` sets **no** page headers (corrected 2026-11-17: an earlier version of this table said it did) |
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
- Logout revokes the presented token; there is no "sign out everywhere" and a password change does not revoke other
  sessions (no password-change route exists). Tokens expire after `SESSION_HOURS`.
- The database owner (Supabase `postgres`) can disable triggers. That cannot be prevented inside Postgres, but any
  edit is detected by `ss.verify_ledger()` (hash mismatch / broken link), which the UI exposes as "Verify now".
- The rate limiter is in-process (fine for one Render instance; use a shared store if scaled out).
- Demo accounts share one password (stored only as bcrypt hashes) because this is a public demo.
- Voice uses the browser's Web Speech API in this deployment; on Chrome that sends audio to the browser vendor's
  speech service. No server STT/TTS keys are configured.

## Additions (v1.2)
| Area | Control |
|---|---|
| Tenancy model | **Single tenant per deployment**: one database (or `ss` schema) per organisation. No route accepts an organisation/tenant id, so a client cannot select another tenant; tested in `test_single_tenant_boundary_ignores_client_supplied_org`. Multi-tenant hosting would require an `org_id` column on every table plus RLS keyed on the session — documented as a limitation, not implemented. |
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

## Live meeting audio (migration 0020, branch `feat/live-meeting-intelligence`)
| Area | Control |
|---|---|
| New tables | `meeting_audio_streams` (state and counters only, never content), `meeting_speaker_mappings` (append-only, `tg_reject_mutation`). RLS on; `anon`/`authenticated` revoked; `ss_api` SELECT + INSERT. |
| Widened `ss_api` grants | UPDATE on `meeting_audio_streams(state, stop_reason, stopped_at, last_seq, chunks_*, segments_final)` only (no identity, consent, provider or retention columns). UPDATE on `meeting_captures(owner_employee_id)`, guarded by trigger `tg_capture_owner_only_while_proposed`: the owner can change only while the capture is proposed, and only to a verified internal participant of that meeting. Tested in `test_audio_is_never_stored_and_audit_has_no_transcript_text` and `test_unknown_speakers_stay_unknown_until_the_organiser_maps_them`. |
| Consent | Enforced server-side at stream start: meeting consent, an explicit per-capture consent flag, mode not `off`, meeting active, organiser only. Refusals are audited and start nothing. |
| Fail closed | `LIVE_STT_PROVIDER` defaults to `none` (503). The development adapter is refused in production. A provider failure stops the stream and discards audio. |
| Authorisation | Every stream call checks the stream row's meeting and organiser against the caller: anyone else, another meeting's stream id, or an unknown id → 404. Permissions are re-checked when each statement is recorded (account active and linked; organiser, mode, meeting state). |
| Identity | Live statements are `Unknown speaker` unless the organiser declares a personal microphone (`device_owner_declared`, 0.80). Mappings never change a participant's identity status. No display-name matching, no voice biometrics. |
| Prompt injection | Live transcripts go through the same analyser: instruction-like text is INJECTION_IGNORED, quiet, and changes nothing. |
| Retention | Raw audio is memory-only until transcribed (no bytea columns; `audio_retention` constrained). Partials are never stored. In-memory events: ≤ 500 per stream, organiser-only, forgotten 10 min after stop. |
| Abuse bounds | Own chunk rate limit (`LIVE_CHUNKS_PER_MINUTE`, default 360/min per user), 64 KB max chunk (declared length checked, read capped: 413), octet-stream only, ≤ 16 held chunks, far-ahead chunks never buffered (reported as a gap), ≤ 6 queued transcription jobs per stream, `LIVE_MAX_STREAMS` (default 2) streams receiving audio in the last 10 s, checked atomically, one per source per meeting (a restart replaces the organiser's own stale stream), paused streams stopped after 10 min. The events long-poll holds no database connection while waiting. |
| Audit | `meeting.live_*` and `meeting.speaker_mapped` hold ids, counts and reason codes, never transcript text. |
| Tenancy | Unchanged: single tenant per database. The in-process stream registry is keyed by unguessable UUIDs and every access is checked against the database row. |

## Kaira database scoping (migrations 0029–0030, 0036–0037, docs/sunday/FINAL_SECURITY_REVIEW.md)
| Area | Control |
|---|---|
| Per-business RLS | Every `sd` business table: `ss_api` policy `business_id = sd.current_business()` (transaction-local `sunday.business_id`, set by `core.member()`, per job and per business in sweeps; no setting = no rows). `businesses`/`business_members` read-only unscoped; `worker_heartbeats`/`scheduler_slots` open; `jobs` scoped inside a business scope, all rows with none (worker). `ss_seeder` keeps permissive `seeder_all`. |
| New grants | `sd.product_changes`: `ss_api`/`ss_seeder` SELECT + INSERT only (append-only trigger; written by a trigger on `sd.products`). EXECUTE on `sd.current_business()` (`ss_api`, `ss_seeder`) and `sd.redact_transcripts(text, int)` (`ss_api`; SECURITY DEFINER, owner-owned, refuses any business but the caller's current one, only replaces old ended-conversation transcript text with a redaction marker). No other grant widened; `ss_api` still has no UPDATE/DELETE on utterances. |
| Integrity | Composite `(business_id, x_id)` foreign keys on every child table (0030). |
| Consent withdrawal (0037) | `ss_api` SELECT + INSERT on the append-only audit `sd.conversation_redactions`; EXECUTE on `sd.redact_conversation_transcript(text, uuid)` and `sd.redact_value(text, uuid, text, bigint, text, jsonb)` (SECURITY DEFINER, owner-owned, current business only, redacted conversations only, a whitelist of text columns, and only a value that is the same shape with some strings replaced by the marker) plus the helpers `sd.redaction_marker()`, `sd.is_marker(text)`, `sd.is_redaction(jsonb, jsonb)`. Still no UPDATE/DELETE on utterances or event tables for `ss_api`. Owner-only route `POST /api/sunday/b/{biz}/conversations/{cid}/redact`; details in FINAL_SECURITY_REVIEW.md §7a. |
| Sessions (0036) | `ss.revoked_sessions`: `ss_api` SELECT + INSERT only (a revocation cannot be withdrawn by the API); see Authentication above. |
| Tests | `apps/api/tests/test_sunday_rls.py` (fail closed, unfiltered query in a request, pooled-connection leak, worker scope, composite FKs, price audit, retention, per-business live cap, prompt injection, rate limits). |
