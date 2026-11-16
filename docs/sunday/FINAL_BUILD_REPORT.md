# Sunday: final build report

Branch `hackathon/sunday-autonomous-build` (GitHub `Tapanp1710/secondseat`, private). Not merged into `main`; nothing
deployed; no production database or configuration touched; no paid service enabled. Final commit and push status are
at the end of this file.

## Legend
**Implemented** = code exists · **Tested** = automated tests on synthetic data pass · **Live-verified** = exercised against
the real external provider · **Simulated** = development/demo stand-in, labelled in the UI · **Blocked** = needs a
credential or account · **Real-world** = needs real people/devices to judge.

## Capabilities
| Capability | Implemented | Tested | Live-verified | Notes |
|---|---|---|---|---|
| Orb home, sign-in, business selection, session | yes | yes (browser) | n/a | |
| Tenant isolation: application (every route) | yes | yes (isolation matrix ~370 checks) | n/a | |
| Tenant isolation: database (per-transaction RLS, composite FKs) | yes | yes (31 RLS tests) | n/a | job table readable unscoped by the worker (documented) |
| Kirana storefront, catalogue, inventory ledger, orders | yes | yes | n/a | |
| Real (non-demo) business onboarding | yes (`create_sunday_business.py`) | manually verified | n/a | labelled live data |
| Mic → VAD → chunks → STT → utterances | yes | yes (browser, real local Whisper, synthesized voices) | local Whisper only | Real-world |
| Sarvam Saaras v4 (REST per segment, language id, timestamps, usage, health, silence refused) | yes | yes (34 mock tests) | **no — Blocked (no key)** | streaming not used (reasons in SARVAM.md) |
| Sarvam batch diarisation for meeting uploads | yes | yes (mock) | **no — Blocked** | flow partly from the official SDK source |
| Speaker identification (shopkeeper vs customer) | yes (mfcc-vq-v2) | synthetic eval: 0 false shopkeeper IDs | n/a | Real-world |
| Negotiation understanding: English, Hindi, Telugu, code-mixed | yes | 321 tests incl. review traps | n/a | Real-world phrasing |
| Pending decisions: confirm/reject/edit/clarify/defer, exact terms, idempotent, stale | yes | yes (integrity + browser) | n/a | agreement never executes a sale |
| WovenWhale: live/upload, summary, decisions, actions, owners (evidence only), deadlines (IST), open questions | yes | yes | n/a | rule-based; optional LLM rewording |
| Business Memory Engine (status, provenance, confidence, expiry, dedupe, search) | yes | yes (14 + e2e) | n/a | Postgres full-text + trigram |
| Business Intelligence (trends, performance, stock-outs, unavailable demand, pricing anomalies, demand and negotiation patterns, bottlenecks) | yes | yes (10 + e2e) | n/a | labelled synthetic on demo data |
| Business Reasoning (`/ask`, grounded, evidence, uncertainty) | yes | yes (12 + grounding fixes) | deterministic only | LLM optional |
| LLM providers (local, OpenAI-compatible, xAI, Gemini, Anthropic; fallback; validation) | yes | yes (52 mocked-HTTP tests) | **no — none configured** | deterministic by default |
| Autonomous Action Engine (PO drafts, inventory adjustments, reports, reminders, supplier drafts; approve exact terms; verify; audit) | yes | yes (18 + e2e) | n/a | Sunday never sends anything |
| Proactive Intelligence (low stock, sales change, ageing decisions, pricing, unavailable demand, follow-ups; cooldown) | yes | yes (11 + e2e) | n/a | Real-world tuning |
| Background jobs (Postgres queue, inline/external worker, scheduler, cron endpoint, retries, dead letter, lease renewal) | yes | yes (jobs tests + fixes) | n/a | |
| Notifications (in-app) | yes | yes | n/a | no e-mail/SMS by design |
| Environment files + `env:check` | yes | yes (10 tests) | n/a | |
| Deployment config (Render blueprint, Vercel settings, GitHub cron) | yes | config validated locally | **not deployed** (authorization required) | |
| Development transcription adapter, synthesized demo recordings, synthetic suppliers/orders | — | — | — | **Simulated**, labelled everywhere |

Not implemented, with reasons: Sarvam realtime streaming (payloads undocumented, conflicts with our segmenter; REST
per segment works), embeddings/vector search (not needed at this scale; no pgvector locally), object storage (audio is
never stored), e-mail/SMS (Sunday drafts, never sends), customer identity at the counter (no reliable signal; analytics
say so instead of guessing), payments/delivery/GST (out of scope).

## Test results (final run, fresh database built from all 30 migrations, seed run twice)
| Suite | Result |
|---|---|
| Backend full (`apps/api/tests`) | **1332 passed, 0 failed**, 46 skipped (the port-pinned files below, run separately) |
| Ledger / forecasting / simulation harness | 33 passed |
| Seed integrity (as ss_seeder) | 33 passed |
| Negotiation (pure) | 321 passed (77 + 133 + 111) |
| Web (`apps/sunday`): tsc / lint / Vitest / build | clean / clean / 34 passed / compiled |
| Browser (Playwright, real API + DB) | **23 passed** incl. live microphone with real local Whisper (synthesized voices) |
| Load test (local, synthetic) | 10 users: 33.8 req/s, 0 errors; 40 users: 37.4 req/s, 0 errors (FINAL_CAPACITY_AND_COST_ANALYSIS.md) |
| Clean clone install (fresh `git clone`, new Python 3.11 venv, `pip install -r requirements-dev.txt`, `npm ci`) | app imports; 284 pure tests passed; web build compiled; `env_check` on the blank template reports exactly the missing `JWT_SECRET` |

## Independent review
A read-only reviewer found 12 verified defects; all were fixed with regression tests, including two high-severity
negotiation false positives ("wait two minutes" became ₹2; "discount nahi hai" became a stock-out) and an LLM check
that would have accepted a 100× rupee figure. The security pass closed every previously open item except those listed
as remaining risks in FINAL_SECURITY_REVIEW.md.

## Speaker identification and negotiation evaluations
Unchanged thresholds; see SPEAKER_EVAL.md (synthetic: shopkeeper→shopkeeper 323/640, →customer 0; customer→shopkeeper
0/640; near-voice stress 0/768) and NEGOTIATION_EVAL.md (321 cases). No real-world accuracy is claimed.

## What the owner does next
1. Credentials: ENVIRONMENT_SETUP.md (Sarvam key is the only one required for multilingual live speech).
2. Deploy: FINAL_DEPLOYMENT_GUIDE.md (Supabase → Render blueprint → Vercel → GitHub secrets).
3. Validate: VALIDATION_READINESS_CHECKLIST.md. External items: KNOWN_EXTERNAL_DEPENDENCIES.md.

## Git and CI
- Final commit: see `git log` on `hackathon/sunday-autonomous-build` (the report's own commit is the last one); every
  commit was pushed and the remote HEAD matched the local HEAD after each push.
- CI: `.github/workflows/ci.yml` now triggers on `hackathon/**` and builds `apps/sunday`. Results are **unverified** from
  this environment (private repository; no `gh` CLI or token). Every CI step was run locally and passed.
