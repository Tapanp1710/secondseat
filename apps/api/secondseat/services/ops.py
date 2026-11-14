"""Deterministic operational intelligence.

Every authoritative number in SecondSeat comes from these SQL queries. The LLM
only ever sees their results; it never computes or invents business metrics.
All business dates are evaluated in IST, relative to the simulation's `sim_as_of`.
"""
from datetime import date, timedelta
from typing import Any

from sqlalchemy.engine import Connection

from ..db import one, org_scope, rows, scalar

IST_DAY = "(({col}) at time zone 'Asia/Kolkata')::date"

# Operational tables change only when the synthetic organisation is re-seeded, so
# aggregate results are cached briefly per process. Ledger, reviews, scenarios and
# conversations are never cached.
_CACHE: dict = {}
CACHE_TTL_S = 300


def cached(fn):
    import functools
    import time as _t

    @functools.wraps(fn)
    def wrapper(conn, *args, **kwargs):
        # Keyed by organisation (database) first: one process serves several isolated orgs.
        key = (org_scope(conn), fn.__name__, args, tuple(sorted(kwargs.items())))
        hit = _CACHE.get(key)
        if hit and _t.monotonic() - hit[0] < CACHE_TTL_S:
            return hit[1]
        val = fn(conn, *args, **kwargs)
        _CACHE[key] = (_t.monotonic(), val)
        return val
    return wrapper


def ist(col: str) -> str:
    return IST_DAY.format(col=col)


@cached
def sim(conn: Connection) -> dict:
    s = {r["key"]: r["value"] for r in rows(conn, "select key, value from ss.org_settings")}
    return {
        "org_name": s.get("org_name", "Simulated organisation"),
        "org_tagline": s.get("org_tagline", ""),
        "banner": s.get("synthetic_banner", "SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC."),
        "sim_start": date.fromisoformat(s["sim_start"]) if "sim_start" in s else None,
        "sim_as_of": date.fromisoformat(s["sim_as_of"]) if "sim_as_of" in s else date.today(),
    }


def _f(x: Any, nd: int = 2) -> float:
    return round(float(x or 0), nd)


def pct(a: float, b: float) -> float | None:
    """Percentage change relative to the size of the base, so a growing loss (e.g. -18.4 -> -18.9) reads as a decline."""
    return round((a - b) / abs(b) * 100, 1) if b else None


# ───────────────────────── Sales ─────────────────────────

@cached
def sales_window(conn: Connection, start: date, end: date) -> dict:
    r = one(conn, f"""
        with o as (select * from ss.orders where {ist('placed_at')} between :s and :e and status <> 'cancelled'),
             li as (select li.* from ss.order_items li join o on o.id = li.order_id)
        select (select coalesce(sum(net_amount),0) from o) revenue,
               (select count(*) from o) orders,
               (select coalesce(sum(qty),0) from li) units,
               (select coalesce(sum(line_total),0) from li) line_rev,
               (select coalesce(sum(line_total - qty*unit_cost),0) from li) gross_profit,
               (select coalesce(sum(refund_amount),0) from ss.returns
                 where status='refunded' and {ist('refunded_at')} between :s and :e) refunds,
               (select count(*) from ss.returns where {ist('requested_at')} between :s and :e) returns_n,
               (select count(*) from ss.order_items li2 join ss.orders o2 on o2.id=li2.order_id
                 where {ist('o2.placed_at')} between :s and :e and o2.status <> 'cancelled') items_n
    """, s=start, e=end)
    revenue, orders = _f(r["revenue"]), int(r["orders"])
    return {
        "revenue": revenue, "orders": orders, "units": int(r["units"]),
        "aov": _f(revenue / orders) if orders else 0.0,
        "gross_margin_pct": _f(float(r["gross_profit"]) / float(r["line_rev"]) * 100, 1) if r["line_rev"] else 0.0,
        "refunds": _f(r["refunds"]),
        "returns_adjusted_revenue": _f(revenue - float(r["refunds"])),
        "return_rate": _f(r["returns_n"] / r["items_n"] * 100, 1) if r["items_n"] else 0.0,
    }


@cached
def daily_series(conn: Connection, start: date, end: date) -> list[dict]:
    return [
        {"date": x["d"].isoformat(), "revenue": _f(x["revenue"]), "orders": int(x["orders"]), "units": int(x["units"])}
        for x in rows(conn, f"""
            with days as (select generate_series(cast(:s as date), cast(:e as date), interval '1 day')::date d),
                 o as (select {ist('placed_at')} d, sum(net_amount) revenue, count(*) orders
                       from ss.orders where {ist('placed_at')} between :s and :e and status <> 'cancelled' group by 1),
                 u as (select {ist('o.placed_at')} d, sum(li.qty) units from ss.order_items li join ss.orders o on o.id=li.order_id
                       where {ist('o.placed_at')} between :s and :e and o.status <> 'cancelled' group by 1)
            select days.d, coalesce(o.revenue,0) revenue, coalesce(o.orders,0) orders, coalesce(u.units,0) units
            from days left join o using (d) left join u using (d) order by days.d""", s=start, e=end)
    ]


@cached
def product_performance(conn: Connection, start: date, end: date) -> list[dict]:
    return [
        {"product_id": x["id"], "sku": x["sku"], "name": x["name"], "category": x["category"],
         "units": int(x["units"]), "revenue": _f(x["revenue"]),
         "margin_pct": _f(x["margin_pct"], 1), "return_rate": _f(x["return_rate"], 1)}
        for x in rows(conn, f"""
            with li as (select li.product_id, sum(li.qty) units, sum(li.line_total) revenue,
                               sum(li.line_total - li.qty*li.unit_cost) gp
                        from ss.order_items li join ss.orders o on o.id=li.order_id
                        where {ist('o.placed_at')} between :s and :e and o.status <> 'cancelled'
                        group by li.product_id),
                 r as (select product_id, count(*) n from ss.returns where {ist('requested_at')} between :s and :e group by 1)
            select p.id, p.sku, p.name, p.category, coalesce(li.units,0) units, coalesce(li.revenue,0) revenue,
                   case when li.revenue > 0 then li.gp/li.revenue*100 else 0 end margin_pct,
                   case when li.units > 0 then coalesce(r.n,0)::numeric/li.units*100 else 0 end return_rate
            from ss.products p left join li on li.product_id=p.id left join r on r.product_id=p.id
            order by revenue desc""", s=start, e=end)
    ]


@cached
def promotions_performance(conn: Connection) -> list[dict]:
    """Uplift = average daily in-scope units during the promotion vs the 14 days before it."""
    out = []
    for p in rows(conn, f"""
        select pr.*,
          (select coalesce(sum(li.qty),0) from ss.order_items li join ss.orders o on o.id=li.order_id
             join ss.products pp on pp.id=li.product_id
            where o.status<>'cancelled' and {ist('o.placed_at')} between pr.starts_on and pr.ends_on
              and (pr.scope_category is null or pp.category = pr.scope_category)) units_in,
          (select coalesce(sum(li.qty),0) from ss.order_items li join ss.orders o on o.id=li.order_id
             join ss.products pp on pp.id=li.product_id
            where o.status<>'cancelled' and {ist('o.placed_at')} between pr.starts_on - 14 and pr.starts_on - 1
              and (pr.scope_category is null or pp.category = pr.scope_category)) units_before,
          (select coalesce(sum(o.net_amount),0) from ss.orders o where o.promotion_id = pr.id and o.status<>'cancelled') revenue,
          (select case when sum(li.line_total)>0 then sum(li.line_total-li.qty*li.unit_cost)/sum(li.line_total)*100 else 0 end
             from ss.order_items li join ss.orders o on o.id=li.order_id where o.promotion_id = pr.id and o.status<>'cancelled') margin_pct
        from ss.promotions pr order by pr.starts_on desc"""):
        days = (p["ends_on"] - p["starts_on"]).days + 1
        rate_in, rate_before = float(p["units_in"]) / days, float(p["units_before"]) / 14
        out.append({
            "promotion_id": p["id"], "code": p["code"], "name": p["name"],
            "starts_on": p["starts_on"].isoformat(), "ends_on": p["ends_on"].isoformat(),
            "discount_pct": _f(p["discount_pct"], 1), "scope_category": p["scope_category"],
            "revenue": _f(p["revenue"]), "units": int(p["units_in"]),
            "uplift_pct": pct(rate_in, rate_before), "margin_pct": _f(p["margin_pct"], 1),
            "outcome_summary": p["outcome_summary"],
        })
    return out


def sales(conn: Connection, days: int) -> dict:
    a = sim(conn)["sim_as_of"]
    start = a - timedelta(days=days - 1)
    cur = sales_window(conn, start, a)
    prev = sales_window(conn, start - timedelta(days=days), start - timedelta(days=1))
    perf = product_performance(conn, start, a)
    cats: dict[str, dict] = {}
    for p in perf:
        c = cats.setdefault(p["category"], {"category": p["category"], "revenue": 0.0, "units": 0, "_gp": 0.0})
        c["revenue"] += p["revenue"]; c["units"] += p["units"]; c["_gp"] += p["revenue"] * p["margin_pct"] / 100
    by_cat = sorted(({"category": c["category"], "revenue": _f(c["revenue"]), "units": c["units"],
                      "margin_pct": _f(c["_gp"] / c["revenue"] * 100, 1) if c["revenue"] else 0.0} for c in cats.values()),
                    key=lambda c: -c["revenue"])
    sold = [p for p in perf if p["units"] > 0]
    return {
        "as_of": a.isoformat(), "days": days,
        "series": daily_series(conn, start, a),
        "by_category": by_cat,
        "top_products": perf[:10],
        "bottom_products": sorted(sold, key=lambda p: p["revenue"])[:10],
        "promotions": promotions_performance(conn),
        "totals": {**cur, "growth_pct": pct(cur["revenue"], prev["revenue"])},
        "evidence": [{"table": "orders", "label": f"Orders placed {start} to {a} (IST), excluding cancelled",
                      "query": "sum(net_amount) from ss.orders"}],
    }


# ───────────────────────── Inventory ─────────────────────────

INVENTORY_SQL = f"""
with snap as (select * from ss.inventory_snapshots where snapshot_date = :a),
     d28 as (select li.product_id, sum(li.qty)::numeric / 28 v
             from ss.order_items li join ss.orders o on o.id=li.order_id
             where {ist('o.placed_at')} between :a - 27 and :a and o.status <> 'cancelled'
             group by li.product_id),
     nextpo as (select distinct on (product_id) product_id, po_no, promised_on, qty
                from ss.purchase_orders where status in ('open','in_transit') order by product_id, promised_on)
select p.id product_id, p.sku, p.name, p.category, p.unit_cost, p.list_price, p.reorder_point, p.reorder_qty,
       s.id supplier_id, s.name supplier_name, s.base_lead_days,
       coalesce(snap.on_hand,0) on_hand, coalesce(snap.reserved,0) reserved, coalesce(snap.available,0) available,
       coalesce(snap.inbound,0) inbound, coalesce(d28.v,0) avg_daily_demand_28d,
       nextpo.po_no next_po_no, nextpo.promised_on next_promised_on, nextpo.qty next_po_qty
from ss.products p join ss.suppliers s on s.id=p.supplier_id
left join snap on snap.product_id=p.id left join d28 on d28.product_id=p.id
left join nextpo on nextpo.product_id=p.id
"""


def _inventory_status(r: dict) -> tuple[str, float | None]:
    demand = float(r["avg_daily_demand_28d"])
    avail = int(r["available"])
    cover = round(avail / demand, 1) if demand > 0 else None
    if avail <= 0:
        return "stockout", cover
    if (cover is not None and cover < r["base_lead_days"] + 3) or avail < r["reorder_point"]:
        return "at_risk", cover
    if cover is None or cover > 120:
        return "excess", cover
    return "healthy", cover


@cached
def inventory_rows(conn: Connection, product_id: int | None = None) -> list[dict]:
    a = sim(conn)["sim_as_of"]
    sql = INVENTORY_SQL + (" where p.id = :pid" if product_id else "") + " order by p.sku"
    out = []
    for r in rows(conn, sql, a=a, pid=product_id):
        status, cover = _inventory_status(r)
        out.append({
            "product_id": r["product_id"], "sku": r["sku"], "name": r["name"], "category": r["category"],
            "supplier": {"id": r["supplier_id"], "name": r["supplier_name"], "base_lead_days": r["base_lead_days"]},
            "unit_cost": _f(r["unit_cost"]), "list_price": _f(r["list_price"]),
            "on_hand": int(r["on_hand"]), "reserved": int(r["reserved"]), "available": int(r["available"]),
            "inbound": int(r["inbound"]), "avg_daily_demand_28d": _f(r["avg_daily_demand_28d"], 2),
            "days_of_cover": cover, "reorder_point": r["reorder_point"], "reorder_qty": r["reorder_qty"],
            "status": status,
            "next_receipt": ({"po_no": r["next_po_no"], "promised_on": r["next_promised_on"].isoformat(),
                              "qty": r["next_po_qty"]} if r["next_po_no"] else None),
        })
    return out


def inventory(conn: Connection, q: str | None, category: str | None, status: str | None) -> dict:
    items = list(inventory_rows(conn))  # copy: the cached list must not be re-sorted in place
    categories = sorted({i["category"] for i in items})
    summary = {
        "skus": len(items),
        "stockout_skus": sum(i["status"] == "stockout" for i in items),
        "at_risk_skus": sum(i["status"] == "at_risk" for i in items),
        "below_reorder": sum(i["available"] < i["reorder_point"] for i in items),
        "excess_skus": sum(i["status"] == "excess" for i in items),
        "capital_tied_inr": _f(sum(i["on_hand"] * i["unit_cost"] for i in items if i["status"] == "excess")),
        "inventory_value_inr": _f(sum(i["on_hand"] * i["unit_cost"] for i in items)),
    }
    if q:
        ql = q.lower()
        items = [i for i in items if ql in i["name"].lower() or ql in i["sku"].lower()]
    if category:
        items = [i for i in items if i["category"] == category]
    if status:
        items = [i for i in items if i["status"] == status]
    order = {"stockout": 0, "at_risk": 1, "excess": 2, "healthy": 3}
    items.sort(key=lambda i: (order[i["status"]], i["days_of_cover"] if i["days_of_cover"] is not None else 1e9))
    return {"as_of": sim(conn)["sim_as_of"].isoformat(), "items": items, "summary": summary, "categories": categories}


def product_detail(conn: Connection, product_id: int) -> dict | None:
    inv = inventory_rows(conn, product_id)
    if not inv:
        return None
    a = sim(conn)["sim_as_of"]
    history = [{"date": r["snapshot_date"].isoformat(), "on_hand": r["on_hand"], "available": r["available"],
                "inbound": r["inbound"]}
               for r in rows(conn, "select snapshot_date, on_hand, available, inbound from ss.inventory_snapshots "
                                   "where product_id=:p order by snapshot_date", p=product_id)]
    demand = [{"date": r["d"].isoformat(), "units": int(r["units"])}
              for r in rows(conn, f"""
                with days as (select generate_series((select min(snapshot_date) from ss.inventory_snapshots), cast(:a as date), interval '1 day')::date d),
                     u as (select {ist('o.placed_at')} d, sum(li.qty) units from ss.order_items li join ss.orders o on o.id=li.order_id
                           where li.product_id=:p and o.status<>'cancelled' group by 1)
                select days.d, coalesce(u.units,0) units from days left join u using (d) order by days.d""", p=product_id, a=a)]
    pos = purchase_orders(conn, product_id=product_id)
    item = inv[0]
    ev = [{"table": "inventory_snapshots", "id": f"{a}:{product_id}", "label": f"Available stock on {a}", "value": item["available"]},
          {"table": "order_items", "label": "Average daily units ordered, last 28 days", "value": item["avg_daily_demand_28d"]}]
    if item["next_receipt"]:
        ev.append({"table": "purchase_orders", "id": item["next_receipt"]["po_no"], "label": "Next expected receipt",
                   "value": item["next_receipt"]["promised_on"]})
    return {"product": item, "history": history, "demand": demand, "open_pos": [p for p in pos if p["status"] in ("open", "in_transit")],
            "purchase_orders": pos, "evidence": ev}


def purchase_orders(conn: Connection, product_id: int | None = None, supplier_id: int | None = None, limit: int = 200) -> list[dict]:
    a = sim(conn)["sim_as_of"]
    cond, params = [], {"a": a, "lim": limit}
    if product_id:
        cond.append("po.product_id = :pid"); params["pid"] = product_id
    if supplier_id:
        cond.append("po.supplier_id = :sid"); params["sid"] = supplier_id
    where = ("where " + " and ".join(cond)) if cond else ""
    return [{
        "id": r["id"], "po_no": r["po_no"], "supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"],
        "product_id": r["product_id"], "sku": r["sku"], "product_name": r["product_name"], "qty": r["qty"],
        "ordered_on": r["ordered_on"].isoformat(), "promised_on": r["promised_on"].isoformat(),
        "received_on": r["received_on"].isoformat() if r["received_on"] else None, "status": r["status"],
        "delay_days": r["delay_days"], "overdue": bool(r["overdue"]), "notes": r["notes"],
    } for r in rows(conn, f"""
        select po.*, s.name supplier_name, p.sku, p.name product_name,
               case when po.received_on is not null then greatest(po.received_on - po.promised_on, 0)
                    when po.status in ('open','in_transit') and po.promised_on < :a then :a - po.promised_on end delay_days,
               (po.status in ('open','in_transit') and po.promised_on < :a) overdue
        from ss.purchase_orders po join ss.suppliers s on s.id=po.supplier_id join ss.products p on p.id=po.product_id
        {where} order by po.ordered_on desc limit :lim""", **params)]


# ───────────────────────── Suppliers ─────────────────────────

SUPPLIER_SQL = """
with base as (
  select po.*, (po.received_on is not null and po.received_on <= po.promised_on) on_time,
         case when po.received_on is not null then greatest(po.received_on - po.promised_on, 0) end delay,
         case when po.received_on is not null then po.received_on - po.ordered_on end lead
  from ss.purchase_orders po where po.status <> 'cancelled'),
due as (  -- POs whose promised date fell in the window: received ones + overdue open ones (counted late)
  select * from base where promised_on between :a - :w and :a and (received_on is not null or promised_on < :a))
select s.id supplier_id, s.code, s.name, s.city, s.state, s.speciality, s.base_lead_days,
  (select count(*) from base b where b.supplier_id=s.id) pos_total,
  (select count(*) from base b where b.supplier_id=s.id and b.status in ('open','in_transit')) pos_open,
  (select count(*) from base b where b.supplier_id=s.id and b.status in ('open','in_transit') and b.promised_on < :a) pos_late_open,
  (select avg(case when d.on_time then 1.0 else 0.0 end) from due d where d.supplier_id=s.id) on_time_w,
  (select avg(case when d.on_time then 1.0 else 0.0 end) from due d where d.supplier_id=s.id and d.promised_on > :a - (:w/2)) on_time_recent,
  (select avg(case when b.on_time then 1.0 else 0.0 end) from base b where b.supplier_id=s.id
     and b.promised_on between :a - 2 * :w and :a - :w - 1 and b.received_on is not null) on_time_prior,
  (select avg(coalesce(d.delay, :a - d.promised_on)) from due d where d.supplier_id=s.id) avg_delay,
  (select avg(d.lead) from due d where d.supplier_id=s.id and d.lead is not null) avg_lead,
  (select count(*) from ss.products p where p.supplier_id=s.id) skus
from ss.suppliers s
"""


@cached
def suppliers(conn: Connection, window_days: int = 90) -> list[dict]:
    a = sim(conn)["sim_as_of"]
    rev = {r["supplier_id"]: float(r["rev"]) for r in rows(conn, f"""
        select p.supplier_id, sum(li.line_total) rev from ss.order_items li join ss.orders o on o.id=li.order_id
        join ss.products p on p.id=li.product_id where {ist('o.placed_at')} between :a - 89 and :a and o.status<>'cancelled'
        group by 1""", a=a)}
    total = sum(rev.values()) or 1
    out = []
    for r in rows(conn, SUPPLIER_SQL, a=a, w=window_days):
        cur, rec, pri = r["on_time_w"], r["on_time_recent"], r["on_time_prior"]
        trend = "stable"
        # Trend compares the current 90-day window with the 90 days before it.
        if cur is not None and pri is not None:
            if float(cur) - float(pri) <= -0.12:
                trend = "deteriorating"
            elif float(cur) - float(pri) >= 0.12:
                trend = "improving"
        out.append({
            "supplier_id": r["supplier_id"], "code": r["code"], "name": r["name"], "city": r["city"], "state": r["state"],
            "speciality": r["speciality"], "base_lead_days": r["base_lead_days"],
            "pos_total": r["pos_total"], "pos_open": r["pos_open"], "pos_late_open": r["pos_late_open"],
            "on_time_rate_90d": _f(float(r["on_time_w"]) * 100, 1) if r["on_time_w"] is not None else None,
            "on_time_recent_45d": _f(float(rec) * 100, 1) if rec is not None else None,
            "on_time_prior_90d": _f(float(pri) * 100, 1) if pri is not None else None,
            "avg_delay_days_90d": _f(r["avg_delay"], 1) if r["avg_delay"] is not None else None,
            "avg_lead_days_90d": _f(r["avg_lead"], 1) if r["avg_lead"] is not None else None,
            "trend": trend, "skus_supplied": r["skus"],
            "revenue_dependency_pct": _f(rev.get(r["supplier_id"], 0) / total * 100, 1),
        })
    out.sort(key=lambda s: (s["on_time_rate_90d"] if s["on_time_rate_90d"] is not None else 101))
    return out


def supplier_detail(conn: Connection, supplier_id: int) -> dict | None:
    s = one(conn, "select * from ss.suppliers where id=:i", i=supplier_id)
    if not s:
        return None
    a = sim(conn)["sim_as_of"]
    summary = next((x for x in suppliers(conn) if x["supplier_id"] == supplier_id), None)
    monthly = [{"month": r["m"].strftime("%Y-%m"), "pos": r["n"],
                "on_time_rate": _f(float(r["ot"]) * 100, 1) if r["ot"] is not None else None,
                "avg_delay_days": _f(r["dl"], 1) if r["dl"] is not None else None}
               for r in rows(conn, """
                 select date_trunc('month', promised_on)::date m, count(*) n,
                        avg(case when received_on <= promised_on then 1.0 else 0.0 end) ot,
                        avg(coalesce(greatest(received_on - promised_on,0), :a - promised_on)) dl
                 from ss.purchase_orders where supplier_id=:i and status<>'cancelled'
                   and promised_on <= :a and (received_on is not null or promised_on < :a)
                 group by 1 order by 1""", i=supplier_id, a=a)]
    from .memory import search_memory
    mem = search_memory(conn, entity=("supplier", supplier_id), limit=20)["items"]
    if not mem:
        mem = search_memory(conn, q=s["name"].split()[0], limit=20)["items"]
    pos = purchase_orders(conn, supplier_id=supplier_id)
    late = [p for p in pos if (p["delay_days"] or 0) > 0]
    return {
        "supplier": {**{k: (v.isoformat() if isinstance(v, date) else v) for k, v in s.items()}, **(summary or {})},
        "monthly": monthly, "purchase_orders": pos, "memory": mem,
        "evidence": [{"table": "purchase_orders", "id": p["po_no"], "label": f"{p['po_no']} ({p['sku']}) {p['delay_days']} days late",
                      "value": p["promised_on"]} for p in late[:8]],
    }


# ───────────────────────── Fulfilment ─────────────────────────

@cached
def fulfilment(conn: Connection, days: int) -> dict:
    a = sim(conn)["sim_as_of"]
    s = a - timedelta(days=days - 1)
    series = [{"date": r["d"].isoformat(), "shipped": r["shipped"], "delivered": r["delivered"], "late": r["late"], "failed": r["failed"]}
              for r in rows(conn, f"""
        with days as (select generate_series(cast(:s as date), cast(:a as date), interval '1 day')::date d),
             sh as (select {ist('shipped_at')} d, count(*) n from ss.shipments where shipped_at is not null group by 1),
             dl as (select {ist('delivered_at')} d, count(*) n, count(*) filter (where {ist('delivered_at')} > promised_by) late
                    from ss.shipments where delivered_at is not null group by 1),
             fl as (select {ist('e.event_at')} d, count(*) n from ss.shipment_events e where e.event_type ilike '%fail%' group by 1)
        select days.d, coalesce(sh.n,0) shipped, coalesce(dl.n,0) delivered, coalesce(dl.late,0) late, coalesce(fl.n,0) failed
        from days left join sh using(d) left join dl using(d) left join fl using(d) order by days.d""", s=s, a=a)]
    k = one(conn, f"""
        select count(*) filter (where o.status in ('placed','backordered')) awaiting,
               count(*) filter (where o.status = 'backordered') backordered
        from ss.orders o""")
    w = one(conn, f"""
        select count(*) filter (where delivered_at is not null) delivered,
               count(*) filter (where delivered_at is not null and {ist('delivered_at')} > promised_by) late,
               count(*) filter (where sh.status in ('failed','returned_to_origin')) failed,
               avg(extract(epoch from (delivered_at - o.placed_at))/86400) filter (where delivered_at is not null) avg_days
        from ss.shipments sh join ss.orders o on o.id=sh.order_id
        where {ist('o.placed_at')} between :s and :a""", s=s, a=a)
    attempted = (w["delivered"] or 0) + (w["failed"] or 0)
    carriers = [{"carrier": r["carrier"], "shipments": r["n"], "late_rate": _f(r["late"] * 100.0 / r["dlv"], 1) if r["dlv"] else 0.0,
                 "failed_rate": _f(r["failed"] * 100.0 / r["n"], 1) if r["n"] else 0.0}
                for r in rows(conn, f"""
        select carrier, count(*) n, count(*) filter (where delivered_at is not null) dlv,
               count(*) filter (where delivered_at is not null and {ist('delivered_at')} > promised_by) late,
               count(*) filter (where sh.status in ('failed','returned_to_origin')) failed
        from ss.shipments sh join ss.orders o on o.id=sh.order_id where {ist('o.placed_at')} between :s and :a
        group by 1 order by n desc""", s=s, a=a)]
    returns = [{"reason": r["reason"], "count": r["n"], "refund_inr": _f(r["refund"])}
               for r in rows(conn, f"""select reason, count(*) n, coalesce(sum(refund_amount),0) refund from ss.returns
                                      where {ist('requested_at')} between :s and :a group by 1 order by n desc""", s=s, a=a)]
    return {
        "as_of": a.isoformat(), "days": days, "series": series,
        "awaiting_shipment": k["awaiting"], "backordered": k["backordered"],
        "late_rate": _f((w["late"] or 0) * 100.0 / w["delivered"], 1) if w["delivered"] else 0.0,
        "delivery_success_rate": _f((w["delivered"] or 0) * 100.0 / attempted, 1) if attempted else 0.0,
        "avg_fulfilment_days": _f(w["avg_days"], 1) if w["avg_days"] is not None else None,
        "by_carrier": carriers, "returns": returns, "refunds_total_inr": _f(sum(r["refund_inr"] for r in returns)),
    }


# ───────────────────────── Risks ─────────────────────────

@cached
def risks(conn: Connection) -> list[dict]:
    a = sim(conn)["sim_as_of"]
    out: list[dict] = []
    inv = inventory_rows(conn)
    # Stockout exposure: rank by revenue at risk over the next 14 days.
    exposed = [i for i in inv if i["status"] in ("stockout", "at_risk") and i["avg_daily_demand_28d"] >= 1]
    exposed.sort(key=lambda i: -(i["avg_daily_demand_28d"] * i["list_price"]))
    for i in exposed[:5]:
        short = max(0.0, i["avg_daily_demand_28d"] * 14 - i["available"])
        nr = i["next_receipt"]
        state = "out of stock" if i["status"] == "stockout" else f"{i['days_of_cover']} days of cover"
        out.append({
            "id": f"stock:{i['product_id']}", "category": "inventory",
            "severity": "high" if i["status"] == "stockout" or (i["days_of_cover"] or 0) < 7 else "medium",
            "title": f"{i['name']}: {state}",
            "detail": (f"{i['available']} available vs ~{i['avg_daily_demand_28d']:.1f}/day demand; projected 14-day shortfall "
                       f"~{short:.0f} units." + (f" Next receipt {nr['po_no']} promised {nr['promised_on']}." if nr else " No open purchase order.")),
            "entity": {"type": "product", "id": i["product_id"], "name": i["name"]},
            "evidence": [{"table": "inventory_snapshots", "id": f"{a}:{i['product_id']}", "label": "Available", "value": i["available"]},
                         {"table": "order_items", "label": "28-day avg daily demand", "value": i["avg_daily_demand_28d"]}]
                        + ([{"table": "purchase_orders", "id": nr["po_no"], "label": "Promised", "value": nr["promised_on"]}] if nr else []),
        })
    for s in suppliers(conn):
        if s["trend"] == "deteriorating" or (s["on_time_rate_90d"] is not None and s["on_time_rate_90d"] < 70):
            out.append({
                "id": f"supplier:{s['supplier_id']}", "category": "supplier",
                "severity": "high" if (s["on_time_rate_90d"] or 100) < 65 else "medium",
                "title": f"{s['name']} reliability {s['trend']}",
                "detail": (f"On-time {s['on_time_rate_90d']}% over 90 days (previous 90 days {s['on_time_prior_90d']}%; most recent 45 days "
                           f"{s['on_time_recent_45d']}%), avg delay {s['avg_delay_days_90d']} days, {s['pos_late_open']} open POs overdue; "
                           f"{s['revenue_dependency_pct']}% of 90-day revenue depends on its SKUs."),
                "entity": {"type": "supplier", "id": s["supplier_id"], "name": s["name"]},
                "evidence": [{"table": "purchase_orders", "label": "On-time rate (90d)", "value": s["on_time_rate_90d"]},
                             {"table": "purchase_orders", "label": "Open POs overdue", "value": s["pos_late_open"]}],
            })
    cur = sales_window(conn, a - timedelta(days=29), a)
    prev = sales_window(conn, a - timedelta(days=59), a - timedelta(days=30))
    if cur["gross_margin_pct"] < prev["gross_margin_pct"] - 1.5:
        out.append({"id": "margin", "category": "financial", "severity": "medium",
                    "title": "Gross margin compression",
                    "detail": f"Gross margin {cur['gross_margin_pct']}% in the last 30 days vs {prev['gross_margin_pct']}% in the prior 30.",
                    "entity": {"type": "org", "id": 0, "name": "Company"},
                    "evidence": [{"table": "order_items", "label": "Gross margin 30d", "value": cur["gross_margin_pct"]},
                                 {"table": "order_items", "label": "Gross margin prior 30d", "value": prev["gross_margin_pct"]}]})
    if cur["refunds"] > 0 and cur["refunds"] > prev["refunds"] * 1.2:
        out.append({"id": "refunds", "category": "financial", "severity": "medium", "title": "Refund exposure rising",
                    "detail": f"Refunds ₹{cur['refunds']:,.0f} in 30 days vs ₹{prev['refunds']:,.0f} prior.",
                    "entity": {"type": "org", "id": 0, "name": "Company"},
                    "evidence": [{"table": "returns", "label": "Refunds 30d", "value": cur["refunds"]}]})
    excess = [i for i in inv if i["status"] == "excess"]
    tied = sum(i["on_hand"] * i["unit_cost"] for i in excess)
    if tied > 0:
        out.append({"id": "excess", "category": "financial", "severity": "low",
                    "title": f"₹{tied:,.0f} of capital in slow-moving stock",
                    "detail": f"{len(excess)} SKUs have more than 120 days of cover (or no sales in 28 days).",
                    "entity": {"type": "org", "id": 0, "name": "Company"},
                    "evidence": [{"table": "inventory_snapshots", "label": "Excess SKUs", "value": len(excess)}]})
    f = fulfilment(conn, 30)
    if f["backordered"] > 0:
        out.append({"id": "backorders", "category": "fulfilment", "severity": "high" if f["backordered"] > 50 else "medium",
                    "title": f"{f['backordered']} orders backordered",
                    "detail": f"{f['awaiting_shipment']} orders awaiting shipment; 30-day late-delivery rate {f['late_rate']}%.",
                    "entity": {"type": "org", "id": 0, "name": "Company"},
                    "evidence": [{"table": "orders", "label": "Backordered orders", "value": f["backordered"]}]})
    sev = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda r: sev[r["severity"]])
    return out
