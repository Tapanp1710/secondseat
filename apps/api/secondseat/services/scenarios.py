"""Scenario simulator — hypothetical only.

Results are written exclusively to ss.scenario_runs (is_hypothetical is forced
true by a CHECK constraint). Nothing here touches the prediction ledger,
evaluations or organisational memory.
"""
import json
from datetime import timedelta

import numpy as np
from sqlalchemy.engine import Connection

from ..db import one, rows
from ..errors import ApiError
from .analysis import SEED, daily_demand, project_stock, supplier_delay_profile
from .ops import inventory_rows, ist, promotions_performance, sim, suppliers


def _m(label, baseline, scenario, unit=""):
    r = lambda v: round(float(v), 2) if isinstance(v, (int, float, np.floating)) else v
    return {"label": label, "baseline": r(baseline), "scenario": r(scenario), "unit": unit}


def _product(conn, pid):
    inv = inventory_rows(conn, int(pid))
    if not inv:
        raise ApiError(422, "invalid_request", "Unknown product_id.")
    return inv[0]


def order_quantity(conn: Connection, inputs: dict) -> dict:
    p = _product(conn, inputs["product_id"])
    q, h = int(inputs["quantity"]), int(inputs.get("ship_within_days", 14))
    if not (0 < q <= 100000 and 1 <= h <= 90):
        raise ApiError(422, "invalid_request", "quantity must be 1–100000 and ship_within_days 1–90.")
    horizon = max(h, 30)
    base = project_stock(conn, p["product_id"], horizon)
    scen = project_stock(conn, p["product_id"], horizon, extra_commit=q, commit_by_day=h)
    return {
        "summary": (f"Committing {q} extra units of {p['name']} by day {h} changes the probability of a shortfall within {horizon} days "
                    f"from {base['p_any_shortfall']*100:.0f}% to {scen['p_any_shortfall']*100:.0f}%."),
        "metrics": [_m("Probability of any shortfall", base["p_any_shortfall"] * 100, scen["p_any_shortfall"] * 100, "%"),
                    _m("Expected unmet units", base["expected_unmet_units"], scen["expected_unmet_units"], "units"),
                    _m("90th percentile unmet units", base["p90_unmet_units"], scen["p90_unmet_units"], "units"),
                    _m("Expected days with unmet demand", base["expected_short_days"], scen["expected_short_days"], "days")],
        "series": [{"day": i + 1, "baseline": b, "scenario": s} for i, (b, s) in enumerate(zip(base["median_path"], scen["median_path"]))],
        "series_label": "Median projected available stock",
        "risks": ([f"Supplier on-time rate {base['supplier_profile']['on_time_rate']*100:.0f}% across {base['supplier_profile']['n']} recent POs."]
                  if base["supplier_profile"]["on_time_rate"] is not None and base["supplier_profile"]["on_time_rate"] < 0.8 else []),
        "assumptions": ["Daily demand resampled from the last 56 days.", "Open POs arrive at promised date + a delay drawn from the supplier's last 120 days.",
                        "2,000 simulations, fixed seed (reproducible)."],
    }


def promotion(conn: Connection, inputs: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    disc, days, cat = float(inputs["discount_pct"]), int(inputs.get("days", 7)), inputs.get("category")
    if not (1 <= disc <= 70 and 1 <= days <= 60):
        raise ApiError(422, "invalid_request", "discount_pct must be 1–70 and days 1–60.")
    past = [p for p in promotions_performance(conn) if p["uplift_pct"] is not None and p["ends_on"] <= a.isoformat()]
    if len(past) >= 3:
        x = np.array([p["discount_pct"] for p in past]); y = np.array([p["uplift_pct"] for p in past])
        slope, intercept = np.polyfit(x, y, 1)
        uplift = float(intercept + slope * disc)
        resid = float(np.std(y - (intercept + slope * x)))
    else:
        uplift, resid = disc * 1.5, 30.0
    uplift = max(uplift, -20.0)
    r = one(conn, f"""select coalesce(sum(li.qty),0)::numeric/28 units, coalesce(sum(li.line_total),0)/28 rev,
                             coalesce(sum(li.line_total - li.qty*li.unit_cost),0)/28 gp, coalesce(sum(li.qty*p.list_price),0)/28 list_rev
                      from ss.order_items li join ss.orders o on o.id=li.order_id join ss.products p on p.id=li.product_id
                      where o.status<>'cancelled' and {ist('o.placed_at')} between :a - 27 and :a
                        and (cast(:c as text) is null or p.category = :c)""", a=a, c=cat)
    units, rev, gp, list_rev = (float(r[k]) for k in ("units", "rev", "gp", "list_rev"))
    unit_price = rev / units if units else 0
    unit_cost = (rev - gp) / units if units else 0
    list_unit = list_rev / units if units else 0
    s_units = units * (1 + uplift / 100)
    s_price = list_unit * (1 - disc / 100)
    base_rev, scen_rev = units * unit_price * days, s_units * s_price * days
    base_gp, scen_gp = (unit_price - unit_cost) * units * days, (s_price - unit_cost) * s_units * days
    inv = [i for i in inventory_rows(conn) if (cat is None or i["category"] == cat)]
    at_risk = [i for i in inv if i["avg_daily_demand_28d"] * (1 + uplift / 100) * days > i["available"] + 0.5 * i["inbound"] and i["avg_daily_demand_28d"] > 0.3]
    return {
        "summary": (f"A {disc:.0f}% promotion on {cat or 'all categories'} for {days} days: estimated uplift {uplift:+.0f}% "
                    f"(±{resid:.0f} pts from {len(past)} past promotions). Gross profit {'rises' if scen_gp > base_gp else 'falls'} "
                    f"from ₹{base_gp:,.0f} to ₹{scen_gp:,.0f}; {len(at_risk)} SKUs would likely stock out."),
        "metrics": [_m("Units sold", units * days, s_units * days, "units"), _m("Revenue", base_rev, scen_rev, "INR"),
                    _m("Gross profit", base_gp, scen_gp, "INR"),
                    _m("Gross margin", (base_gp / base_rev * 100) if base_rev else 0, (scen_gp / scen_rev * 100) if scen_rev else 0, "%"),
                    _m("SKUs likely to stock out", 0, len(at_risk), "SKUs")],
        "series": [{"day": d + 1, "baseline": round(units * (d + 1)), "scenario": round(s_units * (d + 1))} for d in range(days)],
        "series_label": "Cumulative units",
        "risks": [f"{i['name']} ({i['available']} available, ~{i['avg_daily_demand_28d']:.1f}/day today)" for i in at_risk[:8]],
        "assumptions": [f"Uplift from a linear fit of uplift vs discount across {len(past)} completed promotions (residual sd {resid:.0f} pts).",
                        "Prices are list price less the discount; costs at recent average unit cost.",
                        "Stockout check ignores receipts beyond half of current inbound."],
    }


def supplier_change(conn: Connection, inputs: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    p = _product(conn, inputs["product_id"])
    new_id = int(inputs["new_supplier_id"])
    sups = {s["supplier_id"]: s for s in suppliers(conn)}
    if new_id not in sups:
        raise ApiError(422, "invalid_request", "Unknown new_supplier_id.")
    cur, new = sups[p["supplier"]["id"]], sups[new_id]
    horizon = 45
    base = project_stock(conn, p["product_id"], horizon)
    # Under the new supplier, re-run with its delay profile applied to the same open/planned quantities.
    scen = project_stock(conn, p["product_id"], horizon, supplier_id=new_id)
    pc, pn = supplier_delay_profile(conn, cur["supplier_id"], a), supplier_delay_profile(conn, new_id, a)
    return {
        "summary": f"Moving {p['name']} from {cur['name']} to {new['name']}: on-time {cur['on_time_rate_90d']}% → {new['on_time_rate_90d']}%, "
                   f"shortfall probability over {horizon} days {base['p_any_shortfall']*100:.0f}% → {scen['p_any_shortfall']*100:.0f}%.",
        "metrics": [_m("On-time rate (90d)", cur["on_time_rate_90d"] or 0, new["on_time_rate_90d"] or 0, "%"),
                    _m("Mean delay per PO", pc["mean_delay"] or 0, pn["mean_delay"] or 0, "days"),
                    _m("Base lead time", cur["base_lead_days"], new["base_lead_days"], "days"),
                    _m("Probability of shortfall (45d)", base["p_any_shortfall"] * 100, scen["p_any_shortfall"] * 100, "%"),
                    _m("Expected unmet units", base["expected_unmet_units"], scen["expected_unmet_units"], "units")],
        "series": [{"day": i + 1, "baseline": b, "scenario": s} for i, (b, s) in enumerate(zip(base["median_path"], scen["median_path"]))],
        "series_label": "Median projected available stock",
        "risks": [f"{new['name']} speciality is {new['speciality']}; quality and fabric match are not captured in delivery data."]
                 + (["New supplier has little recent PO history."] if pn["n"] < 5 else []),
        "assumptions": ["Existing open POs are assumed to be re-placed with the same promised dates.",
                        "Delays drawn from each supplier's last 120 days of purchase orders.", "Unit cost differences are not modelled."],
    }


def reorder_point(conn: Connection, inputs: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    p = _product(conn, inputs["product_id"])
    rp, rq = int(inputs["reorder_point"]), int(inputs["reorder_qty"])
    if not (0 <= rp <= 100000 and 1 <= rq <= 100000):
        raise ApiError(422, "invalid_request", "reorder_point 0–100000, reorder_qty 1–100000.")
    hist = daily_demand(conn, p["product_id"], a)
    prof = supplier_delay_profile(conn, p["supplier"]["id"], a)
    lead = p["supplier"]["base_lead_days"]

    def run(point, qty, sims=1000, days=90):
        rng = np.random.default_rng(SEED + p["product_id"] + 7)
        stockout_days, avg_stock, orders = [], [], []
        for _ in range(sims):
            stock, pipeline, so, tot, n = float(p["available"]), [], 0, 0.0, 0
            for t in range(days):
                stock += sum(q for (d, q) in pipeline if d == t)
                pipeline = [(d, q) for (d, q) in pipeline if d != t]
                dmd = hist[rng.integers(0, len(hist))]
                if dmd > stock:
                    so += 1
                stock = max(0.0, stock - dmd)
                if stock + sum(q for _, q in pipeline) <= point:
                    pipeline.append((t + lead + int(rng.choice(prof["delays"])), qty)); n += 1
                tot += stock
            stockout_days.append(so); avg_stock.append(tot / days); orders.append(n)
        return float(np.mean(stockout_days)), float(np.mean(avg_stock)), float(np.mean(orders))

    b = run(p["reorder_point"], p["reorder_qty"]); s = run(rp, rq)
    return {
        "summary": f"Reorder point {p['reorder_point']}→{rp}, quantity {p['reorder_qty']}→{rq}: expected stockout days over 90 days "
                   f"{b[0]:.1f} → {s[0]:.1f}; average stock {b[1]:.0f} → {s[1]:.0f} units (₹{b[1]*p['unit_cost']:,.0f} → ₹{s[1]*p['unit_cost']:,.0f} at cost).",
        "metrics": [_m("Expected stockout days (90d)", b[0], s[0], "days"), _m("Average units on hand", b[1], s[1], "units"),
                    _m("Average capital in stock", b[1] * p["unit_cost"], s[1] * p["unit_cost"], "INR"),
                    _m("Purchase orders raised", b[2], s[2], "POs")],
        "risks": [],
        "assumptions": [f"Lead time {lead} days + supplier delay sampled from {prof['n']} recent POs.",
                        "Demand bootstrapped from the last 56 days; 1,000 simulations, fixed seed."],
    }


def delivery_commitment(conn: Connection, inputs: dict) -> dict:
    a = sim(conn)["sim_as_of"]
    days, per_day = int(inputs["days"]), float(inputs.get("orders_per_day", 0) or 0)
    if not (1 <= days <= 30):
        raise ApiError(422, "invalid_request", "days must be 1–30.")
    r = rows(conn, f"""select extract(epoch from (sh.delivered_at - o.placed_at))/86400 d
                       from ss.shipments sh join ss.orders o on o.id=sh.order_id
                       where sh.delivered_at is not null and {ist('o.placed_at')} between :a - 59 and :a""", a=a)
    d = np.array([float(x["d"]) for x in r]) if r else np.array([5.0])
    cur_promise = one(conn, f"""select percentile_cont(0.5) within group (order by (sh.promised_by - {ist('o.placed_at')})) p
                               from ss.shipments sh join ss.orders o on o.id=sh.order_id where {ist('o.placed_at')} between :a - 59 and :a""", a=a)
    cp = float(cur_promise["p"] or 5)
    base_rate, scen_rate = float(np.mean(d <= cp)) * 100, float(np.mean(d <= days)) * 100
    vol = per_day or len(r) / 60
    return {
        "summary": f"Promising delivery within {days} days would be met for {scen_rate:.0f}% of orders on the last 60 days' performance "
                   f"(current typical promise {cp:.0f} days met {base_rate:.0f}%). At {vol:.0f} orders/day that is ~{vol*(100-scen_rate)/100:.0f} missed promises a day.",
        "metrics": [_m("Promise (days)", cp, days, "days"), _m("Orders delivered within promise", base_rate, scen_rate, "%"),
                    _m("Missed promises per day", vol * (100 - base_rate) / 100, vol * (100 - scen_rate) / 100, "orders")],
        "series": [{"day": k, "baseline": round(float(np.mean(d <= k)) * 100, 1), "scenario": round(float(np.mean(d <= k)) * 100, 1)} for k in range(1, 15)],
        "series_label": "Share of orders delivered within N days (%)",
        "risks": ["Backlog-driven delays during stock shortages are included only to the extent they occurred in the last 60 days."],
        "assumptions": [f"Empirical distribution of {len(r)} delivered orders placed in the last 60 days."],
    }


KINDS = {"order_quantity": order_quantity, "promotion": promotion, "supplier_change": supplier_change,
         "reorder_point": reorder_point, "delivery_commitment": delivery_commitment}


def run(conn: Connection, user: dict, kind: str, inputs: dict) -> dict:
    if kind not in KINDS:
        raise ApiError(422, "invalid_request", f"kind must be one of {sorted(KINDS)}")
    try:
        results = KINDS[kind](conn, inputs)
    except (KeyError, ValueError, TypeError) as e:
        raise ApiError(422, "invalid_request", f"Invalid inputs for {kind}: {e}")
    r = one(conn, """insert into ss.scenario_runs(created_by, kind, inputs, results) values (cast(:u as uuid), :k, cast(:i as jsonb), cast(:r as jsonb))
                     returning id, created_at""", u=user["id"], k=kind, i=json.dumps(inputs), r=json.dumps(results, default=float))
    return {"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "kind": kind, "hypothetical": True, "inputs": inputs, "results": results}


def history(conn: Connection, limit: int = 30) -> list[dict]:
    return [{"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "kind": r["kind"], "inputs": r["inputs"],
             "summary": r["results"].get("summary"), "hypothetical": True, "created_by": r["display_name"]}
            for r in rows(conn, """select s.*, u.display_name from ss.scenario_runs s join ss.app_users u on u.id=s.created_by
                                   order by s.created_at desc limit :l""", l=limit)]
