# Prediction evaluation: methodology, leakage controls and results

> **All numbers below come from a walk-forward replay on SYNTHETIC data** generated for the
> fictional demo organisation. They show that SecondSeat recorded forecasts *before* the outcomes
> existed and scored them independently against simple baselines. They are **not** real-world
> validation, and there is deliberately **no single "trust score"**: each domain is judged on
> its own proper metrics against its own baselines.

Code: `apps/api/secondseat/forecasting/` · tests: `apps/api/tests/test_forecasting.py`,
`apps/api/tests/test_ledger.py` · runner: `scripts/replay_predictions.py`.

## 1. What is predicted

| Domain | Entity | Target | Issued for (each weekly cutoff) | Model | Baselines |
|---|---|---|---|---|---|
| `demand` | product | units ordered over the next 7 days (+ central 80% interval) | top 60 SKUs by trailing-28-day revenue, plus the hero SKU `SKU-SHR-LIN-001` | DOW-adjusted damped-trend exponential smoothing | seasonal naive (same weekday last week), 28-day moving average, all-history average |
| `stockout` | product | P(available ≤ 0 on some day in the next 14 days) | up to 40 in-stock SKUs with the fewest days of cover | Monte Carlo: negative-binomial demand vs available + open POs with supplier-delay-adjusted arrival | climatology (pooled historical frequency), per-SKU historical base rate, planner "cover rule" (p=1 iff cover < 14 days) |
| `supplier_delay` | purchase order | P(PO not received by its promised date) and expected delay days | every PO open at the cutoff whose promised date is after the cutoff (first time seen; re-issued with `supersedes` if P(late) moves ≥ 0.15) | recency-weighted Beta-Binomial supplier late rate, shrunk to the pooled rate, with a shrunk "tight promise" odds adjustment | pooled historical base rate; "promised date" (p=0, delay 0 — taking the supplier at its word) |

Replay cadence: weekly cutoffs from `sim_start + 21 days` to `sim_as_of`; each forecast has
`data_cutoff = issued_as_of = cutoff 23:59:59 IST`, `origin = 'historical_replay'`, and a
target window starting the day after the cutoff. Only targets that end on/before `sim_as_of`
are issued in the replay, so every replay forecast is scoreable. Live forecasts
(`origin = 'live'`, `issue_live_forecasts(conn, sim_as_of)`) target the days after `sim_as_of`
and stay `awaiting_outcome`.

Every prediction stores its baselines (frozen at issue time) and an `evidence` array of the
key inputs (`{table, id?, label, value}`): trailing 28-day units, last-7-day units, available
stock, days of cover, open PO numbers with promised dates, the supplier's on-time record before
the cutoff, the model's chosen smoothing constant and residual quantiles.

## 2. Models

**Demand.** Daily units per SKU (IST calendar days, all orders placed whatever their later
status). Weekday factors come from the trailing 8 weeks and are shrunk towards the pooled
portfolio profile with weight `units/(units+20)`. The deseasonalised series is smoothed with
additive damped-trend ETS (β = 0.05, φ = 0.9, fixed a priori); α is picked at each cutoff
from {0.05, 0.1, 0.2, 0.3} by a rolling-origin backtest *inside the pre-cutoff history*
(six weekly origins, restricted to the SKUs being forecast at that cutoff). The 80% interval uses pooled empirical quantiles (10th/90th) of the
standardised backtest residuals `(A − F)/√(F+1)`, i.e. `[F + q10·√(F+1), F + q90·√(F+1)]`,
clipped at 0. Pre-launch days are ignored.

**Stockout.** 4,000 simulated 14-day paths per SKU. Daily demand ~ NegBin(mean = the demand
model's 14-day daily path, size k), k = pooled method-of-moments estimate from the trailing 28
days. Each open PO arrives on its promised day or, with the supplier-delay model's P(late),
`1 + Geometric` days later (mean = supplier's expected delay given late); POs already overdue
arrive after a fresh geometric wait. Replenishment the business will raise *after* the cutoff is
simulated from a reorder policy learned leak-free from the SKU's own last three POs before the
cutoff: the median stock position (available + inbound on the day before each PO), order qty and
promised lead (`products.reorder_point` is deliberately not read — it is a current value that was
changed during the period). One simulated reorder per path. Stockout = end-of-day stock ≤ 0 on any day.

**Supplier delay.** For each supplier, POs whose promised date is on/before the cutoff are
resolved as of the cutoff (late = not received by the promised date). Weights `0.5^(age/90 days)`;
supplier rate = (Σw·late + 5·pooled)/(Σw + 5). A pooled odds ratio for "tight" promises
(promised lead < 90% of the supplier's base lead time) is shrunk by n/(n+20) and halved.
Expected delay = P(late) × the supplier's recency-weighted mean delay given late (shrunk to the
pooled mean with strength 3).

**Tuning disclosure (read this).** The only per-cutoff data-driven choice (α) uses pre-cutoff
data. The fixed constants (β, φ, shrinkage strengths, 90-day half-life, 0.15 revision threshold)
were set before any run on the seeded data and never changed. **However, two structural changes
(v1.0 → v1.1) were made after seeing v1.0 replay results on the same synthetic window**:

1. *Demand interval pool*: v1.0 pooled backtest residuals over every SKU; most are slow movers, so
   intervals were too narrow for the top-revenue SKUs that are actually forecast (coverage 0.64,
   worsening with volume: 0.71 → 0.58 from lowest to highest forecast quartile). v1.1 restricts the
   backtest pool (and therefore also the α choice) to the forecast SKUs.
2. *Stockout replenishment*: v1.0 ignored POs raised after the cutoff although PO lead times are
   9–12 days (< the 14-day horizon). v1.1 adds the learned reorder policy above.

Both were motivated by a diagnosed mechanism, not by searching parameter values, and there was no
further iteration — but because they were chosen after looking at outcomes in this window, the v1.1
replay numbers are **optimistically biased** relative to a truly out-of-sample test. Only the
`origin='live'` forecasts (issued as of `sim_as_of`) are untouched by this. Change (1) traded a slightly
worse point MAE for much better coverage; change (2) made no material difference.

## 3. Leakage controls

* **Single read path.** Models never query the database. `forecasting.features.build_snapshot(conn, cutoff)`
  is the only loader; every statement is bound to the cutoff:
  * `orders.placed_at <= cutoff`
  * `inventory_snapshots.snapshot_date <= cutoff_date`
  * `purchase_orders.ordered_on <= cutoff_date`, and `received_on` is returned **only if ≤ cutoff_date**
    (otherwise the PO is "open"); `status` and `notes` are never read because they describe the PO's
    *current* state (e.g. a later cancellation)
  * products / suppliers only if launched / onboarded by the cutoff; mutable columns such as
    `lifecycle` are not read
* **Defensive re-check.** `assert_point_in_time` raises `LeakageError` if any returned row is dated
  after the cutoff.
* **Tests.** `test_every_feature_query_is_cutoff_bound` asserts every SQL statement carries the
  cutoff filters. `test_snapshot_unchanged_by_post_cutoff_data` builds the snapshot at C, then (as the
  owner, inside a rolled-back transaction) inserts orders one second after C, later snapshots, a new
  product launched after C, a new PO, and changes an existing PO's receipt date/status/notes — the
  snapshot is byte-for-byte identical; a single order one second *before* C does change it (the test is
  sensitive). `test_forecast_only_depends_on_past` shows the model output is a function of the prefix only.
* **Database guards.** `check (target_start > data_cutoff::date)` forbids "forecasting" an already
  observed day; the evaluation trigger refuses to score before `target_end`.
* **Known limitation.** Cancellation of POs and orders is not time-stamped in the schema. Demand is
  therefore defined as *units ordered* (cancellations included) in both features and actuals, and a
  cancelled PO is scored as "not delivered on time".

## 4. Scoring (independent of the models)

`forecasting.evaluation.evaluate_due(conn, observed_through)` scores every unevaluated
prediction whose `target_end ≤ observed_through`, computing actuals only from operational rows
observed by then, using the immutable prediction row (point, interval, probability and the
frozen baselines). Evaluator version: `evaluator-1.0`.

| Domain | Actual | Per-prediction metrics (`metrics` JSON) | Aggregates in the summary |
|---|---|---|---|
| demand | units ordered in the window | `abs_error`, `sq_error`, `actual_abs` (WAPE denominator), `covered`, `interval_score`, `interval_width`, and `abs_error`/`sq_error` per baseline | MAE, RMSE, WAPE = Σ\|e\|/Σ actual, coverage of the 80% interval, mean interval score |
| stockout | min available in the window; outcome = min ≤ 0 | `brier`, `outcome`, per-baseline `brier`, `observed_days` | Brier, Brier skill vs climatology, calibration (10 bins, non-empty only) |
| supplier_delay | delay days; outcome = not received by promised date | `brier`, per-baseline `brier`, `actual_delay_days`, `delay_censored`, `delay_abs_error` (model and baselines) | Brier, delay MAE (uncensored POs only), calibration |

Interval score (Gneiting & Raftery 2007) for the central 80% interval, α = 0.2:
`IS = (u − l) + (2/α)(l − y)·1[y < l] + (2/α)(y − u)·1[y > u]` (lower is better).
Brier = mean (p − y)². A stockout window needs at least half of its daily snapshots to be scored;
a PO not yet received at `observed_through` is late with a censored delay (excluded from MAE).

The weekly `error_trend` groups evaluated predictions by the ISO week of `target_end` and compares the
model with the **single best baseline over the whole period** (not the best per week, which would
cherry-pick).

## 5. Integrity guarantees — and their limits

* `ss.predictions` and `ss.prediction_evaluations` are append-only for the application role `ss_api`
  (no UPDATE/DELETE/TRUNCATE grants, and triggers that reject them anyway).
* `seq`, `prev_hash`, `hash` and `recorded_at` are assigned by a BEFORE INSERT trigger under an advisory
  lock; client-supplied values are overwritten (tested with forged values). `hash = sha256(canonical
  payload incl. prev_hash)`, so each row commits to the whole history before it.
* One evaluation per prediction (unique), never before the target window ends (trigger).
* `ss.verify_ledger()` recomputes every hash and link; `GET /api/predictions/verify` exposes it.

**Limits.** The database *owner* (or a superuser) can disable the triggers and rewrite rows — the
chain makes that **detectable, not impossible**: `test_tampering_by_owner_is_detected` edits one value
with the triggers disabled and `verify()` reports a `hash mismatch` at that seq. An owner who rewrites
an entire suffix of the chain consistently would pass `verify()`; detecting that requires anchoring the
head hash outside the database (e.g. periodically publishing `max(seq), hash`), which this demo does not
do. `recorded_at` is the database server clock. Historical-replay predictions are, by construction,
recorded *after* the business dates they simulate: their honesty rests on the cutoff-bound feature
loaders above, not on wall-clock time; only `origin = 'live'` predictions are genuinely made before
their outcomes exist.

## 6. Results (synthetic replay)

Run on the local seeded database (generator 1.0.0, seed 20261110, `sim_start` 2026-05-15,
`sim_as_of` 2026-11-10):

```
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:...@localhost:54330/postgres     --wipe-local-ledger --owner-url postgresql://postgres:...@localhost:54330/postgres --live
```

22 weekly cutoffs (2026-06-05 … 2026-11-03); **2,566 replay predictions, all 2,566 evaluated**, plus
**138 live predictions** (60 demand, 40 stockout, 38 PO delay) awaiting outcome. `verify_ledger()`:
2,704 predictions, 2,566 evaluations, **chain verified, 0 problems**. Runtime ≈ 11 s locally,
dominated by model fitting. Each cutoff makes about 9 read queries plus one pipelined `executemany`,
so at about 100 ms round-trip time the estimate is about 1 minute (not measured against the remote DB).

### Demand — 1,320 evaluated (7-day units, targets ending 2026-06-12 … 2026-11-06)

| | MAE | RMSE | WAPE | 80% coverage | mean interval score |
|---|---|---|---|---|---|
| **model v1.1** | 6.69 | **10.87** | 0.367 | 0.754 | 35.9 |
| historical average | **6.67** | 11.27 | **0.366** | – | – |
| 28-day moving average | 6.96 | 11.32 | 0.381 | – | – |
| seasonal naive | 8.11 | 12.37 | 0.445 | – | – |

**Honest reading:** the model does *not* beat the all-history average on MAE/WAPE (it is 0.3% worse).
It is better on RMSE (fewer large misses, e.g. during the October festival ramp), and better than the
28-day average and seasonal naive on every metric. Its 80% intervals cover 75%, which is slightly too
narrow. Hero SKU `SKU-SHR-LIN-001`: 23 forecasts, MAE 21.5 units/week, coverage 0.73.

### Stockout — 840 evaluated (P(stockout within 14 days), 40 lowest-cover in-stock SKUs per cutoff)

| | Brier |
|---|---|
| **model v1.1** | **0.161** (skill vs climatology +0.17) |
| climatology | 0.193 |
| per-SKU historical base rate | 0.198 |
| cover rule (p = 1 iff cover < 14 d) | 0.464 |

Observed stockout rate in the scored set is 0.20 (PO late rate: 0.19). The model is **over-confident at the high end**:
calibration bins (mean predicted → observed, n): 0.03→0.05 (318), 0.15→0.16 (105), 0.25→0.12 (66),
0.36→0.25 (60), 0.44→0.24 (54), 0.55→0.19 (58), 0.65→0.36 (53), 0.74→0.35 (26), 0.84→0.54 (46),
0.97→0.70 (54). It ranks risk well and beats every baseline, but its probabilities above about 0.3 should be
read as "high risk", not taken at face value.

### Purchase-order delay — 406 evaluated (one forecast per PO open at a cutoff)

| | Brier | delay MAE (days, 399 uncensored) |
|---|---|---|
| **model v1.1** | **0.150** | 1.16 |
| pooled historical base rate | 0.154 | 1.21 |
| "promised date" (p = 0, delay 0) | 0.187 | **0.78** |

**Honest reading:** the supplier-specific model is only marginally better than the pooled base rate
on Brier. On delay MAE it loses to simply trusting the promised date. That is expected for a mean
forecast scored by MAE when most POs arrive on time: the MAE-optimal point is the median, which is 0.
The model reports *expected* delay days by design. Its probabilities are compressed (all below 0.4), and the
small 0.3–0.4 bin (n = 7) was late 71% of the time, so it under-reacts to suppliers that are deteriorating.
No PO's P(late) moved by ≥ 0.15 between cutoffs, so the replay issued no `supersedes` revisions.

### v1.0 (before the post-hoc changes)

Same pipeline on a scratch copy seeded by an earlier build of the same generator (21,374 vs 21,409
orders): demand MAE 6.51 vs historical average 6.55, RMSE 10.73, 80% coverage **0.64**, interval
score 36.7; stockout Brier 0.163 vs climatology 0.213; PO delay Brier 0.143 vs base rate 0.143. Not
directly comparable to the table above (slightly different data), and kept here for transparency.

## 7. Additional honesty measures (v1.2)
- **Log loss** for stockout and supplier-delay (model and every probability baseline). Probabilities are clipped to
  [0.001, 0.999] so a deterministic 0/1 baseline gets a large but finite penalty.
- **Expected calibration error** = Σ nᵢ·|mean predictedᵢ − observedᵢ| / N over the 10 non-empty bins.
- **Mean interval width** of the 80% demand interval, reported next to coverage and interval score.
- **Assessment**: on the domain's primary metric (MAE / Brier, lower is better) the model is compared with the single
  best baseline: skill = 1 − model/baseline; > +2% → `model_better`, < −2% → `baseline_better`, otherwise
  `no_material_difference`. On the current local replay: demand `no_material_difference` (skill −0.3% vs historical
  average), stockout `model_better` (+16.7% vs climatology), supplier delay `model_better` (+2.5%, marginal).
- **Drift**: evaluated forecasts are split at the median target date; skill in the later half vs the earlier half
  (±5 points → `degrading` / `improving`, else `stable`). Requires ≥ 40 evaluations.
- Every domain shows `sample_note` (n and evaluation window). Human forecasts remain excluded from model metrics.

## 8. Revenue domain (v1.3)
**What:** company-wide revenue (sum of order line totals, all orders placed whatever their later status — the same
definition the demand domain uses for units) over the 7 days after the cutoff, IST calendar days. One forecast per cutoff.
**Model (`revenue-dow-damped-ets-1.0`):** day-of-week adjusted damped-trend ETS on the daily revenue series; the smoothing
constant is chosen by a rolling-origin backtest inside the pre-cutoff history. The 80% interval multiplies the point
forecast by the 10th/90th percentiles of actual/forecast ratios from that backtest (≥ 6 origins, else ±20%).
**Baselines:** seasonal naive, 28-day moving average, historical average (the demand baselines on the revenue series).
**Backfill:** added after the original replay, so `--backfill-domain revenue` issued forecasts at the 20 existing replay
cutoffs from point-in-time snapshots (2 earliest cutoffs had < 35 days of history and were skipped). `recorded_at` is the real
insertion time, so the ledger shows these were written later than their `issued_as_of`.

**Result (local synthetic replay, 20 evaluated, targets ending 2026-06-26 … 2026-11-06):**

| | MAE (₹) | RMSE (₹) | WAPE | 80% coverage |
|---|---:|---:|---:|---:|
| Model | 6.64 L | 8.98 L | 16.1% | 55% |
| 28-day moving average | **5.92 L** | **8.20 L** | **14.4%** | — |
| Historical average | 6.77 L | 10.04 L | 16.5% | — |
| Seasonal naive | 7.10 L | 9.16 L | 17.3% | — |

The model is **worse than the 28-day moving average** and its interval under-covers (55% vs 80% nominal); the scorecard
reports `baseline_better`. Twenty forecasts is a small sample. The model was not tuned on these results.
