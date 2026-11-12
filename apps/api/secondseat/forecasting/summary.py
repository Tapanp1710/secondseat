"""Model-vs-baseline scorecard (GET /api/predictions/summary)."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .ledger import verify
from .models import calibration_bins

DISCLAIMER = (
    "These results come from a walk-forward replay on SYNTHETIC data generated for this demo "
    "organisation. They show that forecasts were recorded before outcomes and scored independently "
    "against simple baselines; they are not real-world validation. Metrics are reported per domain "
    "against baselines - there is deliberately no single universal trust score."
)

LABELS = {"demand": "7-day SKU demand", "stockout": "14-day stockout risk", "supplier_delay": "Purchase-order delay"}
METRIC_NAMES = {
    "demand": ["mae", "rmse", "wape", "coverage_80", "mean_interval_score"],
    "stockout": ["brier", "brier_skill_vs_climatology"],
    "supplier_delay": ["brier", "delay_mae"],
}
PRIMARY = {"demand": "mae", "stockout": "brier", "supplier_delay": "brier"}

_ROWS = text("""
    select p.domain, p.origin, p.target_end, p.predicted_prob::float8 as prob, e.metrics, e.actual_outcome,
           (e.id is not null) as evaluated, p.model_version, p.entity_id, p.target_start
    from ss.predictions p left join ss.prediction_evaluations e on e.prediction_id = p.id""")


def _clean(v):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), 4)


def _demand_metrics(ms: list[dict], key=None) -> dict:
    """key=None → model metrics; key=name → that baseline's metrics."""
    if key is None:
        ae = np.array([m["abs_error"] for m in ms], float)
        se = np.array([m["sq_error"] for m in ms], float)
    else:
        sub = [m["baselines"][key] for m in ms if key in m.get("baselines", {})]
        ae = np.array([b["abs_error"] for b in sub], float)
        se = np.array([b["sq_error"] for b in sub], float)
    act = np.array([m["actual_abs"] for m in ms], float)
    out = {"mae": ae.mean() if ae.size else None, "rmse": math.sqrt(se.mean()) if se.size else None,
           "wape": ae.sum() / act.sum() if act.sum() > 0 and ae.size == act.size else None, "n": int(ae.size)}
    if key is None:
        cov = [m["covered"] for m in ms if "covered" in m]
        isc = [m["interval_score"] for m in ms if "interval_score" in m]
        out["coverage_80"] = float(np.mean(cov)) if cov else None
        out["mean_interval_score"] = float(np.mean(isc)) if isc else None
    return out


def _prob_metrics(ms: list[dict], key=None, delay=False) -> dict:
    src = ms if key is None else [m["baselines"][key] for m in ms if key in m.get("baselines", {})]
    b = np.array([m["brier"] for m in src if m.get("brier") is not None], float)
    out = {"brier": b.mean() if b.size else None, "n": int(b.size)}
    if delay:
        d = np.array([m["delay_abs_error"] for m in src if m.get("delay_abs_error") is not None], float)
        out["delay_mae"] = d.mean() if d.size else None
        out["delay_n"] = int(d.size)
    return out


def _metric_fn(domain):
    if domain == "demand":
        return _demand_metrics
    if domain == "supplier_delay":
        return lambda ms, key=None: _prob_metrics(ms, key, delay=True)
    return _prob_metrics


def _week(d: date) -> str:
    return (d - timedelta(days=d.weekday())).isoformat()


def _tournament(all_rows: list[dict]) -> list[dict]:
    """Head-to-head: each human forecaster vs the model on exactly the same targets."""
    model_by_target = {(r["domain"], r["entity_id"], r["target_start"], r["target_end"]): r
                       for r in all_rows if not r["model_version"].startswith("human:") and r["origin"] == "live"}
    people = defaultdict(list)
    for r in all_rows:
        if r["model_version"].startswith("human:"):
            people[(r["model_version"][6:], r["domain"])].append(r)
    out = []
    for (who, dom), rs in sorted(people.items()):
        prim = PRIMARY[dom]
        fn = _metric_fn(dom)
        pairs = [(r, model_by_target.get((dom, r["entity_id"], r["target_start"], r["target_end"]))) for r in rs]
        scored = [(h, m) for h, m in pairs if h["evaluated"] and m and m["evaluated"]]
        human_v = fn([h["metrics"] for h, _ in scored]).get(prim) if scored else None
        model_v = fn([m["metrics"] for _, m in scored]).get(prim) if scored else None
        out.append({"forecaster": who, "domain": dom, "metric": prim, "forecasts": len(rs),
                    "evaluated_head_to_head": len(scored), "human": _clean(human_v), "model": _clean(model_v),
                    "awaiting_outcome": sum(1 for r in rs if not r["evaluated"])})
    return out


def domain_summary(conn: Connection) -> dict:
    sim_as_of = conn.execute(text("select value::date from ss.org_settings where key = 'sim_as_of'")).scalar()
    all_rows = [dict(r) for r in conn.execute(_ROWS).mappings()]
    # Human challenges are scored by the same evaluator but reported separately (tournament),
    # so they never change the model's own track record.
    rows = [r for r in all_rows if not r["model_version"].startswith("human:")]
    by = defaultdict(list)
    for r in rows:
        by[r["domain"]].append(r)
    domains = []
    for dom in ("demand", "stockout", "supplier_delay"):
        rs = by.get(dom, [])
        ev = [r for r in rs if r["evaluated"]]
        ms = [r["metrics"] for r in ev]
        fn = _metric_fn(dom)
        model = fn(ms) if ms else {}
        names = sorted({k for m in ms for k in m.get("baselines", {})})
        baselines = {k: fn(ms, k) for k in names}
        if dom == "stockout" and model.get("brier") is not None and baselines.get("climatology", {}).get("brier"):
            model["brier_skill_vs_climatology"] = 1 - model["brier"] / baselines["climatology"]["brier"]
        prim = PRIMARY[dom]
        best = min((k for k in names if baselines[k].get(prim) is not None),
                   key=lambda k: baselines[k][prim], default=None)
        # weekly trend by target_end week, model vs the overall-best baseline (fixed, not cherry-picked per week)
        weeks = defaultdict(list)
        for r in ev:
            weeks[_week(r["target_end"])].append(r["metrics"])
        trend = []
        for w in sorted(weeks):
            mw = weeks[w]
            mv = fn(mw).get(prim)
            bv = fn(mw, best).get(prim) if best else None
            trend.append({"week": w, "model": _clean(mv), "best_baseline": _clean(bv), "n": len(mw)})
        awaiting_eval = sum(1 for r in rs if not r["evaluated"] and sim_as_of and r["target_end"] <= sim_as_of)
        item = {
            "domain": dom, "label": LABELS[dom], "metric_names": METRIC_NAMES[dom],
            "predictions": len(rs), "evaluated": len(ev),
            "awaiting_outcome": len(rs) - len(ev) - awaiting_eval, "awaiting_evaluation": awaiting_eval,
            "by_origin": {o: sum(1 for r in rs if r["origin"] == o) for o in ("historical_replay", "live")},
            "evaluation_period": {"from": min((r["target_end"] for r in ev), default=None),
                                  "to": max((r["target_end"] for r in ev), default=None)},
            "model": {k: _clean(v) if k not in ("n", "delay_n") else v for k, v in model.items()},
            "baselines": {k: {kk: _clean(vv) if kk not in ("n", "delay_n") else vv for kk, vv in v.items()}
                          for k, v in baselines.items()},
            "best_baseline": best,
            "error_trend": trend,
        }
        if dom in ("stockout", "supplier_delay") and ev:
            p = [r["prob"] for r in ev]
            y = [1.0 if r["actual_outcome"] else 0.0 for r in ev]
            item["calibration"] = calibration_bins(p, y, 10)
            item["observed_rate"] = _clean(np.mean(y))
        domains.append(item)
    v = verify(conn)
    return {"domains": domains, "tournament": _tournament(all_rows),
            "ledger": {"predictions": v["predictions"], "evaluations": v["evaluations"],
                       "chain_verified": v["verified"], "verified_at": v["verified_at"],
                       "problems": len(v["problems"])},
            "disclaimer": DISCLAIMER}
