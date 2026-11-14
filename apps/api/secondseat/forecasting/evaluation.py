"""Independent scoring of predictions against observed outcomes.

Actuals are computed only from operational data observed on/before ``observed_through``
and only for predictions whose whole target window has elapsed (the database enforces
the same rule). The evaluator never reads model internals: it uses the immutable
prediction row (point, interval, probability and the baselines frozen at issue time).

Outcome definitions
-------------------
demand          units ordered (all orders placed, any later status) for the product
                over target_start..target_end, by IST calendar day
stockout        True iff some daily snapshot in the window has available <= 0
revenue         sum of order line totals (all orders placed, any later status) over
                target_start..target_end, by IST calendar day — the same definition the
                model was trained on
supplier_delay  late = not received by promised_on (received later, or cancelled /
                still outstanding); delay_days = max(0, received_on - promised_on).
                If not yet received at observed_through the delay is censored
                (observed lower bound) and excluded from the delay MAE.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.engine import Connection

from . import EVALUATOR_VERSION
from .features import cutoff_for
from .ledger import record_evaluations
from .models import INTERVAL_LEVEL, interval_score

_DUE = text("""
    select p.id, p.domain, p.entity_id, p.target_start, p.target_end, p.predicted_value::float8 as predicted_value,
           p.predicted_prob::float8 as predicted_prob, p.interval_low::float8 as interval_low,
           p.interval_high::float8 as interval_high, p.interval_level::float8 as interval_level, p.baselines
    from ss.predictions p
    where p.target_end <= :ot
      and not exists (select 1 from ss.prediction_evaluations e where e.prediction_id = p.id)
    order by p.seq""")

_DEMAND_ACTUALS = text("""
    select oi.product_id, (o.placed_at at time zone 'Asia/Kolkata')::date as d, sum(oi.qty)::float8
    from ss.orders o join ss.order_items oi on oi.order_id = o.id
    where o.placed_at >= :from_ts and o.placed_at <= :to_ts and oi.product_id = any(:pids)
    group by 1, 2""")

_REVENUE_ACTUALS = text("""
    select (o.placed_at at time zone 'Asia/Kolkata')::date as d, sum(oi.line_total)::float8
    from ss.orders o join ss.order_items oi on oi.order_id = o.id
    where o.placed_at >= :from_ts and o.placed_at <= :to_ts
    group by 1""")

_SNAPSHOTS = text("""
    select product_id, snapshot_date, available from ss.inventory_snapshots
    where snapshot_date between :d0 and :d1 and product_id = any(:pids)""")

_POS = text("""
    select id, promised_on, case when received_on <= :ot then received_on end as received_on
    from ss.purchase_orders where id = any(:ids)""")


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def score_demand(pred: dict, actual: float) -> dict:
    f = pred["predicted_value"]
    m = {"abs_error": _r(abs(actual - f)), "sq_error": _r((actual - f) ** 2), "actual_abs": _r(abs(actual))}
    lo, hi = pred.get("interval_low"), pred.get("interval_high")
    if lo is not None and hi is not None:
        alpha = 1 - (pred.get("interval_level") or INTERVAL_LEVEL)
        m["covered"] = bool(lo <= actual <= hi)
        m["interval_score"] = _r(interval_score(lo, hi, actual, alpha))
        m["interval_width"] = _r(hi - lo)
    m["baselines"] = {}
    for name, b in (pred.get("baselines") or {}).items():
        v = b.get("value") if isinstance(b, dict) else b
        if v is None:
            continue
        m["baselines"][name] = {"abs_error": _r(abs(actual - v)), "sq_error": _r((actual - v) ** 2)}
    return m


def score_probability(p: float, outcome: bool, baselines: dict) -> dict:
    y = 1.0 if outcome else 0.0
    m = {"brier": _r((p - y) ** 2, 6), "outcome": bool(outcome), "baselines": {}}
    for name, b in (baselines or {}).items():
        bp = b.get("prob") if isinstance(b, dict) else b
        if bp is not None:
            m["baselines"][name] = {"brier": _r((bp - y) ** 2, 6)}
    return m


def score_supplier(pred: dict, late: bool, delay: float, censored: bool) -> dict:
    m = score_probability(pred["predicted_prob"], late, pred.get("baselines"))
    m["actual_delay_days"] = delay
    m["delay_censored"] = censored
    f = pred.get("predicted_value")
    m["delay_abs_error"] = None if (censored or f is None) else _r(abs(delay - f))
    for name, b in (pred.get("baselines") or {}).items():
        if name in m["baselines"]:
            v = b.get("value") if isinstance(b, dict) else None
            m["baselines"][name]["delay_abs_error"] = None if (censored or v is None) else _r(abs(delay - v))
    return m


def evaluate_due(conn: Connection, observed_through: date, *, batch_size: int = 2000) -> int:
    """Score every unevaluated prediction whose target_end <= observed_through. Returns #evaluations written.

    Does not commit; the caller owns the transaction.
    """
    due = [dict(r) for r in conn.execute(_DUE, {"ot": observed_through}).mappings()]
    if not due:
        return 0
    by_dom = defaultdict(list)
    for p in due:
        by_dom[p["domain"]].append(p)
    out: list[dict] = []

    def emit(p, metrics, actual_value=None, actual_outcome=None):
        metrics["evaluated_through"] = observed_through.isoformat()
        out.append({"prediction_id": p["id"], "evaluator_version": EVALUATOR_VERSION,
                    "actual_value": actual_value, "actual_outcome": actual_outcome,
                    "metrics": metrics, "observed_through": observed_through})

    # ── demand
    dem = by_dom.get("demand", [])
    if dem:
        pids = sorted({int(p["entity_id"]) for p in dem})
        d0 = min(p["target_start"] for p in dem)
        d1 = max(p["target_end"] for p in dem)
        daily = defaultdict(float)
        for pid, d, u in conn.execute(_DEMAND_ACTUALS, {"from_ts": cutoff_for(d0 - timedelta(days=1)),
                                                        "to_ts": cutoff_for(min(d1, observed_through)),
                                                        "pids": pids}):
            daily[(pid, d)] += u
        for p in dem:
            pid = int(p["entity_id"])
            n = (p["target_end"] - p["target_start"]).days + 1
            actual = sum(daily.get((pid, p["target_start"] + timedelta(days=i)), 0.0) for i in range(n))
            emit(p, score_demand(p, actual), actual_value=actual)

    # ── revenue (company-wide)
    rv = by_dom.get("revenue", [])
    if rv:
        d0 = min(p["target_start"] for p in rv)
        d1 = max(p["target_end"] for p in rv)
        daily = dict(conn.execute(_REVENUE_ACTUALS, {"from_ts": cutoff_for(d0 - timedelta(days=1)),
                                                     "to_ts": cutoff_for(min(d1, observed_through))}).all())
        for p in rv:
            n = (p["target_end"] - p["target_start"]).days + 1
            actual = sum(daily.get(p["target_start"] + timedelta(days=i), 0.0) for i in range(n))
            emit(p, score_demand(p, actual), actual_value=round(actual, 2))

    # ── stockout
    so = by_dom.get("stockout", [])
    if so:
        pids = sorted({int(p["entity_id"]) for p in so})
        d0 = min(p["target_start"] for p in so)
        d1 = min(max(p["target_end"] for p in so), observed_through)
        snaps = defaultdict(dict)
        for pid, d, a in conn.execute(_SNAPSHOTS, {"d0": d0, "d1": d1, "pids": pids}):
            snaps[pid][d] = a
        for p in so:
            pid = int(p["entity_id"])
            n = (p["target_end"] - p["target_start"]).days + 1
            vals = [snaps[pid][d] for d in (p["target_start"] + timedelta(days=i) for i in range(n)) if d in snaps[pid]]
            if len(vals) < max(1, n // 2):
                continue  # not enough observations to score; stays awaiting evaluation
            outcome = min(vals) <= 0
            m = score_probability(p["predicted_prob"], outcome, p.get("baselines"))
            m["observed_days"] = len(vals)
            emit(p, m, actual_value=float(min(vals)), actual_outcome=outcome)

    # ── supplier delay
    sd = by_dom.get("supplier_delay", [])
    if sd:
        ids = sorted({int(p["entity_id"]) for p in sd})
        pos = {r[0]: r for r in conn.execute(_POS, {"ot": observed_through, "ids": ids})}
        for p in sd:
            r = pos.get(int(p["entity_id"]))
            if r is None:
                continue
            _, promised, received = r
            if promised > observed_through:
                continue
            if received is not None:
                delay = max((received - promised).days, 0)
                late, censored = received > promised, False
            else:
                late, delay, censored = True, (observed_through - promised).days, True
            emit(p, score_supplier(p, late, float(delay), censored), actual_value=float(delay), actual_outcome=late)

    n = 0
    for i in range(0, len(out), batch_size):
        n += record_evaluations(conn, out[i:i + batch_size])
    return n
