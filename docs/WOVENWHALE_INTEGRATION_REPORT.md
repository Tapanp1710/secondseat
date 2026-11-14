# SecondSeat × WovenWhale: integration report (14 Nov 2026)

> **Superseded figures:** this report describes PR #6 at `b375542`. For the readiness phase (regenerated dataset, stockout
> calibration `stockout-mc-platt-1.2`, 120-question evaluation, 325 backend tests) see `SECONDSEAT_FINAL_READINESS_REPORT.md`.

**Scope:**
- A fictional WovenWhale (Simulated) business is generated into its own isolated database.
- The same SecondSeat deployment serves it next to the default organisation, through database-per-organisation routing.
- The existing assistant, forecasting ledger, alerts, decision review and memory now work on it.

All data is synthetic. Only WovenWhale's business-domain concepts were used (handwoven menswear D2C, couriers, COD/prepaid, a 14-day return window). No WovenWhale code, records or personal data were copied (reference: `WOVENWHALE_DOMAIN_MAPPING.md`).

## Status

| Item | Status |
|---|---|
| Migrations 0008 (business extensions) and 0009 (`marketing_spend` scenario kind) | Applied to both local databases with checksums matching. Additive only: new tables and nullable/defaulted columns, RLS on every table, views `security_invoker`, `ss_api` SELECT-only on new tables |
| Generator `database/seed/wovenwhale` | Generated and loaded locally: seed 20261110, 2026-05-13..2026-11-10, 189,242 rows. Reproducible (dry-run regeneration gives identical per-table SHA-256) |
| Validation | 108 pass, 1 warn, 0 fail (`docs/wovenwhale_data_quality.json`). Finance reconciles exactly |
| Org routing (`orgs.py`, `db.py`, `auth.py`) | Tested with two organisations: 23 isolation tests, including 8 adversarial |
| Business endpoints `/api/business/*`, `/api/memory/discussions` | Tested |
| Assistant tools and planner | 110/110 strict evaluation questions pass |
| Leakage-free backtesting | Tested: historical forecasts identical with future rows removed; ledger `verify_ledger` 0 problems |
| End-to-end rehearsal | 12/12 steps on real records |
| Web demo (org picker, Business section, labelled assistant replies) | lint, tsc, 23 unit tests, build and 29 Playwright tests pass against the local API with both orgs |
| Production deployment of WovenWhale | **Blocked**: no isolated production database (project creation denied). Production code is backward compatible; `DATABASE_URL_WOVENWHALE` is unset |

## Integration work beyond the agents' reports
Each agent's report was checked against the code and the data rather than taken at face value. These are the changes made during integration:
- **Contract alignment.** The decision `details` keys now match: `lessons_learned`, `chosen_option`, `rejected_alternatives`, `review_on`, `expected_financial_impact_inr`, `outcome_evidence`. The generator's outcome classes (success/partial/failed/unevaluable/reversed/obsolete) are accepted by the API filters and the assistant, and `category` was added by the generator.
- **Migration 0009.** Lets the hypothetical `marketing_spend` scenario be persisted to `scenario_runs`. Before this it was computed but not stored.
- **Assistant defects** found by the strict evaluation, all fixed with regression tests:
  1. Planner routing: about 40 paraphrased finance, decision, support, incident, marketing and courier questions fell through to memory search only. Broader intent routes were added; the figures still come only from the tools.
  2. Questions about periods outside the records (e.g. "Diwali 2027", "December 2026") were answered from unrelated data. Now: `explain_data_limits` states the recorded period.
  3. "Why did we decide to open a store in Dubai?" returned an unrelated decision ("store credit") as the answer. A relevance threshold was added for decision and memory retrieval.
  4. A product question matched an unrelated supplier on the single word "Indigo". A supplier's first word now counts only if no product name uses it.
  5. The stockout root-cause tool blamed the product's **current** supplier for late POs placed with its **previous** supplier. It now names the supplier on the purchase orders.
  6. Memory evidence cited non-existent rows (e.g. `customers#hv-lapse`, table `objectives`). The assistant now cites the memory item itself when no source row exists.
  7. A request for customer emails got an unrelated memory answer. Now it is declined explicitly.
  8. A question naming the other organisation silently returned this organisation's figures. Now it is declined explicitly ("I can only access …").
  9. A false premise about a courier wasn't challenged. Now it gets "the records say otherwise", with the late rates.
  10. An escaping slip left literal backspace characters in the date guard's regular expressions. Found by testing and fixed; sources were checked for any others.

## Predictive accountability on WovenWhale (synthetic point-in-time replay; ledger evaluations)

| Domain | Evaluated | Production model | Best baseline | Verdict |
|---|---:|---|---|---|
| Demand (`demand-hist-avg-1.2`) | 1,304 | MAE 4.92, RMSE 7.91, WAPE 0.417, 80% coverage 0.758 | damped-ETS challenger MAE 4.57, WAPE 0.387 | baseline better (skill −7.7%) |
| Stockout (`stockout-mc-nb-1.1`) | 840 | Brier 0.089, log-loss 0.316 | climatology Brier 0.063 | baseline better (skill −42%) |
| Supplier delay (`supdelay-beta-recency-1.0`) | 454 | Brier 0.136, delay MAE 1.13 d | historical base rate Brier 0.135 | no material difference |
| Revenue (`revenue-ma28-aci-1.3`) | 20 | MAE ₹1,38,428, WAPE 0.169, 80% coverage 0.65 | seasonal naive MAE ₹1,15,692 | baseline better (skill −20%; n = 20) |

- **No predictive superiority is claimed.** On Saanjh the historical average beat damped ETS for demand; on WovenWhale the opposite holds. The per-version scorecard and the recorded challenger make that visible.
- **No model was retuned for WovenWhale:** that would be post-hoc.
- **The stockout model's miss is shown in the rehearsal:** for the July Ikat stockout it said 1.5% a week before (Brier 0.97) and 100% once 3 units were left.
- **Leakage:** `test_wovenwhale_leakage.py` deletes every record after 15 Sep inside a rolled-back transaction, and the forecasts at that cutoff are identical. The validator confirms targets start after the data cutoff and evaluations happen only after target end and no later than `sim_as_of`.
- **Ledger:** 2,795 predictions and 2,618 evaluations, hash chain verified.

## Tests

| Suite | Before this work | Now |
|---|---|---|
| Backend (pytest, both orgs configured) | 181 passed | **315 passed, 1 skipped** (skip: local Saanjh copy holds probe rows; see limitations) |
| WovenWhale dataset tests | — | 37 (included above) |
| Org isolation | — | 23 (included above) |
| Assistant business, regression and leakage tests | — | included above |
| Assistant evaluation (`scripts/evaluate_assistant.py`) | — | **110/110** (20 BI, 15 memory, 15 decision, 15 predictive, 15 operational, 15 executive, 15 adversarial) |
| Web unit (Vitest) | 11 | **23** |
| Web lint / tsc / build | clean | clean |
| Playwright (local, both orgs) | 28 | **29 passed** (incl. the WovenWhale journey) |
| Validator (WovenWhale) | — | 108 pass / 1 warn / 0 fail |
| Rehearsal | — | 12/12 |

## Databases used
- `localhost:54330/wovenwhale`: the isolated WovenWhale organisation (generated, validated, used for every WovenWhale test).
- `localhost:54330/postgres`: the local Saanjh copy (organisation B for isolation tests).
- **Production Supabase (Saanjh):** not touched. No migration was applied there and no rows were written. Migrations 0008/0009 must be applied (additive) before this branch is deployed; see `RELEASE_HANDOFF.md`.

Related documents: `WOVENWHALE_DATA_QUALITY_REPORT.md`, `WOVENWHALE_TENANT_ISOLATION.md`, `WOVENWHALE_ASSISTANT_EVALUATION.md`, `WOVENWHALE_DEMO_RUNBOOK.md`, `WOVENWHALE_LIMITATIONS.md`, `WOVENWHALE_DATA_DICTIONARY.md`, `WOVENWHALE_DOMAIN_MAPPING.md`, `WOVENWHALE_IMPORT.md`.
