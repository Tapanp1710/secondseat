"""Integrity tests for the synthetic seed (database/seed/generate.py).

Reads TEST_DATABASE_URL (default: local seeder role); skipped when the database
is unreachable or has not been seeded.  All data under test is SYNTHETIC.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import os
import sys
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

URL = os.environ.get("TEST_DATABASE_URL", "postgresql://ss_seeder:localdev@localhost:54330/postgres")
AS_OF = "2026-11-10"


@pytest.fixture(scope="module")
def conn():
    try:
        c = psycopg.connect(URL, connect_timeout=5)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database unreachable: {exc}")
    try:
        with c.cursor() as cur:
            cur.execute("select count(*) from ss.orders")
            if cur.fetchone()[0] == 0:
                pytest.skip("database not seeded")
    except Exception as exc:  # pragma: no cover
        c.rollback()
        pytest.skip(f"ss schema unavailable: {exc}")
    yield c
    c.close()


def q(conn, sql, *args):
    with conn.cursor() as cur:
        cur.execute(sql, args or None)
        return cur.fetchall()


def one(conn, sql, *args):
    return q(conn, sql, *args)[0][0]


@pytest.mark.parametrize("table,lo,hi", [
    ("customers", 5000, 7000), ("products", 200, 300), ("orders", 18000, 25000), ("order_items", 35000, 50000),
    ("inventory_snapshots", 40000, 50000), ("inventory_movements", 20000, 40000), ("suppliers", 12, 20),
    ("purchase_orders", 300, 500), ("shipments", 18000, 25000), ("returns", 1500, 2500), ("support_tickets", 2500, 5000),
    ("promotions", 20, 40), ("employees", 20, 30), ("meetings", 50, 100), ("decisions", 100, 200), ("commitments", 200, 400),
    ("memory_items", 400, 1000),
])
def test_volumes(conn, table, lo, hi):
    n = one(conn, f"select count(*) from ss.{table}")
    assert lo <= n <= hi, f"{table}: {n} not in [{lo}, {hi}]"


def test_org_settings(conn):
    s = dict(q(conn, "select key, value from ss.org_settings"))
    assert s["org_name"] == "Saanjh Threads Pvt. Ltd. (Simulated)"
    assert s["sim_start"] == "2026-05-15" and s["sim_as_of"] == AS_OF
    assert s["synthetic_banner"].startswith("SIMULATED DEMO ORGANISATION")
    assert s["generator_seed"] and s["generator_version"]


def test_no_forbidden_name(conn):
    n = one(conn, "select count(*) from ss.memory_items where title ilike '%wovenwhale%' or description ilike '%wovenwhale%' or description ilike '%woven whale%'")
    assert n == 0


def test_foreign_keys(conn):
    checks = [
        "select count(*) from ss.orders o left join ss.customers c on c.id=o.customer_id where c.id is null",
        "select count(*) from ss.order_items i left join ss.orders o on o.id=i.order_id where o.id is null",
        "select count(*) from ss.order_items i left join ss.products p on p.id=i.product_id where p.id is null",
        "select count(*) from ss.shipments s left join ss.orders o on o.id=s.order_id where o.id is null",
        "select count(*) from ss.shipment_events e left join ss.shipments s on s.id=e.shipment_id where s.id is null",
        "select count(*) from ss.returns r left join ss.order_items i on i.id=r.order_item_id where i.id is null or i.order_id<>r.order_id or i.product_id<>r.product_id",
        "select count(*) from ss.purchase_orders po left join ss.products p on p.id=po.product_id where p.id is null",
        "select count(*) from ss.decisions d left join ss.employees e on e.id=d.owner_id where e.id is null",
        "select count(*) from ss.commitments c left join ss.decisions d on d.id=c.decision_id where c.decision_id is not null and d.id is null",
        "select count(*) from ss.orders o left join ss.promotions p on p.id=o.promotion_id where o.promotion_id is not null and p.id is null",
    ]
    for sql in checks:
        assert one(conn, sql) == 0, sql


def test_money_consistency(conn):
    assert one(conn, "select count(*) from ss.orders where abs(gross_amount-discount_amount-net_amount)>0.01") == 0
    assert one(conn, """select count(*) from ss.orders o join (select order_id, sum(qty*unit_price) g, sum(line_total) n from ss.order_items group by 1) x
                        on x.order_id=o.id where abs(x.g-o.gross_amount)>0.05 or abs(x.n-o.net_amount)>0.05""") == 0
    assert one(conn, "select min(list_price) from ss.products") >= 499
    assert one(conn, "select max(list_price) from ss.products") <= 6999
    assert one(conn, "select count(*) from ss.products where unit_cost/list_price not between 0.34 and 0.56") == 0


def test_no_future_data(conn):
    cutoff = "2026-11-10 23:59:59+05:30"
    for sql in [
        "select count(*) from ss.orders where placed_at > %s", "select count(*) from ss.shipment_events where event_at > %s",
        "select count(*) from ss.returns where requested_at > %s", "select count(*) from ss.support_tickets where opened_at > %s",
        "select count(*) from ss.inventory_movements where moved_at > %s", "select count(*) from ss.meetings where held_at > %s",
        "select count(*) from ss.decisions where decided_at > %s", "select count(*) from ss.commitments where made_at > %s",
        "select count(*) from ss.memory_items where occurred_at > %s",
    ]:
        assert one(conn, sql, cutoff) == 0, sql
    assert one(conn, "select count(*) from ss.purchase_orders where received_on > '2026-11-10' or ordered_on > '2026-11-10'") == 0
    assert one(conn, "select count(*) from ss.inventory_snapshots where snapshot_date > '2026-11-10'") == 0


def test_order_numbers_sequential(conn):
    rows = q(conn, "select id, order_no, placed_at from ss.orders order by id")
    prev = None
    for i, (oid, no, ts) in enumerate(rows):
        assert no.startswith("ST-") and int(no[-5:]) == i + 1 == oid
        if prev is not None:
            assert ts >= prev
        prev = ts


def test_snapshots_complete_and_consistent(conn):
    assert one(conn, "select count(*) from (select product_id from ss.inventory_snapshots group by 1 having count(*)<>180) x") == 0
    assert one(conn, "select count(*) from ss.inventory_snapshots where available <> on_hand-reserved") == 0


def test_snapshot_reconciliation(conn):
    """on_hand(t) = on_hand(t-1) + sum(movements on day t) for every product-day."""
    bad = one(conn, """
        with m as (select product_id, (moved_at at time zone 'Asia/Kolkata')::date d, sum(qty) q from ss.inventory_movements group by 1,2),
        s as (select product_id, snapshot_date d, on_hand, lag(on_hand) over (partition by product_id order by snapshot_date) prev from ss.inventory_snapshots)
        select count(*) from s left join m on m.product_id=s.product_id and m.d=s.d
        where s.prev is not null and s.on_hand - s.prev <> coalesce(m.q,0)""")
    assert bad == 0


def test_reserved_bounded_by_unshipped_orders(conn):
    r = one(conn, "select coalesce(sum(reserved),0) from ss.inventory_snapshots where snapshot_date='2026-11-10'")
    u = one(conn, """select coalesce(sum(i.qty),0) from ss.order_items i join ss.orders o on o.id=i.order_id where o.status in ('placed','backordered')""")
    assert r <= u


def test_hero_sku_state(conn):
    avail, inbound = q(conn, """select s.available, s.inbound from ss.inventory_snapshots s join ss.products p on p.id=s.product_id
                                where p.sku='SKU-SHR-LIN-001' and s.snapshot_date=%s""", AS_OF)[0]
    assert 70 <= avail <= 100
    dem = float(one(conn, """select sum(i.qty)/28.0 from ss.order_items i join ss.orders o on o.id=i.order_id join ss.products p on p.id=i.product_id
                             where p.sku='SKU-SHR-LIN-001' and o.placed_at >= '2026-10-14' and o.status <> 'cancelled'"""))
    assert 9 <= dem <= 14
    pos = q(conn, """select po.status, po.promised_on, s.name from ss.purchase_orders po join ss.products p on p.id=po.product_id
                     join ss.suppliers s on s.id=po.supplier_id where p.sku='SKU-SHR-LIN-001' and po.status in ('open','in_transit')""")
    assert len(pos) == 1 and pos[0][2] == "Kaveri Weaves"
    assert 5 <= (pos[0][1] - dt.date(2026, 11, 10)).days <= 9
    assert inbound > 0
    assert one(conn, "select name from ss.products where sku='SKU-SHR-LIN-001'") == "Indigo Slub Linen Shirt"


def test_other_inventory_risks(conn):
    n = one(conn, """select count(*) from ss.inventory_snapshots s join ss.products p on p.id=s.product_id
                     where s.snapshot_date=%s and s.available<=1 and p.lifecycle<>'clearance'""", AS_OF)
    assert n >= 3
    assert one(conn, "select count(*) from ss.inventory_snapshots where snapshot_date=%s and available>=120", AS_OF) >= 5


def test_kaveri_degradation(conn):
    rows = dict(q(conn, """select to_char(promised_on,'YYYY-MM'), avg((received_on<=promised_on)::int)::float
                           from ss.purchase_orders po where supplier_id=1 and status='received' group by 1"""))
    assert rows["2026-06"] >= 0.80
    n = q(conn, """select count(*), sum((received_on<=promised_on)::int) from ss.purchase_orders
                   where supplier_id=1 and status='received' and promised_on >= '2026-09-01'""")[0]
    assert n[0] >= 15 and 0.30 <= n[1] / n[0] <= 0.70


def test_story_chains_present(conn):
    assert one(conn, "select count(*) from ss.promotions where name='Monsoon Linen Fest' and discount_pct=30") == 1
    assert one(conn, "select count(*) from ss.decisions where title ilike '%dual-source%' and title ilike '%Narmada%'") >= 1
    assert one(conn, "select count(*) from ss.memory_items where kind='supplier_commitment' and description ilike '%10 days%' and description ilike '%Kaveri%'") >= 1
    assert one(conn, "select count(*) from ss.commitments where status='missed' and description ilike 'Kaveri Weaves to deliver%'") == 1
    st = {r[0] for r in q(conn, "select distinct outcome_status from ss.decisions")}
    assert st == {"positive", "negative", "mixed", "pending"}
    assert one(conn, "select count(*) from ss.commitments where status='open' and due_on < %s", AS_OF) > 0
    assert one(conn, "select count(*) from ss.promotions where outcome_summary like '%Judged a success%'") >= 1
    assert one(conn, "select count(*) from ss.promotions where outcome_summary like '%unsuccessful%'") >= 1
    kinds = {r[0] for r in q(conn, "select distinct kind from ss.memory_items")}
    assert {"decision", "meeting", "commitment", "event", "escalation", "supplier_commitment", "objective"} <= kinds
    assert one(conn, "select count(*) from ss.memory_items where evidence <> '[]'::jsonb") > 50


def test_memory_items_point_at_sources(conn):
    assert one(conn, "select count(*) from ss.decisions d where not exists (select 1 from ss.memory_items m where m.id='decision:'||d.id)") == 0
    assert one(conn, "select count(*) from ss.meetings d where not exists (select 1 from ss.memory_items m where m.id='meeting:'||d.id)") == 0


def test_returns_and_late_rates(conn):
    rr = float(one(conn, """select count(*)::float / (select sum(qty) from ss.order_items i join ss.orders o on o.id=i.order_id
                            where o.status in ('delivered','returned','partially_returned')) from ss.returns"""))
    assert 0.02 <= rr <= 0.10
    late = float(one(conn, "select avg((delivered_at::date > promised_by)::int)::float from ss.shipments where status='delivered'"))
    assert 0.04 <= late <= 0.25


def test_determinism():
    """Same seed => identical rows (generated in-process; the database is not touched)."""
    root = Path(__file__).resolve().parents[3] / "database" / "seed"
    sys.path.insert(0, str(root))
    gen = importlib.import_module("generate")

    def digest():
        _, _, R = gen.generate_all(20261110, gen.D(2026, 5, 15), gen.D(2026, 11, 10), log=lambda *_: None)
        h = hashlib.sha256()
        for tb in ("orders", "purchase_orders", "inventory_snapshots", "returns", "decisions", "memory_items"):
            for row in R[tb][::37]:
                h.update(repr(row).encode())
        return h.hexdigest()
    assert digest() == digest()
