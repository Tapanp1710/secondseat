"""Read-only integrity validator for any SecondSeat organisation database.

Usage:
  python scripts/validate_dataset.py --database-url postgresql://ss_api:...@localhost:54330/wovenwhale [--json]

Runs referential, temporal, financial, inventory, ledger and evidence-citation checks and prints a
PASS / WARN / FAIL / SKIP report. Checks whose tables are empty (or do not exist in an older schema)
are skipped. Exits 1 if any check FAILs. The connection is opened read-only; nothing is written.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

import psycopg

EVIDENCE_TABLES = {
    "orders": "id", "order_items": "id", "products": "id", "product_variants": "id", "customers": "id", "suppliers": "id",
    "purchase_orders": "id", "shipments": "id", "shipment_events": "id", "returns": "id", "payments": "id",
    "support_tickets": "id", "promotions": "id", "marketing_campaigns": "id", "web_events": "id", "expenses": "id",
    "meetings": "id", "decisions": "id", "commitments": "id", "incidents": "id", "discussions": "id", "employees": "id",
    "inventory_movements": "id", "memory_items": "id",
}


class V:
    def __init__(self, conn):
        self.c = conn
        self.results = []
        self.tables = {r[0] for r in conn.execute("select tablename from pg_tables where schemaname='ss'")}
        self.views = {r[0] for r in conn.execute("select viewname from pg_views where schemaname='ss'")}
        self.cols = defaultdict(set)
        for t, c in conn.execute("select table_name, column_name from information_schema.columns where table_schema='ss'"):
            self.cols[t].add(c)
        self._n = {}

    def n(self, table):
        if table not in self._n:
            self._n[table] = self.c.execute(f"select count(*) from ss.{table}").fetchone()[0] if table in self.tables else 0
        return self._n[table]

    def scalar(self, sql, *a):
        return self.c.execute(sql, a or None).fetchone()[0]

    def rec(self, group, name, status, detail=""):
        self.results.append(dict(group=group, check=name, status=status, detail=str(detail)))

    def zero(self, group, name, sql, need=(), cols=(), warn=False, sample_sql=None):
        """PASS when the violation-count query returns 0."""
        for t in need:
            if t not in self.tables and t not in self.views:
                return self.rec(group, name, "SKIP", f"table {t} not present")
            if t in self.tables and self.n(t) == 0:
                return self.rec(group, name, "SKIP", f"table {t} is empty")
        for t, c in cols:
            if c not in self.cols[t]:
                return self.rec(group, name, "SKIP", f"column {t}.{c} not present")
        try:
            k = self.scalar(sql)
        except psycopg.Error as e:
            self.c.rollback()
            return self.rec(group, name, "FAIL", f"query error: {str(e).splitlines()[0]}")
        if k == 0:
            return self.rec(group, name, "PASS", "0 violations")
        detail = f"{k} violations"
        if sample_sql:
            try:
                detail += f"; e.g. {[r[0] for r in self.c.execute(sample_sql).fetchall()][:5]}"
            except psycopg.Error:
                self.c.rollback()
        return self.rec(group, name, "WARN" if warn else "FAIL", detail)


IST = "Asia/Kolkata"


def run(conn) -> list[dict]:
    v = V(conn)
    s = dict(conn.execute("select key, value from ss.org_settings").fetchall()) if "org_settings" in v.tables else {}
    start, as_of = s.get("sim_start"), s.get("sim_as_of")
    v.rec("meta", "organisation", "PASS" if s.get("org_name") else "WARN", s.get("org_name", "org_name missing"))
    # ── referential integrity ──
    G = "referential"
    v.zero(G, "orders -> customers", "select count(*) from ss.orders o left join ss.customers c on c.id=o.customer_id where c.id is null", need=("orders",))
    v.zero(G, "order_items -> orders/products", """select count(*) from ss.order_items i left join ss.orders o on o.id=i.order_id
           left join ss.products p on p.id=i.product_id where o.id is null or p.id is null""", need=("order_items",))
    v.zero(G, "order_items.variant belongs to product", """select count(*) from ss.order_items i join ss.product_variants pv on pv.id=i.variant_id
           where pv.product_id<>i.product_id""", need=("order_items", "product_variants"), cols=(("order_items", "variant_id"),))
    v.zero(G, "order_items have a variant when variants exist", "select count(*) from ss.order_items where variant_id is null",
           need=("order_items", "product_variants"), cols=(("order_items", "variant_id"),), warn=True)
    v.zero(G, "returns -> same order/product as the item", """select count(*) from ss.returns r join ss.order_items i on i.id=r.order_item_id
           where i.order_id<>r.order_id or i.product_id<>r.product_id""", need=("returns",))
    v.zero(G, "support ticket order belongs to ticket customer", """select count(*) from ss.support_tickets t join ss.orders o on o.id=t.order_id
           where o.customer_id<>t.customer_id""", need=("support_tickets",))
    v.zero(G, "refund payment's return belongs to the same order", """select count(*) from ss.payments p join ss.returns r on r.id=p.return_id
           where r.order_id<>p.order_id""", need=("payments",))
    v.zero(G, "web event order belongs to web event customer", """select count(*) from ss.web_events w join ss.orders o on o.id=w.order_id
           where w.customer_id is not null and w.customer_id<>o.customer_id""", need=("web_events",))
    v.zero(G, "web event customer acquired before the event", f"""select count(*) from ss.web_events w join ss.customers c on c.id=w.customer_id
           where (w.occurred_at at time zone '{IST}')::date < c.acquired_on""", need=("web_events",), warn=True)
    v.zero(G, "ticket assignee exists", """select count(*) from ss.support_tickets t left join ss.employees e on e.id=t.assigned_employee_id
           where t.assigned_employee_id is not null and e.id is null""", need=("support_tickets",), cols=(("support_tickets", "assigned_employee_id"),))
    v.zero(G, "customer acquired on/before first order", f"""select count(*) from ss.customers c join (select customer_id, min(placed_at) f from ss.orders group by 1) o
           on o.customer_id=c.id where c.acquired_on > (o.f at time zone '{IST}')::date""", need=("orders",))
    # ── duplicates ──
    G = "duplicates"
    v.zero(G, "order_no unique", "select count(*) from (select order_no from ss.orders group by 1 having count(*)>1) x", need=("orders",))
    v.zero(G, "variant_sku unique", "select count(*) from (select variant_sku from ss.product_variants group by 1 having count(*)>1) x", need=("product_variants",))
    v.zero(G, "payment reference unique", "select count(*) from (select reference from ss.payments group by 1 having count(*)>1) x", need=("payments",))
    v.zero(G, "AWB unique", "select count(*) from (select awb from ss.shipments where awb is not null group by 1 having count(*)>1) x",
           need=("shipments",), cols=(("shipments", "awb"),))
    v.zero(G, "one shipment per order", "select count(*) from (select order_id from ss.shipments group by 1 having count(*)>1) x", need=("shipments",), warn=True)
    # ── dates ──
    G = "dates"
    if start and as_of:
        lo, hi = f"(date '{start}' - interval '1 year')", f"((date '{as_of}' + 1)::timestamp at time zone '{IST}')"
        for t, c in [("orders", "placed_at"), ("payments", "occurred_at"), ("shipments", "shipped_at"), ("shipments", "delivered_at"),
                     ("shipment_events", "event_at"), ("returns", "requested_at"), ("returns", "refunded_at"), ("support_tickets", "opened_at"),
                     ("support_tickets", "resolved_at"), ("support_tickets", "first_response_at"), ("web_events", "occurred_at"),
                     ("inventory_movements", "moved_at"), ("meetings", "held_at"), ("decisions", "decided_at"), ("decisions", "outcome_recorded_at"),
                     ("commitments", "made_at"), ("commitments", "resolved_at"), ("incidents", "opened_at"), ("incidents", "resolved_at"),
                     ("discussions", "posted_at"), ("memory_items", "occurred_at")]:
            v.zero(G, f"{t}.{c} within [sim_start-1y, as_of]", f"select count(*) from ss.{t} where {c} < {lo} or {c} >= {hi}", need=(t,), cols=((t, c),))
        for t, c in [("expenses", "incurred_on"), ("inventory_snapshots", "snapshot_date"), ("purchase_orders", "ordered_on"),
                     ("purchase_orders", "received_on"), ("campaign_daily", "day")]:
            v.zero(G, f"{t}.{c} within [sim_start-1y, as_of]", f"select count(*) from ss.{t} where {c} < date '{start}' - 365 or {c} > date '{as_of}'",
                   need=(t,), cols=((t, c),))
    else:
        v.rec(G, "date window", "SKIP", "sim_start/sim_as_of not set")
    v.zero(G, "payment at/after order", "select count(*) from ss.payments p join ss.orders o on o.id=p.order_id where p.occurred_at < o.placed_at", need=("payments",))
    v.zero(G, "shipment at/after order", "select count(*) from ss.shipments s join ss.orders o on o.id=s.order_id where s.shipped_at < o.placed_at", need=("shipments",))
    v.zero(G, "delivery at/after shipping", "select count(*) from ss.shipments where delivered_at < shipped_at or (delivered_at is not null and shipped_at is null)", need=("shipments",))
    v.zero(G, "return requested after delivery", """select count(*) from ss.returns r join ss.shipments s on s.order_id=r.order_id
           where s.delivered_at is null or r.requested_at < s.delivered_at""", need=("returns", "shipments"))
    v.zero(G, "refund after return request", "select count(*) from ss.returns where refunded_at < requested_at", need=("returns",))
    v.zero(G, "refund payment after return request", "select count(*) from ss.payments p join ss.returns r on r.id=p.return_id where p.occurred_at < r.requested_at", need=("payments",))
    v.zero(G, "ticket after its order", "select count(*) from ss.support_tickets t join ss.orders o on o.id=t.order_id where t.opened_at < o.placed_at", need=("support_tickets",))
    v.zero(G, "ticket resolved after opened", "select count(*) from ss.support_tickets where resolved_at < opened_at", need=("support_tickets",))
    v.zero(G, "first response between opened and resolved", """select count(*) from ss.support_tickets where first_response_at < opened_at
           or (resolved_at is not null and first_response_at > resolved_at)""", need=("support_tickets",), cols=(("support_tickets", "first_response_at"),))
    v.zero(G, "PO received/promised on or after ordered", "select count(*) from ss.purchase_orders where received_on < ordered_on or promised_on < ordered_on", need=("purchase_orders",))
    v.zero(G, "commitment resolved after made", "select count(*) from ss.commitments where resolved_at < made_at", need=("commitments",))
    v.zero(G, "decision outcome recorded after decision", "select count(*) from ss.decisions where outcome_recorded_at < decided_at", need=("decisions",))
    # ── order state transitions ──
    G = "transitions"
    v.zero(G, "delivered/returned orders have a delivered shipment", """select count(*) from ss.orders o left join ss.shipments s on s.order_id=o.id
           where o.status in ('delivered','returned','partially_returned') and (s.id is null or s.delivered_at is null)""", need=("orders", "shipments"))
    v.zero(G, "cancelled orders never shipped", """select count(*) from ss.orders o join ss.shipments s on s.order_id=o.id
           where o.status='cancelled' and (s.shipped_at is not null or s.delivered_at is not null)""", need=("orders", "shipments"))
    v.zero(G, "shipped orders have a shipped shipment", """select count(*) from ss.orders o left join ss.shipments s on s.order_id=o.id
           where o.status='shipped' and s.shipped_at is null""", need=("orders", "shipments"))
    v.zero(G, "placed/backordered orders not yet shipped", """select count(*) from ss.orders o join ss.shipments s on s.order_id=o.id
           where o.status in ('placed','backordered') and s.shipped_at is not null""", need=("orders", "shipments"))
    v.zero(G, "failed_delivery orders have a failed/RTO shipment", """select count(*) from ss.orders o left join ss.shipments s on s.order_id=o.id
           where o.status='failed_delivery' and coalesce(s.status,'') not in ('failed','returned_to_origin')""", need=("orders", "shipments"))
    v.zero(G, "returned orders have returns", """select count(*) from ss.orders o where o.status in ('returned','partially_returned')
           and not exists (select 1 from ss.returns r where r.order_id=o.id and r.status<>'rejected')""", need=("orders", "returns"))
    v.zero(G, "shipment status matches timestamps", """select count(*) from ss.shipments where (status='delivered') <> (delivered_at is not null)
           or (status='pending' and shipped_at is not null) or (status<>'pending' and shipped_at is null)""", need=("shipments",))
    # ── money ──
    G = "money"
    v.zero(G, "order gross - discount = net", "select count(*) from ss.orders where gross_amount - discount_amount <> net_amount", need=("orders",))
    v.zero(G, "order lines sum to order gross/net (exact)", """select count(*) from ss.orders o join (select order_id, sum(qty*unit_price) g, sum(line_total) n
           from ss.order_items group by 1) x on x.order_id=o.id where x.g<>o.gross_amount or x.n<>o.net_amount""", need=("orders", "order_items"))
    v.zero(G, "line_total = qty*unit_price - discount", "select count(*) from ss.order_items where qty*unit_price - discount <> line_total", need=("order_items",))
    if "payments" in v.tables and v.n("payments"):
        chg = "coalesce((select sum(amount) from ss.payments p where p.order_id=o.id and p.kind='charge' and p.status='succeeded'),0)"
        ref = "coalesce((select sum(amount) from ss.payments p where p.order_id=o.id and p.kind='refund' and p.status='succeeded'),0)"
        v.zero(G, "prepaid non-cancelled: charges = net + shipping", f"select count(*) from ss.orders o where o.payment_method='prepaid' and o.status<>'cancelled' and {chg} <> o.net_amount + o.shipping_fee", need=("payments",))
        v.zero(G, "COD: charged at delivery = net + shipping", f"""select count(*) from ss.orders o where o.payment_method='cod' and
               ((o.status in ('delivered','returned','partially_returned') and {chg} <> o.net_amount + o.shipping_fee)
                or (o.status not in ('delivered','returned','partially_returned') and {chg} <> 0))""", need=("payments",))
        v.zero(G, "cancelled prepaid orders fully refunded", f"select count(*) from ss.orders o where o.payment_method='prepaid' and o.status='cancelled' and {ref} <> {chg}", need=("payments",))
        v.zero(G, "refunds never exceed charges", f"select count(*) from ss.orders o where {ref} > {chg}", need=("payments",))
        v.zero(G, "refund rows match returns.refund_amount", """select count(*) from ss.payments p join ss.returns r on r.id=p.return_id
               where p.amount<>r.refund_amount or r.status<>'refunded' or p.occurred_at<>r.refunded_at""", need=("payments",))
        v.zero(G, "refunded returns have exactly one refund payment", """select count(*) from ss.returns r where r.status='refunded'
               and (select count(*) from ss.payments p where p.return_id=r.id and p.kind='refund' and p.status='succeeded') <> 1""", need=("payments", "returns"))
        v.zero(G, "refund amount <= amount paid for the line", """select count(*) from ss.returns r join ss.order_items i on i.id=r.order_item_id
               where r.refund_amount > i.line_total""", need=("returns",))
        v.zero(G, "failed attempts precede the successful charge", """select count(*) from ss.payments f join ss.payments s on s.order_id=f.order_id
               and s.kind='charge' and s.status='succeeded' where f.kind='charge' and f.status='failed' and f.occurred_at > s.occurred_at""", need=("payments",))
    else:
        v.rec(G, "payments reconciliation", "SKIP", "ss.payments empty or absent")
    if "finance_daily" in v.views:
        for col, src in [("net_sales", "select coalesce(sum(net_amount),0) from ss.orders where status<>'cancelled'"),
                         ("gross_revenue", "select coalesce(sum(gross_amount),0) from ss.orders where status<>'cancelled'"),
                         ("refunds", "select coalesce(sum(amount),0) from ss.payments where kind='refund' and status='succeeded'"),
                         ("marketing_spend", "select coalesce(sum(spend),0) from ss.campaign_daily"),
                         ("operating_expenses", "select coalesce(sum(amount),0) from ss.expenses"),
                         ("courier_cost", "select coalesce(sum(cost),0) from ss.shipments")]:
            try:
                a = v.scalar(f"select coalesce(sum({col}),0) from ss.finance_daily")
                b = v.scalar(src)
                v.rec(G, f"finance_daily.{col} reconciles", "PASS" if a == b else "FAIL", f"view {a} vs source {b}")
            except psycopg.Error as e:
                conn.rollback()
                v.rec(G, f"finance_daily.{col} reconciles", "SKIP", str(e).splitlines()[0])
    # ── inventory ──
    G = "inventory"
    v.zero(G, "no negative stock in snapshots", "select count(*) from ss.inventory_snapshots where on_hand<0 or reserved<0 or inbound<0", need=("inventory_snapshots",))
    v.zero(G, "available = on_hand - reserved", "select count(*) from ss.inventory_snapshots where available <> on_hand - reserved", need=("inventory_snapshots",))
    v.zero(G, "no negative variant stock", "select count(*) from ss.product_variants where stock_on_hand < 0", need=("product_variants",))
    v.zero(G, "snapshot day-over-day change = movements", f"""
        with m as (select product_id, (moved_at at time zone '{IST}')::date d, sum(qty) q from ss.inventory_movements group by 1,2),
        s as (select product_id, snapshot_date d, on_hand, lag(on_hand) over (partition by product_id order by snapshot_date) prev,
                     lag(snapshot_date) over (partition by product_id order by snapshot_date) pd from ss.inventory_snapshots)
        select count(*) from s left join m on m.product_id=s.product_id and m.d=s.d
        where s.prev is not null and s.pd = s.d - 1 and s.on_hand - s.prev <> coalesce(m.q,0)""", need=("inventory_snapshots", "inventory_movements"))
    v.zero(G, "snapshots are daily without gaps", """select count(*) from (select product_id, max(snapshot_date)-min(snapshot_date)+1 span, count(*) n
           from ss.inventory_snapshots group by 1) x where span<>n""", need=("inventory_snapshots",))
    v.zero(G, "variant stock sums to latest product on_hand", """select count(*) from (select pv.product_id, sum(pv.stock_on_hand) v from ss.product_variants pv group by 1) x
           join (select distinct on (product_id) product_id, on_hand from ss.inventory_snapshots order by product_id, snapshot_date desc) s
           on s.product_id=x.product_id where s.on_hand<>x.v""", need=("product_variants", "inventory_snapshots"))
    v.zero(G, "latest inbound = open PO quantity", """select count(*) from (select distinct on (product_id) product_id, inbound from ss.inventory_snapshots
           order by product_id, snapshot_date desc) s left join (select product_id, sum(qty) q from ss.purchase_orders where status in ('open','in_transit')
           group by 1) p on p.product_id=s.product_id where s.inbound<>coalesce(p.q,0)""", need=("inventory_snapshots", "purchase_orders"), warn=True)
    v.zero(G, "products with variants have >=1 active variant (unless archived)", """select count(*) from ss.products p where exists (select 1 from ss.product_variants)
           and coalesce(p.status,'active')='active' and not exists (select 1 from ss.product_variants v where v.product_id=p.id and v.is_active)""",
           need=("product_variants",), cols=(("products", "status"),))
    # ── suppliers / POs ──
    G = "suppliers"
    v.zero(G, "PO status consistent with received_on", "select count(*) from ss.purchase_orders where (status='received') <> (received_on is not null)", need=("purchase_orders",))
    v.zero(G, "PO supplier = product's current supplier (else alternate)", """select count(*) from ss.purchase_orders po join ss.products p on p.id=po.product_id
           where po.supplier_id<>p.supplier_id""", need=("purchase_orders",), warn=True)
    # ── shipment events ──
    G = "shipment_events"
    v.zero(G, "events not before the order", """select count(*) from ss.shipment_events e join ss.shipments s on s.id=e.shipment_id join ss.orders o on o.id=s.order_id
           where e.event_at < o.placed_at""", need=("shipment_events",))
    v.zero(G, "carrier events not before pickup", """select count(*) from ss.shipment_events e join ss.shipments s on s.id=e.shipment_id
           where s.shipped_at is not null and e.event_type not in ('created','picked','picked_up') and e.event_at < s.shipped_at""", need=("shipment_events",))
    v.zero(G, "delivered event matches delivered_at", """select count(*) from ss.shipments s where s.delivered_at is not null and not exists
           (select 1 from ss.shipment_events e where e.shipment_id=s.id and e.event_type='delivered' and e.event_at=s.delivered_at)""", need=("shipment_events",))
    v.zero(G, "at most one delivered event per shipment", "select count(*) from (select shipment_id from ss.shipment_events where event_type='delivered' group by 1 having count(*)>1) x", need=("shipment_events",))
    # ── campaigns ──
    G = "campaigns"
    v.zero(G, "clicks <= impressions", "select count(*) from ss.campaign_daily where clicks > impressions", need=("campaign_daily",))
    v.zero(G, "spend <= budget", """select count(*) from ss.marketing_campaigns c join (select campaign_id, sum(spend) s from ss.campaign_daily group by 1) d
           on d.campaign_id=c.id where d.s > c.budget""", need=("campaign_daily",))
    v.zero(G, "campaign_daily within campaign dates", """select count(*) from ss.campaign_daily d join ss.marketing_campaigns c on c.id=d.campaign_id
           where d.day < c.starts_on or d.day > c.ends_on""", need=("campaign_daily",))
    v.rec(G, "no order attributed to two campaigns", "PASS" if "campaign_id" in v.cols["orders"] else "SKIP",
          "structural: orders.campaign_id is a single column")
    v.zero(G, "attributed orders within campaign dates (+7 days)", f"""select count(*) from ss.orders o join ss.marketing_campaigns c on c.id=o.campaign_id
           where (o.placed_at at time zone '{IST}')::date < c.starts_on or (o.placed_at at time zone '{IST}')::date > c.ends_on + 7""",
           need=("marketing_campaigns",), cols=(("orders", "campaign_id"),))
    # ── decisions ──
    G = "decisions"
    if "details" in v.cols["decisions"] and v.n("decisions") and v.scalar("select count(*) from ss.decisions where details <> '{}'::jsonb"):
        v.zero(G, "non-pending decisions have outcome_class", """select count(*) from ss.decisions where outcome_status<>'pending' and
               coalesce(details->>'outcome_class','') not in ('success','partial','failed','unevaluable','reversed','obsolete')""")
        v.zero(G, "pending decisions have no outcome_class", "select count(*) from ss.decisions where outcome_status='pending' and details->>'outcome_class' is not null")
        # A decision whose outcome was measured was implemented and reported: its commitments cannot still be open or missed.
        v.zero(G, "commitments of measured decisions are done", """select count(*) from ss.commitments c join ss.decisions d on d.id = c.decision_id
               where d.details->>'outcome_class' in ('success','partial','failed','reversed','unevaluable') and c.status <> 'done'
               and c.due_on <= (select value::date from ss.org_settings where key='sim_as_of')""")
        v.zero(G, "no escalated ticket open for more than 30 days", """select count(*) from ss.support_tickets
               where status in ('open','escalated') and opened_at < (select value::date from ss.org_settings where key='sim_as_of') - 30""")
        v.zero(G, "decision details complete", """select count(*) from ss.decisions where not (details ?& array['category','problem','evidence','alternatives',
               'chosen_option','rejected_alternatives','expected_outcome','risks','assumptions','confidence','review_on','recommended_by','opposed_by',
               'outcome_class','outcome_evidence','lessons_learned'])""")
        v.zero(G, "non-pending decisions cite outcome evidence", """select count(*) from ss.decisions where outcome_status<>'pending'
               and jsonb_array_length(coalesce(details->'outcome_evidence','[]'::jsonb))=0""")
        v.zero(G, "owner / recommender are employees", """select count(*) from ss.decisions d where not exists (select 1 from ss.employees e where e.id=d.owner_id)
               or (details ? 'recommended_by' and not exists (select 1 from ss.employees e where e.id=(d.details->>'recommended_by')::int))""")
    else:
        v.rec(G, "decision details", "SKIP", "no structured decision details")
    # ── evidence citations ──
    cite_check(v)
    # ── ledger ──
    G = "ledger"
    try:
        bad = conn.execute("select * from ss.verify_ledger()").fetchall()
        v.rec(G, "verify_ledger() returns 0 rows", "PASS" if not bad else "FAIL", f"{len(bad)} problems" + (f": {bad[:3]}" if bad else ""))
    except psycopg.Error as e:
        conn.rollback()
        v.rec(G, "verify_ledger()", "SKIP", f"not callable as this role: {str(e).splitlines()[0]}")
    v.zero(G, "evaluations only after target_end", """select count(*) from ss.prediction_evaluations e join ss.predictions p on p.id=e.prediction_id
           where p.target_end > e.observed_through""", need=("prediction_evaluations",))
    if as_of:
        v.zero(G, "evaluations observed no later than sim_as_of", f"select count(*) from ss.prediction_evaluations where observed_through > date '{as_of}'",
               need=("prediction_evaluations",))
        v.zero(G, "forecast targets start after data cutoff", "select count(*) from ss.predictions where target_start <= (data_cutoff at time zone 'Asia/Kolkata')::date",
               need=("predictions",))
    # ── security ──
    G = "security"
    nors = [r[0] for r in conn.execute("""select c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where n.nspname='ss' and c.relkind='r' and not c.relrowsecurity""")]
    v.rec(G, "RLS enabled on every ss table", "PASS" if not nors else "FAIL", f"missing on {nors}" if nors else f"{len(v.tables)} tables")
    return v.results


def cite_check(v: V):
    G = "citations"
    sources = [("memory_items", "evidence"), ("discussions", "evidence"), ("incidents", "evidence"), ("decisions", "details")]
    refs = defaultdict(set)
    agg = bad_shape = 0
    total = 0
    for t, col in sources:
        if t not in v.tables or col not in v.cols[t] or not v.n(t):
            continue
        for (val,) in v.c.execute(f"select {col} from ss.{t}"):
            items = []
            if col == "details":
                items = (val or {}).get("evidence", []) + ((val or {}).get("outcome_evidence") or [])
            else:
                items = val or []
            for e in items:
                total += 1
                if not isinstance(e, dict) or "table" not in e:
                    bad_shape += 1
                    continue
                if e.get("id") in (None, 0, "", "0"):
                    agg += 1
                    continue
                refs[e["table"]].add(str(e["id"]))
    if not total:
        return v.rec(G, "evidence citations resolve", "SKIP", "no evidence citations")
    missing = []
    for table, ids in sorted(refs.items()):
        if table == "inventory_snapshots":
            have = {f"{p}:{d}" for p, d in v.c.execute("select product_id, snapshot_date from ss.inventory_snapshots")}
        elif table == "campaign_daily":
            have = {f"{p}:{d}" for p, d in v.c.execute("select campaign_id, day from ss.campaign_daily")} if "campaign_daily" in v.tables else set()
        elif table in EVIDENCE_TABLES and table in v.tables:
            key = EVIDENCE_TABLES[table]
            arr = [i for i in ids]
            have = {str(r[0]) for r in v.c.execute(f"select {key}::text from ss.{table} where {key}::text = any(%s)", (arr,))}
        else:
            have = set()
        miss = ids - have
        if miss:
            missing.append(f"{table}: {len(miss)} e.g. {sorted(miss)[:3]}")
    v.rec(G, "evidence citations resolve to real rows", "PASS" if not missing else "FAIL",
          f"{total} citations checked ({agg} aggregate/id-less skipped)" + (f"; unresolved {missing}" if missing else ""))
    if bad_shape:
        v.rec(G, "evidence entries well-formed", "WARN", f"{bad_shape} entries without a table key")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.database_url:
        ap.error("--database-url (or DATABASE_URL) is required")
    url = a.database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as conn:
        conn.read_only = True
        res = run(conn)
    fails = sum(1 for r in res if r["status"] == "FAIL")
    if a.json:
        print(json.dumps(dict(results=res, summary={k: sum(1 for r in res if r["status"] == k) for k in ("PASS", "WARN", "FAIL", "SKIP")}), indent=2))
    else:
        for r in res:
            print(f"{r['status']:<5} {r['group']:<16} {r['check']:<58} {r['detail']}")
        print(f"\n{sum(1 for r in res if r['status'] == 'PASS')} pass, {sum(1 for r in res if r['status'] == 'WARN')} warn, "
              f"{fails} fail, {sum(1 for r in res if r['status'] == 'SKIP')} skip")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
