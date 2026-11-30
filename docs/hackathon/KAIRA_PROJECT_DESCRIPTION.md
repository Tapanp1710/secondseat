# KAIRA: a voice-first business companion for Indian shopkeepers

**Submission for "India Runs on Voice" (Scaler × Wispr Flow), Small business track.**

## 1. Abstract

At an Indian kirana counter the real business record is spoken: a customer asks for *aloo*, the price is
haggled in Telugu, Hindi or English, and the deal is closed in a few words. KAIRA follows that conversation and turns
it into a *proposed* sale with its evidence: product, quantity, unit price and total. The owner reviews and approves the
exact terms. Only then does KAIRA record the order, take the stock off the shelf and add the revenue, exactly once,
with an audit trail. The owner can then ask questions in Telugu, Hindi or English and get answers computed from their
own records. KAIRA proposes; the owner decides; SQL computes the figures.

> All demo data is synthetic (two demo businesses: Sharma Kirana Store and WovenWhale). Internal code names appear in
> file paths: the web app is `apps/sunday`, the API package is `secondseat`.

## 2. Problem statement (KAIRA's own framing)

> This is KAIRA's framing of the problem. The official Round 2 problem statement and rubric were not available to us
> (they sit behind the signed-in dashboard), so this document does not claim alignment with them.

Small Indian shopkeepers run their business by voice, but their books need structured records. Today the gap is closed
by memory, a notebook at the end of the day, or not at all. The result:

- sales made by haggling are never written down, or are written down with the wrong price;
- stock on the shelf drifts away from stock in the books;
- the owner cannot answer simple questions ("how did potatoes sell this week?") without paging through notebooks;
- generic voice assistants that act on their own are unsafe for money: a mis-heard number becomes a wrong record.

The problem KAIRA addresses: **turn spoken, multilingual, haggled counter conversations into correct business records
without asking the shopkeeper to type forms, and without letting any machine change the books on its own.**

## 3. Intended users

- **Primary:** owners of small neighbourhood shops (kirana and similar retail) who sell at a counter, haggle verbally,
  and are more fluent speaking Telugu, Hindi or code-mixed English than typing.
- **Secondary:** small teams (the WovenWhale demo, a fashion retailer) who hold short meetings and need the decisions,
  action items and open questions written down.

## 4. Why it matters in India

- A large share of Indian retail happens in small shops where the transaction is a conversation, not a scanned barcode.
- Counter conversations switch between languages and scripts in a single sentence ("Aloo 3 kaadu, 4 kilo kar do").
  Tools built for one language, or for typed forms, do not fit that reality.
- Owners already use their voice and their phone. A tool that listens to the way they already work, and asks them only
  to approve, lowers the cost of keeping proper records.
- Correct records of sales and stock are the base for everything else a small business needs: reordering on time,
  knowing what sells, and (in future) credit and finance.

## 5. Proposed solution

KAIRA is a web application with a voice stage at its centre:

1. The owner opens a **counter conversation** after ticking consent.
2. Each line of the conversation is **spoken (browser speech recognition), typed, or dictated** into an editable box,
   tagged with who said it, checked, and added.
3. A **deterministic multilingual negotiation engine** tracks products, quantities, quotes, counteroffers, corrections
   and acceptance across lines.
4. When the conversation ends, KAIRA shows each deal as a **proposed sale with evidence** (the exact lines it relied on).
5. The owner **confirms the exact terms**. KAIRA then writes the order, the stock movement and the revenue in one
   database transaction, exactly once.
6. **Ask KAIRA** answers questions in Telugu, Hindi or English from the shop's own records, and refuses requests to
   change anything.
7. **Operations** prepares owner-approved actions (draft purchase orders, stock adjustments, price flags, daily reports, reminders): propose, approve the
   exact terms, execute, verify.

## 6. Key implemented features

| Area | What is implemented |
|---|---|
| Counter | Consent before any capture; start / end conversation; per-line speaker tag (Customer / Me); speech language select (Telugu, Hindi, English); Speak / Pause / Stop; editable box before Add |
| Negotiation | Products and aliases (e.g. *aloo* = Potatoes), quantities and units, quotes, counteroffers, corrections ("3 kaadu, 4 kilo"), acceptance, "not agreed" deals, conditional deals; native script, romanised and code-mixed text |
| Decisions | Proposed sale with evidence lines; confirm / edit / clarify / defer / reject; versioned; replay-safe |
| Sales and stock | Order + order item + stock movement + revenue in one transaction; stock never goes below zero |
| Inventory and orders | Catalogue, stock levels, every stock movement with its reason, restock, price edit, low-stock flags; orders traced back to the decision |
| Ask KAIRA | Grounded answers in en / hi / te (sales change, top products, reorder, what needs attention, past decisions); change requests refused |
| Analytics | Sales trend, top products, revenue by day: SQL over the shop's records |
| Operations | Proposals with evidence; approve the exact terms (version + payload hash); deterministic execution; verification; draft purchase orders (never sent) |
| Memory | Business memories with source, status (verified, inferred, outdated) and confidence; owner can verify or mark outdated |
| Meetings | A meeting typed line by line and analysed into a summary, decisions, action items with owners and deadlines, and open questions (shown with the WovenWhale demo business) |
| Notifications | Low-stock and decision notifications, read / read-all |
| Privacy | Consent required by the database; owner can redact a conversation; no raw audio stored on the browser path |
| UI | Glass design system; KAIRA's own orb page; orb that docks into the sidebar |

## 7. End-to-end workflow (the counter sale in the main demo)

```
 Owner ticks consent ──► Start counter conversation
        │
        ▼
 Line by line: Speak / type / dictate ──► editable box ──► owner checks ──► Add (tagged Customer or Me)
        │                                                     (each line has an idempotency key)
        ▼
 Negotiation engine (deterministic) re-reads the whole conversation after every line:
   product, quantity, quotes, counteroffers, corrections, who accepted
        │
        ▼
 End conversation ──► Proposed sale: Potatoes · 4 kg · ₹38/kg · ₹152  + evidence lines
        │                (nothing in the books has changed yet)
        ▼
 Owner: Confirm ──► "Yes, record this sale"  (bound to the decision version and the exact terms)
        │
        ▼
 One database transaction: order + order item + stock movement (−4 kg) + decision marked confirmed + audit event
        │
        ▼
 Read back: Potatoes 55.5 kg → 51.5 kg · revenue today +₹152
```

## 8. Architecture and actual technology stack

KAIRA consists of two applications in a monorepo (`apps/sunday`, `apps/api`) and one database. In the local Docker
demo the browser talks only to the web container; the web server forwards `/api/*` to the API container (same origin,
first-party session cookie); only the web port is published, on `127.0.0.1`.

```
 Browser ──► web  (Next.js; :3200 in the container, 127.0.0.1:3300 on the host)
               │
               │  /api/* rewrite
               ▼
             api  (FastAPI + uvicorn, :8010, internal only)
               │
               ▼
             db   (PostgreSQL 17, internal only)  ◄── setup (one-shot: migrations, role passwords, synthetic seed)
```

| Layer | Technology (version) | Verified in |
|---|---|---|
| Web framework | Next.js 15.5.29, React 19.0.0, React DOM 19.0.0 | `apps/sunday/package.json` |
| Language (web) | TypeScript 5.7.2 | `apps/sunday/package.json` |
| Styling | Tailwind CSS 3.4.17, PostCSS 8.5.32, Autoprefixer 10.4.20 | `apps/sunday/package.json` |
| Icons | lucide-react 0.468.0 | `apps/sunday/package.json` |
| Typeface | Instrument Sans via `next/font` | `apps/sunday/app/layout.tsx` |
| Browser speech input | Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`), locales te-IN, hi-IN, en-IN | `apps/sunday/lib/speech.ts` |
| Orb rendering | Canvas 2D; Web Audio analyser for loudness | `apps/sunday/components/Orb.tsx`, `apps/sunday/lib/micLevel.ts` |
| API framework | FastAPI 0.162.5, Starlette 1.10.0, uvicorn 0.54.0 | `apps/api/requirements.txt`, `deploy/kaira/api.sh` |
| Language (API) | Python 3.11 | `deploy/kaira/Dockerfile.api` (`python:3.11-slim`) |
| Validation / settings | Pydantic 2.14.3, pydantic-settings 2.16.2 | `apps/api/requirements.txt` |
| Database access | SQLAlchemy 2.0.36 (Core), psycopg 3.2.3 | `apps/api/requirements.txt` |
| Auth | PyJWT 2.15.0 (signed session in httpOnly cookie), bcrypt 4.2.1 | `apps/api/requirements.txt`, `apps/api/secondseat/auth.py` |
| HTTP client (optional providers) | httpx 0.28.1 | `apps/api/requirements.txt`, `apps/api/secondseat/sunday/llm.py` |
| Numerics | NumPy 2.1.3 | `apps/api/requirements.txt` |
| Database | PostgreSQL 17 with row-level security | `docker-compose.kaira.yml` (`postgres:17`), `database/migrations/0029_sunday_business_rls.sql` |
| Job queue | Postgres-backed queue (`sd.jobs`, `FOR UPDATE SKIP LOCKED`), worker thread inside the API (`SUNDAY_WORKER_MODE: inline`) | `apps/api/secondseat/sunday/jobs.py`, `worker.py`, `docker-compose.kaira.yml` |
| Containers | Docker Compose; `python:3.11-slim` and `node:20-slim` images | `docker-compose.kaira.yml`, `deploy/kaira/Dockerfile.api`, `deploy/kaira/Dockerfile.web` |
| Tests | Vitest 4.1.12, Playwright 1.65.0, pytest 8.3.4 | `apps/sunday/package.json`, `apps/api/requirements-dev.txt` |
| Lint / types | ESLint 8.57.1 with eslint-config-next 15.5.29, `tsc` | `apps/sunday/package.json` |
| Optional, not in the Docker image | faster-whisper 1.2.1 (local STT); onnxruntime 1.32.0 + tokenizers 0.23.3 (local sentence encoder for classifiers) | `apps/api/requirements-stt.txt`, `apps/api/requirements-intel.txt` (the Docker image installs `requirements.txt` only) |

## 9. AI / LLM role and deterministic validation

KAIRA's core path does **not** use a large language model. The rule in the code base is: *AI proposes, people decide,
SQL computes.*

- **Understanding the counter conversation is deterministic.** `apps/api/secondseat/sunday/negotiation.py` and `lang.py`
  normalise scripts (Telugu, Devanagari, romanised), number words in three languages, units and product aliases, and run
  a negotiation state machine that tracks quotes, counteroffers, corrections and acceptance, with evidence for each
  conclusion. It is built to abstain ("not agreed", "needs clarification") when unsure. It is rule-based, so it can
  still make mistakes on phrasing it has not seen; the owner's approval step exists for exactly that reason.
- **Every figure is computed in SQL.** Revenue, top products, sales change and reorder quantities come from
  `apps/api/secondseat/sunday/analytics.py`, using integer paise and integer milli-units, scoped to one business.
- **Ask KAIRA classifies the question without any data access** (`sunday/intent.py`, a pure step), refuses out-of-scope
  questions and change requests, and only then runs deterministic tools (`sunday/reasoning.py`).
- **Meeting analysis is rule-based** (`sunday/meeting_extract.py`: "no LLM, no network").
- **An optional LLM layer exists** (`sunday/llm.py`, providers: none, local, openai_compatible, xai, gemini, anthropic).
  It may only *reword* facts that were already computed. Its reply is discarded, and the deterministic text kept, if it
  contains any number not present in the facts, claims an action that did not happen, contradicts the computed
  direction, or fails a length/format check. It never computes figures, chooses data or writes anything.
- **In the Docker demo the LLM is off:** `docker-compose.kaira.yml` sets `LLM_PROVIDER: none` and
  `SUNDAY_LLM_PROVIDER: none`. The optional local sentence-encoder classifiers are also absent from the Docker image
  (their packages are in `requirements-intel.txt`, which the image does not install), so the rules decide alone.

Everything shown in the demo videos is therefore produced by deterministic code and SQL.

## 10. Voice and language interaction design

- **Consent first.** A counter conversation cannot start until the owner ticks the consent box
  (`app/b/[biz]/counter/page.tsx`); the database itself rejects a conversation without consent
  (`check (consent)` in `database/migrations/0021_sunday.sql`).
- **The microphone turns on only on Speak.** There is no wake word, no background listening and no auto-start. *Pause*
  releases the microphone; *Stop* ends the line (`components/VoiceLine.tsx`). KAIRA's own page never starts the
  microphone.
- **Speech becomes editable text.** The browser's speech recognition (Web Speech API, `lib/speech.ts`) fills an editable
  box. The owner corrects any word, chooses who said it (Customer / Me), and presses *Add*. Editing while listening stops
  the microphone so a late result cannot overwrite the correction. KAIRA receives text only on this path, never audio.
- **Three languages.** The speech-language select offers తెలుగు (te-IN), हिन्दी (hi-IN) and English (en-IN). The
  negotiation engine reads native script, romanised and code-mixed text.
- **Other ways to fill the same box:** typing, or any OS dictation tool. The builders used Wispr Flow for their own
  dictation; KAIRA has **no Wispr Flow API integration**.
- **KAIRA never speaks.** There is no speech synthesis anywhere in the web app (enforced by `tests/neverSpeaks.test.ts`):
  at a counter the customer would hear it, and the microphone could pick it up.
- **The orb shows only real state** (`lib/orbState.ts`): idle, waiting for microphone permission, listening, paused,
  processing, reviewing the conversation, awaiting owner approval, approved, sale applied, microphone blocked, error.
  *Approved* appears only after the server confirmed the sale, and *sale applied* only after stock and revenue were read
  back from the database. While listening, the orb moves with loudness from a Web Audio analyser; nothing is recorded
  for it.
- **Server live capture exists but is off in the demo.** `apps/api/secondseat/live/stt.py` supports faster-whisper
  (local) and Sarvam (remote) providers. `docker-compose.kaira.yml` sets `LIVE_STT_PROVIDER: none`, so in the Docker demo
  live server capture is refused (fail closed).

## 11. Safety, approval and audit principles

- **Nothing is recorded until the owner confirms the exact terms.** A proposed sale changes nothing. Confirmation must
  carry the decision's expected version; for a deal the customer did not agree, the owner must confirm the exact product,
  quantity, unit price and total, and any mismatch is refused (`sunday/decisions.py`, `confirm`).
- **Idempotency.** Every utterance and every decision action carries an idempotency key, unique in the database
  (`unique (conversation_id, idempotency_key)`, `unique (business_id, idempotency_key)` in `0021_sunday.sql`). A repeated
  request returns the original result.
- **Exactly-once application.** The order, order item, stock decrement (conditional: never below zero) and stock
  movement are written in one transaction with the decision update; the database enforces
  `(status = 'confirmed') = (applied_order_id is not null)`. The e2e test replays a confirmation and checks that no
  second sale is recorded.
- **Ask only reads.** Requests to send, change, book, cancel, delete or approve are recognised and refused, never
  executed (`sunday/intent.py`, `sunday/reasoning.py`).
- **Operations need approval of the exact terms.** Approval requires the expected version, an idempotency key and the
  hash of the exact payload shown; execution is deterministic and verified by re-reading the effect before commit
  (`sunday/actions.py`). Purchase orders are drafts and are never sent.
- **Audit trail.** Append-only stock ledger (`sd.inventory_movements`), append-only decision history
  (`sd.decision_events`), append-only operations history (`sd.action_events`), and a trigger-written price / availability
  audit (`sd.product_changes`, migration 0029).
- **Tenant isolation.** Postgres row-level security on the business tables, keyed to a transaction-local
  `sunday.business_id` set only after a server-side membership check; with no setting, no rows are visible (fail
  closed). The API connects as a low-privilege role (`ss_api`).
- **Session and request safety.** Signed session JWT in an httpOnly, SameSite=Lax cookie; cross-site state-changing
  requests are rejected (`main.py`); security headers on every page (`next.config.mjs`).
- **Privacy.** Consent enforced by the database; no raw audio stored on the browser speech path; owner-initiated
  transcript redaction.

## 12. UI / UX design

- **Glass design system** (`docs/hackathon/ui-review/DESIGN_SYSTEM.md`; tokens in `tailwind.config.ts`, surfaces in
  `app/globals.css`, primitives in `components/ui.tsx`): one glass level per area, colour only with meaning (azure =
  action/live, amber = waiting for the owner, green = confirmed, red = error), always paired with text; tabular numbers.
- **KAIRA's own page** (`app/b/[biz]/kaira/page.tsx`): the orb, large, with its real status line and two clear paths:
  talk at the counter, or ask a question.
- **The orb docks into the sidebar.** Leaving KAIRA's page shrinks the orb into its place in the navigation, and opening
  it from the dock grows it back: a FLIP animation (transform only) in `lib/orbTransit.ts` and `components/OrbDock.tsx`.
  Under `prefers-reduced-motion` the travel is skipped and the orb does not animate.
- **Decluttered pages.** Figures sit in one row instead of a card per figure; at most one state badge per item; no emoji
  or decorative graphics; anything synthetic is labelled once.

## 13. Demo results (exact arithmetic)

As shown in the main submission video (the before/after stock figures are the demo database's state at recording time). The
automated e2e test `apps/sunday/e2e/r10-voice-ledger.spec.ts` checks the same deal independently: stock −4 kg (4000
milli-units), revenue today +₹152 (15200 paise), and no second sale when the confirmation is replayed.

| Item | Value |
|---|---|
| Agreed deal | Potatoes, 4 kg at ₹38/kg (after the customer corrected "3 kaadu, 4 kilo" = "not 3, make it 4 kilos") |
| Sale total | 4 kg × ₹38/kg = **₹152** |
| Stock | Potatoes **55.5 kg → 51.5 kg** (55.5 − 4 = 51.5) |
| Revenue today | **+₹152** |

The ₹152 is **revenue from a sale**. It is not a collection, a receivable, a payment, an expense or profit: KAIRA does
not track those (see Limitations).

### Demo videos

Synthetic data; each video has a silent audio track for human narration.

| Video | File | Facts |
|---|---|---|
| Main submission | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` | 2:52.5 (172.5 s), 1920×1080, 30 fps, H.264, silent audio track |
| Complete feature walkthrough (supporting) | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | 6:15, 1920×1080, 30 fps, H.264; includes a WovenWhale meeting typed and analysed into decisions, action items and open questions |

## 14. Test evidence

Release test runs on 30 Nov 2026, all local (Docker test stack and local test database); details and commands in
`docs/hackathon/KAIRA_FINAL_QA_REPORT.md`.

| Suite | Tool | Result |
|---|---|---|
| Frontend unit tests | Vitest | 228 / 228 passed |
| Browser end-to-end | Playwright against the Docker test stack | 55 passed, 2 skipped, 0 failed |
| Orb page spec | Playwright (`e2e/orb-page.spec.ts`) | 16 / 16, across 4 repeats |
| Type check and lint | `tsc`, `next lint` | clean |
| API security | pytest (`tests/test_api_security.py`) | 39 passed |
| Backend full suite | pytest | 4124 passed, 2 failed, 33 skipped, 6 xfailed. Neither failure comes from this release (no backend change): one is the known negotiation-evaluation baseline, the other is caused by data left in the reused local test database (QA report) |

The two skipped browser tests need a live server-side speech provider and recorded audio. **Physical-device microphone
tests in Telugu, Hindi and English were not run.**

## 15. Current limitations

- **Customer credit accounts, customer payment collection and expense tracking are NOT implemented.** They are out of
  scope for this release: there is no schema, API or UI for credit balances, payments or expenses, so KAIRA does not
  report collections, receivables or profit.
- **The counter lines in the demo videos are typed** into the box that the Speak button fills. They are not live
  microphone transcription.
- **Physical-device microphone tests in Telugu, Hindi and English have not been completed.** Browser speech
  recognition is tested with a mocked recogniser in a real browser; a real voice on a real device is not yet tested.
- **The latest glass UI release is not publicly deployed.** There is no live URL for it; it runs locally with Docker
  Compose (`docker-compose.kaira.yml`, `http://localhost:3300`).
- **Wispr Flow is the builders' dictation tool, not an integration.** There is no Wispr Flow SDK, API call or key in
  the code; any OS dictation can type into KAIRA's box.
- Lines added through browser speech are stored with the origin "typed", so stored data cannot prove a line was spoken.
- When Chrome ends a long recognition session on its own, interim words not yet final can be lost; the owner presses
  Speak again or types.
- The negotiation engine is rule-based: it handles the tested phrasings in three languages but will miss some
  real-world phrasing, which is why every sale waits for the owner.
- Server live capture (faster-whisper / Sarvam) and the optional LLM rewording are off in the Docker demo.

## 16. Future possibilities

- Customer accounts with credit (*udhaar*) balances, payment collection and reminders, built on the same
  propose → approve → record pattern.
- Expense entry by voice and a simple profit view.
- Completing physical-device testing in Telugu, Hindi and English, then enabling on-device or local server
  transcription (the faster-whisper path already exists) for shops with poor connectivity.
- Storing the true origin of each line (spoken vs typed) and a per-line confidence.
- More Indian languages (Tamil, Kannada, Marathi, Bengali) in the normalisation and negotiation rules.
- A public, per-visitor isolated deployment of the glass UI release (the single-container public image and per-visitor
  provisioning scripts exist in `deploy/kaira/` and `scripts/`).
- Supplier ordering from approved draft purchase orders, and WhatsApp-style sharing of daily reports, each still
  gated by owner approval.
