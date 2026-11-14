"""Tests for the WovenWhale (Simulated) synthetic environment (database/seed/wovenwhale).

DB-backed tests read WOVENWHALE_DATABASE_URL (default: local ss_api role on the `wovenwhale` database)
and skip cleanly when it is unreachable or not seeded. Generator and guard tests need no database.
All data under test is SYNTHETIC.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

psycopg = pytest.importorskip("psycopg")
URL = os.environ.get("WOVENWHALE_DATABASE_URL", "postgresql://ss_api:localdev@localhost:54330/wovenwhale")


@pytest.fixture(scope="module")
def conn():
    try:
        c = psycopg.connect(URL, connect_timeout=5)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"wovenwhale database unreachable: {exc}")
    try:
        row = c.execute("select value from ss.org_settings where key='org_name'").fetchone()
        if not row or not row[0].startswith("WovenWhale") or c.execute("select count(*) from ss.orders").fetchone()[0] == 0:
            pytest.skip("wovenwhale database not seeded")
    except Exception as exc:  # pragma: no cover
        c.rollback()
        pytest.skip(f"ss schema unavailable: {exc}")
    yield c
    c.close()


def one(c, sql, *a):
    return c.execute(sql, a or None).fetchone()[0]


def _validator():
    spec = importlib.util.spec_from_file_location("validate_dataset", ROOT / "scripts" / "validate_dataset.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ───────────────────────── validator ─────────────────────────
def test_validator_has_no_failures(conn):
    res = _validator().run(conn)
    fails = [r for r in res if r["status"] == "FAIL"]
    assert not fails, fails
    assert sum(1 for r in res if r["status"] == "PASS") >= 90


@pytest.mark.parametrize("table,lo,hi", [
    ("products", 60, 75), ("product_variants", 230, 260), ("customers", 2000, 3000), ("orders", 8000, 12000),
    ("order_items", 15000, 25000), ("payments", 9000, 13000), ("inventory_snapshots", 10000, 13000),
    ("inventory_movements", 8000, 15000), ("suppliers", 30, 40), ("purchase_orders", 500, 1000),
    ("shipment_events", 8000, 25000), ("support_tickets", 1500, 2500), ("marketing_campaigns", 50, 100),
    ("campaign_daily", 2000, 4000), ("web_events", 50000, 100000), ("expenses", 2000, 4000), ("employees", 40, 55),
    ("discussions", 3000, 5000), ("meetings", 150, 250), ("decisions", 150, 250), ("commitments", 200, 400),
    ("incidents", 200, 400),
])
def test_volumes(conn, table, lo, hi):
    n = one(conn, f"select count(*) from ss.{table}")
    assert lo <= n <= hi, f"{table}: {n} not in [{lo}, {hi}]"


def test_org_settings(conn):
    s = dict(conn.execute("select key, value from ss.org_settings").fetchall())
    assert s["org_name"] == "WovenWhale (Simulated)"
    assert s["synthetic_banner"].startswith("SIMULATED DEMO ORGANISATION")
    assert s["sim_start"] == "2026-05-13" and s["sim_as_of"] == "2026-11-10"
    assert "dataset_manifest" in s and "orders" in s["dataset_manifest"]


# ───────────────────────── causal chains ─────────────────────────
def test_chain_a_campaign_stockout_supplier_switch(conn):
    pid, = conn.execute("select id from ss.products where sku='SH-IKT-001'").fetchone()
    camp_start = one(conn, "select starts_on from ss.marketing_campaigns where code='IG-INF-IKAT-JUL'")
    zero_days = one(conn, """select count(*) from ss.inventory_snapshots where product_id=%s and available<=0
                             and snapshot_date between %s and date '2026-08-15'""", pid, camp_start)
    assert zero_days >= 10
    late = one(conn, """select count(*) from ss.purchase_orders po join ss.suppliers s on s.id=po.supplier_id
                        where po.product_id=%s and s.code='NGU' and po.received_on > po.promised_on and po.ordered_on between date '2026-07-01' and date '2026-08-10'""", pid)
    assert late >= 1
    assert one(conn, "select count(*) from ss.purchase_orders po join ss.suppliers s on s.id=po.supplier_id where po.product_id=%s and s.code='SAW'", pid) >= 1
    tix_out = one(conn, "select count(*) from ss.support_tickets where category='product_availability' and opened_at between '2026-07-12' and '2026-08-10'")
    tix_before = one(conn, "select count(*) from ss.support_tickets where category='product_availability' and opened_at between '2026-06-12' and '2026-07-11'")
    assert tix_out > tix_before
    assert one(conn, "select count(*) from ss.decisions where details->>'category'='supplier_selection' and title like 'Move the Indigo Ikat bestsellers%%'") == 1


def test_chain_b_linen_discount_debate(conn):
    d = conn.execute("select id, details from ss.decisions where title like 'Approve 15%% (not 25%%) on Linen%%'").fetchone()
    assert d is not None
    did, det = d
    assert det["outcome_class"] in ("partial", "success", "failed")
    stances = {r[0] for r in conn.execute("select stance from ss.discussions where decision_id=%s", (did,))}
    assert {"proposes", "opposes", "supports", "concludes"} <= stances


def test_chain_c_courier_degrades_after_mid_august(conn):
    def late(a, b):
        return one(conn, """select avg(((delivered_at at time zone 'Asia/Kolkata')::date > promised_by)::int)::float from ss.shipments
                            where carrier='Ekart' and delivered_at between %s and %s""", a, b)
    assert late("2026-08-20", "2026-09-30") > 2 * late("2026-05-13", "2026-08-10")


def test_chain_d_release_conversion_drop(conn):
    def conv(a, b):
        return one(conn, """select count(*) filter (where event_type='order_created')::float /
                                   nullif(count(distinct session_id) filter (where event_type='checkout_started'),0)
                            from ss.web_events where occurred_at between %s and %s""", a, b)
    assert conv("2026-09-09", "2026-09-16") < 0.9 * conv("2026-08-24", "2026-09-07")
    assert one(conn, "select count(*) from ss.web_events where site_release='r2026.09.08' and event_type='payment_failed'") > 100
    assert one(conn, "select count(*) from ss.incidents where kind='website' and severity='critical'") >= 1


def test_chain_e_xl_quality_returns(conn):
    xl, n = conn.execute("""select avg((pv.size='XL')::int)::float, count(*) from ss.returns r join ss.order_items i on i.id=r.order_item_id
                            join ss.product_variants pv on pv.id=i.variant_id join ss.products p on p.id=r.product_id
                            where p.sku='SH-KLM-004' and r.reason in ('size_issue','quality') and r.requested_at between '2026-08-01' and '2026-09-30'""").fetchone()
    assert n >= 8 and xl > 0.45, (xl, n)
    assert one(conn, "select count(*) from ss.inventory_movements where reference like 'QC-QUARANTINE%%'") == 1


def test_chain_f_three_week_revenue_decline(conn):
    rows = conn.execute("""select date_trunc('week', placed_at at time zone 'Asia/Kolkata') w, sum(net_amount) from ss.orders where status<>'cancelled'
                           and placed_at >= '2026-06-29' and placed_at < '2026-08-24' group by 1 order by 1""").fetchall()
    vals = [r[1] for r in rows]
    assert any(vals[i] > vals[i + 1] > vals[i + 2] > vals[i + 3] for i in range(len(vals) - 3)), vals


def test_chain_g_marketing_efficiency(conn):
    low = one(conn, "select count(*) from ss.campaign_performance where spend > 0 and attributed_net_sales / spend < 1.5")
    assert low >= 5
    teaser = conn.execute("select clicks, attributed_orders from ss.campaign_performance where code='IG-REELS-FESTIVE-TEASER'").fetchone()
    assert teaser[0] > 5000 and teaser[1] / teaser[0] < 0.003
    jam = conn.execute("select attributed_net_sales / nullif(spend,0) from ss.campaign_performance where code='EM-JAMDANI-HERITAGE'").fetchone()[0]
    assert jam is not None and jam > 3


def test_chain_h_high_value_customers_lapsed(conn):
    n = one(conn, """select count(*) from ss.customer_metrics where net_sales >= 8000 and last_order_at < '2026-09-26'
                     and segment <> 'wholesale'""")
    assert n >= 10


def test_decisions_outcomes_and_contradictions(conn):
    classes = {r[0] for r in conn.execute("select distinct details->>'outcome_class' from ss.decisions")}
    assert {"success", "partial", "failed", "unevaluable", "reversed", "obsolete"} <= classes
    assert one(conn, "select count(*) from ss.decisions where outcome_status='pending'") >= 5
    assert one(conn, "select count(*) from ss.discussions where verification='contradicted'") >= 20
    cats = {r[0] for r in conn.execute("select distinct details->>'category' from ss.decisions")}
    assert len(cats) == 15


def test_demo_users_linked(conn):
    rows = dict(conn.execute("select email, employee_id from ss.app_users where email like '%%@wovenwhale.demo.secondseat.app'").fetchall())
    if not rows:
        pytest.skip("demo users not created")
    assert rows["ceo@wovenwhale.demo.secondseat.app"] == 1 and rows["viewer@wovenwhale.demo.secondseat.app"] is None


# ───────────────────────── generator (no database) ─────────────────────────
def test_generation_is_deterministic():
    from database.seed.wovenwhale.__main__ import generate_all
    a = generate_all(scale=0.1, log=lambda *x: None)["manifest"]
    b = generate_all(scale=0.1, log=lambda *x: None)["manifest"]
    assert a == b
    assert a["orders"]["rows"] > 500


def test_loader_host_guard():
    from database.seed.wovenwhale.load import GuardError, check_host
    assert check_host("postgresql://u:p@localhost:5432/x", None) == "localhost"
    assert check_host("postgresql://u:p@127.0.0.1:5432/x", None) == "127.0.0.1"
    with pytest.raises(GuardError):
        check_host("postgresql://u:p@db.example.com:5432/x", None)
    with pytest.raises(GuardError):
        check_host("postgresql://u:p@db.example.com:5432/x", "other.example.com")
    assert check_host("postgresql://u:p@db.example.com:5432/x", "db.example.com") == "db.example.com"


def test_loader_org_guard():
    from database.seed.wovenwhale.load import GuardError, check_org
    check_org(None, "localhost")
    check_org("WovenWhale (Simulated)", "db.example.com")
    with pytest.raises(GuardError):
        check_org("Saanjh Threads Pvt. Ltd. (Simulated)", "localhost")
    with pytest.raises(GuardError):
        check_org("Some Other Org", "db.example.com")
