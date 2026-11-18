# Kaira: final architecture

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Kaira is one FastAPI service, one Next.js web app and one Postgres database, plus remote AI providers. Background work
runs from a Postgres-backed queue. Nothing in the core path depends on the owner's laptop: once deployed, the web app
(Vercel), the API and worker (Render), the database (Supabase) and the scheduler (GitHub Actions cron) all run in the cloud.

```
 Browser / phone (apps/sunday, Next.js on Vercel)
   │  orb, sign-in, business selection, mic permission, VAD + 300 ms pre-roll, 500 ms PCM chunks, approvals, notifications
   │  same-origin /api/* → Next.js rewrite (server side) → API_ORIGIN          (no provider key ever reaches the browser)
   ▼
  Kaira API (FastAPI, apps/api, Render web service)                         ┌──────────────────────────────────────┐
   auth (httpOnly JWT cookie) · membership → 404 · owner checks · rate limits│ AI providers (server side only)      │
   ├─ routers/sunday.py         catalogue, orders, conversations, decisions  │  Sarvam STT  (REST per segment;      │
   ├─ routers/sunday_voice.py   provider health, usage                       │   batch diarisation for uploads)     │
   ├─ routers/sunday_memory.py  business memory                              │  LLM (optional): local / OpenAI-     │
   ├─ routers/sunday_intel.py   analytics, ask (reasoning), LLM status       │   compatible / xAI / Gemini /        │
   ├─ routers/sunday_ops.py     operations, reports, POs, notifications,     │   Anthropic — rephrasing only        │
   │                            alert settings, worker health, cron endpoint └──────────────────────────────────────┘
   ├─ live/ (LiveManager, Segmenter, STT providers)  in-memory audio only, never stored
   └─ sunday/worker.py  inline job-worker thread (default) ─┐
                                                            ▼
 Postgres (Supabase; schema sd, RLS on every table, API role ss_api with column-level grants, append-only ledgers)
   businesses · members · products · suppliers · customers · orders · inventory_movements (ledger) · conversations ·
   utterances · utterance_stt · counter_transactions · decisions · decision_events · meeting_outputs · speaker_profiles ·
   memories · memory_events · jobs · worker_heartbeats · scheduler_slots · actions · action_events · purchase_orders ·
   reports · notifications · alert_settings · provider_usage
   ▲
 GitHub Actions cron (every 30 min) → POST /api/sunday/internal/scheduled (token) — wakes a sleeping free instance,
   enqueues due scheduled jobs (deduplicated) and runs a bounded batch.
 Optional paid: separate `python -m secondseat.sunday.worker` service (SUNDAY_WORKER_MODE=external on the API).
```

## Layers and their rules

| Layer | Responsibility | Hard rules |
|---|---|---|
| Device (web) | UI, mic, VAD, chunking, approvals, notifications | Shows only real state (orb reflects in-flight requests and live audio). Holds no secrets. |
| API: business rules | Auth, membership, validation, deterministic money/stock arithmetic, idempotency, audit | Every `/b/{biz}` route resolves membership on the server; a foreign id is a 404. Money in integer paise, quantity in integer milli-units. |
| Intelligence | STT, speaker roles, negotiation extraction, memory, analytics, reasoning, proactive detection, action planning | Deterministic first. LLMs (optional) only rephrase facts computed in SQL; replies with numbers not in the facts are rejected. No LLM has a write path. Transcripts are untrusted data. |
| Execution | Confirm sale, inventory adjustment, PO draft, report, reminder | Only after an explicit human approval bound to the exact displayed terms (version + payload hash), except the read-only scheduled daily report (recorded with actor `policy`). Idempotency key per business; verify step re-reads the effect. |
| Background | Jobs: memory extraction, proactive scans, reports, expiry; scheduler | Postgres queue with `FOR UPDATE SKIP LOCKED`, retries with backoff, dead letter, stuck-lock recovery, dedupe keys so restarts or several instances never double-schedule. A job carries its business id and only reads that business. |

## The two businesses on one architecture
- **Kirana**: counter conversation → live audio → STT → speaker role (enrolled shopkeeper voice) → utterance →
  `negotiation.analyse()` (English, Hindi, Telugu, code-mixed) → counter transaction state → pending decision → human
  confirm → order + ledger movement (atomic, idempotent) → event hook → memory extraction + proactive scan.
- **WovenWhale**: meeting conversation (live capture or uploaded recording; optional Sarvam batch diarisation as
  "Speaker 1/2…") → rule-based meeting extraction (summary, decisions, action items, owners only with evidence, deadlines
  relative to the meeting date, open questions) → meeting outputs → memory → cross-meeting links, ask/memory search.

## Decision lifecycle (Kirana)
`OBSERVE` utterances → `UNDERSTAND` negotiation state (AGREED is not completion) → `RECOMMEND` pending decision with
uncertainty → `APPROVE` confirm with expected version/terms → `EXECUTE` order + conditional stock decrement in one
transaction (lock order: negotiation row → decision → product) → `VERIFY` (constraints, ledger) → `RECORD`
decision_events (append-only) and memory.

## Action lifecycle (operations engine)
Detectors (SQL, evidence attached) or a user request → `sd.actions` proposal with exact payload and hash → owner approve
(expected_version + payload hash + idempotency key) → deterministic executor per kind → verify by re-reading the effect →
`action_events`. Drafts (purchase orders, supplier messages) are stored and labelled; Kaira never sends anything.

## Memory
`sd.memories` with status (verified, user_provided, inferred, hypothesis, outdated), confidence, provenance
(source_type/id/label), expiry, dedupe key and an append-only event log. Retrieval is Postgres full-text (`simple`
configuration: works for English, Hindi and Telugu tokens) plus trigram on subjects, ranked by relevance, recency,
confidence and status. Embeddings were evaluated and not added: pgvector is not available on the local database, the data
volume per business is small, and full-text + trigram meets the retrieval needs without new infrastructure.

## Tenant isolation, in depth
1. Application: membership on every route, every query filtered by the business id from `member()`, foreign ids 404.
   Verified by a matrix test that auto-classifies every `/b/{biz}` route (a new route fails until classified).
2. Database: RLS enabled on every table, `ss_api` has no DELETE anywhere and column-level UPDATE only; append-only
   tables reject UPDATE/DELETE by trigger. See FINAL_SECURITY_REVIEW.md for the database-level business scoping.
3. Background: jobs carry one business id; handlers query only that business.

## Why these choices
| Choice | Reason |
|---|---|
| Postgres queue instead of Redis/Celery | The free tier has no Redis; job volume is small; transactional enqueue with the business event (same commit) gives exactly-once enqueue without a second system. |
| Inline worker + cron wake-ups | A free Render web service sleeps; a paid worker is optional. The cron makes scheduled work happen while nobody uses the app. |
| Segment-based Sarvam REST, not streaming | Our own segmenter provides speaker-verification spans and idempotency keys; Sarvam's streaming payloads are not fully documented; see SARVAM.md. Latency ≈ 0.7 s silence + ≤ 0.5 s buffering + one HTTPS round trip. |
| No object storage | Audio is processed in memory and never stored (privacy by design). Nothing else needs blobs. |
| No email/SMS | In-app notifications only; sending messages on the owner's behalf needs explicit design and consent (drafts only). |
| Deterministic extraction, optional LLM | Correctness of money and stock must not depend on a model. |
