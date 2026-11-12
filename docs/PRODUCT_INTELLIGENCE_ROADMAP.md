# Product intelligence audit and roadmap

Status of the eight capabilities requested for SecondSeat's next stage, judged against the code as it stands
(commit history on `main`). "Exists" means implemented and covered by tests; "Partial" means a foundation exists.

| # | Capability | Status | What exists | Next step (priority) |
|---|---|---|---|---|
| 1 | Decision Intelligence Engine | **Exists (v1)** | `services/decision_room.py`: intent/entity/quantity/horizon parsing, Monte Carlo stock projection with the supplier's empirical delays, free-to-promise, verdicts, alternatives, uncertainty, missing information; frozen analysis + management decision/outcome columns | P1: parse more proposal types (price changes, supplier contracts) with the LLM *only* extracting structured fields, never figures |
| 2 | Evidence-backed root-cause analysis | **Exists (new tonight)** | `services/root_cause.py` + `GET /api/insights/root-cause/{product}` + assistant tool + UI card: stockout episodes → late POs, demand surge, promotions → backorders, late deliveries, tickets, memory. Reproduces the seeded Monsoon Linen Fest → Kaveri delay chain from records alone | P2: same pattern for late-delivery spikes and margin drops |
| 3 | Proactive risk detection | **Exists (v1)** | `ops.risks()`: stockout exposure ranked by revenue at risk, supplier deterioration (90d vs prior 90d), margin compression, refund growth, excess capital, backorders; overview observations; forecast alerts from the ledger | P1: persist detected risks with first-seen/resolved timestamps so their lifecycle can be audited |
| 4 | Decision memory and outcome tracking | **Exists** | 126 decisions with rationale/alternatives/expected vs actual outcome; decision reviews record final decision + later outcome (write-once by trigger) | P2: link a decision review's outcome back to the predictions it relied on |
| 5 | Prediction tournament (models, baselines, humans) | **Partial** | Every evaluation stores model *and* 2–3 baseline scores per prediction; summary shows per-domain comparisons and weekly error trends. No human forecasts yet | P1: `POST /api/predictions/human` (manager+) writing ledger rows with `model_version='human:<user>'`, scored by the same evaluator; leaderboard per domain. Needs a schema check that human rows use `origin='live'` and a future target |
| 6 | Executive intervention system | **Partial** | Decision Room verdicts and alternatives; overview risks; assistant answers proactively only when asked | P2: rule-driven interventions (e.g. "order > free-to-promise", "supplier on-time < 60% with open PO for an at-risk SKU") surfaced as dismissible, audited cards — never auto-executed |
| 7 | Continuous prediction verification and calibration | **Partial** | `ss.verify_ledger()` + UI "Verify now"; `evaluate_due()` is idempotent; calibration bins in the summary | P1: a scheduled job (Render cron or GitHub Action with a read/insert-only role) that runs `evaluate_due` and `verify_ledger` daily and records the result in `audit_events`; P2: recalibrate the stockout model (it is over-confident in the top bins) using only data before each cutoff |
| 8 | Organisational knowledge graph | **Partial** | `memory_items.entities` (typed entity references) + structural links (decision↔meeting↔commitment) used by memory detail and root cause | P3: materialised `ss.entity_edges` view (entity ↔ entity via co-occurrence and FK relations) and a graph endpoint; only once there is a concrete question it answers better than search |

## Implementation principles to keep
- Figures from SQL/deterministic Python; the LLM only routes and phrases.
- New predictive features write to the ledger through `forecasting.ledger` and are scored by `evaluation.evaluate_due`;
  never add an UPDATE path.
- Interventions advise; management decides; every intervention and response is audited.

## Known model weaknesses to address (from production scores)
- Demand: does not beat the all-history average on MAE/WAPE (better RMSE only).
- Stockout: good ranking, over-confident above 0.8.
- Supplier delay: probabilities never exceed ~0.4 — under-reacts to deteriorating suppliers; delay MAE worse than
  "trust the promised date" because it forecasts the mean, not the median.
