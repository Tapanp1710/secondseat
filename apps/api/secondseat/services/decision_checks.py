"""Decision intelligence helpers: challenge claims, state assumptions, compare options.

A proposal often carries management's own premises ("the supplier is always on time",
"we have plenty of stock", "discounts always lift sales"). These are checked against the
records and reported as *supported*, *contradicted* or *unverifiable* — never silently
accepted. Option comparisons re-run the same fixed-seed simulation for each option, so
every number is reproducible and comes from SQL + Monte Carlo, not from a language model.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import numpy as np
from sqlalchemy.engine import Connection

from ..db import org_scope, rows
from .analysis import daily_demand, project_stock
from .ops import promotions_performance, sales_window, sim

_POS_RELIABLE = re.compile(r"\b(always|usually|reliably|consistently)\s+(on[- ]time|deliver\w*\s+on[- ]time)|\bnever\s+(late|delays?)\b|"
                           r"\b(very\s+)?reliable\b|\bon[- ]time\s+(supplier|every\s+time)\b")
_NEG_RELIABLE = re.compile(r"\b(always|often|usually)\s+late\b|\bunreliable\b|\bkeeps?\s+(being\s+)?late\b")
_STOCK_OK = re.compile(r"\b(plenty|enough|sufficient|lots|ample)\s+(of\s+)?(stock|inventory|units)\b|\bstock\s+is\s+(fine|enough|sufficient|healthy)\b")
_HAVE_UNITS = re.compile(r"\bwe\s+(?:have|hold|still\s+have)\s+(?:about\s+|around\s+|roughly\s+)?(\d[\d,]*)\s*(?:units|pcs|pieces)\b")
_DEMAND_UP = re.compile(r"\bdemand\s+(?:is|has\s+been|keeps)\s+(?:\w+\s+)?(rising|growing|increasing|up|strong|booming|surging)\b|\bsales\s+are\s+(up|growing|rising)\b")
_DEMAND_DOWN = re.compile(r"\bdemand\s+(?:is|has\s+been|keeps)\s+(?:\w+\s+)?(falling|declining|down|slow|weak|dropping)\b|\bsales\s+are\s+(down|falling|slow)\b")
_PROMO_WORKS = re.compile(r"\b(discounts?|promotions?|sales?|offers?)\s+(always|will|should)\s+(work|boost|lift|double|increase|grow|drive)\b")
_CERTAINTY = re.compile(r"\b(no\s+risk|risk[- ]free|guaranteed?|definitely|certainly|obviously|zero\s+risk|can'?t\s+go\s+wrong)\b")


def _c(claim: str, verdict: str, detail: str, evidence: list[dict]) -> dict:
    return {"claim": claim, "verdict": verdict, "detail": detail, "evidence": evidence}


_CLAUSE = re.compile(r"[.?!;]|,\s|\s(?:and|but|so)\s")


def _quote(t: str, m: re.Match) -> str:
    """The clause of the proposal that contains the claim."""
    s, e = 0, len(t)
    for b in _CLAUSE.finditer(t):
        if b.end() <= m.start():
            s = b.end()
        elif b.start() >= m.end():
            e = b.start()
            break
    return t[s:e].strip()


def demand_trend(conn: Connection, product_id: int | None) -> dict:
    """Recent 14-day rate vs the 42 days before it (product, or company-wide when no product)."""
    a = sim(conn)["sim_as_of"]
    if product_id:
        h = daily_demand(conn, product_id, a, 56)
    else:
        h = np.array([float(r["u"]) for r in rows(conn, """
            with d as (select generate_series(cast(:a as date) - 55, cast(:a as date), interval '1 day')::date d),
                 u as (select (o.placed_at at time zone 'Asia/Kolkata')::date d, sum(li.qty) u from ss.order_items li
                       join ss.orders o on o.id = li.order_id where o.status <> 'cancelled'
                         and o.placed_at >= cast(:a as date) - 56 group by 1)
            select coalesce(u.u, 0) u from d left join u using (d) order by d.d""", a=a)])
    recent, prior = float(h[-14:].mean()), float(h[:-14].mean()) if len(h) > 14 else 0.0
    change = (recent / prior - 1) * 100 if prior > 0 else None
    return {"recent_per_day": round(recent, 2), "prior_per_day": round(prior, 2),
            "change_pct": None if change is None else round(change, 1)}


def challenge_claims(conn: Connection, proposal: str, *, sup_stats: dict | None = None, item: dict | None = None,
                     need_units: float | None = None, product_id: int | None = None, risks: list[dict] | None = None) -> list[dict]:
    """Detect premises stated in the proposal and test each against the records."""
    t = proposal.lower()
    out: list[dict] = []

    m = _POS_RELIABLE.search(t) or _NEG_RELIABLE.search(t)
    if m:
        positive = bool(_POS_RELIABLE.search(t))
        if sup_stats and sup_stats.get("on_time_rate_90d") is not None:
            rate = sup_stats["on_time_rate_90d"]
            ev = [{"table": "purchase_orders", "label": f"{sup_stats['name']} on-time rate, 90 days", "value": rate},
                  {"table": "purchase_orders", "label": "Average delay per due PO (days)", "value": sup_stats["avg_delay_days_90d"]},
                  {"table": "purchase_orders", "label": "Open POs already overdue", "value": sup_stats["pos_late_open"]}]
            if positive:
                verdict = "supported" if rate >= 90 else ("contradicted" if rate < 80 else "partly_supported")
            else:
                verdict = "supported" if rate < 80 else ("contradicted" if rate >= 90 else "partly_supported")
            out.append(_c(_quote(proposal, m), verdict,
                          f"{sup_stats['name']} delivered {rate}% of purchase orders on time over the last 90 days "
                          f"(recent 45 days {sup_stats['on_time_recent_45d']}%, trend {sup_stats['trend']}).", ev))
        else:
            out.append(_c(_quote(proposal, m), "unverifiable",
                          "No supplier with delivery history could be identified, so this cannot be checked.", []))

    m = _STOCK_OK.search(t)
    if m:
        if item is not None and need_units is not None:
            avail = item["available"]
            verdict = "contradicted" if avail < need_units else "supported"
            out.append(_c(_quote(proposal, m), verdict,
                          f"{avail} units are available against ~{need_units:.0f} units needed (regular demand over the horizon"
                          f" plus the proposed quantity).",
                          [{"table": "inventory_snapshots", "label": f"{item['sku']} available", "value": avail},
                           {"table": "order_items", "label": "Units needed over the horizon", "value": round(need_units)}]))
        else:
            out.append(_c(_quote(proposal, m), "unverifiable", "No specific product was identified to check stock against.", []))

    m = _HAVE_UNITS.search(t)
    if m and item is not None:
        claimed = int(m.group(1).replace(",", ""))
        actual = item["available"]
        close = abs(claimed - actual) <= max(5, 0.1 * max(actual, 1))
        out.append(_c(_quote(proposal, m), "supported" if close else "contradicted",
                      f"The records show {actual} units available ({item['on_hand']} on hand, {item['reserved']} reserved for open orders)"
                      f" as of the latest snapshot, versus {claimed} stated.",
                      [{"table": "inventory_snapshots", "label": f"{item['sku']} available", "value": actual}]))

    m = _DEMAND_UP.search(t) or _DEMAND_DOWN.search(t)
    if m:
        up = bool(_DEMAND_UP.search(t))
        tr = demand_trend(conn, product_id)
        ch = tr["change_pct"]
        scope = "this product" if product_id else "company-wide units"
        if ch is None:
            verdict, detail = "unverifiable", "There is not enough recent order history to measure a trend."
        else:
            if up:
                verdict = "supported" if ch >= 5 else ("contradicted" if ch <= -5 else "not_supported")
            else:
                verdict = "supported" if ch <= -5 else ("contradicted" if ch >= 5 else "not_supported")
            detail = (f"For {scope}, the last 14 days averaged {tr['recent_per_day']} units/day vs {tr['prior_per_day']} in the 42 days "
                      f"before ({ch:+.1f}%). A trend is not a cause; seasonality and promotions can explain it.")
        out.append(_c(_quote(proposal, m), verdict, detail,
                      [{"table": "order_items", "label": "Units/day, last 14 days", "value": tr["recent_per_day"]},
                       {"table": "order_items", "label": "Units/day, prior 42 days", "value": tr["prior_per_day"]}]))

    m = _PROMO_WORKS.search(t)
    if m:
        a = sim(conn)["sim_as_of"].isoformat()
        past = [p for p in promotions_performance(conn) if p["uplift_pct"] is not None and p["ends_on"] <= a]
        if past:
            pos = sum(1 for p in past if p["uplift_pct"] > 0)
            ad = date.fromisoformat(a)
            company = sales_window(conn, ad - timedelta(days=89), ad)["gross_margin_pct"]
            thin = sum(1 for p in past if p["margin_pct"] < company - 5)
            share = pos / len(past)
            verdict = "supported" if share >= 0.9 and thin == 0 else ("contradicted" if share < 0.6 else "partly_supported")
            out.append(_c(_quote(proposal, m), verdict,
                          f"{pos} of {len(past)} completed promotions lifted units (median uplift "
                          f"{float(np.median([p['uplift_pct'] for p in past])):+.0f}%), but {thin} ran at a gross margin more than 5 points "
                          f"below the company's 90-day {company}% — more units is not the same as more profit.",
                          [{"table": "promotions", "label": "Completed promotions measured", "value": len(past)},
                           {"table": "promotions", "label": "Promotions with positive uplift", "value": pos},
                           {"table": "order_items", "label": "Company gross margin, 90 days (%)", "value": company}]))
        else:
            out.append(_c(_quote(proposal, m), "unverifiable", "No completed promotions are on record to test this against.", []))

    m = _CERTAINTY.search(t)
    if m:
        material = [r for r in (risks or []) if r.get("severity") in ("high", "medium")]
        out.append(_c(_quote(proposal, m), "contradicted" if material else "unverifiable",
                      (f"The records show {len(material)} material risk(s): " + "; ".join(r["title"] for r in material[:3]) + "."
                       if material else "No record can establish certainty; outcomes depend on demand and supplier behaviour."),
                      []))
    return out


def assumptions_for(intent: str, *, horizon_given: bool, product: bool, supplier_profile: dict | None = None) -> list[str]:
    a = []
    if product:
        a.append("Regular demand continues at the pattern of the last 56 days (resampled day by day, weekday mix kept).")
        a.append("Open purchase orders arrive at their promised date plus a delay drawn from this supplier's last 120 days"
                 + (f" ({supplier_profile['n']} POs)." if supplier_profile else "."))
        a.append("Existing reservations for open customer orders are honoured before new commitments.")
        if not horizon_given:
            a.append("No deadline was stated, so a 14-day horizon is assumed.")
    if intent == "promotion":
        a.append("Promotion uplift follows the relationship between discount and uplift seen in past promotions.")
    if intent == "supplier_change":
        a.append("A new supplier performs as its recent purchase-order history shows; quality and cost are not in the data.")
    a.append("No external events (festivals, competitor actions, logistics disruptions) beyond what history contains.")
    return a


def order_options(conn: Connection, product_id: int, qty: int, horizon: int, feasible: int, next_receipt: dict | None,
                  p80_delay: float | None, as_of: date, list_price: float) -> list[dict]:
    """Compare accepting fully, partially, deferring, or declining — each with the same simulation."""
    defer_day = None
    if next_receipt:
        defer_day = (date.fromisoformat(next_receipt["promised_on"]) - as_of).days + int(round(p80_delay or 0)) + 1
        defer_day = max(defer_day, 1)
        if defer_day > 80:
            defer_day = None
    H = min(90, max(horizon, 21, (defer_day or 0) + 7))
    opts = [("Decline the order", 0, horizon), (f"Accept all {qty} units within {horizon} days", qty, horizon)]
    if 0 < feasible < qty:
        opts.append((f"Accept {feasible} units now (what can be promised with confidence)", feasible, horizon))
    if defer_day and defer_day > horizon:
        opts.append((f"Accept all {qty} units, delivering on day {defer_day} (after {next_receipt['po_no']} is expected to land)", qty, defer_day))
    base = project_stock(conn, product_id, H)
    out = []
    for label, units, day in opts:
        r = base if units == 0 else project_stock(conn, product_id, H, extra_commit=units, commit_by_day=day)
        out.append({"label": label, "units_committed": units, "deliver_by_day": day if units else None,
                    "p_shortfall_pct": round(r["p_any_shortfall"] * 100, 1),
                    "expected_unmet_units": round(r["expected_unmet_units"], 1),
                    "order_value_inr": round(units * list_price, 2), "horizon_days": H})
    # Unmet regular demand harms existing customers, so it counts double against units won.
    for o in out:
        o["extra_unmet_units"] = round(o["expected_unmet_units"] - out[0]["expected_unmet_units"], 1)
        o["score"] = round(o["units_committed"] - 2 * o["extra_unmet_units"], 1)
    ok = [o for o in out if o["p_shortfall_pct"] <= out[0]["p_shortfall_pct"] + 15]
    best = max(ok, key=lambda o: o["score"])
    for o in out:
        o["recommended"] = o is best
    return out


SENSITIVITY_CASES = (("Demand 20% lower", 0.8, 0), ("As recorded", 1.0, 0), ("Demand 20% higher", 1.2, 0),
                     ("Supplier 7 days later than usual", 1.0, 7))


def order_sensitivity(conn: Connection, product_id: int, qty: int, deliver_by: int, horizon: int) -> dict:
    """Re-run the proposal as stated under plausible errors in its own assumptions (same seed, same horizon),
    so the reader can see whether the conclusion survives them."""
    H = min(90, max(horizon, 21, deliver_by + 7))
    cases = []
    for label, mult, late in SENSITIVITY_CASES:
        base = project_stock(conn, product_id, H, demand_multiplier=mult, extra_delay_days=late)
        r = project_stock(conn, product_id, H, extra_commit=qty, commit_by_day=deliver_by, demand_multiplier=mult,
                          extra_delay_days=late)
        cases.append({"case": label, "p_shortfall_pct": round(r["p_any_shortfall"] * 100, 1),
                      "extra_unmet_units": round(r["expected_unmet_units"] - base["expected_unmet_units"], 1)})
    ps = [c["p_shortfall_pct"] for c in cases]
    lo, hi = min(ps), max(ps)
    robust = hi <= 20 or lo > 20
    note = (f"Accepting {qty} units as proposed: shortfall probability ranges {lo:.0f}%–{hi:.0f}% across these cases; "
            + ("the conclusion does not change within this range." if robust else
               "the conclusion depends on these assumptions — the 20% risk threshold is crossed within this range."))
    return {"horizon_days": H, "cases": cases, "robust": robust, "note": note}


_CATS: dict[str, list[str]] = {}   # per organisation database


def find_category(conn: Connection, text_: str) -> str | None:
    scope = org_scope(conn)
    if scope not in _CATS:
        _CATS[scope] = [r["category"] for r in rows(conn, "select distinct category from ss.products")]
    t = text_.lower()
    for c in _CATS[scope]:
        lc = c.lower()
        forms = {lc, lc[:-1] if lc.endswith("s") else lc, lc[:-2] if lc.endswith("es") else lc}
        if any(re.search(rf"\b{re.escape(f)}\b", t) for f in forms):
            return c
    return None


def parse_pct(text_: str) -> float | None:
    m = re.search(r"(\d{1,2}(?:\.\d)?)\s*(?:%|percent|per\s*cent)", text_.lower())
    return float(m.group(1)) if m else None


def find_suppliers(conn: Connection, text_: str) -> list[dict]:
    t = text_.lower()
    out = []
    for s in rows(conn, "select id, name, code from ss.suppliers order by id"):
        first = s["name"].split()[0].lower()
        if s["name"].lower() in t or (len(first) > 3 and re.search(rf"\b{re.escape(first)}\b", t)):
            out.append(s)
    return out
