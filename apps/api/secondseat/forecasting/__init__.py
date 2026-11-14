"""SecondSeat forecasting and predictive accountability.

Modules
-------
features    the only database read path for models; every loader takes a cutoff and
            never returns information recorded after it (anti-leakage boundary)
models      pure numpy forecasters, probability models and baselines
ledger      append-only, hash-chained prediction ledger (ss.predictions / ss.prediction_evaluations)
evaluation  scores predictions whose target window has fully elapsed, from data only
replay      historical walk-forward replay and live forecast issuance
summary     model-vs-baseline scorecard for GET /api/predictions/summary
"""

MODEL_VERSIONS = {
    # 1.2: the historical average, because the damped-ETS model (1.1) did not beat it on chronological
    # validation (docs/PREDICTION_INTELLIGENCE_REPORT.md). 1.1 is still recorded as a challenger baseline.
    "demand": "demand-hist-avg-1.2",
    # 1.2: the 1.1 Monte Carlo probability, Platt-recalibrated on the org's earlier forecasts whose outcome was known at
    # the cutoff (1.1 was over-confident on both orgs; credibility study in docs/PREDICTION_INTELLIGENCE_REPORT.md).
    # The raw probability is recorded as the baseline ``mc_uncalibrated`` so the ledger keeps scoring it.
    "stockout": "stockout-mc-platt-1.2",
    "supplier_delay": "supdelay-beta-recency-1.0",
    "revenue": "revenue-ma28-aci-1.3",   # earlier 1.0 / 1.2 rows stay in the ledger unchanged
}
EVALUATOR_VERSION = "evaluator-1.0"
