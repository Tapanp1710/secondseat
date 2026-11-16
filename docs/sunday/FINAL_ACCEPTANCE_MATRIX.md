# Sunday: final acceptance matrix

Date 2026-11-16, updated after the final engineering hardening round. Every feature is classified with exactly one of:

- **COMPLETE AND VERIFIED**: implemented and verified with real external evidence (a live provider, real users or real recordings).
- **COMPLETE LOCALLY**: implemented and passing automated tests on an isolated local stack.
- **PARTIALLY COMPLETE**: works, but with a measured gap.
- **BLOCKED BY EXTERNAL DEPENDENCY**: implemented, but cannot be verified without an account, key or consent.
- **NOT IMPLEMENTED**.

The "Evidence" column says what kind: **U** unit or integration test (real local Postgres), **S** synthetic fixture
(hand-written transcripts or synthesised speech), **X** blind synthetic set (written by a separate author without reading
the code; still synthetic), **B** browser test (Playwright, production build). **No feature has
real-world evidence**, so no feature is COMPLETE AND VERIFIED.

Test names are in FINAL_TEST_REPORT.md, FINAL_KIRANA_VALIDATION.md and FINAL_WOVENWHALE_VALIDATION.md.

## Platform

| Feature | Status | Evidence |
|---|---|---|
| Login, session cookie (HttpOnly, SameSite=Lax, Secure in production), logout, 401 → login | COMPLETE LOCALLY | U, B |
| Business selection and switching (no data carried over) | COMPLETE LOCALLY | B |
| Tenant isolation: every `{biz}` route and foreign ids in paths and bodies | COMPLETE LOCALLY | U (isolation matrix), B |
| Row-level security (API role sees nothing without a business) | COMPLETE LOCALLY | U |
| Input size limits per field (utterance, question, memory, upload) | COMPLETE LOCALLY | U |
| Global request-body size cap (1 MiB default; larger only for upload, voice-sample and import routes; refused before the body is read) | COMPLETE LOCALLY | U (Content-Length, chunked, real uvicorn) |
| Rate limits (login, ask, analyse, live chunks) | COMPLETE LOCALLY | U |
| Secrets never in API responses, settings errors, job errors or worker logs | COMPLETE LOCALLY | U |
| Unexpected server errors never log transcripts, request bodies, SQL parameters, credentials or tokens | COMPLETE LOCALLY | U (route errors, SQLAlchemy and driver errors, worker logs) |
| Access log never prints query strings (search terms can be transcript words) | COMPLETE LOCALLY | U, real-server log scan |
| 413 for an oversized body reaches real HTTP clients (no connection reset) | COMPLETE LOCALLY | U (real uvicorn, httpx and curl) |
| Request ids cannot forge log fields | COMPLETE LOCALLY | U |
| 28 migrations apply on an empty Postgres 17 | COMPLETE LOCALLY | U |
| Hosted deployment | BLOCKED BY EXTERNAL DEPENDENCY | not in this mission's scope (DEPLOYMENT_APPROVAL_CHECKLIST.md) |

## Kirana (counter)

| Feature | Status | Evidence |
|---|---|---|
| Microphone permission, capture, chunk upload | COMPLETE LOCALLY | B (faster-whisper, synthesised speech) |
| Chunk and upload validation | COMPLETE LOCALLY | U |
| Silence / voice activity handling | COMPLETE LOCALLY | U |
| Transcription with local faster-whisper | COMPLETE LOCALLY | B, S |
| Transcription with Sarvam | BLOCKED BY EXTERNAL DEPENDENCY | U with mock only; no key |
| Speaker roles; unknown speakers never guessed | COMPLETE LOCALLY | U, S |
| Enrolled shopkeeper voice identification | COMPLETE LOCALLY | S (synthetic voices) |
| Product, quantity, price, counteroffer, negotiated price (Telugu, Hindi, English, code-mixed) | COMPLETE LOCALLY | S: 90/90; X: 15/15 (was 6/15); unsupported phrasings in FINAL_PRODUCT_STATUS.md §4 |
| Later-turn bundle price; distributive quantities ("aadha aadha kilo aloo aur pyaaz"); price revision after agreement (same transaction reopened, decision refreshed, old terms refused) | COMPLETE LOCALLY | U, S, X |
| Telugu distributive forms beyond చొప్పున | PARTIALLY COMPLETE | not covered; no native review |
| Conversation states, pending decision only after agreement, with evidence and timestamps | COMPLETE LOCALLY | U, S |
| Quoted but unagreed price at conversation end | COMPLETE LOCALLY (as documented) | proposes a decision marked "not agreed"; product decision open |
| Confirm, reject, edit, clarify, defer | COMPLETE LOCALLY | U, B |
| Confirm binds the shown terms; stale versions refused | COMPLETE LOCALLY | U, B |
| Exactly-once confirmation under concurrency | COMPLETE LOCALLY | U (threads, connections; 8 concurrent HTTP confirms) |
| Sale → order, stock movement, revenue, history reconcile | COMPLETE LOCALLY | U, B |
| Manual orders, restock (idempotent), product edits with validation | COMPLETE LOCALLY | U, B |
| Real shop accuracy | BLOCKED BY EXTERNAL DEPENDENCY | needs consenting shop and participants |

## WovenWhale (meetings)

| Feature | Status | Evidence |
|---|---|---|
| Upload, live chunks, typed lines | COMPLETE LOCALLY | U, B |
| Audio validation; failed transcription creates nothing | COMPLETE LOCALLY | U |
| Transcription with local faster-whisper | COMPLETE LOCALLY | U (synthesised speech) |
| Sarvam transcription and diarisation | BLOCKED BY EXTERNAL DEPENDENCY | U with mock only |
| Speaker attribution without invention; timestamps | COMPLETE LOCALLY | U |
| Summary | COMPLETE LOCALLY | U, S |
| Decisions (vs proposals, hedges, ratifications, settling phrases, withdrawals) | PARTIALLY COMPLETE | S held-out P 1.0 / R 0.875 (was 0.625); X P 0.600 / R 0.300 (was 0.333 / 0.100) |
| Proposals and withdrawn decisions stored and shown apart, never decisions, memories or answers | COMPLETE LOCALLY | U (migration 0031), B |
| Ratified decisions show the agreeing line; reported speech, injected commands and casual remarks are never decisions or tasks | COMPLETE LOCALLY | U, B |
| Action items incl. bare imperatives and Hindi/Telugu commitments | COMPLETE LOCALLY | S held-out P 1.0 / R 0.857; X P 1.0 / R 0.931 (was 0.724) |
| Owners and deadlines only when stated (0 invented on every dev, held-out and blind set) | COMPLETE LOCALLY | S, X |
| Open questions vs commitments | COMPLETE LOCALLY | S |
| Source evidence on every output | COMPLETE LOCALLY | U, B |
| Meeting history search by keyword, person, date | COMPLETE LOCALLY | U |
| Reversed decisions retired from memory | COMPLETE LOCALLY | U |
| Real meeting accuracy | BLOCKED BY EXTERNAL DEPENDENCY | needs consenting participants |

## Ask Sunday (reasoning and memory)

| Feature | Status | Evidence |
|---|---|---|
| The nine owner questions, both businesses, figures equal to independent SQL | COMPLETE LOCALLY | U, S |
| Explicit IST time windows in every answer | COMPLETE LOCALLY | U |
| Other periods (e.g. "March 2019") answered "no answer for that period", not this week's figures | COMPLETE LOCALLY | U |
| Source attribution to rows of the same business | COMPLETE LOCALLY | U |
| Hindi and Telugu questions (Devanagari, Telugu script, romanised, code-mixed) | PARTIALLY COMPLETE | X: 87/100 (was 45/100); U: 164 own questions; curated vocabulary, no translation |
| Memory status, expiry, conflicting memories surfaced | COMPLETE LOCALLY | U |
| Prompt-injection resistance; LLM cannot mutate records | COMPLETE LOCALLY | U (read-only transaction, mocked LLM) |
| LLM grounding: invented numbers, counts, record ids, names, action claims rejected | COMPLETE LOCALLY | U |
| LLM wording with a real provider | BLOCKED BY EXTERNAL DEPENDENCY | optional; mocked only |
| A question about another business is answered from the current business without saying so | PARTIALLY COMPLETE | no leak; the answer does not refuse explicitly |
| Insights reorder in whole units | COMPLETE LOCALLY | U |
| Insights, Ask and proactive purchase orders suggest the same reorder quantity (one shared rule) | COMPLETE LOCALLY | U (both businesses, against independent SQL) |

## Automation and reliability

| Feature | Status | Evidence |
|---|---|---|
| Worker modes (inline, external, off) | COMPLETE LOCALLY | U, separate worker process |
| Scheduler slots and cron endpoint (token, 404 when unset, idempotent per slot) | COMPLETE LOCALLY | U |
| Hosted scheduler (GitHub Actions from `main`) | BLOCKED BY EXTERNAL DEPENDENCY | owner decision (D2) |
| Retry with backoff, dead-letter, redacted errors and logs | COMPLETE LOCALLY | U |
| No job runs twice (threads and two OS processes) | COMPLETE LOCALLY | U |
| Restart recovery of stale leases | COMPLETE LOCALLY | U, separate worker process |
| Stale or resolved proposals never execute | COMPLETE LOCALLY | U |
| Operations approve, reject, cancel; double approve executes once | COMPLETE LOCALLY | U |
| Low-stock alerts (threshold, cooldown, per business) | COMPLETE LOCALLY | U, S |
| Daily reports (IST day, once per business per day) | COMPLETE LOCALLY | U, S |
| Deferred decisions resurface | COMPLETE LOCALLY | U (via the ageing alert; no "defer until" time) |
| A failed scheduled report is retried with backoff, dead-lettered after the limit, one report per business-day | COMPLETE LOCALLY | U (partial writes, races, stale leases, re-runs) |

## Interface

| Feature | Status | Evidence |
|---|---|---|
| All routes navigable for both businesses; no dead controls found | COMPLETE LOCALLY | B |
| Form validation with reasons (decision edit, alert settings, inventory, store, meetings) | COMPLETE LOCALLY | U, B |
| Loading, empty and error states with Retry | COMPLETE LOCALLY | B |
| 375 px layout without page overflow | COMPLETE LOCALLY | B |
| Labels, focus, keyboard, aria-live | COMPLETE LOCALLY | B (automated checks; no screen-reader session) |
| Orb reflects real state only | COMPLETE LOCALLY | U (192 input combinations), B |
| Decision and meeting evidence shown with speaker and time | COMPLETE LOCALLY | U, B |
