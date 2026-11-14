# SecondSeat × WovenWhale: final readiness report (15 Nov 2026)

**Labels:** VERIFIED = demonstrated with evidence in this phase · UNVERIFIED = implemented or claimed but not demonstrated · BLOCKED = not possible within the constraints · FAILED = attempted and did not work.

## Release boundary
| Item | Status |
|---|---|
| PR #6 open, not merged, CI green at `b375542` (start of phase) | VERIFIED |
| No deploy, no production migration (0008/0009 not applied to production), no new Supabase project, production Saanjh data untouched | VERIFIED (no production connection was opened in this phase) |
| Blocked cleanup SQL not executed, by any route | VERIFIED |
| Process on port 3100 not touched | VERIFIED (the only processes stopped were my own servers on 3102 and 8011) |
| No money spent, no paid API or LLM (`LLM_PROVIDER=none`) | VERIFIED |

## 1. Clean-database test
- **Setup:** a new disposable database `saanjh_clean_disposable` was created locally. It got the shim and migrations 0001–0009, the Saanjh generator, demo users and the ledger replay. The existing local Saanjh copy wasn't cleaned or reseeded.
- `test_empty_0008_sources_are_explicit_not_invented`: **PASSED** (VERIFIED).
- **Full backend suite with the clean database as the default organisation:** 316 passed, 0 skipped at the start of the phase; **332 passed, 0 skipped** at the end (VERIFIED).
- **On the existing local Saanjh copy:** 331 passed, 1 skipped (the same probe-data skip as before) (VERIFIED). These test runs add application records (conversations, audit events, scenario runs, alert scans) to that copy, as all earlier test runs did. Its business and probe rows were not changed.
- **Kept for reuse:** the disposable database is used as the clean default organisation for the demo and regression. It is rebuildable with `scripts/reset_demo_org.py --db saanjh_clean_disposable`.

## 2. Manual UI inspection: defects found and fixed
**Pages inspected:** login and organisation selection, Overview, Business (Overview, Products, Customers, Marketing, Decisions and decision detail), Assistant, Predictions, Memory, Early warnings, and Saanjh after switching organisation (no WovenWhale data; "not recorded" shown instead of zeros).

| # | Defect | Fix | Status |
|---|---|---|---|
| 1 | Organisation names truncated in the login picker | Names wrap | VERIFIED (screenshot) |
| 2 | Overview "Revenue" (= net sales) disagreed with Business "Net revenue" (after refunds); "Gross margin" 47.2% vs 45.2% with no basis | Tiles labelled "Net sales", "Gross margin (on net sales)" and "Gross margin (on net revenue)" | VERIFIED (screenshot) |
| 3 | 74 commitments of decisions with measured outcomes still open or missed (e.g. "report the measured result" open on a decision already marked a success) | Generator fixed; validator check added; dataset regenerated | VERIFIED (validator 110/1/0) |
| 4 | A growing operating loss shown as "+2.7%" in green | Percentage change divides by the magnitude of the base; regression test | VERIFIED |
| 5 | Revenue metrics shown as raw floats ("138428.302") | Grouped integers for large values | VERIFIED (build) |
| 6 | Revenue verdict on n=20 shown without a sample warning | `small_sample` flag plus an "Insufficient evidence: small sample" badge (under 50 evaluated) | VERIFIED (API test; UI build) |
| 7 | Alert "Support tickets rising: positive feedback" | Positive feedback excluded from surge alerts; regression test | VERIFIED |
| 8 | Escalated tickets open for up to 166 days | Generator fixed (none open beyond 30 days); validator check | VERIFIED |

Found but **not fixed** (out of bounds): the Saanjh generator writes same-day shipments with `shipped_at` before `placed_at` (5,883 rows; production has the same property). It's documented in `WOVENWHALE_LIMITATIONS.md`.

Intermittently, browser screenshots timed out because the machine was short of memory. The flows are covered by Playwright (29/29). The inspection is UNVERIFIED for the Operations, Logistics, Incidents, Scenarios and Voice pages at full manual depth; Playwright covers their main journeys.

## 3. Assistant as the centrepiece
I asked the 10 cross-department demo questions and reviewed every answer by hand. Retrieval and presentation fixes, all general rather than question-specific:
- **Lead answer first:** a false premise is answered directly ("Direct answer: net sales did not decline … what did weaken: AOV −20.8%, discount rate 5.8% → 15.1%").
- **Category-aware decision queries:** "which supplier decision…" now returns only `supplier_selection` decisions.
- **New `get_relevant_precedents` tool:** finds past decisions about the same product, supplier or category as today's top risks, with outcome and lesson.
- **Cross-department routes:**
  - delivery delays and churn: courier + support + retention;
  - products destroying contribution margin: says per-product contribution isn't recorded;
  - campaign profitability: ranked by ROAS with a minimum-sample rule (₹10,000 spend and 10 new customers), stating that lifetime profit per customer isn't computed;
  - causes of stockout risk: shows per-SKU cause details.
- **"Contradicted assumptions":** limited to statements made in decision discussions, most recent first.

**Result:** the strict evaluation is now **120 questions** (the 10 cross-department questions added). **120/120 pass** (VERIFIED) — 20 business intelligence, 15 memory, 15 decision, 15 predictive, 15 operational, 15 executive, 10 cross-department and 15 adversarial.

## 4. Predictive credibility (synthetic, point-in-time replay)
- **Study:** `scripts/study_forecast_credibility.py` is read-only, has a pre-registered development/test split and decision rule, and runs on both organisations. Details are in `PREDICTION_INTELLIGENCE_REPORT.md` §Credibility study.
- **Disclosure:** the candidate families were chosen after looking at the full ledger, so the test half is out-of-sample for the fitted parameters only.

| Domain | Decision | Evidence |
|---|---|---|
| Stockout | **Adopted `stockout-mc-platt-1.2`** (Platt recalibration of the Monte Carlo probability; cutoff-bound refit; raw probability kept as baseline `mc_uncalibrated`) | Test-half Brier skill vs best baseline +31% (WovenWhale) and +27% (Saanjh). In the rebuilt replay: Saanjh +18% vs the best baseline (now the raw model); WovenWhale −11.5% overall vs climatology, but **+27% in the later half**. Early cutoffs have too little calibration history and fall back to the raw probability. VERIFIED |
| Demand | Kept `demand-hist-avg-1.2` | No candidate passed on both organisations. WovenWhale's loss is growth lag (damped ETS is better on its test half); Saanjh's average is best. Open item. VERIFIED |
| Supplier delay | Kept | AUC 0.51–0.59; lateness isn't predictable from pre-cutoff data. VERIFIED |
| Revenue | Kept MA28; flagged **insufficient evidence** | n = 20 per organisation; bootstrap intervals cross zero, with opposite directions on the two organisations. VERIFIED |

- **Ledger integrity:** both rebuilt databases verify (WovenWhale: 2,795 predictions, 2,618 evaluations; Saanjh clean: 2,726, 2,588) (VERIFIED).
- **Leakage:** the leakage test passes (forecasts identical when future rows are removed) (VERIFIED).
- **Production impact:** the Saanjh production ledger still has 1.1 rows. The new version would affect only new live forecasts after a deploy, which didn't happen (UNVERIFIED in production by design).

## 5. Demonstration
| Item | Status |
|---|---|
| Demo script and presentation narrative (`SECONDSEAT_HACKATHON_DEMO_SCRIPT.md`) | VERIFIED |
| Judge Q&A (`SECONDSEAT_JUDGE_QA.md`) | VERIFIED: answers match implemented behaviour |
| Clean snapshot `.demo/wovenwhale_clean.dump` (git-ignored) | VERIFIED: test-restored into a scratch database, validator 110/1/0, scratch database dropped |
| Reproducible reset `scripts/reset_demo_org.py` (local and allow-listed only) | VERIFIED: used to rebuild both demo databases |
| Known demo logins (local password set at reset; not stored in the repo) | VERIFIED |
| Pretested question sequence (all 120 in the evaluation) | VERIFIED |
| Backup recording `secondseat_wovenwhale_demo_backup.gif` (browser download, 10 frames: login, Business overview, assistant evidence, Predictions) | VERIFIED: short, not a full walkthrough |
| End-to-end scenario rehearsal `scripts/rehearse_wovenwhale.py`: campaign → decline → supplier delay → ledger warning → explanation (now naming the supplier on the late POs) → alternatives → comparison → recorded decision → isolated 14-day advance (169 evaluations, rolled back) → evaluated predictions → memory lesson → precedent in a later question | **12/12 VERIFIED** |
| Step 9 (advance the timeline) available in the UI | Not available: CLI only (`simulate_business_week.py`). The demo uses the historical July evaluation for step 10. Documented. |

## 6. Final regression (end of phase)
| Suite | Result | Status |
|---|---|---|
| Backend pytest, clean default org + WovenWhale | **332 passed, 0 skipped, 0 failed** | VERIFIED |
| Backend pytest, existing local Saanjh copy + WovenWhale | 331 passed, 1 skipped (probe data) | VERIFIED |
| Organisation isolation (included) | 23 tests pass | VERIFIED |
| Forecast calibration tests (included) | 9 pass | VERIFIED |
| Web lint / tsc / Vitest | clean / clean / 23 passed | VERIFIED |
| Web production build | succeeds | VERIFIED |
| Playwright (rebuilt app, both orgs) | **29 passed** | VERIFIED |
| Assistant evaluation | **120/120** | VERIFIED |
| Dataset validator (WovenWhale) | **110 pass, 1 warn, 0 fail**; fingerprint `ff62d503…fd865712e`, 189,227 rows | VERIFIED |
| Ledger integrity (both local organisations) | chain verified, 0 problems | VERIFIED |
| End-to-end rehearsal | 12/12 | VERIFIED |
| CI on the updated PR | see the PR checks after push | (reported at hand-off) |

## Remaining limitations
- **BLOCKED:** a production WovenWhale database (project creation denied), and therefore production smoke tests for WovenWhale.
- **BLOCKED:** cleaning the local Saanjh copy (cleanup SQL denied).
- **UNVERIFIED:** voice on a physical device; LLM-provider mode (deliberately off).
- **FAILED:** none outstanding.
- **Known model and data limits:** see `WOVENWHALE_LIMITATIONS.md` (demand on WovenWhale, revenue sample, Saanjh timestamp quirk, CLI-only time advance, config-based organisation slots).
