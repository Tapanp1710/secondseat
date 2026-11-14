"""Business intelligence over the 0008 extensions (finance, catalogue, customers, marketing, logistics,
support, incidents, decision history, internal discussions).

Every figure is SQL over source rows (or the reproducible views ss.finance_daily, ss.customer_metrics,
ss.campaign_performance). All windows are relative to the organisation's ``sim_as_of`` and bucketed by IST
day, never the wall clock. An organisation that does not record a concept (e.g. no ss.payments rows) gets
explicit ``null`` figures plus a ``missing_sources`` note — never an invented or zero-filled number.

Revenue vocabulary (kept strictly apart):
  gross revenue  = order gross amounts (before discounts), non-cancelled orders only
  net sales      = gross revenue − discounts (ss.orders.net_amount), non-cancelled orders only
  net revenue    = net sales − refunds paid (refunds are never revenue; cancelled orders are never revenue)
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from .ops import _f, cached, ist, pct, sim

COMPLAINT_RE = "(late|delay|fail|damag|quality|wrong|complain|defect|missing)"
LATE_TICKET_RE = "(late|delay|fail|courier|deliver|rto)"


def _as_of(conn: Connection) -> date:
    return sim(conn)["sim_as_of"]


def _win(a: date, days: int, back: int = 0) -> tuple[date, date]:
    """Inclusive IST-day window of `days` ending `back` windows before as-of."""
    end = a - timedelta(days=days * back)
    return end - timedelta(days=days - 1), end


def _n(x: Any, nd: int = 2) -> float | None:
    return None if x is None else _f(x, nd)


def _ratio(a: Any, b: Any, mult: float = 1.0, nd: int = 2) -> float | None:
    try:
        return _f(float(a) / float(b) * mult, nd) if b not in (None, 0) and float(b) != 0 and a is not None else None
    except (TypeError, ValueError):
        return None


@cached
def coverage(conn: Connection) -> dict:
    """Which optional sources this organisation actually records (row counts > 0)."""
    r = one(conn, """
        select exists(select 1 from ss.payments) payments,
               exists(select 1 from ss.payments where kind = 'refund') payment_refunds,
               exists(select 1 from ss.campaign_daily) campaign_daily,
               exists(select 1 from ss.marketing_campaigns) campaigns,
               exists(select 1 from ss.expenses) expenses,
               exists(select 1 from ss.shipments where cost is not null) shipment_costs,
               exists(select 1 from ss.shipments where attempts is not null) shipment_attempts,
               exists(select 1 from ss.incidents) incidents,
               exists(select 1 from ss.discussions) discussions,
               exists(select 1 from ss.product_variants) variants,
               exists(select 1 from ss.decisions where details <> '{}'::jsonb) decision_details,
               exists(select 1 from ss.support_tickets where first_response_at is not null) ticket_response_times,
               exists(select 1 from ss.support_tickets where csat is not null) ticket_csat,
               exists(select 1 from ss.orders) orders""")
    return {k: bool(v) for k, v in r.items()}


# ───────────────────────── Finance ─────────────────────────

_FD_COLS = {"orders": "orders", "cancelled": "cancelled_orders", "gross_revenue": "gross_revenue", "discounts": "discounts",
            "net_sales": "net_sales", "refunds_payments": "refunds", "cogs": "cogs", "marketing": "marketing_spend",
            "courier": "courier_cost", "gateway": "gateway_fees", "opex": "operating_expenses", "shipping_fees": "shipping_fees_collected"}


def _finance_days(conn: Connection, s: date, e: date) -> list[dict]:
    """ss.finance_daily rows for [s, e]; fetched once per overview (the view is computed over all days)."""
    return rows(conn, "select * from ss.finance_daily where day between :s and :e", s=s, e=e)


def _finance_window(conn: Connection, s: date, e: date, cov: dict, fd: list[dict]) -> dict:
    f = {k: sum(float(r[c]) for r in fd if s <= r["day"] <= e) for k, c in _FD_COLS.items()}
    # Refunds: ss.payments when the org records payments, otherwise refunded returns (labelled).
    if cov["payment_refunds"] or cov["payments"]:
        refunds, refund_source = float(f["refunds_payments"]), "payments"
    else:
        refunds = float(scalar(conn, f"""select coalesce(sum(refund_amount),0) from ss.returns
                                         where status='refunded' and {ist('refunded_at')} between :s and :e""", s=s, e=e))
        refund_source = "returns"
    net_sales, cogs = float(f["net_sales"]), float(f["cogs"])
    net_revenue = net_sales - refunds
    gross_profit = net_revenue - cogs
    mk = float(f["marketing"]) if cov["campaign_daily"] else None
    cc = float(f["courier"]) if cov["shipment_costs"] else None
    gw = float(f["gateway"]) if cov["payments"] else None
    opex = float(f["opex"]) if cov["expenses"] else None
    contribution = gross_profit - mk - cc - gw if None not in (mk, cc, gw) else None
    op_profit = contribution - opex if contribution is not None and opex is not None else None
    cust = one(conn, f"""
        with o as (select customer_id, placed_at from ss.orders where status <> 'cancelled'),
             first as (select customer_id, min(placed_at) f from o group by 1),
             w as (select o.customer_id, o.placed_at from o where {ist('o.placed_at')} between :s and :e)
        select (select count(*) from first where {ist('f')} between :s and :e) new_customers,
               (select count(*) from w) window_orders,
               (select count(*) from w join first using (customer_id) where w.placed_at > first.f) repeat_orders""", s=s, e=e)
    returned_units = scalar(conn, f"""select coalesce(sum(i.qty),0) from ss.returns r join ss.order_items i on i.id=r.order_item_id
                                      join ss.orders o on o.id=r.order_id
                                      where r.status <> 'rejected' and {ist('o.placed_at')} between :s and :e""", s=s, e=e)
    sold_units = scalar(conn, f"""select coalesce(sum(i.qty),0) from ss.order_items i join ss.orders o on o.id=i.order_id
                                  where o.status <> 'cancelled' and {ist('o.placed_at')} between :s and :e""", s=s, e=e)
    orders = int(f["orders"])
    return {
        "start": s.isoformat(), "end": e.isoformat(),
        "gross_revenue": _f(f["gross_revenue"]), "discounts": _f(f["discounts"]), "net_sales": _f(net_sales),
        "refunds": _f(refunds), "refund_source": refund_source, "net_revenue": _f(net_revenue),
        "shipping_fees_collected": _f(f["shipping_fees"]),
        "cogs": _f(cogs), "gross_profit": _f(gross_profit), "gross_margin_pct": _ratio(gross_profit, net_revenue, 100, 1),
        "marketing_spend": _n(mk), "courier_cost": _n(cc), "gateway_fees": _n(gw),
        "contribution_margin": _n(contribution), "contribution_margin_pct": _ratio(contribution, net_revenue, 100, 1),
        "operating_expenses": _n(opex), "operating_profit": _n(op_profit),
        "orders": orders, "cancelled_orders": int(f["cancelled"]),
        "aov": _ratio(net_sales, orders), "refund_rate_pct": _ratio(refunds, net_sales, 100, 1),
        "return_rate_units_pct": _ratio(returned_units, sold_units, 100, 1),
        "new_customers": int(cust["new_customers"]),
        "cac": _ratio(mk, cust["new_customers"]) if mk is not None else None,
        "repeat_customer_share_pct": _ratio(cust["repeat_orders"], cust["window_orders"], 100, 1),
    }


@cached
def overview(conn: Connection, days: int = 30) -> dict:
    a = _as_of(conn)
    cov = coverage(conn)
    fd = _finance_days(conn, a - timedelta(days=max(181, 2 * days - 1)), a)
    cur = _finance_window(conn, *_win(a, days), cov, fd)
    prev = _finance_window(conn, *_win(a, days, 1), cov, fd)
    change = {k: pct(cur[k], prev[k]) for k in ("gross_revenue", "net_sales", "net_revenue", "gross_profit", "orders", "aov",
                                                "marketing_spend", "contribution_margin", "operating_profit")
              if isinstance(cur.get(k), (int, float)) and isinstance(prev.get(k), (int, float))}
    weekly = []
    use_payments = cov["payment_refunds"] or cov["payments"]
    ret_refunds = {} if use_payments else {int(r["k"]): float(r["rf"]) for r in rows(conn, f"""
            select floor((cast(:a as date) - {ist('refunded_at')}) / 7)::int k, sum(refund_amount) rf from ss.returns
            where status='refunded' and {ist('refunded_at')} between cast(:a as date) - 181 and :a group by 1""", a=a)}
    buckets: dict[int, dict] = {}
    for d in fd:
        k = (a - d["day"]).days // 7
        if k < 26:
            b = buckets.setdefault(k, {"ns": 0.0, "rf": 0.0, "cogs": 0.0, "mk": 0.0, "orders": 0})
            for bk, col in (("ns", "net_sales"), ("rf", "refunds"), ("cogs", "cogs"), ("mk", "marketing_spend"), ("orders", "orders")):
                b[bk] += float(d[col])
    for k in sorted(buckets, reverse=True):
        r = buckets[k]
        week_end = a - timedelta(days=7 * k)
        rf = float(r["rf"]) if use_payments else ret_refunds.get(k, 0.0)
        nr = float(r["ns"]) - rf
        weekly.append({"week_start": (week_end - timedelta(days=6)).isoformat(), "week_end": week_end.isoformat(),
                       "net_revenue": _f(nr), "gross_margin_pct": _ratio(nr - float(r["cogs"]), nr, 100, 1),
                       "marketing_spend": _f(r["mk"]) if cov["campaign_daily"] else None, "orders": int(r["orders"])})
    missing = [k for k in ("payments", "campaign_daily", "shipment_costs", "expenses") if not cov[k]]
    notes = []
    if not cov["payments"]:
        notes.append("ss.payments has no records: refunds are taken from refunded returns (ss.returns); gateway fees, "
                     "contribution margin and operating profit cannot be computed.")
    if not cov["campaign_daily"]:
        notes.append("No marketing spend is recorded (ss.campaign_daily): marketing spend and CAC are unavailable.")
    if not cov["expenses"]:
        notes.append("No operating expenses are recorded (ss.expenses): operating profit is unavailable.")
    return {
        "as_of": a.isoformat(), "days": days, "current": cur, "previous": prev, "change_pct": change,
        "weekly": weekly[-26:], "missing_sources": missing, "notes": notes,
        "definitions": {
            "gross_revenue": "Order gross amounts before discounts; non-cancelled orders only.",
            "net_sales": "Gross revenue minus discounts; non-cancelled orders only.",
            "net_revenue": "Net sales minus refunds paid in the window. Refunds and cancelled orders are never revenue.",
            "gross_profit": "Net revenue minus COGS (COGS of refunded returns added back).",
            "contribution_margin": "Gross profit − marketing spend − courier cost − payment gateway fees.",
            "operating_profit": "Contribution margin − operating expenses (ss.expenses).",
            "aov": "Net sales / non-cancelled orders.", "cac": "Marketing spend / customers whose first order fell in the window.",
            "repeat_customer_share_pct": "Share of the window's orders placed by customers with an earlier order.",
        },
        "sources": {
            "revenue": ["finance_daily", "orders"], "refunds": ["payments"] if cov["payments"] else ["returns"],
            "cogs": ["finance_daily", "order_items", "returns"], "marketing": ["campaign_daily"], "courier": ["shipments"],
            "gateway": ["payments"], "operating_expenses": ["expenses"], "customers": ["orders", "customers"],
        },
        "evidence": [{"table": "finance_daily", "label": f"Daily finance {cur['start']}–{cur['end']}", "value": cur["net_revenue"]},
                     {"table": "orders", "label": f"Non-cancelled orders {cur['start']}–{cur['end']}", "value": cur["orders"]}],
    }


# ───────────────────────── Products ─────────────────────────

PRODUCT_SORTS = {"profit": "gross_profit", "revenue": "net_sales", "margin": "margin_pct", "returns": "return_rate_pct"}


@cached
def products(conn: Connection, days: int = 90, sort: str = "profit", limit: int = 200) -> dict:
    a = _as_of(conn)
    s, e = _win(a, days)
    data = rows(conn, f"""
        with li as (select i.product_id, sum(i.qty) units, sum(i.line_total) net_sales, sum(i.qty * i.unit_cost) cogs
                    from ss.order_items i join ss.orders o on o.id = i.order_id
                    where o.status <> 'cancelled' and {ist('o.placed_at')} between :s and :e group by 1),
             r as (select r.product_id, sum(i.qty) units from ss.returns r join ss.order_items i on i.id = r.order_item_id
                   join ss.orders o on o.id = r.order_id
                   where r.status <> 'rejected' and {ist('o.placed_at')} between :s and :e group by 1),
             last28 as (select i.product_id, sum(i.qty) filter (where {ist('o.placed_at')} > cast(:a as date) - 28) u_recent,
                               sum(i.qty) filter (where {ist('o.placed_at')} between cast(:a as date) - 55 and cast(:a as date) - 28) u_prior
                        from ss.order_items i join ss.orders o on o.id = i.order_id
                        where o.status <> 'cancelled' and {ist('o.placed_at')} between cast(:a as date) - 55 and :a group by 1),
             inv as (select distinct on (product_id) product_id, available from ss.inventory_snapshots
                     where snapshot_date <= :a order by product_id, snapshot_date desc)
        select p.id, p.sku, p.name, p.category, p.lifecycle, p.status, p.season, p.rating, p.review_count, s.name supplier,
               coalesce(li.units,0) units, coalesce(li.net_sales,0) net_sales, coalesce(li.cogs,0) cogs,
               coalesce(r.units,0) returned_units, coalesce(last28.u_recent,0) u_recent, coalesce(last28.u_prior,0) u_prior,
               inv.available
        from ss.products p join ss.suppliers s on s.id = p.supplier_id
        left join li on li.product_id = p.id left join r on r.product_id = p.id
        left join last28 on last28.product_id = p.id left join inv on inv.product_id = p.id""", s=s, e=e, a=a)
    variants: dict[int, list] = {}
    for v in rows(conn, "select product_id, variant_sku, size, colour, stock_on_hand, is_active from ss.product_variants order by product_id, id"):
        variants.setdefault(v["product_id"], []).append({k: v[k] for k in ("variant_sku", "size", "colour", "stock_on_hand", "is_active")})
    items = []
    for d in data:
        units, ns, cogs = int(d["units"]), float(d["net_sales"]), float(d["cogs"])
        gp = ns - cogs
        items.append({"product_id": d["id"], "sku": d["sku"], "name": d["name"], "category": d["category"], "supplier": d["supplier"],
                      "lifecycle": d["lifecycle"], "status": d["status"], "season": d["season"],
                      "rating": _n(d["rating"], 1), "review_count": d["review_count"],
                      "units": units, "net_sales": _f(ns), "cogs": _f(cogs), "gross_profit": _f(gp),
                      "margin_pct": _ratio(gp, ns, 100, 1), "returned_units": int(d["returned_units"]),
                      "return_rate_pct": _ratio(d["returned_units"], units, 100, 1),
                      "units_last_28d": int(d["u_recent"]), "units_prior_28d": int(d["u_prior"]),
                      "available": d["available"], "variants": variants.get(d["id"], []), "flags": []})
    sold = [i for i in items if i["units"] > 0]
    if sold:
        by_units = sorted(i["units"] for i in sold)
        best_cut = by_units[int(len(by_units) * 0.9)] if len(by_units) >= 10 else by_units[-1]
        sales_sorted = sorted(i["net_sales"] for i in sold)
        q75_sales = sales_sorted[int(len(sales_sorted) * 0.75)]
        margins = sorted(i["margin_pct"] for i in sold if i["margin_pct"] is not None)
        q25_margin = margins[int(len(margins) * 0.25)] if margins else None
        for i in items:
            f = i["flags"]
            if i["units"] > 0 and i["units"] >= best_cut:
                f.append("bestseller")
            daily = i["units_last_28d"] / 28
            if (i["available"] or 0) > 0 and (i["units_last_28d"] == 0 or (i["available"] / daily if daily else 1e9) > 120):
                f.append("slow_mover")
            if i["units"] >= 10 and (i["return_rate_pct"] or 0) >= 20:
                f.append("high_return")
            if i["units"] > 0 and i["net_sales"] >= q75_sales and q25_margin is not None and (i["margin_pct"] or 0) <= q25_margin:
                f.append("low_margin_high_sales")
            if (i["season"] or i["lifecycle"] == "seasonal") and i["units_prior_28d"] >= 5 and i["units_last_28d"] < 0.5 * i["units_prior_28d"]:
                f.append("seasonal_end")
    key = PRODUCT_SORTS.get(sort, "gross_profit")
    items.sort(key=lambda i: (i[key] is not None, i[key] or 0), reverse=True)
    tot_ns = sum(i["net_sales"] for i in items)
    tot_gp = sum(i["gross_profit"] for i in items)
    return {"as_of": a.isoformat(), "days": days, "start": s.isoformat(), "end": e.isoformat(), "sort": key,
            "totals": {"products": len(items), "products_sold": len(sold), "net_sales": _f(tot_ns), "gross_profit": _f(tot_gp),
                       "margin_pct": _ratio(tot_gp, tot_ns, 100, 1)},
            "items": items[:limit],
            "flag_rules": {"bestseller": "Top 10% of sold products by units in the window.",
                           "slow_mover": "Stock available and no units in the last 28 days, or > 120 days of cover at the 28-day rate.",
                           "high_return": "≥ 10 units sold and ≥ 20% of units returned (non-rejected returns).",
                           "low_margin_high_sales": "Top-quartile net sales and bottom-quartile margin among sold products.",
                           "seasonal_end": "Seasonal product whose last-28-day units fell below half of the prior 28 days."},
            "sources": ["order_items", "orders", "returns", "products", "product_variants", "inventory_snapshots"],
            "evidence": [{"table": "order_items", "label": f"Order lines {s}–{e} (non-cancelled orders)"},
                         {"table": "returns", "label": f"Returns on orders placed {s}–{e}"}]}


# ───────────────────────── Customers ─────────────────────────

@cached
def customers(conn: Connection) -> dict:
    a = _as_of(conn)
    base = rows(conn, f"""
        with o as (select o.* from ss.orders o where o.status <> 'cancelled' and {ist('o.placed_at')} <= :a),
             agg as (select customer_id, count(*) orders, sum(net_amount) net_sales,
                            count(*) filter (where discount_amount > 0) discounted,
                            min({ist('placed_at')}) first_day, max({ist('placed_at')}) last_day, max(placed_at) last_at
                     from o group by 1),
             u as (select o.customer_id, sum(i.qty) units from o join ss.order_items i on i.order_id = o.id group by 1),
             ru as (select o.customer_id, sum(i.qty) units from ss.returns r join ss.order_items i on i.id = r.order_item_id
                    join o on o.id = r.order_id where r.status <> 'rejected' group by 1),
             t as (select customer_id, count(*) n, max(opened_at) last_ticket from ss.support_tickets
                   where category ~* '{COMPLAINT_RE}' and {ist('opened_at')} between cast(:a as date) - 89 and :a group by 1)
        select c.id, c.code, c.segment, c.channel, c.loyalty_tier, agg.orders, agg.net_sales, agg.discounted, agg.first_day,
               agg.last_day, coalesce(u.units,0) units, coalesce(ru.units,0) returned_units,
               coalesce(t.n,0) complaint_tickets, (t.last_ticket is not null and t.last_ticket > agg.last_at) complaint_since_last_order
        from ss.customers c join agg on agg.customer_id = c.id left join u on u.customer_id = c.id
        left join ru on ru.customer_id = c.id left join t on t.customer_id = c.id""", a=a)
    total_customers = scalar(conn, "select count(*) from ss.customers")
    segs = {k: [] for k in ("new", "repeat", "high_value", "discount_sensitive", "inactive", "churn_risk", "high_returns")}
    if base:
        ns_sorted = sorted(float(b["net_sales"]) for b in base)
        hv_cut = ns_sorted[int(len(ns_sorted) * 0.9)]
    for b in base:
        since = (a - b["last_day"]).days
        b["days_since_last_order"] = since
        reasons = []
        if (a - b["first_day"]).days <= 30:
            segs["new"].append(b)
        if b["orders"] >= 2:
            segs["repeat"].append(b)
        if float(b["net_sales"]) >= hv_cut:
            segs["high_value"].append(b); b["high_value"] = True
        if b["orders"] >= 2 and b["discounted"] / b["orders"] >= 0.7:
            segs["discount_sensitive"].append(b)
        if since > 90:
            segs["inactive"].append(b)
        if b["orders"] >= 2 and since > 60:
            reasons.append(f"{b['orders']} orders, none in the last {since} days")
        if b["complaint_since_last_order"]:
            reasons.append(f"{b['complaint_tickets']} delivery/quality complaint ticket(s) in 90 days with no order since")
        if reasons:
            segs["churn_risk"].append(b); b["churn_reasons"] = reasons
        if b["units"] >= 3 and b["returned_units"] / b["units"] >= 0.4:
            segs["high_returns"].append(b)
    at_risk = sorted([b for b in base if b.get("high_value") and (b.get("churn_reasons") or b["days_since_last_order"] > 90)],
                     key=lambda b: -float(b["net_sales"]))[:10]
    monthly = [{"month": r["m"].isoformat()[:7], "ordering_customers": r["n"], "returning_customers": r["ret"],
                "repeat_purchase_rate_pct": _ratio(r["ret"], r["n"], 100, 1)}
               for r in rows(conn, f"""
        with o as (select customer_id, placed_at, date_trunc('month', {ist('placed_at')})::date m from ss.orders
                   where status <> 'cancelled' and {ist('placed_at')} <= :a),
             first as (select customer_id, min(m) fm from o group by 1)
        select o.m, count(distinct o.customer_id) n, count(distinct o.customer_id) filter (where first.fm < o.m) ret
        from o join first using (customer_id) where o.m >= date_trunc('month', cast(:a as date)) - interval '11 months'
        group by 1 order by 1""", a=a)]
    # Inactivity by recorded customer segment now vs 30 days ago (who is drifting away).
    by_segment = [{"segment": r["segment"], "customers": r["n"], "inactive_now": r["inact_now"], "inactive_30d_ago": r["inact_prev"],
                   "inactive_pct_now": _ratio(r["inact_now"], r["n"], 100, 1), "inactive_pct_30d_ago": _ratio(r["inact_prev"], r["n_prev"], 100, 1),
                   "change_pts": (round(_ratio(r["inact_now"], r["n"], 100, 1) - _ratio(r["inact_prev"], r["n_prev"], 100, 1), 1)
                                  if r["n"] and r["n_prev"] else None)}
                  for r in rows(conn, f"""
        with o as (select customer_id, {ist('placed_at')} d from ss.orders where status <> 'cancelled' and {ist('placed_at')} <= :a),
             c as (select c.segment, max(o.d) last_now, max(o.d) filter (where o.d <= cast(:a as date) - 30) last_prev
                   from ss.customers c join o on o.customer_id = c.id group by c.id, c.segment)
        select segment, count(*) n, count(*) filter (where last_now < cast(:a as date) - 90) inact_now,
               count(*) filter (where last_prev is not null) n_prev,
               count(*) filter (where last_prev < cast(:a as date) - 120) inact_prev
        from c group by 1 order by 1""", a=a)]
    by_segment.sort(key=lambda x: -(x["change_pts"] or -1e9))
    return {"as_of": a.isoformat(), "customers": total_customers, "customers_with_orders": len(base),
            "segments": {k: len(v) for k, v in segs.items()},
            "inactivity_by_segment": by_segment,
            "monthly_repeat_rate": monthly,
            "high_value_at_risk": [{"code": b["code"], "segment": b["segment"], "loyalty_tier": b["loyalty_tier"], "orders": b["orders"],
                                    "net_sales": _f(b["net_sales"]), "last_order": b["last_day"].isoformat(),
                                    "days_since_last_order": b["days_since_last_order"],
                                    "reasons": b.get("churn_reasons") or [f"no order in {b['days_since_last_order']} days"]}
                                   for b in at_risk],
            "rules": {"new": "First non-cancelled order within the last 30 days.",
                      "repeat": "Two or more non-cancelled orders.",
                      "high_value": "Top 10% of ordering customers by lifetime net sales.",
                      "discount_sensitive": "Two or more orders and at least 70% of them carried a discount.",
                      "inactive": "No order in the last 90 days.",
                      "churn_risk": "Two or more orders but none in the last 60 days, or a delivery/quality complaint ticket in the "
                                    "last 90 days with no order since.",
                      "high_returns": "At least 3 units bought and at least 40% of units returned (non-rejected returns)."},
            "sources": ["orders", "order_items", "returns", "customers", "support_tickets", "customer_metrics"],
            "evidence": [{"table": "orders", "label": f"Customer order history to {a}"},
                         {"table": "support_tickets", "label": "Complaint tickets in the last 90 days"}]}


# ───────────────────────── Marketing ─────────────────────────

@cached
def marketing(conn: Connection) -> dict:
    a = _as_of(conn)
    camps = rows(conn, "select * from ss.campaign_performance order by starts_on")
    halves = {r["campaign_id"]: r for r in rows(conn, """
        with mc as (select id, starts_on, least(ends_on, cast(:a as date)) e from ss.marketing_campaigns where starts_on <= :a),
             mid as (select id, starts_on + (e - starts_on) / 2 m from mc),
             sp as (select d.campaign_id, sum(d.spend) filter (where d.day <= mid.m) s1, sum(d.spend) filter (where d.day > mid.m) s2
                    from ss.campaign_daily d join mid on mid.id = d.campaign_id group by 1),
             nc as (select o.campaign_id,
                           count(*) filter (where (o.placed_at at time zone 'Asia/Kolkata')::date <= mid.m) n1,
                           count(*) filter (where (o.placed_at at time zone 'Asia/Kolkata')::date > mid.m) n2
                    from ss.orders o join mid on mid.id = o.campaign_id
                    where o.status <> 'cancelled' and not exists (select 1 from ss.orders p where p.customer_id = o.customer_id
                                                                  and p.placed_at < o.placed_at and p.status <> 'cancelled')
                    group by 1)
        select sp.campaign_id, sp.s1, sp.s2, coalesce(nc.n1,0) n1, coalesce(nc.n2,0) n2 from sp left join nc using (campaign_id)""", a=a)}
    owners = {r["id"]: r["name"] for r in rows(conn, "select mc.id, e.name from ss.marketing_campaigns mc join ss.employees e on e.id = mc.owner_id")}
    tot_clicks = sum(int(c["clicks"]) for c in camps)
    tot_orders = sum(int(c["attributed_orders"]) for c in camps)
    overall_conv = tot_orders / tot_clicks if tot_clicks else None
    clicks_sorted = sorted(int(c["clicks"]) for c in camps)
    med_clicks = clicks_sorted[len(clicks_sorted) // 2] if clicks_sorted else 0
    items = []
    for c in camps:
        spend, clicks, orders = float(c["spend"]), int(c["clicks"]), int(c["attributed_orders"])
        sales, newc = float(c["attributed_net_sales"]), int(c["new_customers"])
        roas = sales / spend if spend else None
        conv = orders / clicks if clicks else None
        flags = []
        if spend > 0 and roas is not None and roas < 1.5:
            flags.append("roas_below_1_5")
        if clicks >= med_clicks and clicks > 0 and overall_conv and conv is not None and conv < 0.5 * overall_conv:
            flags.append("high_traffic_low_conversion")
        h = halves.get(c["campaign_id"])
        cac1 = cac2 = None
        if h and h["n1"] and h["n2"]:
            cac1, cac2 = float(h["s1"] or 0) / h["n1"], float(h["s2"] or 0) / h["n2"]
            if cac1 > 0 and cac2 > 1.25 * cac1:
                flags.append("rising_cac")
        items.append({"campaign_id": c["campaign_id"], "code": c["code"], "name": c["name"], "channel": c["channel"],
                      "starts_on": c["starts_on"].isoformat(), "ends_on": c["ends_on"].isoformat(), "owner": owners.get(c["campaign_id"]),
                      "budget": _f(c["budget"]), "spend": _f(spend), "impressions": int(c["impressions"]), "clicks": clicks,
                      "ctr_pct": _ratio(clicks, c["impressions"], 100, 2), "cpc": _ratio(spend, clicks),
                      "attributed_orders": orders, "conversion_rate_pct": _ratio(orders, clicks, 100, 2),
                      "attributed_net_sales": _f(sales), "roas": _n(roas), "new_customers": newc, "cac": _ratio(spend, newc),
                      "cac_first_half": _n(cac1), "cac_second_half": _n(cac2), "flags": flags})
    channels: dict[str, dict] = {}
    for i in items:
        ch = channels.setdefault(i["channel"], {"channel": i["channel"], "campaigns": 0, "spend": 0.0, "impressions": 0, "clicks": 0,
                                                "attributed_orders": 0, "attributed_net_sales": 0.0, "new_customers": 0})
        ch["campaigns"] += 1
        for k in ("spend", "impressions", "clicks", "attributed_orders", "attributed_net_sales", "new_customers"):
            ch[k] += i[k]
    for ch in channels.values():
        ch["spend"], ch["attributed_net_sales"] = _f(ch["spend"]), _f(ch["attributed_net_sales"])
        ch["roas"] = _ratio(ch["attributed_net_sales"], ch["spend"])
        ch["cac"] = _ratio(ch["spend"], ch["new_customers"])
        ch["conversion_rate_pct"] = _ratio(ch["attributed_orders"], ch["clicks"], 100, 2)
    tot_spend = sum(i["spend"] for i in items)
    tot_sales = sum(i["attributed_net_sales"] for i in items)
    tot_new = sum(i["new_customers"] for i in items)
    return {"as_of": a.isoformat(), "campaigns": items,
            "channels": sorted(channels.values(), key=lambda x: -x["spend"]),
            "totals": {"campaigns": len(items), "spend": _f(tot_spend), "attributed_orders": tot_orders,
                       "attributed_net_sales": _f(tot_sales), "roas": _ratio(tot_sales, tot_spend), "new_customers": tot_new,
                       "cac": _ratio(tot_spend, tot_new), "conversion_rate_pct": _ratio(tot_orders, tot_clicks, 100, 2)},
            "attribution_note": "Attributed net sales are attributed (last-touch, ss.orders.campaign_id), not accounting revenue.",
            "flag_rules": {"roas_below_1_5": "Attributed net sales / spend below 1.5.",
                           "high_traffic_low_conversion": "Clicks at or above the median campaign and conversion below half the overall rate.",
                           "rising_cac": "CAC in the second half of the campaign's run > 1.25× the first half."},
            "sources": ["campaign_performance", "campaign_daily", "marketing_campaigns", "orders"],
            "evidence": [{"table": "campaign_daily", "label": "Campaign spend, impressions and clicks"},
                         {"table": "orders", "label": "Orders attributed via orders.campaign_id (last touch)"}]}


# ───────────────────────── Couriers ─────────────────────────

@cached
def couriers(conn: Connection, days: int = 90) -> dict:
    a = _as_of(conn)
    s, e = _win(a, days)
    cov = coverage(conn)
    refund_sql = ("(select coalesce(sum(p.amount),0) from ss.payments p where p.order_id = sh.order_id and p.kind='refund' and p.status='succeeded')"
                  if cov["payments"] else
                  "(select coalesce(sum(r.refund_amount),0) from ss.returns r where r.order_id = sh.order_id and r.status='refunded')")
    late_cond = f"(({ist('sh.delivered_at')} > sh.promised_by) or (sh.delivered_at is null and sh.status in ('pending','in_transit') and sh.promised_by < cast(:a as date)))"
    data = rows(conn, f"""
        with sh as (select sh.*, {late_cond} is_late from ss.shipments sh join ss.orders o on o.id = sh.order_id
                    where {ist('o.placed_at')} between :s and :e)
        select sh.carrier, count(*) n, count(*) filter (where is_late) late,
               count(*) filter (where status in ('failed','returned_to_origin')) failed,
               avg(attempts) avg_attempts, avg(cost) avg_cost, sum(cost) total_cost,
               sum({refund_sql}) filter (where is_late or status in ('failed','returned_to_origin')) refunds_affected
        from sh group by 1 order by n desc""", s=s, e=e, a=a)
    tickets = {r["carrier"]: r["n"] for r in rows(conn, f"""
        select coalesce(t.carrier, sh.carrier) carrier, count(distinct t.id) n
        from ss.support_tickets t left join ss.shipments sh on sh.order_id = t.order_id
        where t.category ~* '{LATE_TICKET_RE}' and {ist('t.opened_at')} between :s and :e
          and coalesce(t.carrier, sh.carrier) is not null group by 1""", s=s, e=e)}
    items = [{"carrier": r["carrier"], "shipments": r["n"], "late": r["late"], "late_rate_pct": _ratio(r["late"], r["n"], 100, 1),
              "failed_or_rto": r["failed"], "failed_rto_rate_pct": _ratio(r["failed"], r["n"], 100, 1),
              "avg_attempts": _n(r["avg_attempts"]), "avg_cost": _n(r["avg_cost"]), "total_cost": _n(r["total_cost"]),
              "late_delivery_tickets": tickets.get(r["carrier"], 0), "refunds_on_affected_orders": _f(r["refunds_affected"])}
             for r in data]
    tot = sum(i["shipments"] for i in items)
    overall_late = _ratio(sum(i["late"] for i in items), tot, 100, 1)
    for i in items:
        i["underperforming"] = bool(overall_late is not None and i["shipments"] >= 30 and (i["late_rate_pct"] or 0) > 1.25 * overall_late
                                    and (i["late_rate_pct"] or 0) - overall_late >= 2)
    weekly = [{"week_end": (a - timedelta(days=7 * int(r["k"]))).isoformat(), "carrier": r["carrier"], "shipments": r["n"],
               "late_rate_pct": _ratio(r["late"], r["n"], 100, 1)}
              for r in rows(conn, f"""
        with sh as (select sh.*, {late_cond} is_late, {ist('o.placed_at')} d from ss.shipments sh join ss.orders o on o.id = sh.order_id
                    where {ist('o.placed_at')} between cast(:a as date) - 181 and :a)
        select floor((cast(:a as date) - d) / 7)::int k, carrier, count(*) n, count(*) filter (where is_late) late
        from sh group by 1, 2 order by 1 desc, 2""", a=a)]
    return {"as_of": a.isoformat(), "days": days, "start": s.isoformat(), "end": e.isoformat(), "overall_late_rate_pct": overall_late,
            "carriers": items, "weekly": weekly,
            "missing_sources": [k for k in ("shipment_costs", "shipment_attempts") if not cov[k]],
            "definitions": {"late": "Delivered after promised_by (IST), or still undelivered past promised_by.",
                            "underperforming": "≥ 30 shipments and a late rate > 1.25× the overall rate and ≥ 2 points above it.",
                            "refunds_on_affected_orders": "Refunds on orders whose shipment was late, failed or RTO ("
                            + ("ss.payments" if cov["payments"] else "ss.returns") + ")."},
            "sources": ["shipments", "orders", "support_tickets", "payments" if cov["payments"] else "returns"],
            "evidence": [{"table": "shipments", "label": f"Shipments for orders placed {s}–{e}"},
                         {"table": "support_tickets", "label": "Delivery-related tickets in the window"}]}


# ───────────────────────── Support ─────────────────────────

@cached
def support(conn: Connection, days: int = 60) -> dict:
    a = _as_of(conn)
    s, e = _win(a, days)
    ps, pe = _win(a, days, 1)
    by_cat = rows(conn, f"""
        select category, count(*) filter (where {ist('opened_at')} between :s and :e) n,
               count(*) filter (where {ist('opened_at')} between :ps and :pe) prev
        from ss.support_tickets where {ist('opened_at')} between :ps and :e group by 1 order by 2 desc""", s=s, e=e, ps=ps, pe=pe)
    weekly = [{"week_end": (a - timedelta(days=7 * int(r["k"]))).isoformat(), "category": r["category"], "tickets": r["n"]}
              for r in rows(conn, f"""
        select floor((cast(:a as date) - {ist('opened_at')}) / 7)::int k, category, count(*) n from ss.support_tickets
        where {ist('opened_at')} between :s and :e group by 1, 2 order by 1 desc, 3 desc""", a=a, s=s, e=e)]
    backlog_dept = rows(conn, f"""
        select coalesce(department, 'Unassigned') department, count(*) open, count(*) filter (where status='escalated') escalated,
               max(cast(:a as date) - {ist('opened_at')}) oldest_days
        from ss.support_tickets where status in ('open','escalated') and {ist('opened_at')} <= :a group by 1 order by 2 desc""", a=a)
    backlog_assignee = rows(conn, f"""
        select e.name assignee, coalesce(t.department, e.department) department, count(*) open
        from ss.support_tickets t join ss.employees e on e.id = t.assigned_employee_id
        where t.status in ('open','escalated') and {ist('t.opened_at')} <= :a group by 1, 2 order by 3 desc limit 15""", a=a)
    t = one(conn, f"""
        select count(*) n, percentile_cont(0.5) within group (order by extract(epoch from first_response_at - opened_at)/3600)
                 filter (where first_response_at is not null) med_first,
               percentile_cont(0.5) within group (order by extract(epoch from resolved_at - opened_at)/3600)
                 filter (where resolved_at is not null) med_resolve,
               avg(csat) csat, count(csat) csat_n, count(*) filter (where status='escalated') escalated
        from ss.support_tickets where {ist('opened_at')} between :s and :e""", s=s, e=e)
    prev_n = scalar(conn, f"select count(*) from ss.support_tickets where {ist('opened_at')} between :ps and :pe", ps=ps, pe=pe)
    causes = rows(conn, f"""select root_cause, count(*) n from ss.support_tickets where root_cause is not null
                            and {ist('opened_at')} between :s and :e group by 1 order by 2 desc limit 8""", s=s, e=e)
    esc = rows(conn, f"""select t.id, {ist('t.opened_at')} opened, t.category, t.priority, t.summary, t.department
                         from ss.support_tickets t where t.status='escalated' and {ist('t.opened_at')} <= :a
                         order by t.opened_at desc limit 10""", a=a)
    cats = [{"category": r["category"], "tickets": r["n"], "previous": r["prev"], "change": r["n"] - r["prev"],
             "change_pct": pct(r["n"], r["prev"])} for r in by_cat]
    return {"as_of": a.isoformat(), "days": days, "start": s.isoformat(), "end": e.isoformat(),
            "totals": {"tickets": t["n"], "previous_tickets": prev_n, "change_pct": pct(t["n"], prev_n),
                       "median_first_response_hours": _n(t["med_first"], 1), "median_resolution_hours": _n(t["med_resolve"], 1),
                       "csat_avg": _n(t["csat"], 2), "csat_responses": t["csat_n"], "escalated": t["escalated"],
                       "open_backlog": sum(r["open"] for r in backlog_dept)},
            "by_category": cats, "biggest_increases": sorted([c for c in cats if c["change"] > 0], key=lambda c: -c["change"])[:5],
            "weekly": weekly,
            "backlog_by_department": [{**r, "oldest_days": r["oldest_days"]} for r in backlog_dept],
            "backlog_by_assignee": backlog_assignee,
            "root_causes": [{"root_cause": r["root_cause"], "tickets": r["n"]} for r in causes],
            "escalations": [{"id": r["id"], "opened_on": r["opened"].isoformat(), "category": r["category"], "priority": r["priority"],
                             "department": r["department"], "summary": r["summary"]} for r in esc],
            "sources": ["support_tickets", "employees"],
            "evidence": [{"table": "support_tickets", "label": f"Tickets opened {s}–{e}", "value": t["n"]},
                         {"table": "support_tickets", "label": f"Tickets opened {ps}–{pe}", "value": prev_n}]}


# ───────────────────────── Incidents ─────────────────────────

def incidents(conn: Connection, status: str | None = None, limit: int = 100) -> dict:
    a = _as_of(conn)
    items = [{"id": r["id"], "opened_at": r["opened_at"].isoformat(), "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
              "kind": r["kind"], "severity": r["severity"], "department": r["department"], "title": r["title"],
              "description": r["description"], "root_cause": r["root_cause"], "impact": r["impact"], "status": r["status"],
              "owner": r["owner"], "duration_hours": _n(r["hours"], 1), "entities": r["entities"], "evidence": r["evidence"]}
             for r in rows(conn, """
        select i.*, e.name owner, extract(epoch from coalesce(i.resolved_at, i.opened_at) - i.opened_at)/3600 hours
        from ss.incidents i left join ss.employees e on e.id = i.owner_id
        where (cast(:st as text) is null or i.status = :st) and (i.opened_at at time zone 'Asia/Kolkata')::date <= :a
        order by i.opened_at desc limit :l""", st=status, a=a, l=limit)]
    counts = rows(conn, """select kind, severity, status, count(*) n from ss.incidents
                           where (opened_at at time zone 'Asia/Kolkata')::date <= :a group by 1, 2, 3 order by 4 desc""", a=a)
    return {"as_of": a.isoformat(), "count": len(items), "items": items, "counts": counts,
            "sources": ["incidents", "employees"],
            "evidence": [{"table": "incidents", "id": i["id"], "label": i["title"]} for i in items[:20]]}


# ───────────────────────── Decisions and discussions ─────────────────────────

OUTCOME_CLASS = {"positive": "success", "negative": "failure", "mixed": "mixed", "pending": "pending"}


def _names(conn: Connection, ids: set[int]) -> dict[int, str]:
    return {r["id"]: r["name"] for r in rows(conn, "select id, name from ss.employees where id = any(:i)", i=list(ids))} if ids else {}


def _people(v: Any, names: dict[int, str]) -> list[str]:
    """details.recommended_by / opposed_by may hold employee ids, names or {id,name} objects."""
    if v is None:
        return []
    out = []
    for x in (v if isinstance(v, list) else [v]):
        if isinstance(x, dict):
            x = x.get("name") or x.get("id")
        if isinstance(x, int) or (isinstance(x, str) and x.isdigit()):
            out.append(names.get(int(x), str(x)))
        elif x:
            out.append(str(x))
    return out


def _ids_in(v: Any) -> set[int]:
    out: set[int] = set()
    for x in (v if isinstance(v, list) else [v] if v is not None else []):
        if isinstance(x, dict):
            x = x.get("id")
        if isinstance(x, int) or (isinstance(x, str) and x.isdigit()):
            out.add(int(x))
    return out


def _decision(r: dict, names: dict[int, str], stances: dict[int, dict]) -> dict:
    d = r["details"] or {}
    st = stances.get(r["id"], {})
    rec = _people(d.get("recommended_by"), names) or st.get("supports", [])
    opp = _people(d.get("opposed_by"), names) or st.get("opposes", [])
    return {"id": r["id"], "decided_at": r["decided_at"].isoformat(), "date": r["decided_at"].date().isoformat(), "title": r["title"],
            "department": r["department"], "category": d.get("category") or r["department"],
            "owner": {"id": r["owner_id"], "name": r["owner_name"], "title": r["owner_title"]},
            "recommended_by": rec, "opposed_by": opp,
            "rationale": r["rationale"], "problem": d.get("problem"),
            "alternatives": d.get("alternatives") or r["alternatives"],
            "chosen": d.get("chosen_option") or d.get("chosen"),
            "rejected": d.get("rejected_alternatives") or d.get("rejected"),
            "evidence": d.get("evidence") or [], "assumptions": d.get("assumptions") or [], "risks": d.get("risks") or [],
            "expected_outcome": d.get("expected_outcome") or d.get("expected_impact") or r["expected_outcome"],
            "expected_financial_impact_inr": d.get("expected_financial_impact_inr"),
            "expected_operational_impact": d.get("expected_operational_impact"),
            "actual_outcome": r["actual_outcome"], "outcome_evidence": d.get("outcome_evidence") or [],
            "outcome_status": r["outcome_status"], "outcome_class": d.get("outcome_class") or OUTCOME_CLASS.get(r["outcome_status"]),
            "variance": d.get("variance"), "lessons": d.get("lessons_learned") or d.get("lessons"), "confidence": d.get("confidence"),
            "review_date": d.get("review_on") or d.get("review_date"), "meeting_id": r["meeting_id"], "source_ref": r["source_ref"],
            "entities": r["entities"], "discussion_posts": st.get("n", 0)}


DECISION_SQL = """
    select d.*, e.name owner_name, e.title owner_title from ss.decisions d join ss.employees e on e.id = d.owner_id"""


def _stances(conn: Connection, ids: list[int]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for r in rows(conn, """select x.decision_id, x.stance, e.name from ss.discussions x join ss.employees e on e.id = x.author_id
                           where x.decision_id = any(:i) order by x.posted_at""", i=ids):
        s = out.setdefault(r["decision_id"], {"supports": [], "opposes": [], "n": 0})
        s["n"] += 1
        key = "supports" if r["stance"] in ("proposes", "supports") else "opposes" if r["stance"] == "opposes" else None
        if key and r["name"] not in s[key]:
            s[key].append(r["name"])
    return out


def decisions(conn: Connection, q: str | None = None, outcome_class: str | None = None, category: str | None = None,
              limit: int = 100) -> dict:
    a = _as_of(conn)
    cond, params = ["(d.decided_at at time zone 'Asia/Kolkata')::date <= :a"], {"a": a, "l": limit}
    if q and q.strip():
        cond.append("""(d.title ilike :like or d.rationale ilike :like or coalesce(d.alternatives,'') ilike :like
                        or d.details::text ilike :like or exists (select 1 from ss.discussions x where x.decision_id = d.id
                        and x.search @@ websearch_to_tsquery('english', :q)))""")
        params.update(like=f"%{q.strip()}%", q=q.strip())
    if outcome_class:
        # Generator classes: success/partial/failed/unevaluable/reversed/obsolete; base status fallback for older orgs.
        oc = {"failure": ["failed", "failure"], "failed": ["failed", "failure"], "mixed": ["mixed", "partial"],
              "partial": ["partial", "mixed"]}.get(outcome_class, [outcome_class])
        cond.append("""coalesce(d.details->>'outcome_class', case d.outcome_status when 'positive' then 'success' when 'negative'
                       then 'failure' else d.outcome_status end) = any(:oc)"""); params["oc"] = oc
    if category:
        cond.append("lower(coalesce(d.details->>'category', d.department)) = lower(:cat)"); params["cat"] = category
    found = rows(conn, DECISION_SQL + " where " + " and ".join(cond) + " order by d.decided_at desc limit :l", **params)
    ids = {i for r in found for k in ("recommended_by", "opposed_by") for i in _ids_in((r["details"] or {}).get(k))}
    names = _names(conn, ids)
    st = _stances(conn, [r["id"] for r in found])
    items = [_decision(r, names, st) for r in found]
    return {"as_of": a.isoformat(), "count": len(items), "items": items,
            "sources": ["decisions", "employees", "discussions"],
            "evidence": [{"table": "decisions", "id": i["id"], "label": i["title"]} for i in items[:20]]}


def decision_detail(conn: Connection, decision_id: int) -> dict | None:
    r = one(conn, DECISION_SQL + " where d.id = :i", i=decision_id)
    if not r:
        return None
    d = r["details"] or {}
    names = _names(conn, _ids_in(d.get("recommended_by")) | _ids_in(d.get("opposed_by")))
    item = _decision(r, names, _stances(conn, [decision_id]))
    thread = discussions(conn, decision_id=decision_id, limit=200)["items"]
    meeting = one(conn, "select id, held_at, title, department, summary, source_ref from ss.meetings where id = :i", i=r["meeting_id"]) \
        if r["meeting_id"] else None
    mem = rows(conn, "select id, kind, occurred_at, title, description, outcome from ss.memory_items where source_table='decisions' and source_id = :s",
               s=str(decision_id))
    commitments = rows(conn, """select c.id, c.description, c.due_on, c.status, e.name owner from ss.commitments c
                                join ss.employees e on e.id = c.owner_id where c.decision_id = :i order by c.due_on""", i=decision_id)
    return {"decision": item, "details": d, "discussions": thread,
            "meeting": {**meeting, "held_at": meeting["held_at"].isoformat()} if meeting else None,
            "memory": [{**m, "occurred_at": m["occurred_at"].isoformat()} for m in mem],
            "commitments": [{**c, "due_on": c["due_on"].isoformat()} for c in commitments],
            "evidence": [{"table": "decisions", "id": decision_id, "label": r["title"]}]
                        + [{"table": "discussions", "id": x["id"], "label": x["subject"][:80]} for x in thread[:10]]}


def discussions(conn: Connection, q: str | None = None, decision_id: int | None = None, verification: str | None = None,
                limit: int = 50, offset: int = 0) -> dict:
    a = _as_of(conn)
    cond, params = ["(x.posted_at at time zone 'Asia/Kolkata')::date <= :a"], {"a": a, "l": limit, "o": offset}
    order = "x.posted_at"
    if q and q.strip():
        cond.append("(x.search @@ websearch_to_tsquery('english', :q) or x.subject ilike :like or x.body ilike :like)")
        params.update(q=q.strip(), like=f"%{q.strip()}%")
        order = "ts_rank(x.search, websearch_to_tsquery('english', :q)) desc, x.posted_at desc"
    if decision_id is not None:
        cond.append("x.decision_id = :d"); params["d"] = decision_id
    if verification:
        cond.append("x.verification = :v"); params["v"] = verification
        if decision_id is None and not (q and q.strip()):
            order = "x.posted_at desc"  # "what has been contradicted?" — most recent statements first
    where = " and ".join(cond)
    total = scalar(conn, f"select count(*) from ss.discussions x where {where}", **params)
    items = [{"id": r["id"], "thread_id": r["thread_id"], "posted_at": r["posted_at"].isoformat(),
              "author": {"id": r["author_id"], "name": r["author"], "title": r["author_title"]}, "department": r["department"],
              "channel": r["channel"], "subject": r["subject"], "body": r["body"], "stance": r["stance"],
              "confidence": _n(r["confidence"]), "verification": r["verification"], "entities": r["entities"],
              "evidence": r["evidence"], "decision_id": r["decision_id"], "meeting_id": r["meeting_id"]}
             for r in rows(conn, f"""select x.id, x.thread_id, x.posted_at, x.author_id, x.department, x.channel, x.subject, x.body,
                                           x.stance, x.confidence, x.verification, x.entities, x.evidence, x.decision_id, x.meeting_id,
                                           e.name author, e.title author_title
                                    from ss.discussions x join ss.employees e on e.id = x.author_id
                                    where {where} order by {order} limit :l offset :o""", **params)]
    return {"total": total, "items": items,
            "note": "Discussion posts are what people said, not facts; `verification` says whether the records bore them out.",
            "evidence": [{"table": "discussions", "id": i["id"], "label": i["subject"][:80]} for i in items[:20]]}


# ───────────────────────── Revenue drivers ─────────────────────────

@cached
def revenue_drivers(conn: Connection, days: int = 30) -> dict:
    """Where net sales changed between the current and the previous window (category, channel, campaign vs organic)."""
    a = _as_of(conn)
    s, e = _win(a, days)
    ps, pe = _win(a, days, 1)

    def split(sql_dim: str, join: str = "") -> list[dict]:
        out = []
        for r in rows(conn, f"""
                select {sql_dim} k, coalesce(sum(x.v) filter (where x.d between :s and :e), 0) cur,
                       coalesce(sum(x.v) filter (where x.d between :ps and :pe), 0) prev
                from (select {ist('o.placed_at')} d, o.* , {'i.product_id, i.line_total' if join else 'o.net_amount'} v
                      from ss.orders o {join} where o.status <> 'cancelled' and {ist('o.placed_at')} between :ps and :e) x
                {'join ss.products p on p.id = x.product_id' if join else ''}
                group by 1 order by (coalesce(sum(x.v) filter (where x.d between :s and :e), 0)
                                     - coalesce(sum(x.v) filter (where x.d between :ps and :pe), 0))""", s=s, e=e, ps=ps, pe=pe):
            cur, prev = float(r["cur"]), float(r["prev"])
            out.append({"key": r["k"], "current": _f(cur), "previous": _f(prev), "change": _f(cur - prev), "change_pct": pct(cur, prev)})
        return out

    by_category = split("p.category", "join ss.order_items i on i.order_id = o.id")
    # The category split uses order-line totals (net of line discounts); channel and source use order net amounts.
    by_channel = split("x.channel")
    by_source = split("case when x.campaign_id is null then 'no campaign (organic / unattributed)' else 'campaign-attributed' end")
    cur = one(conn, f"""select count(*) n, coalesce(sum(net_amount),0) ns, coalesce(sum(discount_amount),0) disc,
                               coalesce(sum(gross_amount),0) gross from ss.orders
                        where status <> 'cancelled' and {ist('placed_at')} between :s and :e""", s=s, e=e)
    prev = one(conn, f"""select count(*) n, coalesce(sum(net_amount),0) ns, coalesce(sum(discount_amount),0) disc,
                                coalesce(sum(gross_amount),0) gross from ss.orders
                         where status <> 'cancelled' and {ist('placed_at')} between :s and :e""", s=ps, e=pe)
    aov_c = float(cur["ns"]) / cur["n"] if cur["n"] else None
    aov_p = float(prev["ns"]) / prev["n"] if prev["n"] else None
    return {"as_of": a.isoformat(), "days": days, "current_window": [s.isoformat(), e.isoformat()],
            "previous_window": [ps.isoformat(), pe.isoformat()],
            "net_sales": {"current": _f(cur["ns"]), "previous": _f(prev["ns"]), "change": _f(float(cur["ns"]) - float(prev["ns"])),
                          "change_pct": pct(float(cur["ns"]), float(prev["ns"]))},
            "orders": {"current": cur["n"], "previous": prev["n"], "change_pct": pct(cur["n"], prev["n"])},
            "aov": {"current": _n(aov_c), "previous": _n(aov_p), "change_pct": pct(aov_c, aov_p) if aov_c and aov_p else None},
            "discount_rate_pct": {"current": _ratio(cur["disc"], cur["gross"], 100, 1), "previous": _ratio(prev["disc"], prev["gross"], 100, 1)},
            "by_category": by_category, "by_channel": by_channel, "by_source": by_source,
            "sources": ["orders", "order_items", "products"],
            "evidence": [{"table": "orders", "label": f"Non-cancelled orders {s}–{e} vs {ps}–{pe}"}]}
