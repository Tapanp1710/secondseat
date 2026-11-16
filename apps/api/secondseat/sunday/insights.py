"""Business insights computed only from persisted Sunday data (orders, order lines, stock ledger, decisions).

Honesty rules: every insight states the data it rests on (window, days with sales, number of orders). Reorder
suggestions are arithmetic on observed sales velocity, labelled "illustrative" whenever the history is short or the
business is marked as demo data. Nothing is forecast beyond a stated simple rule; nothing is invented.
"""
from __future__ import annotations

from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from .analytics import _whole_units
from .core import Member

TZ = "Asia/Kolkata"
WINDOW_DAYS = 14
LEAD_DAYS = 3          # reorder rule: cover lead time + safety at the observed daily rate
SAFETY_DAYS = 2
MIN_DAYS_FOR_ADVICE = 7


def insights(conn: Connection, m: Member, window_days: int = WINDOW_DAYS) -> dict:
    b = m.business_id
    demo = bool(scalar(conn, "select demo_data from sd.businesses where id = :b", b=b))
    basis = one(conn, f"""select count(*)::int orders, count(distinct (created_at at time zone '{TZ}')::date)::int days_with_sales,
                                 min(created_at) first_at, max(created_at) last_at, coalesce(sum(total_paise), 0)::bigint revenue_paise
                          from sd.orders where business_id = :b and status = 'completed' and created_at >= now() - make_interval(days => :w)""",
                b=b, w=window_days)
    per = rows(conn, f"""select p.id product_id, p.name, p.unit, p.category, p.stock_milli, p.low_stock_milli, p.price_paise,
                                coalesce(s.qty, 0)::bigint sold_milli, coalesce(s.revenue, 0)::bigint revenue_paise, s.last_sale
                         from sd.products p left join (
                             select i.product_id, sum(i.qty_milli) qty, sum(i.line_paise) revenue, max(o.created_at) last_sale
                             from sd.order_items i join sd.orders o on o.id = i.order_id
                             where i.business_id = :b and o.status = 'completed' and o.created_at >= now() - make_interval(days => :w)
                             group by i.product_id) s on s.product_id = p.id
                         where p.business_id = :b and p.active order by p.name""", b=b, w=window_days)
    days = max(1, basis["days_with_sales"])
    short_history = basis["days_with_sales"] < MIN_DAYS_FOR_ADVICE
    label = ("illustrative: based on synthetic demo data" if demo else
             f"illustrative: only {basis['days_with_sales']} day(s) of sales" if short_history else "based on recorded sales")
    for r in per:
        r["daily_rate_milli"] = r["sold_milli"] // window_days
        r["days_of_cover"] = round(r["stock_milli"] / r["daily_rate_milli"], 1) if r["daily_rate_milli"] else None
    best = sorted([r for r in per if r["revenue_paise"] > 0], key=lambda r: -r["revenue_paise"])[:5]
    slow = sorted([r for r in per if r["stock_milli"] > 0 and r["sold_milli"] == 0], key=lambda r: -r["stock_milli"] * r["price_paise"])[:5]
    low = [r for r in per if r["stock_milli"] <= r["low_stock_milli"]]
    reorder = []
    for r in per:
        need = r["daily_rate_milli"] * (LEAD_DAYS + SAFETY_DAYS)
        if r["daily_rate_milli"] and r["stock_milli"] < need:
            reorder.append({"product_id": r["product_id"], "name": r["name"], "unit": r["unit"], "stock_milli": r["stock_milli"],
                            "daily_rate_milli": r["daily_rate_milli"],
                            # pieces and packs are ordered whole (as in analytics.reorder_recommendations): never "10.07 piece"
                            "suggested_qty_milli": _whole_units(need - r["stock_milli"] + r["low_stock_milli"], r["unit"]),
                            "days_of_cover": r["days_of_cover"],
                            "reason": f"sells about {r['daily_rate_milli'] / 1000:g} {r['unit']}/day over {window_days} days; "
                                      f"{r['days_of_cover']} days of stock left, below {LEAD_DAYS + SAFETY_DAYS} days (lead {LEAD_DAYS} + safety {SAFETY_DAYS})"})
    reorder.sort(key=lambda x: x["days_of_cover"] if x["days_of_cover"] is not None else 0)
    trend = rows(conn, f"""select to_char(d, 'YYYY-MM-DD') as day,
                                  coalesce(sum(-v.delta_milli) filter (where v.reason in ('storefront_order', 'counter_sale')), 0)::bigint sold_milli,
                                  coalesce(sum(v.delta_milli) filter (where v.reason = 'restock'), 0)::bigint restocked_milli
                           from generate_series((now() at time zone '{TZ}')::date - 6, (now() at time zone '{TZ}')::date, interval '1 day') d
                           left join sd.inventory_movements v on v.business_id = :b and (v.at at time zone '{TZ}')::date = d::date
                           group by d order by d""", b=b)
    channels = rows(conn, """select channel, count(*)::int orders, coalesce(sum(total_paise), 0)::bigint revenue_paise from sd.orders
                             where business_id = :b and status = 'completed' and created_at >= now() - make_interval(days => :w)
                             group by channel order by channel""", b=b, w=window_days)
    decisions = one(conn, """select count(*) filter (where status in ('pending', 'deferred', 'needs_clarification'))::int open,
                                    count(*) filter (where status = 'confirmed')::int confirmed,
                                    count(*) filter (where status = 'rejected')::int rejected,
                                    count(*) filter (where status = 'stale')::int stale
                             from sd.decisions where business_id = :b""", b=b)
    strip = lambda r: {k: r[k] for k in ("product_id", "name", "unit", "category", "stock_milli", "sold_milli", "revenue_paise", "days_of_cover")}
    headline = []
    if best:
        headline.append(f"Best seller: {best[0]['name']} (₹{best[0]['revenue_paise'] / 100:,.0f} in {window_days} days).")
    if low:
        headline.append(f"{len(low)} product(s) at or below their low-stock level.")
    if reorder:
        headline.append(f"Reorder soon: {reorder[0]['name']} ({reorder[0]['days_of_cover']} days of stock at the current rate).")
    if slow:
        headline.append(f"Not selling: {slow[0]['name']} has stock but no sales in {window_days} days.")
    return {"window_days": window_days, "label": label, "demo_data": demo,
            "data_label": "synthetic_demo" if demo else "live",  # same vocabulary as /analytics and /ask
            "basis": {"orders": basis["orders"], "days_with_sales": basis["days_with_sales"], "revenue_paise": int(basis["revenue_paise"]),
                      "first_at": basis["first_at"], "last_at": basis["last_at"]},
            "headline": headline, "best_sellers": [strip(r) for r in best], "slow_movers": [strip(r) for r in slow],
            "low_stock": [strip(r) for r in low], "reorder": reorder[:8], "inventory_trend": trend, "channels": channels,
            "decisions": decisions, "rules": {"reorder": f"reorder when stock < daily rate × {LEAD_DAYS + SAFETY_DAYS} days",
                                              "daily_rate": f"units sold in the last {window_days} days ÷ {window_days}"}}
