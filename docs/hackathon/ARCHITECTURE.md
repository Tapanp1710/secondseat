# Kaira architecture

```mermaid
flowchart LR
  subgraph Browser["Browser (Next.js 15 / React 19)"]
    MIC["Speak button<br/>browser speech recognition<br/>te-IN · hi-IN · en-IN"]
    BOX["Editable line box<br/>typing · Wispr Flow / OS dictation"]
    UI["Counter · Decisions · Ask · Dashboard"]
  end
  MIC --> BOX --> UI
  UI -- "same-origin /api/* (cookie session, CSRF guard)" --> API

  subgraph API["FastAPI (Python 3.11)"]
    CONV["conversations.py<br/>store utterance (idempotency key)"]
    NEG["negotiation.py + lang.py<br/>deterministic multilingual<br/>negotiation state machine"]
    DEC["decisions.py<br/>proposed sale · version · evidence"]
    APPLY["confirm → order + stock movement<br/>one transaction, exactly once"]
    ASK["intent.py → reasoning.py<br/>scope + refusal first, then SQL facts"]
    ANA["analytics.py<br/>sales · low stock · reorder calc"]
    LLM["llm.py (optional, off)<br/>reword only, number-grounded,<br/>falls back to deterministic text"]
  end
  CONV --> NEG --> DEC --> APPLY
  ASK --> ANA

  subgraph PG["PostgreSQL 17 (schema sd)"]
    RLS["Row-level security<br/>per-transaction business id"]
    T1["conversations · utterances"]
    T2["counter_transactions · decisions · decision_events"]
    T3["orders · order_items · inventory_movements · products"]
  end
  CONV --> T1
  DEC --> T2
  APPLY --> T3
  ASK --> T3
  ANA --> T3
```

## Who does what

| Step | Responsibility | AI or deterministic | Code |
|---|---|---|---|
| Speech → text | Browser speech service (Chrome / Edge) or OS dictation; optional server STT (Whisper / Sarvam) | Speech model, outside Kaira's trust boundary | `apps/sunday/components/VoiceLine.tsx`, `lib/speech.ts`; `apps/api/secondseat/live/stt.py` |
| Human check of the words | The owner edits the line before adding it | Human | `VoiceLine.tsx` |
| Language normalisation | Script detection, romanisation, number words (Telugu / Hindi / English) | Deterministic | `apps/api/secondseat/sunday/lang.py` |
| Negotiation understanding | Products, quantities, units, quoted vs accepted prices, corrections, payment/change, who accepted | Deterministic rules with evidence; built to abstain (*Not agreed*, *needs clarification*) when unsure, but still makes measured mistakes (docs/sunday/FINAL_TEST_REPORT.md R8, R9) | `sunday/negotiation.py` |
| Proposed sale | Decision row with version, terms, evidence, uncertainty, agreement flag | Deterministic | `sunday/decisions.py`, migrations 0021–0032 |
| Approval | Confirm / edit / clarify / defer / reject, bound to version and exact terms | **Human** | `components/DecisionCard.tsx`, `routers/sunday.py` |
| Applying the sale | Order, stock movement, revenue, audit, exactly once | Deterministic SQL in one transaction | `sunday/decisions.py` |
| Questions | Scope and refusal of change requests decided from the words before any data is read; answers from SQL | Deterministic routing (optional small local classifier, off in Docker) | `sunday/intent.py`, `sunday/reasoning.py` |
| Figures | Sales, stock, low stock, reorder quantities | SQL only, integer paise / milli-units | `sunday/analytics.py` |
| Rewording | Optional LLM may reword already-computed facts; every number must exist in the facts or the text is discarded | Optional LLM, **off** in this demo | `sunday/llm.py` |

## Trust guarantees

- **No mutation without a person**: a proposed sale changes nothing; confirmation requires the expected version and,
  when the customer did not agree a price, all four exact terms (`terms_required`).
- **Exactly once**: idempotency keys on utterances and decisions; a confirmed decision has exactly one order
  (database check constraint `status = 'confirmed' ⇔ applied_order_id is not null`).
- **Tenant isolation**: every `sd` table is protected by Postgres row-level security keyed to a transaction-local
  business id; the API connects as a low-privilege role.
- **Consent and privacy**: a conversation cannot exist without consent (`check (consent)`); raw audio is never stored
  (the optional voice enrolment keeps derived voice features only); transcripts can be redacted by the owner.
- **Never speaks**: no speech synthesis anywhere in the web app (enforced by a test).
- **Unknown stays unknown**: a line with no identified speaker cannot accept a deal (in the browser path the owner
  tags who is speaking on every line).

## Stack

Next.js 15.5 · React 19 · Tailwind 3 · TypeScript 5.7 — FastAPI 0.162 · Pydantic 2 · SQLAlchemy Core 2.0 · psycopg 3 —
PostgreSQL 17 — pytest · Vitest · Playwright — Docker Compose.

## Voice orb (round 10, 30 Nov 2026)

The counter's orb shows what Kaira is really doing, and only that. The states are: idle, waiting for microphone
permission, listening, paused, processing, reviewing the conversation, awaiting owner approval, approved, sale applied,
microphone blocked, and error. The status line under the orb always matches it.

- **When the microphone turns on:** only after the owner presses *Speak this line* (and has given consent at the start
  of the conversation). There is no background listening, no wake word and no auto-start.
- **While it is on:** "● Microphone on mm:ss" is shown. *Pause* and *Stop* turn it off and release it at once, and so
  does leaving the page or ending the conversation.
- **Audio reactivity:**
  - After the browser's speech recognition reports that audio has started, one metering stream feeds a Web Audio
    analyser.
  - The orb moves with the loudness. Nothing is recorded, stored or uploaded for it.
  - Without Web Audio, the orb pulses without reacting.
- **Correcting the transcript:** the words land in an editable box. Edit, then *Add*. Editing while listening stops the
  microphone so later results cannot overwrite the edit.
- **Approval:**
  - Proposed sales wait for *Confirm* → *Yes, record this sale*.
  - The orb shows *approved* only after the server confirmed it, and *sale applied* only after stock and revenue were
    read back from the database.
- **What the orb does not do:** speak, listen in the background, record audio, or show success before the server
  confirms it.

Tested with a **mocked** microphone in a real browser (`e2e/orb-voice.spec.ts`, 7/7). A physical microphone is not yet
tested (owner action A2). Details: PRODUCT_COMPLETION_REPORT.md.
