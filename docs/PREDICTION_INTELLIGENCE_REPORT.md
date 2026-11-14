# Prediction intelligence report (14 Nov 2026)

Question asked of every model: **does it beat a simple baseline on data it has not seen?** Where it does not, the
baseline is used in production. Historical ledger rows are never modified; new versions only affect new forecasts.

## Revenue (company-wide, next 7 days)
**Method.** `scripts/evaluate_revenue_models.py` (read-only):
- 117 daily forecast origins from 2026-07-09 to 2026-11-02, horizon 7 days.
- Each origin sees only revenue recorded on or before it.
- Chronological split: development (58 origins, to 2026-09-04) and test (59 origins, from 2026-09-05).
- Neighbouring 7-day targets overlap, so the effective test sample is nearer 59/7 ≈ 8 independent weeks.

**Point forecasts (MAE in ₹; test bias = actual − forecast as % of actual).**

| Method | Dev MAE | Test MAE | Test RMSE | Test WAPE | Test bias |
|---|---:|---:|---:|---:|---:|
| historical average (best on dev) | 419,279 | 1,042,174 | 1,417,218 | 22.3% | +20.8% |
| 56-day MA | 437,811 | 934,520 | 1,262,855 | 20.0% | +15.2% |
| ensemble (MA14, MA28, damped ETS α0.1; fixed a priori) | 481,302 | 844,533 | 1,130,694 | 18.1% | +8.5% |
| **28-day MA (production)** | 485,968 | **819,231** | 1,133,631 | **17.6%** | +11.2% |
| damped ETS α0.1 | 487,269 | 852,288 | 1,129,569 | 18.3% | +7.2% |
| 14-day MA | 497,850 | 904,073 | 1,202,503 | 19.4% | +7.2% |
| rolling "recent best" selection | 516,753 | 961,427 | 1,299,729 | 20.6% | +9.5% |
| naive last week / 7-day MA | 578,144 | 935,631 | 1,201,731 | 20.1% | +6.3% |

**Findings**
- **Choosing on development does not transfer.** The historical average wins development and is the worst on test. Revenue rose through Sept–Nov, and every method under-forecasts the test half.
- **No method is reliably better than the 28-day MA** across both halves. The production point forecast is unchanged; no model "improvement" is claimed.
- **Adaptive selection** (rolling "recent best", and v1.1 earlier) is worse than its components; it chases noise.

**Intervals (nominal 80%) for the 28-day MA.**

| Variant | Dev coverage | Dev width | Test coverage | Test width |
|---|---:|---:|---:|---:|
| static symmetric conformal, 120-day window (v1.2) | 53% | ±11% | 66% | ±20% |
| static symmetric conformal, 56-day window | 60% | ±12% | 75% | ±25% |
| static asymmetric conformal (signed errors) | 40–43% | ±12–13% | 59–69% | ±21–29% |
| **adaptive conformal (ACI), 120-day window, γ=0.05 (v1.3)** | **64%** | ±17% | **71%** | ±31% |

**Decision.** ACI was chosen by the pre-set rule (development coverage closest to 80%), and it improves on v1.2 in **both** halves. The cost is wider, more honest intervals. It still **under-covers**, and the forecast evidence says so. Production version: `revenue-ma28-aci-1.3`.

## Demand (per SKU, next 7 days)
**Diagnosis** (1,320 evaluated replay forecasts of `demand-dow-damped-ets-1.1`; MAE in units).

| Slice | n | Model | Historical average | Notes |
|---|---:|---:|---:|---|
| all | 1320 | 6.69 | **6.67** | production scorecard: `baseline_better` |
| low / mid volume | 455 / 430 | 3.94 / 5.83 | **3.85 / 5.64** | noise |
| high volume | 435 | **10.43** | 10.65 | only tier the model wins |
| promotion in the week before the cutoff, none in target | 133 | 7.71 | **5.60** | model carries promo spikes forward (bias +5.6) |
| stock-out at the cutoff | 30 | 13.08 | **9.90** | censored sales; model over-forecasts (bias +8.4) |
| October (sustained growth) | 300 | **9.14** | 10.25 | average lags growth (bias −7.1) |

The in-history smoothing search picked α = 0.05, the flattest value on its grid, at every origin. The model was already converging on an average.

**Walk-forward** (19 weekly cutoffs × top-60 SKUs; development = 9 cutoffs, n=540; test = 10 cutoffs, n=600).

| Method | Dev MAE | Test MAE | Test WAPE | Test 80% coverage |
|---|---:|---:|---:|---:|
| **historical average (best on dev)** | **5.829** | 7.512 | 0.367 | 0.768 |
| damped ETS model (1.1) | 6.290 | 7.401 | 0.361 | 0.762 |
| MA56 / MA28 / MA14 | 6.019 / 6.651 / 7.401 | 7.561 / 7.876 / 8.341 | — | ~0.76 |
| blend 0.25·model + 0.75·average | 5.898 | 7.294 | 0.356 | 0.773 |
| per-SKU recent-best selection | 6.39–6.46 | 7.62–7.80 | — | ~0.75 |

- **Test difference is not material.** The model is 1.5% better than the average on test, but a bootstrap over the 10 test cutoffs gives −15.8% to +19.8%, and the model wins only 4 of 10 cutoffs.
- **Decision:** production demand becomes `demand-hist-avg-1.2`, the historical average. It is simpler, more explainable, best on development, and no worse in any material, measured way.
- **The blend is not adopted.** It led on test, but choosing it now would be post-hoc; it should be re-tested on the next block of cutoffs.
- **The retired model stays accountable.** It is now recorded with every new demand forecast as the baseline `damped_ets_challenger`, so the ledger keeps measuring whether the switch was right.
- **The stock-out model is unchanged.** It still uses the damped-ETS level and negative-binomial size; it beats climatology (Brier skill +17% locally).

## Accountability changes
- **Per-version scorecard.** `by_model_version` in `/api/predictions/summary`, shown in the Predictions UI, scores each model version separately against the same baseline. A model switch never blends old and new track records.
- **Honest interval labels.** Revenue and demand evidence call the interval *nominal* and state the measured coverage.
- **Unchanged guarantees.** The ledger is append-only and hash-chained; `verify_ledger` reports 0 problems in production.

## What production cannot yet show (structural)
Production data is a fixed synthetic snapshot, with `sim_as_of = 2026-11-10`. Live forecasts target 11–17 Nov, and no operational data for those days will arrive, so **live forecasts cannot be evaluated** until real data flows in or the simulation clock advances. Every scorecard figure above comes from point-in-time replays. The loop "prediction → outcome → evaluation" is implemented and tested, but **pending real-world evidence**.

## Release status (verified 14 Nov 2026, ~13:45 UTC)
| Change | Status |
|---|---|
| demand-hist-avg-1.2, revenue-ma28-aci-1.3, per-version scorecard, decision sensitivity | Merged (`7f6b14c`, PR #3, CI green on `144e46f`), deployed (Render + Vercel production on `7f6b14c`), production verified (smoke 44/44; feature checks 20/20) |
| New model versions issuing live forecasts in production | **Pending**: live issuance is idempotent per cutoff and the production cutoff (11-10) already has forecasts, so v1.2 demand / v1.3 revenue rows will appear only when `sim_as_of` advances (see "What production cannot yet show"). The scorecard currently shows only `demand-dow-damped-ets-1.1` replay history. |
