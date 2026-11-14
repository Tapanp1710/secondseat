"""Evidence-backed root-cause analysis for stockout episodes.

For a product, finds every run of days with no available stock and reconstructs the
chain around it from records only:
  causes       — late purchase orders, demand surge vs the prior baseline, overlapping promotions
  consequences — backordered orders, late deliveries, support tickets during the episode
  memory       — what the organisation recorded about it at the time
Every claim carries the rows it came from. Causes are ranked by a transparent rule, not a model.
"""
from datetime import date, timedelta

from sqlalchemy.engine import Connection

from ..db import one, rows
from .memory import COLS as MEM_COLS
from .ops import ist


def _spans(conn: Connection, product_id: int) -> list[tuple[date, date]]:
    days = [r["snapshot_date"] for r in rows(conn, """select snapshot_date from ss.inventory_snapshots
                                                     where product_id=:p and available <= 0 order by snapshot_date""", p=product_id)]
    spans: list[tuple[date, date]] = []
    for d in days:
        # Brief restocks (a return or a handful of units) don't end an episode: gaps of up to 3 days merge.
        if spans and (d - spans[-1][1]).days <= 4:
            spans[-1] = (spans[-1][0], d)
        else:
            spans.append((d, d))
    return spans


def _units(conn: Connection, product_id: int, start: date, end: date) -> float:
    return float(one(conn, f"""select coalesce(sum(li.qty),0) u from ss.order_items li join ss.orders o on o.id=li.order_id
                               where li.product_id=:p and o.status<>'cancelled' and {ist('o.placed_at')} between :s and :e""",
                     p=product_id, s=start, e=end)["u"])


def analyse_product(conn: Connection, product_id: int, max_episodes: int = 3) -> dict | None:
    p = one(conn, """select p.id, p.sku, p.name, p.category, p.supplier_id, s.name supplier_name, s.base_lead_days
                     from ss.products p join ss.suppliers s on s.id=p.supplier_id where p.id=:p""", p=product_id)
    if not p:
        return None
    spans = _spans(conn, product_id)
    episodes = []
    for s, e in sorted(spans, key=lambda x: (x[1] - x[0]).days, reverse=True)[:max_episodes]:
        causes, consequences = [], []
        # Supply: POs for this SKU that were due shortly before or during the episode.
        late = rows(conn, """select po.po_no, po.qty, po.ordered_on, po.promised_on, po.received_on, sp.name supplier_name,
                                    coalesce(po.received_on, cast(:e as date)) - po.promised_on delay
                             from ss.purchase_orders po join ss.suppliers sp on sp.id = po.supplier_id
                             where po.product_id=:p and po.status<>'cancelled'
                               and po.promised_on between cast(:s as date) - 21 and :e
                               and coalesce(po.received_on, cast(:e as date)) > po.promised_on
                             order by po.promised_on""", p=product_id, s=s, e=e)
        if late:
            worst = max(late, key=lambda r: r["delay"])
            causes.append({
                "type": "supply_delay", "weight": float(worst["delay"]),
                # Name the supplier(s) on the late purchase orders, not the product's current supplier (it may have changed since).
                "title": f"{' and '.join(dict.fromkeys(r['supplier_name'] for r in late))} delivered late",
                "detail": f"{len(late)} purchase order(s) for this SKU arrived after the promised date; worst {worst['po_no']} "
                          f"({worst['qty']} units) promised {worst['promised_on']} "
                          + (f"received {worst['received_on']}" if worst["received_on"] else "still not received") + f", {worst['delay']} days late.",
                "evidence": [{"table": "purchase_orders", "id": r["po_no"], "label": f"{r['po_no']} {r['delay']} days late",
                              "value": str(r["received_on"] or "open")} for r in late]})
        # Demand: 14 days before the episode vs the 28 days before that.
        pre = _units(conn, product_id, s - timedelta(days=14), s - timedelta(days=1)) / 14
        base = _units(conn, product_id, s - timedelta(days=42), s - timedelta(days=15)) / 28
        if base > 0 and pre > base * 1.3:
            causes.append({
                "type": "demand_surge", "weight": (pre / base - 1) * 10,
                "title": "Demand surged before the stockout",
                "detail": f"{pre:.1f} units/day in the 14 days before {s} vs {base:.1f}/day in the preceding 28 days ({(pre/base-1)*100:+.0f}%).",
                "evidence": [{"table": "order_items", "label": f"units/day {s - timedelta(days=14)}–{s - timedelta(days=1)}", "value": round(pre, 2)},
                             {"table": "order_items", "label": f"units/day {s - timedelta(days=42)}–{s - timedelta(days=15)}", "value": round(base, 2)}]})
        promos = rows(conn, """select id, code, name, discount_pct, starts_on, ends_on from ss.promotions
                               where starts_on <= :e and ends_on >= cast(:s as date) - 14
                                 and (scope_category is null or scope_category = :c) order by starts_on""", s=s, e=e, c=p["category"])
        if promos:
            causes.append({
                "type": "promotion", "weight": max(float(x["discount_pct"]) for x in promos) / 5,
                "title": "Promotion running into the stockout",
                "detail": "; ".join(f"{x['name']} ({float(x['discount_pct']):.0f}% off, {x['starts_on']}–{x['ends_on']})" for x in promos) + ".",
                "evidence": [{"table": "promotions", "id": x["id"], "label": x["name"], "value": f"{float(x['discount_pct']):.0f}%"} for x in promos]})
        if not causes:
            causes.append({"type": "unexplained", "weight": 0, "title": "No recorded cause found",
                           "detail": "Neither late supply, a demand surge nor a promotion is visible in the records around this episode. "
                                     "SecondSeat does not speculate beyond the data.", "evidence": []})
        causes.sort(key=lambda c: -c["weight"])

        bo = one(conn, f"""select count(distinct o.id) n, coalesce(sum(li.qty),0) u from ss.orders o join ss.order_items li on li.order_id=o.id
                          where li.product_id=:p and {ist('o.placed_at')} between :s and :e and o.status in ('backordered','cancelled')""",
                 p=product_id, s=s, e=e)
        if bo["n"]:
            consequences.append({"title": "Orders that could not be fulfilled from stock",
                                 "detail": f"{bo['n']} orders ({bo['u']} units) placed during the episode were backordered or cancelled.",
                                 "evidence": [{"table": "orders", "label": "backordered/cancelled orders with this SKU", "value": bo["n"]}]})
        lat = one(conn, f"""select count(*) filter (where sh.delivered_at is not null) d,
                                   count(*) filter (where sh.delivered_at is not null and {ist('sh.delivered_at')} > sh.promised_by) l
                            from ss.shipments sh join ss.orders o on o.id=sh.order_id
                            where exists (select 1 from ss.order_items li where li.order_id=o.id and li.product_id=:p)
                              and {ist('o.placed_at')} between :s and cast(:e as date) + 7""", p=product_id, s=s, e=e)
        if lat["d"]:
            consequences.append({"title": "Late deliveries", "detail": f"{lat['l']} of {lat['d']} delivered orders containing this SKU "
                                 f"(placed during or just after the episode) arrived after the promised date.",
                                 "evidence": [{"table": "shipments", "label": "late / delivered", "value": f"{lat['l']}/{lat['d']}"}]})
        tk = one(conn, f"""select count(*) n from ss.support_tickets t
                          where exists (select 1 from ss.order_items li where li.order_id=t.order_id and li.product_id=:p)
                            and {ist('t.opened_at')} between :s and cast(:e as date) + 14""", p=product_id, s=s, e=e)
        if tk["n"]:
            consequences.append({"title": "Customer contacts", "detail": f"{tk['n']} support tickets were raised about orders containing this SKU.",
                                 "evidence": [{"table": "support_tickets", "label": "tickets linked to affected orders", "value": tk["n"]}]})
        mem = [{**m, "occurred_at": m["occurred_at"].isoformat()} for m in rows(conn, f"""
            select {MEM_COLS} from ss.memory_items
            where occurred_at between cast(:s as date) - 21 and cast(:e as date) + 30
              and (entities @> cast(:pe as jsonb) or entities @> cast(:se as jsonb))
            order by occurred_at limit 8""", s=s, e=e, pe=f'[{{"type":"product","id":{product_id}}}]', se=f'[{{"type":"supplier","id":{p["supplier_id"]}}}]')]
        episodes.append({"start": s.isoformat(), "end": e.isoformat(), "days": (e - s).days + 1,
                         "primary_cause": causes[0]["title"], "causes": causes, "consequences": consequences, "memory": mem})
    return {"product": {"id": p["id"], "sku": p["sku"], "name": p["name"], "category": p["category"],
                        "supplier": {"id": p["supplier_id"], "name": p["supplier_name"]}},
            "stockout_episodes_total": len(spans), "stockout_days_total": sum((e - s).days + 1 for s, e in spans),
            "episodes": sorted(episodes, key=lambda x: x["start"]),
            "method": "Episodes are runs of daily snapshots with zero available stock (gaps of up to 3 days merged). Causes: POs due from 21 days before the episode that "
                      "arrived late; demand in the 14 days before vs the 28 days before that (>30% = surge); promotions overlapping the "
                      "episode or the 14 days before it. Ranked by days late, surge size and discount depth."}
