# KAIRA technical architecture

Verified against the code on branch `r10-glass-ui` (repository `E:\Kaira-R10-Hardening`). Paths are relative to the
repository root. Internal code names: the Kaira web app is `apps/sunday`, the API package is `apps/api/secondseat`, the
Kaira database schema is `sd` (the `ss` schema holds users and sessions). `apps/web` is a separate, older app and is not
part of KAIRA.

## 1. Components

| Component | Responsibility | Code |
|---|---|---|
| Web app | Next.js 15 / React 19 pages: sign-in, business select, KAIRA orb page, dashboard, counter, decisions, inventory, orders, operations, Ask, memory, meetings, store | `apps/sunday/app/`, `apps/sunday/components/` |
| Browser speech input | Web Speech API wrapper (te-IN, hi-IN, en-IN), result joining, error mapping | `apps/sunday/lib/speech.ts`, `components/VoiceLine.tsx`, `components/MicButton.tsx` |
| Orb | Canvas 2D orb driven only by a state the page computes from real facts; loudness from Web Audio while listening | `components/Orb.tsx`, `lib/orbState.ts`, `lib/orbVisual.ts`, `lib/micLevel.ts` |
| Orb dock / travel | FLIP animation between the orb page and the sidebar dock; skipped under reduced motion | `lib/orbTransit.ts`, `components/OrbDock.tsx`, `app/b/[biz]/layout.tsx` |
| API proxy | `/api/*` rewritten to the API origin (same-origin cookie) | `apps/sunday/next.config.mjs` |
| API | FastAPI app, routers under `/api/sunday/*` and `/api/meetings/*`, CSRF and security headers middleware | `apps/api/secondseat/main.py`, `routers/` |
| Conversations | Create (with consent), add utterance (idempotent), end, redact; re-analysis after each counter line | `secondseat/sunday/conversations.py` |
| Language + negotiation | Script / number / unit normalisation; deterministic negotiation state machine with evidence | `secondseat/sunday/lang.py`, `secondseat/sunday/negotiation.py` |
| Decisions | Propose, confirm, edit, clarify, defer, reject; versioned, idempotent | `secondseat/sunday/decisions.py` |
| Sales / stock core | Orders, order items, conditional stock decrement, stock ledger; membership check and RLS scope | `secondseat/sunday/core.py` |
| Ask | Pure intent classification, then deterministic tools, then optional (off) rewording | `secondseat/sunday/intent.py`, `reasoning.py`, `analytics.py`, `llm.py` |
| Operations | Propose → approve exact terms → execute → verify, append-only history | `secondseat/sunday/actions.py`, `proactive.py`, `routers/sunday_ops.py` |
| Memory | Tenant-specific memories with provenance, status, confidence | `secondseat/sunday/memory_engine.py`, `routers/sunday_memory.py` |
| Meetings | Rule-based extraction of summary, decisions, action items, open questions | `secondseat/sunday/meeting_extract.py`, `conversations.analyse_meeting` |
| Job queue / worker | Postgres queue with leases; worker thread in the API process | `secondseat/sunday/jobs.py`, `secondseat/sunday/worker.py` |
| Auth | Signed JWT session in httpOnly cookie, bcrypt passwords, server-side revocation | `secondseat/auth.py`, `database/migrations/0036_session_revocation.sql` |
| Database | PostgreSQL 17, numbered checksummed migrations, RLS | `database/migrations/`, `scripts/migrate.py` |
| Optional server STT | faster-whisper (local) or Sarvam (remote); `none` refuses live audio | `secondseat/live/stt.py`, `secondseat/sunday/live.py` |

## 2. Diagram

```mermaid
flowchart LR
  subgraph B["Browser"]
    SP["Speak (Web Speech API)<br/>te-IN / hi-IN / en-IN"] --> BOX["Editable line box<br/>(typing / OS dictation)"]
    BOX --> PAGES["Counter · Decisions · Ask · Operations · Memory · Meetings"]
  end
  PAGES -- "/api/* same origin" --> WEB["web: Next.js server<br/>rewrite to API_ORIGIN"]
  WEB --> API
  subgraph API["api: FastAPI (uvicorn :8010)"]
    CONV["conversations.py"] --> NEG["negotiation.py + lang.py<br/>(deterministic)"] --> DEC["decisions.py<br/>proposed sale"]
    DEC -- "owner confirm<br/>(version + exact terms)" --> CORE["core._sell<br/>order + stock + ledger"]
    ASK["intent.py → reasoning.py"] --> ANA["analytics.py (SQL)"]
    OPS["actions.py<br/>approve → run → verify"]
    W["worker thread<br/>jobs.py"]
  end
  API --> DB[("PostgreSQL 17<br/>schema sd, RLS per business")]
```

ASCII view of the same:

```
 Browser ── Speak / type / dictate ──► editable box ──► Add
    │ same-origin /api/*
    ▼
 web (Next.js) ── rewrite ──► api (FastAPI)
                               ├─ conversations → negotiation (rules) → decisions (proposed)
                               ├─ confirm → orders + order_items + products.stock + inventory_movements (1 txn)
                               ├─ ask → intent (pure) → analytics (SQL) → answer
                               ├─ operations → approve(version, payload hash) → run → verify
                               └─ worker thread → sd.jobs (memory extraction, scans, reports)
                                         │
                                         ▼
                               PostgreSQL 17 (sd.*, RLS by sunday.business_id)
```

## 3. Data flow: one counter sale, exactly once

1. **Consent and start.** The counter page enables *Start counter conversation* only when the consent box is ticked
   (`apps/sunday/app/b/[biz]/counter/page.tsx`). `POST /api/sunday/b/{biz}/conversations` creates the row;
   `sd.conversations.consent` is `boolean not null check (consent)` (`database/migrations/0021_sunday.sql`).
2. **Utterance.** Each line is sent with a `client_key` to `POST .../conversations/{cid}/utterances`.
   `conversations.add_utterance` locks the conversation row (serialising analysis), inserts into `sd.utterances` with
   `on conflict (conversation_id, idempotency_key) do nothing`, and treats a repeat as a duplicate (no re-analysis).
3. **Negotiation tracking.** For a new counter line, `_reanalyse` re-runs `negotiation.analyse` over every utterance in
   the conversation against the business catalogue and upserts one `sd.counter_transactions` row per deal (state,
   quantity, agreed price/total, offers, confidence, uncertainty, evidence). States set by a human (`COMPLETED`,
   `REJECTED`) are never overwritten by re-analysis.
4. **Proposed decision.** `decisions.propose` creates or revises an `sd.decisions` row (`kind = 'record_sale'`) with a
   version, terms (product, `qty_milli`, `unit_price_paise`, `total_paise`), the agreement flag (agreed / not agreed /
   revised not accepted) and evidence lines. **Nothing in stock or orders changes at this point** (the e2e test asserts
   the stock is unchanged).
5. **Owner confirmation.** `POST .../decisions/{did}/confirm` → `decisions.confirm`:
   - replays the stored result if this idempotency key was already applied;
   - locks the decision, checks it is open and at `expected_version`;
   - refuses (409 `terms_mismatch`) if any shown term differs from the stored one; requires all four exact terms
     (422 `terms_required`) when the customer did not agree; refuses a revised price the customer has not accepted;
   - locks the product row and refuses a stale decision; checks `total = qty × unit price`.
6. **Application, one transaction.** Insert `sd.orders` (idempotency key `decision:{did}`), then `core._sell`: insert
   `sd.order_items`, `update sd.products set stock_milli = stock_milli - q ... where stock_milli >= q` (else 409
   `insufficient_stock`), insert an `sd.inventory_movements` row (`reason = 'counter_sale'`, `ref = order:{oid}`). Then the
   decision is set to `confirmed` with `applied_order_id` (conditional on status and version), the counter transaction to
   `COMPLETED`, an `sd.decision_events` row is written, a memory-extraction job is queued, and the transaction commits.
   A concurrent duplicate that hits a unique constraint is rolled back and answered with the original result.
7. **Exactly once.** Database constraint `check ((status = 'confirmed') = (applied_order_id is not null))`
   (`0021_sunday.sql`) plus the idempotency keys. `apps/sunday/e2e/r10-voice-ledger.spec.ts` checks stock −4000 milli-kg,
   revenue +15200 paise, and that a replayed confirmation does not record a second sale.
8. **Read-back.** Revenue today is `revenue_today_paise` from `GET /api/sunday/b/{biz}/summary`
   (`sunday/core.py`, SQL over `sd.orders`). The orb shows *sale applied* only after this read-back (`lib/orbState.ts`).

Demo figures: 4 kg × ₹38/kg = ₹152; Potatoes 55.5 kg → 51.5 kg; revenue today +₹152 (sales revenue only).

## 4. Ask pipeline

`POST /api/sunday/b/{biz}/ask` (`routers/sunday_intel.py`) → `reasoning.ask`:

1. `intent.classify` is a pure step: it reads only the normalised question and the catalogue names, with no database
   tool and no LLM. It decides intent and scope (business / out_of_scope / ambiguous). Requests to act (send, change a
   price, book, cancel, delete, approve; English, Hindi and Telugu forms) are refused; nothing is written.
2. Only for a business-scope verdict, deterministic tools run for that intent: `analytics.py` SQL (integer paise,
   milli-units, Asia/Kolkata calendar days), decisions, meeting outputs, all scoped to the caller's business.
3. The answer is assembled from templates; every figure is a computed figure with evidence; missing data is stated.
4. Related memories are attached; unconfirmed ones are labelled unverified.
5. Optional rewording by an LLM (`llm.py`) is validated (no new numbers, no claimed actions, no contradicted direction)
   or discarded. **Off in the Docker demo** (`LLM_PROVIDER: none`, `SUNDAY_LLM_PROVIDER: none`). An optional local
   encoder layer for intent exists (`encoder.py`, packages in `requirements-intel.txt`) but is not installed in the
   Docker image (`deploy/kaira/Dockerfile.api` installs `requirements.txt` only), so the rules decide.

## 5. Operations: propose → approve exact terms → execute → verify

`secondseat/sunday/actions.py` (module docstring states the pipeline):

- **Propose.** From deterministic detectors (`proactive.py`), the scheduler, or an explicit owner request. `normalise`
  looks up every id in this business; prices, names and units come from the database. Each proposal stores exact terms,
  a `payload_hash`, a version and evidence.
- **Approve.** `POST .../operations/{aid}/approve` needs the owner role, `expected_version`, an idempotency key and the
  `expected_payload_hash` of the terms shown; `revalidate` recomputes the condition now; a mismatch or stale condition
  is a 409 and nothing changes.
- **Execute.** `run` (via the `action.execute` job) moves the action to `executing`, runs a deterministic executor per
  kind (draft purchase order, stock adjustment, report, notification, draft message), each keyed by the action id.
- **Verify.** A per-kind verifier re-reads the effect in the same transaction before commit; failure rolls back and
  marks the action `failed` with a sanitised reason; transient database errors leave it for retry.
- **Record.** Append-only `sd.action_events`. Purchase orders are stored drafts, never sent, never counted as stock.

## 6. Memory

`secondseat/sunday/memory_engine.py` (migration `0025_sunday_memory.sql`): one short fact per memory with provenance
(source type / id / label), status (verified, user_provided, inferred, hypothesis, outdated), confidence and optional
expiry. `remember()` is idempotent (sha256 dedupe key). Only a human (`verify` / `outdated` routes in
`routers/sunday_memory.py`) or a verified source (a confirmed decision, an order) writes `verified`. No deletes: stale
memories are marked outdated. Extraction runs as queued jobs after `decision_confirmed`, `conversation_ended`,
`meeting_analysed` and `order_created` events (`jobs.enqueue_after_event`).

## 7. Meetings analysis

The Meetings page (`apps/sunday/app/b/[biz]/meetings/page.tsx`) creates a conversation of kind `meeting`, adds lines
("Name: text" sets the speaker label), and calls `POST .../conversations/{cid}/analyse` →
`conversations.analyse_meeting` → `meeting_extract.analyse_meeting`, documented as "deterministic, rule-based meeting
intelligence (no LLM, no network)". Output: summary, decisions (including implicit and reversed ones), action items with
stated owners and resolved deadlines, open questions and topics, stored in `sd.meeting_outputs` with a generation
number. The optional LLM may only reword summary lines (off in Docker). Shown in the walkthrough video with the
WovenWhale demo business.

## 8. Auth and session

`secondseat/auth.py`: passwords hashed with bcrypt (12 rounds); the session is a signed JWT (PyJWT) in the httpOnly
cookie `ss_session`, reached same-origin through the Next.js rewrite (SameSite=Lax). Every request re-reads the user,
role and active flag from the database and refuses a token whose id was revoked at logout (`ss.revoked_sessions`,
migration 0036). `main.py` rejects state-changing requests marked `sec-fetch-site: cross-site` (CSRF second line) and
sets `nosniff` / referrer-policy headers; `next.config.mjs` adds frame, permissions and CSP headers. In production mode
the API refuses to start with insecure cookies (`config.py`). In the local demo `deploy/kaira/api.sh` generates a random
`JWT_SECRET` per container run if none is given.

## 9. Tenancy and row-level security

- `core.member` checks membership server-side (`sd.business_members`), then calls `set_business`, which runs
  `set_config('sunday.business_id', :b, true)`: a **transaction-local** setting, re-applied at the start of every
  transaction on that connection (`secondseat/db.py`).
- Migration `0029_sunday_business_rls.sql` defines `sd.current_business()` and RLS policies: for the API role `ss_api`,
  every business table is readable and writable only where `business_id = sd.current_business()`. No setting → no rows
  (fail closed). Membership and business lists are readable without scope; `ss_api` cannot write them.
- Jobs set the business scope per job (`jobs.run_job`); job dedupe keys are prefixed with the business id.
- The API connects as `ss_api` (`DATABASE_URL` in `docker-compose.kaira.yml`); migrations run as the database owner in
  the one-shot `setup` service.

## 10. Job queue and worker

`secondseat/sunday/jobs.py`: a Postgres-backed queue (no Redis). `enqueue` inserts into `sd.jobs` inside the caller's
transaction; `claim` uses `FOR UPDATE SKIP LOCKED` with leases; expired leases are recovered; the handler and the "done"
mark run in one transaction guarded by the lease; failures retry with exponential backoff and are dead-lettered after
`max_attempts`; periodic work is claimed once per slot (`sd.scheduler_slots`). Registered handlers include
`memory.sweep`, `proactive.scan`, `proactive.scan_all`, `report.daily`, `report.daily_all`, `actions.sweep`,
`action.execute`, `transcripts.redact_all` and the memory extraction jobs. `worker.py` runs it `inline` (a daemon thread
in the API process; the Docker demo sets `SUNDAY_WORKER_MODE: inline`), `external` (separate process) or `off`.
Worker health: `GET /api/sunday/health/worker`.

## 11. Deployment topology of the local Docker demo

`docker-compose.kaira.yml` (project name `kaira`), started with
`docker compose -f docker-compose.kaira.yml up --build`, then `http://localhost:3300`:

| Service | Image / build | Role | Network exposure |
|---|---|---|---|
| `db` | `postgres:17`, volume `kaira-db`, init shim `database/local/00_supabase_shim.sql` | Database | Compose network only |
| `setup` | `deploy/kaira/Dockerfile.api` → `kaira-api:local`, command `deploy/kaira/setup.sh` | One-shot: migrations (`scripts/migrate.py`), role passwords, synthetic demo users and shop (`scripts/create_demo_users.py`, `scripts/seed_sunday.py`) | None (exits) |
| `api` | `kaira-api:local` (`python:3.11-slim`, non-root user, `uvicorn` on 8010, health check `/api/health`) | FastAPI; starts after `setup` completes | Compose network only |
| `web` | `deploy/kaira/Dockerfile.web` (`node:20-slim`, multi-stage, `next build`, `next start -p 3200`) with `API_ORIGIN=http://api:8010` baked into the rewrite | Next.js server | `127.0.0.1:3300 → 3200` only |

API environment in the demo: `APP_ENV: development`, `COOKIE_SECURE: "false"`, `LIVE_STT_PROVIDER: none`,
`SUNDAY_LLM_PROVIDER: none`, `LLM_PROVIDER: none`, `SUNDAY_WORKER_MODE: inline`. The demo-account values in the compose
file are for this local, synthetic demo only. Other files (`docker-compose.kaira.test.yml`,
`docker-compose.kaira.video.yml`, `deploy/kaira/Dockerfile.public`) are the test stack, the video stack and a
single-container public image; the latest glass UI release is not publicly deployed.

## 12. Determinism and AI summary

| Step | Deterministic or AI | Code |
|---|---|---|
| Speech → text | Browser speech service (outside KAIRA); optional server STT off in Docker | `lib/speech.ts`; `live/stt.py` |
| Human check of the words | Human | `components/VoiceLine.tsx` |
| Normalisation, negotiation | Deterministic rules | `sunday/lang.py`, `sunday/negotiation.py` |
| Proposed sale | Deterministic | `sunday/decisions.py` |
| Approval | Human | `components/DecisionCard.tsx`, `routers/sunday.py` |
| Applying the sale | Deterministic SQL, one transaction | `sunday/decisions.py`, `sunday/core.py` |
| Figures | SQL | `sunday/analytics.py`, `sunday/core.py` |
| Ask routing | Deterministic rules (optional local encoder not installed in Docker) | `sunday/intent.py` |
| Meeting extraction | Deterministic rules | `sunday/meeting_extract.py` |
| Rewording | Optional LLM, validated, **off in Docker** | `sunday/llm.py` |
