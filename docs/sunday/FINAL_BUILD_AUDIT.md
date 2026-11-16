# Sunday: final build audit (starting point of the final development mission)

Audited 2026-11-16 09:30 IST on `hackathon/sunday-autonomous-build` at `c4152e9` (local = remote, clean tree).
This is the state **before** the final mission's changes. What the mission changed is in `FINAL_BUILD_REPORT.md`.

Classes: **Complete** (implemented and verified by automated tests), **Partial**, **Simulated**, **Broken**, **Missing**,
**Blocked** (external dependency), **Needs real-world validation**. A capability can be Complete *and* need real-world validation.

## Capabilities

| Area | Capability | Class | Evidence / gap |
|---|---|---|---|
| Shell | Orb home, sign-in, business selection, session | Complete | browser tests; auth generation-counter fix |
| Tenancy | Server-side membership on every `/b/{biz}` route | Complete | 227-check isolation matrix |
| Tenancy | Database-level isolation (per-request RLS, composite FKs) | Partial | RLS is `using (true)`; INSERT on businesses/members revoked (0022); single-column child FKs |
| Kirana | Storefront, catalogue, inventory ledger, orders, restock | Complete | atomic, server-priced, idempotent |
| Kirana | Customers | Partial | a name on the order only; no customer history |
| Kirana | Suppliers | Missing | no table, no UI |
| Kirana | Pricing | Partial | list price + negotiated price on decisions; price edits not audited |
| Voice | Browser mic → VAD → chunks → STT → utterances | Complete (synthesized speech) | real local Whisper; needs real-world validation |
| Voice | Sarvam Saaras v4 (REST, per segment) | Blocked | implemented against docs; 22 mock tests; no key |
| Voice | Streaming STT, partial transcripts, timestamps, usage tracking, provider health | Missing | segment-based REST only |
| Voice | Telugu / Hindi / Telugu-English code-switching | Partial | Hinglish text handled by the extractor; Telugu vocabulary absent; no Telugu STT without Sarvam |
| Voice | Speaker identification (shopkeeper vs customer) | Partial | mfcc-vq-v2; synthetic eval only; needs real-world validation |
| Negotiation | Rule-based extraction, 14 scenarios | Complete (English/Hinglish) | 184 tests |
| Decisions | Confirm / reject / edit / clarify / defer, exact terms, stale, idempotent | Complete | integrity tests incl. concurrency |
| Decisions | "Resume later" | Partial | defer exists; no explicit resume action / reminder |
| WovenWhale | Live meeting capture, upload, rule-based summary/decisions/actions/owners/deadlines | Complete (rule-based) | tests; owners only with evidence |
| WovenWhale | Speaker attribution in meetings | Partial | enrolled-voice matching only; no diarisation |
| WovenWhale | Searchable meeting memory, cross-meeting links | Complete (meetings only) | ranked memory, open actions |
| Intelligence | Business Memory Engine (all business events, status/provenance/confidence/expiry) | Missing | only meeting memory exists |
| Intelligence | Business Intelligence (trends, stock-outs, pricing anomalies, demand, negotiation patterns) | Partial | `insights.py`: best/slow sellers, low stock, reorder, trend only |
| Intelligence | Business Reasoning ("why did sales decline…", grounded answers) | Missing | no Sunday question answering |
| Intelligence | Autonomous Action Engine (PO drafts, reports, reminders, approvals, audit) | Missing | — |
| Intelligence | Proactive Intelligence (alerts, dedupe, cooldown) | Missing | SecondSeat has an alert scan; Sunday has none |
| AI providers | LLM abstraction for Sunday | Partial | optional local endpoint for summary rewording only |
| AI providers | Embeddings / vector retrieval | Missing (by evaluation) | pgvector absent locally; Postgres full-text + pg_trgm is sufficient at this scale |
| Background | Job queue, worker, scheduler, retries | Missing | everything is request-scoped |
| Notifications | In-app notifications | Missing | — |
| Storage | Object storage for audio | Not needed (by policy) | audio is processed in memory and never stored |
| Config | `.env.example` | Partial | SecondSeat-centric; no production example; no Sunday web example; no `env:check` |
| Deployment | API on Render free (render.yaml) | Partial | SecondSeat only; no Sunday worker/scheduler; free instance cannot run local Whisper |
| Deployment | Sunday web on Vercel | Missing | never deployed; no documented project settings |
| CI | GitHub Actions | Broken for this branch | triggers cover `main`, `feature/**`, `feat/**` only; no job builds `apps/sunday`; repo private, so results not visible to this session |
| Security | Review + 11 fixes + sprint fixes | Complete for the reviewed scope | open: per-request RLS, composite FKs, per-business live capacity, price-edit audit |
| Security | Prompt-injection handling | Partial | transcripts never execute anything; no LLM reasoning path existed yet to protect |
| Data retention | Transcript retention policy | Missing | audio not stored; transcripts kept indefinitely |
| Tests | Backend 865 + seed 33, web 23 unit, browser 18 | Complete | from the overnight sprint |

## Architectural weaknesses and integration gaps
1. No asynchronous processing: memory, analytics and alerts cannot run without a user request, and a sleeping free instance
   does nothing on its own. Needs a Postgres-backed queue (no Redis on the free tier) plus an external cron to wake it.
2. Intelligence is fragmented: insights, meeting memory and negotiation outcomes don't share a memory or an evidence model.
3. No grounded question answering; any LLM use must be bounded to facts computed in SQL.
4. Database isolation relies on application queries only.
5. Deployment documents cover SecondSeat, not Sunday; secrets for Sunday-specific services are undocumented.
6. CI never ran on the Sunday branch.

## Plan (ownership for the parallel build)
| Workstream | Owner | Main files |
|---|---|---|
| Business Memory Engine | memory agent | migration 0025, `sunday/memory_engine.py`, `routers/sunday_memory.py` |
| Business Intelligence + Reasoning + LLM layer | intelligence agent | `sunday/analytics.py`, `reasoning.py`, `llm.py`, `insights.py`, `routers/sunday_intel.py` |
| Actions, Proactive, Jobs/worker/scheduler, suppliers, notifications | operations agent | migration 0026, `sunday/{jobs,worker,actions,proactive}.py`, `routers/sunday_ops.py`, seed |
| Sarvam, multilingual negotiation, voice pipeline | voice agent | `live/stt.py`, `sunday/{live,negotiation,speaker}.py` |
| Frontend | frontend agent | `apps/sunday/**` |
| CI, integration, environment, deployment, security, capacity, docs | coordinator (+ review agents) | workflows, `.env*.example`, `scripts/env_check.py`, docs |
