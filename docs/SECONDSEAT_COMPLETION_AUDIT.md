# SecondSeat — completion audit

Audit of branch `feat/autonomous-completion` starting at `ee05c18` (14 Nov 2026). Working tree clean at start.
Scores are evidence-based (code read, tests run). Status labels: **Implemented** · **Tested locally** · Tested against
hosted services · Deployed · Production verified. Nothing below is production-verified.

## How the audit was done
- Read every backend service (`apps/api/secondseat/**`), router, migration (0001–0006) and web page/component.
- Ran the suites before changing anything: backend **131 passed** (`.venv/Scripts/python -m pytest apps/api/tests`);
  local stack healthy (`GET :8010/api/health` → `{"status":"ok","database":"ok"}`, `:3100/login` → 200).
- Compared each area with the acceptance criteria in the completion directive (§6 A–H).

## Initial scorecard (at `ee05c18`)

| Area | Weight | Score | Weighted |
|---|---:|---:|---:|
| Core application stability | 10% | 85 | 8.5 |
| Backend and API functionality | 10% | 82 | 8.2 |
| Frontend and user experience | 10% | 78 | 7.8 |
| Database and data integrity | 10% | 85 | 8.5 |
| Authentication and security | 10% | 82 | 8.2 |
| Decision Intelligence Engine | 15% | 62 | 9.3 |
| Organisational memory | 10% | 78 | 7.8 |
| Predictions and accountability | 10% | 72 | 7.2 |
| Operational intelligence | 5% | 75 | 3.75 |
| Scenario simulation | 5% | 72 | 3.6 |
| AI orchestration and voice | 5% | 70 | 3.5 |
| **Product completion** | 100% | | **76.4%** |

**Deployment readiness (initial): 35%.** Frontend deployed from `main` on Vercel; hosted Supabase has 0001–0004;
the API host (Render) does not exist; 0005–0006 not applied to Supabase; preview builds point at a non-existent API.
Deployment blockers are excluded from the product score.

### Initial findings per area
**Core stability (85).** All suites green locally. Defects found earlier and fixed: two UI crashes on history clicks;
stale dev processes serving old code. No process supervision for local dev (documented commands only).

**Backend/API (82).** 60+ routes, consistent error envelope, pydantic validation, role gates. Gaps: no endpoint to list
a user's past assistant conversations (continuity only within one browser session).

**Frontend (78).** Every page uses the real API; loading/empty/error states via `<Async>`. Gaps: no conversation
history in the assistant; admin audit table not filterable; voice and human-forecast journeys not covered by e2e.

**Database (85).** RLS on every table, append-only triggers, hash-chained ledger, checksummed migration runner.
Gap: no concurrency test for simultaneous ledger appends.

**Security (82).** Cookie sessions, CSRF header check, rate-limited login, least-privilege `ss_api`, tenancy model
documented (single tenant per deployment), error-leak tests. No critical finding.

**Decision Intelligence (62).** Works well for *inventory/order-acceptance* proposals (Monte Carlo, precedents,
frozen evidence, outcome tracking, follow-ups). Gaps against criteria A:
- assumptions are not stated explicitly, and claims made *in the proposal* are never checked against records
  ("supplier is always on time", "we have plenty of stock") — it cannot challenge management;
- alternatives are prose, not compared quantitatively;
- promotion and supplier-change proposals get only a generic stock summary (not their own analysis);
- decisions with no product/supplier return "insufficient information" even when the topic is clear.

**Memory (78).** Seeded memory + contributed notes with epistemic status, citations, supersession, validity,
role visibility, dedup. Gap: cross-conversation continuity (no conversation list/resume; nothing an assistant
conversation learns can be saved as a note from the chat).

**Predictions (72).** Ledger, evaluation, scorecard (MAE/RMSE/WAPE/coverage/Brier/log loss/ECE/skill/drift), human vs
model tournament. Gaps: only demand, stockout and supplier-delay domains — no revenue/sales forecast; no ledger
concurrency test.

**Operational intelligence (75).** Stockout, supplier deterioration, margin, refunds, excess stock, backorders,
overdue commitments, demand anomalies, ticket surges, forecast risks; dedup/cooldown/escalation. Gaps: no
revenue-drop anomaly; no carrier/fulfilment late-delivery bottleneck signal.

**Scenarios (72).** Six kinds, fixed seeds, fingerprint, comparison, isolation from ledger. Gaps: no price change,
order cancellation or supplier-outage scenario.

**AI orchestration & voice (70).** 13 role-gated tools, deterministic planner, provider chain, breaker, cache, tool
trace audit, browser speech in/out. Gaps: no local-model (free) tier in the chain; voice untested end to end.

## Ranked backlog (initial)
1. Decision engine: explicit assumptions, claim challenges, quantified option comparison, promotion and
   supplier-change analyses. *(weight 15%)*
2. Revenue forecast domain in the ledger with evaluation and baselines.
3. Scenarios: price change, order cancellation, supplier outage.
4. Alerts: revenue drop, carrier late-delivery bottleneck.
5. Local model tier (OpenAI-compatible endpoint such as Ollama) — opt-in, free.
6. Conversation continuity: list/resume conversations; save an answer as a memory note.
7. Ledger concurrency test.
8. E2E: human forecast, voice fallback, audit history, new features.
9. Docs and final re-score.

## Progress
See the bottom of this file ("Final scorecard") and `docs/AUTONOMOUS_COMPLETION_LOG.md` (run 2).
