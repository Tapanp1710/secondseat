"""Business insights computed only from persisted Sunday data (orders, order lines, stock ledger, decisions).

Honesty rules: every insight states the data it rests on (window, days with sales, number of orders). Reorder
suggestions are arithmetic on observed sales velocity, labelled "illustrative" whenever the history is short or the
business is marked as demo data. Nothing is forecast beyond a stated simple rule; nothing is invented.
"""
from __future__ import annotations

from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from . import analytics as A
from .core import Member

TZ = "Asia/Kolkata"
WINDOW_DAYS = 14
HORIZON_DAYS = A.REORDER_HORIZON_DAYS  # the reorder rule is analytics.reorder_plan's (shared with /ask and the purchase orders)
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
    # Reorder figures (daily rate, days of cover, suggested quantity) come from the ONE shared rule in analytics.reorder_plan:
    # last 14 Asia/Kolkata calendar days, whatever window_days the other insight figures use, so /ask and the proactive
    # purchase order show the same numbers for the same product.
    plan = {r["product_id"]: r for r in A.reorder_plan(conn, b)}
    cfg = A.reorder_settings(conn, b)
    for r in per:
        r["days_of_cover"] = plan[r["product_id"]]["days_of_cover"] if r["product_id"] in plan else None
    best = sorted([r for r in per if r["revenue_paise"] > 0], key=lambda r: -r["revenue_paise"])[:5]
    slow = sorted([r for r in per if r["stock_milli"] > 0 and r["sold_milli"] == 0], key=lambda r: -r["stock_milli"] * r["price_paise"])[:5]
    low = [r for r in per if r["stock_milli"] <= r["low_stock_milli"]]
    rw = A.REORDER_WINDOW_DAYS
    reorder = [{"product_id": x["product_id"], "name": x["name"], "unit": x["unit"], "stock_milli": x["stock_milli"],
                "daily_rate_milli": x["daily_rate_milli"], "suggested_qty_milli": x["suggested_qty_milli"], "days_of_cover": x["days_of_cover"],
                "evidence": x["evidence"], "reorder": x["reorder"],
                "reason": f"sells about {x['daily_rate_milli'] / 1000:g} {x['unit']}/day over the last {x['reorder']['history_days']} day(s) "
                          f"of a {rw}-day window; {x['days_of_cover']} days of stock left, below the {HORIZON_DAYS}-day reorder horizon. "
                          f"Order {A.qty(x['suggested_qty_milli'], x['unit'])}: {x['reorder']['explanation']}"}
               for x in A.reorder_recommendations(conn, b)]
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
            "low_stock": [{**strip(r), "suggested_qty_milli": plan[r["product_id"]]["suggested_qty_milli"],
                           "reorder": plan[r["product_id"]]["reorder"]} for r in low],
            "reorder": reorder[:8], "inventory_trend": trend, "channels": channels,
            "decisions": decisions, "rules": {"reorder": A.reorder_rule(rw, cfg["cover_days"], cfg["level_multiplier_tenths"]),
                                              "daily_rate": f"Best sellers, slow movers and totals cover the last {window_days} days; "
                                                            f"reorder rates and days of stock use the last {rw} days."}}
