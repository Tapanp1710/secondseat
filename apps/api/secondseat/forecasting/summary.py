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

LABELS = {"demand": "7-day SKU demand", "stockout": "14-day stockout risk", "supplier_delay": "Purchase-order delay",
          "revenue": "7-day company revenue (INR)"}
METRIC_NAMES = {
    "demand": ["mae", "rmse", "wape", "coverage_80", "mean_interval_score", "mean_interval_width"],
    "stockout": ["brier", "log_loss", "brier_skill_vs_climatology"],
    "supplier_delay": ["brier", "log_loss", "delay_mae"],
    "revenue": ["mae", "rmse", "wape", "coverage_80", "mean_interval_score", "mean_interval_width"],
}
PRIMARY = {"demand": "mae", "stockout": "brier", "supplier_delay": "brier", "revenue": "mae"}

_ROWS = text("""
    select p.domain, p.origin, p.target_end, p.predicted_prob::float8 as prob, e.metrics, e.actual_outcome, p.baselines,
           p.interval_low::float8 as lo, p.interval_high::float8 as hi,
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
    if domain in ("demand", "revenue"):
        return _demand_metrics
    if domain == "supplier_delay":
        return lambda ms, key=None: _prob_metrics(ms, key, delay=True)
    return _prob_metrics


EPS = 1e-3  # probabilities are clipped to [EPS, 1-EPS] for log loss so a single 0/1 baseline is finite


def log_loss(probs: list[float], ys: list[float]) -> float | None:
    if not probs:
        return None
    p = np.clip(np.array(probs, float), EPS, 1 - EPS)
    y = np.array(ys, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def expected_calibration_error(bins: list[dict]) -> float | None:
    n = sum(b["n"] for b in bins)
    if not n:
        return None
    return float(sum(b["n"] * abs(b["mean_predicted"] - b["observed_rate"]) for b in bins if b["n"]) / n)


def _skill(model_v, base_v):
    if model_v is None or not base_v:
        return None
    return 1 - model_v / base_v


SMALL_SAMPLE = 50


def assessment(dom: str, model: dict, baselines: dict, best: str | None) -> dict:
    """Plain verdict on the primary metric (lower is better for every primary metric used here)."""
    prim = PRIMARY[dom]
    m, b = model.get(prim), (baselines.get(best) or {}).get(prim) if best else None
    if m is None or b is None:
        return {"verdict": "insufficient_data", "metric": prim, "skill_vs_best_baseline": None}
    skill = _skill(m, b)
    verdict = "model_better" if skill > 0.02 else ("baseline_better" if skill < -0.02 else "no_material_difference")
    return {"verdict": verdict, "metric": prim, "best_baseline": best, "skill_vs_best_baseline": _clean(skill)}


def drift(dom: str, ev: list[dict], best: str | None) -> dict | None:
    """Compare skill vs the best baseline in the earlier and later halves of the evaluation window."""
    if len(ev) < 40 or not best:
        return None
    ev = sorted(ev, key=lambda r: r["target_end"])
    half = len(ev) // 2
    fn, prim = _metric_fn(dom), PRIMARY[dom]
    out = {}
    for name, part in (("earlier", ev[:half]), ("later", ev[half:])):
        ms = [r["metrics"] for r in part]
        mv, bv = fn(ms).get(prim), fn(ms, best).get(prim)
        out[name] = {"from": part[0]["target_end"], "to": part[-1]["target_end"], "n": len(part),
                     "model": _clean(mv), "baseline": _clean(bv), "skill": _clean(_skill(mv, bv))}
    e, l = out["earlier"]["skill"], out["later"]["skill"]
    out["status"] = ("insufficient_data" if e is None or l is None else
                     "degrading" if l < e - 0.05 else "improving" if l > e + 0.05 else "stable")
    return out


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
    for dom in ("demand", "stockout", "supplier_delay", "revenue"):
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
            item["calibration_error"] = _clean(expected_calibration_error(item["calibration"]))
            item["model"]["log_loss"] = _clean(log_loss(p, y))
            for k in names:
                pairs = [(r["baselines"][k]["prob"], yy) for r, yy in zip(ev, y)
                         if isinstance(r.get("baselines"), dict) and k in r["baselines"] and r["baselines"][k].get("prob") is not None]
                if pairs:
                    item["baselines"][k]["log_loss"] = _clean(log_loss([a for a, _ in pairs], [b for _, b in pairs]))
        if dom in ("demand", "revenue") and ev:
            w = [r["hi"] - r["lo"] for r in ev if r["hi"] is not None and r["lo"] is not None]
            item["model"]["mean_interval_width"] = _clean(np.mean(w)) if w else None
        by_ver = defaultdict(list)
        for r in ev:
            by_ver[r["model_version"]].append(r)
        item["by_model_version"] = []
        for mv, rs_v in sorted(by_ver.items(), key=lambda kv: min(r["target_end"] for r in kv[1])):
            mm = fn([r["metrics"] for r in rs_v])
            bb = fn([r["metrics"] for r in rs_v], best) if best else {}
            item["by_model_version"].append({
                "model_version": mv, "evaluated": len(rs_v), "metric": prim,
                "model": _clean(mm.get(prim)), "best_baseline": best, "baseline": _clean(bb.get(prim)) if bb else None,
                "from": min(r["target_end"] for r in rs_v), "to": max(r["target_end"] for r in rs_v)})
        item["assessment"] = assessment(dom, item["model"], item["baselines"], best)
        item["drift"] = drift(dom, ev, best)
        item["sample_note"] = (f"{len(ev)} evaluated forecasts between {item['evaluation_period']['from']} and "
                               f"{item['evaluation_period']['to']}" if ev else "No evaluated forecasts yet.")
        if 0 < len(ev) < SMALL_SAMPLE:
            # The direction is shown, but with this few evaluated targets it is not evidence either way.
            item["assessment"]["small_sample"] = True
            item["sample_note"] += f" — fewer than {SMALL_SAMPLE}; insufficient evidence to judge model vs baseline reliably"
        domains.append(item)
    v = verify(conn)
    return {"domains": domains, "tournament": _tournament(all_rows),
            "ledger": {"predictions": v["predictions"], "evaluations": v["evaluations"],
                       "chain_verified": v["verified"], "verified_at": v["verified_at"],
                       "problems": len(v["problems"])},
            "disclaimer": DISCLAIMER}
