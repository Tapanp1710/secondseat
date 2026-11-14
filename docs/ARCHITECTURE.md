# SecondSeat architecture

```
Browser ──► Vercel (Next.js 15, apps/web)
              │  /api/* rewrite (same origin → first-party httpOnly cookie)
              ▼
           Render (FastAPI, apps/api)  ── role ss_api ──►  Supabase Postgres 17, schema `ss`
              │                                              • operational + memory tables (read-only to the API)
              ├─ services/ops.py        deterministic BI      • predictions / prediction_evaluations (append-only, hash-chained)
              ├─ services/memory.py     evidence retrieval    • decision_reviews, scenario_runs, conversations, audit_events
              ├─ services/decision_room.py  interventions
              ├─ services/scenarios.py  hypothetical only
              ├─ forecasting/           models, leakage-safe features, ledger, evaluation, replay
              └─ assistant/             approved tools + provider-independent LLM adapter (xAI → Gemini → deterministic)
```

## Design principles
1. **Numbers come from SQL, never from the LLM.** `services/ops.py` computes every KPI. The assistant can only call
   the thirteen validated tools in `assistant/tools.py` (incl. `get_alerts`, `recall_decisions`, `simulate_demand_supply_shock`);
   there is no SQL tool. The LLM rephrases tool output. Provider chain: configured primary → already-configured secondary →
   deterministic planner, with a per-provider circuit breaker and a 10-minute cache for identical read-only questions.
2. **Trust is earned by a scored record, not by tone.** Predictions are written to `ss.predictions`; a trigger assigns a
   gap-free sequence, server timestamp, previous-hash and SHA-256 hash under an advisory lock. UPDATE/DELETE/TRUNCATE
   are blocked by triggers *and* by grants. Outcomes are scored into a separate, equally protected
   `ss.prediction_evaluations` table that refuses to score a prediction before its target window ends.
   `ss.verify_ledger()` recomputes the whole chain.
3. **No future leakage.** `forecasting/features.py` is the only data path for models and filters every query by the
   prediction's `data_cutoff`. Replayed forecasts carry `origin = 'historical_replay'`; the real insertion time is
   kept separately in `recorded_at`.
4. **Hypothetical ≠ fact.** Scenarios live only in `ss.scenario_runs` (`is_hypothetical` is CHECK-forced true) and
   never touch the ledger or memory. A test asserts this.
5. **Management decides.** The Decision Room records SecondSeat's analysis (frozen by trigger) and the manager's
   decision/outcome (the only updatable columns). Nothing executes business actions.
6. **Least privilege in the database.** The deployed API uses `ss_api` (SELECT + narrow INSERT). Seeding uses
   `ss_seeder` from a developer machine. Migrations use the owner. Supabase's `anon`/`authenticated` roles have
   no access; the `ss` schema is not exposed via PostgREST; RLS is enabled on every table.

## Why these choices
- **One FastAPI service, one Next.js app, one Postgres.** No queues, caches or microservices: the workload is a
  single-tenant analytics app and the free tiers favour fewer moving parts.
- **Raw SQL migrations + a tiny runner (`scripts/migrate.py`) instead of Alembic.** The important logic lives in
  triggers, grants and RLS policies, which are clearer as SQL than as Alembic ops. The runner records SHA-256 of each
  applied file and refuses edited migrations.
- **App-managed auth (bcrypt + signed JWT cookie) instead of Supabase Auth.** The API never talks to Supabase with a
  service-role key; roles are enforced in FastAPI and re-read from the DB on every request.
- **Same-origin rewrite** avoids third-party cookies and keeps CORS tight.
- **Monte Carlo projections with a fixed seed** make decision-room answers reproducible from their evidence.

## Request flow: "Can we accept 200 units of the Indigo Slub Linen Shirt within 10 days?"
1. `POST /api/decisions/review` (manager+) → `decision_room.analyse`.
2. Parse intent, product (name/SKU match), quantity, horizon.
3. Pull latest inventory snapshot, 28-day demand, open POs, supplier 90-day on-time profile, backorders, memory.
4. Simulate 2,000 paths (bootstrapped demand × supplier's empirical delays) with and without the order.
5. Verdict from the simulated shortfall probability and free-to-promise units; alternatives; uncertainty; missing info.
6. Persist to `ss.decision_reviews` (analysis frozen), audit event, return with evidence.

## Code map
| Path | Purpose |
|---|---|
| `database/migrations/` | schema, ledger triggers, verifier, roles, grants, RLS |
| `database/seed/generate.py` | deterministic 180-day simulation of the fictional company |
| `scripts/` | migrate, create demo users, SCRAM verifier, prediction replay |
| `apps/api/secondseat/` | FastAPI app (routers, services, forecasting, assistant) |
| `apps/web/` | Next.js dashboard, voice console, Playwright e2e |
| `docs/API_CONTRACT.md` | the contract both sides were built against |

## Decision intelligence (v1.3)
`services/decision_room.py` parses the proposal, then `services/decision_checks.py`:
1. **Challenges premises** in the proposal against records (supplier on-time rate, available stock, stated stock figures,
   14-vs-42-day demand trend, promotion history, claims of certainty) → supported / contradicted / unverifiable, with evidence.
2. **States its own assumptions.**
3. **Compares options** with the same fixed-seed simulation (order: decline / accept / partial / defer; promotion:
   proposed vs half vs none via `scenarios.promotion`; supplier switch via `scenarios.supplier_change`).
All numbers come from SQL + Monte Carlo; the LLM (if any) may only phrase the answer.

Provider chain: `providers.provider_chain()` = configured primary → already-configured secondary → optional local
OpenAI-compatible model → deterministic planner; each step behind the circuit breaker.

## The loop, by component (v1.2)
| Stage | Component | Records it writes |
|---|---|---|
| Observe | `services/ops.py` (SQL metrics), `services/alerts.py` (deduplicated early warnings) | `ss.alerts`, `ss.alert_events` |
| Understand | `services/memory.py` + `memory_notes.py` (records + contributed notes with provenance), `services/root_cause.py` | `ss.memory_notes` (append-only) |
| Predict | `forecasting/` (cutoff-bounded features, models, ledger) | `ss.predictions` (hash-chained) |
| Advise | `services/decision_room.py` (verdict, precedents from the record, expected outcome, follow-up date), `services/scenarios.py` (hypothetical, reproducible, comparable) | `ss.decision_reviews`, `ss.scenario_runs` |
| Verify | `forecasting/evaluation.py`, decision outcomes | `ss.prediction_evaluations`, `ss.decision_review_notes` |
| Improve | `forecasting/summary.py` (model vs best baseline, log loss, calibration error, drift), human-vs-model tournament, lessons learned | read-only aggregates |

Specialist "agents" are deliberately not separate LLM processes: each specialist role (supplier, forecasting, memory,
risk, decision analyst) is a deterministic service exposed as a validated tool; one orchestrator chooses tools.
