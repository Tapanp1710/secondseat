"""Scenario simulator — hypothetical only.

Results are written exclusively to ss.scenario_runs (is_hypothetical is forced
true by a CHECK constraint). Nothing here touches the prediction ledger,
evaluations or organisational memory.
"""
import hashlib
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


def demand_supply_shock(conn: Connection, inputs: dict) -> dict:
    """What if demand changes by X% and/or the supplier delivers Y days later than usual?"""
    p = _product(conn, inputs["product_id"])
    pct = float(inputs.get("demand_change_pct", 0))
    late = int(inputs.get("supplier_extra_delay_days", 0))
    days = int(inputs.get("days", 30))
    if not (-90 <= pct <= 300 and 0 <= late <= 60 and 7 <= days <= 90):
        raise ApiError(422, "invalid_request", "demand_change_pct must be -90..300, supplier_extra_delay_days 0..60, days 7..90.")
    base = project_stock(conn, p["product_id"], days)
    scen = project_stock(conn, p["product_id"], days, demand_multiplier=1 + pct / 100, extra_delay_days=late)
    price = float(p.get("list_price") or 0)
    parts = []
    if pct:
        parts.append(f"demand {pct:+.0f}%")
    if late:
        parts.append(f"open POs {late} days later than this supplier's usual delays")
    what = " and ".join(parts) or "no change"
    return {
        "summary": (f"With {what}, the probability of a shortfall on {p['name']} within {days} days moves from "
                    f"{base['p_any_shortfall']*100:.0f}% to {scen['p_any_shortfall']*100:.0f}%, and expected unmet demand from "
                    f"{base['expected_unmet_units']:.0f} to {scen['expected_unmet_units']:.0f} units."),
        "metrics": [_m("Probability of any shortfall", base["p_any_shortfall"] * 100, scen["p_any_shortfall"] * 100, "%"),
                    _m("Expected unmet units", base["expected_unmet_units"], scen["expected_unmet_units"], "units"),
                    _m("Revenue at risk (unmet units × list price)", base["expected_unmet_units"] * price,
                       scen["expected_unmet_units"] * price, "INR"),
                    _m("Expected days with unmet demand", base["expected_short_days"], scen["expected_short_days"], "days")],
        "series": [{"day": i + 1, "baseline": b, "scenario": s_} for i, (b, s_) in enumerate(zip(base["median_path"], scen["median_path"]))],
        "series_label": "Median projected available stock",
        "risks": ([f"{len(base['open_pos'])} open purchase order(s) would land later; none can arrive before tomorrow."]
                  if late and base["open_pos"] else []) + (["No open purchase order: only current stock covers demand."] if not base["open_pos"] else []),
        "assumptions": ["Daily demand resampled from the last 56 days and scaled by the stated change.",
                        "Supplier delays drawn from its recent history plus the stated extra days.",
                        "Revenue at risk uses list price and ignores substitution to other SKUs.",
                        "2,000 simulations, fixed seed (reproducible)."],
    }


KINDS["demand_supply_shock"] = demand_supply_shock


def _promo_slope(conn: Connection) -> tuple[float, float, int]:
    """Units uplift (%) per 1% of discount, fitted on completed promotions; (slope, residual sd, n)."""
    a = sim(conn)["sim_as_of"]
    past = [p for p in promotions_performance(conn) if p["uplift_pct"] is not None and p["ends_on"] <= a.isoformat()]
    if len(past) < 3:
        return 1.5, 30.0, len(past)
    x = np.array([p["discount_pct"] for p in past]); y = np.array([p["uplift_pct"] for p in past])
    slope, intercept = np.polyfit(x, y, 1)
    return float(max(slope, 0.0)), float(np.std(y - (intercept + slope * x))), len(past)


def price_change(conn: Connection, inputs: dict) -> dict:
    """A lasting list-price change for one product or a category (not a time-boxed promotion)."""
    a = sim(conn)["sim_as_of"]
    chg, days = float(inputs["price_change_pct"]), int(inputs.get("days", 30))
    pid, cat = inputs.get("product_id"), inputs.get("category")
    if not (-50 <= chg <= 50 and chg != 0 and 7 <= days <= 90):
        raise ApiError(422, "invalid_request", "price_change_pct must be -50..50 (not 0) and days 7..90.")
    if pid is not None:
        p = _product(conn, pid)
        scope, where, params = p["name"], "p.id = :pid", {"pid": int(pid)}
    else:
        scope, where, params = (cat or "all categories"), "(cast(:c as text) is null or p.category = :c)", {"c": cat}
    r = one(conn, f"""select coalesce(sum(li.qty),0)::float8/28 units, coalesce(sum(li.line_total),0)::float8/28 rev,
                             coalesce(sum(li.qty*li.unit_cost),0)::float8/28 cost
                      from ss.order_items li join ss.orders o on o.id=li.order_id join ss.products p on p.id=li.product_id
                      where o.status<>'cancelled' and {ist('o.placed_at')} between cast(:a as date) - 27 and :a and {where}""",
            a=a, **params)
    units, rev, cost = r["units"], r["rev"], r["cost"]
    if units <= 0:
        raise ApiError(422, "invalid_request", "No sales in the last 28 days for this scope.")
    slope, resid, n = _promo_slope(conn)
    # A price cut of x% is treated like an x% discount; a rise of x% as its mirror image.
    unit_change = max(-slope * chg, -90.0)
    s_units = units * (1 + unit_change / 100)
    price, ucost = rev / units, cost / units
    s_price = price * (1 + chg / 100)
    base_rev, scen_rev = units * price * days, s_units * s_price * days
    base_gp, scen_gp = (price - ucost) * units * days, (s_price - ucost) * s_units * days
    lo_pct, hi_pct = max(unit_change - resid, -100.0), unit_change + resid   # units cannot fall below zero
    lo_units = units * (1 + lo_pct / 100)
    hi_units = units * (1 + hi_pct / 100)
    return {
        "summary": (f"A {chg:+.0f}% price change on {scope} over {days} days: estimated units {unit_change:+.0f}% "
                    f"(plausible range {lo_pct:+.0f}% to {hi_pct:+.0f}%), revenue \u20b9{base_rev:,.0f} \u2192 "
                    f"\u20b9{scen_rev:,.0f}, gross profit \u20b9{base_gp:,.0f} \u2192 \u20b9{scen_gp:,.0f}."),
        "metrics": [_m("Units sold", units * days, s_units * days, "units"), _m("Revenue", base_rev, scen_rev, "INR"),
                    _m("Gross profit", base_gp, scen_gp, "INR"),
                    _m("Gross margin", (base_gp / base_rev * 100) if base_rev else 0, (scen_gp / scen_rev * 100) if scen_rev else 0, "%"),
                    _m("Units sold \u2014 low case", units * days, max(lo_units, 0) * days, "units"),
                    _m("Units sold \u2014 high case", units * days, max(hi_units, 0) * days, "units")],
        "series": [{"day": d + 1, "baseline": round(price * units * (d + 1)), "scenario": round(s_price * s_units * (d + 1))} for d in range(days)],
        "series_label": "Cumulative revenue (INR)",
        "risks": ([f"Price sensitivity comes from {n} time-boxed promotions; a permanent price change may behave differently."]
                  + (["A price rise is modelled as the mirror image of a discount; there is no history of price rises."] if chg > 0 else [])
                  + ([f"Wide uncertainty: residual sd {resid:.0f} points of uplift."] if resid > 25 else [])),
        "assumptions": [f"Units respond {slope:.2f}% per 1% of price change (linear fit on {n} past promotions).",
                        "Unit cost stays at the recent 28-day average; competitors do not react.",
                        "Stock is assumed sufficient; use the order-quantity or shock scenarios to test supply."],
    }


def order_cancellation(conn: Connection, inputs: dict) -> dict:
    """A customer cancels units that were reserved: revenue is lost, stock is freed for others."""
    p = _product(conn, inputs["product_id"])
    q, days = int(inputs["quantity"]), int(inputs.get("days", 30))
    if not (0 < q <= 100000 and 7 <= days <= 90):
        raise ApiError(422, "invalid_request", "quantity must be 1\u2013100000 and days 7..90.")
    base = project_stock(conn, p["product_id"], days)
    scen = project_stock(conn, p["product_id"], days, release_units=q)
    price = float(p.get("list_price") or 0)
    backlog = int(one(conn, """select coalesce(sum(li.qty),0) units from ss.orders o join ss.order_items li on li.order_id=o.id
                               where o.status='backordered' and li.product_id=:p""", p=p["product_id"])["units"])
    return {
        "summary": (f"If a customer cancels {q} units of {p['name']}, about \u20b9{q * price:,.0f} of order value (at list price) is lost, "
                    f"while the probability of a shortfall within {days} days moves from {base['p_any_shortfall']*100:.0f}% to "
                    f"{scen['p_any_shortfall']*100:.0f}% and expected unmet demand from {base['expected_unmet_units']:.0f} to "
                    f"{scen['expected_unmet_units']:.0f} units."),
        "metrics": [_m("Order value lost (list price)", 0, q * price, "INR"),
                    _m("Units available now", p["available"], p["available"] + q, "units"),
                    _m("Probability of any shortfall", base["p_any_shortfall"] * 100, scen["p_any_shortfall"] * 100, "%"),
                    _m("Expected unmet units", base["expected_unmet_units"], scen["expected_unmet_units"], "units"),
                    _m("Backordered units that could be served", 0, min(q, backlog), "units")],
        "series": [{"day": i + 1, "baseline": b, "scenario": s} for i, (b, s) in enumerate(zip(base["median_path"], scen["median_path"]))],
        "series_label": "Median projected available stock",
        "risks": (["Cancellation fees, the customer relationship and any restocking cost are not modelled."]
                  + ([f"{backlog} units of this SKU are backordered; freed stock should go to them first."] if backlog else [])),
        "assumptions": ["The cancelled units were reserved and return to available stock immediately.",
                        "Regular demand and supplier delays as in the order-quantity scenario (fixed seed)."],
    }


def supplier_outage(conn: Connection, inputs: dict) -> dict:
    """A supplier delivers nothing for N days: every open PO it holds lands no earlier than day N+1."""
    sid, outage = int(inputs["supplier_id"]), int(inputs.get("outage_days", 21))
    if not (1 <= outage <= 75):
        raise ApiError(422, "invalid_request", "outage_days must be 1\u201375.")
    sups = {s["supplier_id"]: s for s in suppliers(conn)}
    if sid not in sups:
        raise ApiError(422, "invalid_request", "Unknown supplier_id.")
    s = sups[sid]
    horizon = min(90, outage + 14)
    items = [i for i in inventory_rows(conn) if i["supplier"]["id"] == sid and i["avg_daily_demand_28d"] > 0]
    items.sort(key=lambda i: -(i["avg_daily_demand_28d"] * float(i["list_price"] or 0)))
    items = items[:15]
    if not items:
        raise ApiError(422, "invalid_request", "This supplier has no selling SKUs to assess.")
    b_unmet = s_unmet = b_rev = s_rev = 0.0
    hit, per = [], []
    for i in items:
        b = project_stock(conn, i["product_id"], horizon, sims=1000)
        o = project_stock(conn, i["product_id"], horizon, sims=1000, supply_blocked_days=outage)
        price = float(i["list_price"] or 0)
        b_unmet += b["expected_unmet_units"]; s_unmet += o["expected_unmet_units"]
        b_rev += b["expected_unmet_units"] * price; s_rev += o["expected_unmet_units"] * price
        per.append((i, b, o))
        if o["p_any_shortfall"] >= 0.5 and o["p_any_shortfall"] > b["p_any_shortfall"] + 0.1:
            hit.append(f"{i['name']}: shortfall probability {b['p_any_shortfall']*100:.0f}% \u2192 {o['p_any_shortfall']*100:.0f}%"
                       f" ({i['available']} available, ~{i['avg_daily_demand_28d']:.1f}/day)")
    n_b = sum(1 for _, b, _ in per if b["p_any_shortfall"] >= 0.5)
    n_o = sum(1 for _, _, o in per if o["p_any_shortfall"] >= 0.5)
    return {
        "summary": (f"If {s['name']} cannot deliver for {outage} days, {n_o} of its {len(items)} top-selling SKUs are more likely than not "
                    f"to run short within {horizon} days (vs {n_b} today); expected unmet demand rises from {b_unmet:,.0f} to "
                    f"{s_unmet:,.0f} units (\u20b9{b_rev:,.0f} \u2192 \u20b9{s_rev:,.0f} of revenue at list price)."),
        "metrics": [_m("SKUs likely to run short (\u226550%)", n_b, n_o, "SKUs"),
                    _m("Expected unmet units", b_unmet, s_unmet, "units"),
                    _m("Revenue at risk (unmet \u00d7 list price)", b_rev, s_rev, "INR"),
                    _m("Supplier's share of 90-day revenue", s["revenue_dependency_pct"] or 0, s["revenue_dependency_pct"] or 0, "%")],
        "series": [{"day": d + 1, "baseline": round(sum(b["median_path"][d] for _, b, _ in per)),
                    "scenario": round(sum(o["median_path"][d] for _, _, o in per))} for d in range(horizon)],
        "series_label": "Median projected available stock across the assessed SKUs",
        "risks": hit[:10] + [f"Only the top {len(items)} SKUs by revenue are simulated (1,000 runs each)."],
        "assumptions": [f"No purchase order from {s['name']} arrives before day {outage + 1}; after that, normal delays apply.",
                        "No alternative supplier is engaged during the outage.",
                        "Regular demand resampled from the last 56 days per SKU (fixed seed)."],
    }


KINDS.update({"price_change": price_change, "order_cancellation": order_cancellation, "supplier_outage": supplier_outage})


MKT_ELASTICITY = {"low": 0.5, "base": 0.7, "high": 1.0}


def marketing_spend(conn: Connection, inputs: dict) -> dict:
    """HYPOTHETICAL: change total marketing spend by X% for N days. Uses the last 28 days of observed spend
    (ss.campaign_daily) and campaign-attributed orders (ss.orders.campaign_id, last touch). Response to spend is an
    explicit assumption: attributed orders scale with (1 + X%)^elasticity, elasticity 0.7 (range 0.5–1.0, i.e.
    diminishing returns up to proportional). Organic orders are assumed unchanged."""
    a = sim(conn)["sim_as_of"]
    chg, days = float(inputs["spend_change_pct"]), int(inputs.get("days", 28))
    if not (-90 <= chg <= 200 and chg != 0 and 7 <= days <= 90):
        raise ApiError(422, "invalid_request", "spend_change_pct must be -90..200 (≠0) and days 7..90.")
    sp = one(conn, "select coalesce(sum(spend),0) spend from ss.campaign_daily where day between cast(:a as date) - 27 and :a", a=a)
    o = one(conn, f"""
        with o as (select o.* from ss.orders o where o.campaign_id is not null and o.status <> 'cancelled'
                   and {ist('o.placed_at')} between cast(:a as date) - 27 and :a)
        select count(*) n, coalesce(sum(net_amount),0) sales,
               coalesce((select sum(i.qty * i.unit_cost) from ss.order_items i join o on o.id = i.order_id),0) cogs,
               count(*) filter (where not exists (select 1 from ss.orders p where p.customer_id = o.customer_id
                                                  and p.placed_at < o.placed_at and p.status <> 'cancelled')) new_c
        from o""", a=a)
    spend = float(sp["spend"])
    if spend <= 0:
        raise ApiError(422, "invalid_request", "No marketing spend is recorded in the last 28 days (ss.campaign_daily); "
                                               "a marketing-spend simulation needs observed spend.")
    k = days / 28
    b_spend, b_orders, b_sales, b_new = spend * k, float(o["n"]) * k, float(o["sales"]) * k, float(o["new_c"]) * k
    margin = (float(o["sales"]) - float(o["cogs"])) / float(o["sales"]) if float(o["sales"]) else 0.0
    s_spend = b_spend * (1 + chg / 100)

    def case(el: float) -> dict:
        m = (1 + chg / 100) ** el
        return {"orders": b_orders * m, "sales": b_sales * m, "new": b_new * m,
                "gp_after": b_sales * m * margin - s_spend}
    cases = {name: case(el) for name, el in MKT_ELASTICITY.items()}
    base = cases["base"]
    b_gp_after = b_sales * margin - b_spend
    lo, hi = sorted((cases["low"]["gp_after"], cases["high"]["gp_after"]))
    return {
        "summary": (f"Changing marketing spend by {chg:+.0f}% for {days} days (₹{b_spend:,.0f} → ₹{s_spend:,.0f}) gives an "
                    f"estimated {base['orders']:,.0f} campaign-attributed orders (vs {b_orders:,.0f}) and ₹{base['sales']:,.0f} attributed "
                    f"net sales (vs ₹{b_sales:,.0f}) under the stated elasticity assumption; gross profit after marketing "
                    f"{'rises' if base['gp_after'] > b_gp_after else 'falls'} from ₹{b_gp_after:,.0f} to ₹{base['gp_after']:,.0f} "
                    f"(₹{lo:,.0f} to ₹{hi:,.0f} across elasticity 0.5–1.0)."),
        "metrics": [_m("Marketing spend", b_spend, s_spend, "INR"), _m("Attributed orders", b_orders, base["orders"], "orders"),
                    _m("Attributed net sales", b_sales, base["sales"], "INR"), _m("New customers", b_new, base["new"], "customers"),
                    _m("ROAS", b_sales / b_spend if b_spend else 0, base["sales"] / s_spend if s_spend else 0, "x"),
                    _m("CAC", b_spend / b_new if b_new else 0, s_spend / base["new"] if base["new"] else 0, "INR"),
                    _m("Gross profit after marketing", b_gp_after, base["gp_after"], "INR")],
        "sensitivity": [{"elasticity": MKT_ELASTICITY[n], "attributed_orders": round(c["orders"], 1),
                         "attributed_net_sales": round(c["sales"], 2), "gross_profit_after_marketing": round(c["gp_after"], 2)}
                        for n, c in cases.items()],
        "risks": ["Attributed revenue is last-touch attribution, not accounting revenue; part of it may have happened anyway.",
                  "Extra demand may outrun stock on bestsellers (check inventory before raising spend)."],
        "assumptions": [f"Baseline = the last 28 days to {a}: spend ₹{spend:,.0f}, {int(o['n'])} attributed orders, "
                        f"attributed gross margin {margin * 100:.1f}%, scaled to {days} days.",
                        "Attributed orders scale with (1 + spend change)^elasticity; elasticity 0.7 assumed (0.5–1.0 shown). "
                        "This is an assumption, not a fitted response curve.",
                        "Organic (unattributed) orders, prices, discounts and channel mix are unchanged."],
    }


KINDS["marketing_spend"] = marketing_spend
# Kinds the database's scenario_runs_kind_check may not list yet (needs a later migration). Their runs are saved in a
# savepoint; if the constraint rejects them the hypothetical result is still returned, flagged persisted=false.
_PENDING_DB_KINDS = {"marketing_spend"}
ENGINE_VERSION = "scenarios-1.2.0"


def fingerprint(conn: Connection, kind: str, inputs: dict) -> dict:
    """Same kind + inputs + data as-of + engine version → identical results (all simulations use fixed seeds)."""
    a = sim(conn)["sim_as_of"]
    canon = json.dumps({"kind": kind, "inputs": inputs, "as_of": a.isoformat(), "engine": ENGINE_VERSION},
                       sort_keys=True, separators=(",", ":"), default=str)
    return {"engine_version": ENGINE_VERSION, "data_as_of": a.isoformat(), "fingerprint": hashlib.sha256(canon.encode()).hexdigest()}


def _compute(conn: Connection, kind: str, inputs: dict) -> dict:
    if kind not in KINDS:
        raise ApiError(422, "invalid_request", f"kind must be one of {sorted(KINDS)}")
    try:
        results = KINDS[kind](conn, inputs)
    except (KeyError, ValueError, TypeError) as e:
        raise ApiError(422, "invalid_request", f"Invalid inputs for {kind}: {e}")
    results["reproducibility"] = fingerprint(conn, kind, inputs)
    return results


def _metric(res: dict, label_prefix: str) -> float | None:
    for m in res["metrics"]:
        if m["label"].startswith(label_prefix):
            return m["scenario"]
    return None


# Deterministic selection rules per kind: (description, choose(variants) -> index | None)
def _pick(kind: str, variants: list[dict]) -> tuple[int | None, str]:
    res = [v["results"] for v in variants]
    if kind == "order_quantity":
        ok = [i for i, r in enumerate(res) if (_metric(r, "Probability of any shortfall") or 100) <= 20]
        if not ok:
            return None, "No variant keeps the shortfall probability at or below 20%."
        i = max(ok, key=lambda i: float(variants[i]["inputs"].get("quantity", 0)))
        return i, "Largest quantity whose simulated shortfall probability stays at or below 20%."
    if kind == "promotion":
        i = max(range(len(res)), key=lambda i: _metric(res[i], "Gross profit") or float("-inf"))
        return i, "Highest simulated gross profit (check the stockout count before acting)."
    if kind == "reorder_point":
        best = min(_metric(r, "Expected stockout days") or 0 for r in res)
        ok = [i for i, r in enumerate(res) if (_metric(r, "Expected stockout days") or 0) <= best + 0.5]
        i = min(ok, key=lambda i: _metric(res[i], "Average capital") or 0)
        return i, "Least capital in stock among the variants with (near-)minimum stockout days."
    if kind in ("supplier_change", "demand_supply_shock"):
        i = min(range(len(res)), key=lambda i: _metric(res[i], "Probability") or 100)
        return i, "Lowest simulated shortfall probability."
    if kind == "delivery_commitment":
        ok = [i for i, r in enumerate(res) if (_metric(r, "Orders delivered within promise") or 0) >= 95]
        if not ok:
            return None, "No variant delivers at least 95% of orders within the promise."
        return min(ok, key=lambda i: float(variants[i]["inputs"].get("days", 99))), "Shortest promise that still meets 95% on time."
    if kind == "price_change":
        i = max(range(len(res)), key=lambda i: _metric(res[i], "Gross profit") or float("-inf"))
        return i, "Highest estimated gross profit."
    if kind == "marketing_spend":
        i = max(range(len(res)), key=lambda i: _metric(res[i], "Gross profit after marketing") or float("-inf"))
        return i, "Highest simulated gross profit after marketing."
    if kind in ("order_cancellation", "supplier_outage"):
        i = min(range(len(res)), key=lambda i: _metric(res[i], "Expected unmet units") or float("inf"))
        return i, "Lowest expected unmet demand."
    return None, "No selection rule for this kind."


def compare(conn: Connection, user: dict, kind: str, variants: list[dict]) -> dict:
    """Run 2–4 variants of one scenario kind side by side. Each variant is stored as its own
    hypothetical run; the comparison is never written to the ledger or memory."""
    if not 2 <= len(variants) <= 4:
        raise ApiError(422, "invalid_request", "Provide between 2 and 4 variants.")
    out = []
    for v in variants:
        r = run(conn, user, kind, v["inputs"])
        out.append({"label": str(v.get("label") or f"Variant {len(out) + 1}")[:60], "run_id": r["id"], "inputs": v["inputs"],
                    "results": r["results"]})
    idx, rule = _pick(kind, out)
    labels = [m["label"] for m in out[0]["results"]["metrics"]]
    table = [{"label": lab, "unit": out[0]["results"]["metrics"][k]["unit"],
              "baseline": out[0]["results"]["metrics"][k]["baseline"],
              "values": [o["results"]["metrics"][k]["scenario"] if k < len(o["results"]["metrics"]) else None for o in out]}
             for k, lab in enumerate(labels)]
    return {"kind": kind, "hypothetical": True, "variants": out, "table": table,
            "recommended_index": idx, "selection_rule": rule,
            "note": "Hypothetical simulation. Results are not forecasts and are never written to the prediction ledger or memory."}


def run(conn: Connection, user: dict, kind: str, inputs: dict) -> dict:
    results = _compute(conn, kind, inputs)
    if kind in _PENDING_DB_KINDS:
        from sqlalchemy.exc import IntegrityError
        try:
            with conn.begin_nested():
                r = one(conn, """insert into ss.scenario_runs(created_by, kind, inputs, results)
                                 values (cast(:u as uuid), :k, cast(:i as jsonb), cast(:r as jsonb)) returning id, created_at""",
                        u=user["id"], k=kind, i=json.dumps(inputs), r=json.dumps(results, default=float))
        except IntegrityError:
            return {"id": None, "created_at": None, "kind": kind, "hypothetical": True, "persisted": False, "inputs": inputs,
                    "results": results}
        return {"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "kind": kind, "hypothetical": True,
                "persisted": True, "inputs": inputs, "results": results}
    r = one(conn, """insert into ss.scenario_runs(created_by, kind, inputs, results) values (cast(:u as uuid), :k, cast(:i as jsonb), cast(:r as jsonb))
                     returning id, created_at""", u=user["id"], k=kind, i=json.dumps(inputs), r=json.dumps(results, default=float))
    return {"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "kind": kind, "hypothetical": True, "inputs": inputs, "results": results}


def history(conn: Connection, limit: int = 30) -> list[dict]:
    return [{"id": str(r["id"]), "created_at": r["created_at"].isoformat(), "kind": r["kind"], "inputs": r["inputs"], "results": r["results"],
             "summary": r["results"].get("summary"), "hypothetical": True, "created_by": r["display_name"]}
            for r in rows(conn, """select s.*, u.display_name from ss.scenario_runs s join ss.app_users u on u.id=s.created_by
                                   order by s.created_at desc limit :l""", l=limit)]
