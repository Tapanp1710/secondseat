"""Sunday backend business logic on an isolated probe business (its own owner, products and backdated orders), so every figure
can be checked against exact, hand-computed values:

* /summary and /analytics use the same Asia/Kolkata calendar windows (the dashboard's 7-day revenue equals its daily bars),
  and orders one second either side of IST midnight land on the right day.
* pending decision state machine: terminal states refuse every action without side effects; expired and short-of-stock
  decisions become stale and never execute; two connections racing confirm on one decision execute it exactly once;
  edits recalculate money exactly.
* restock idempotency keys bind to their quantity; product PATCH validation; order/ledger totals reconcile.
* the approval question states exact rupee and quantity amounts (never rounded or in exponent notation)."""
import threading
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest

from test_sunday_api import OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]
IST = ZoneInfo("Asia/Kolkata")
BIZ = "tzprobe"
EMAIL = "owner.tzprobe@demo.sunday.app"
PFX = f"/api/sunday/b/{BIZ}"


def sql(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def _wipe():
    """Remove every row of the probe business (append-only triggers and foreign keys are bypassed for this cleanup only)."""
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")
        tabs = o.execute("""select table_name from information_schema.columns where table_schema = 'sd' and column_name = 'business_id'
                            and table_name in (select table_name from information_schema.tables where table_schema = 'sd'
                                               and table_type = 'BASE TABLE')""").fetchall()
        for (t,) in tabs:
            o.execute(f"delete from sd.{t} where business_id = %s", (BIZ,))
        o.execute("delete from sd.businesses where id = %s", (BIZ,))
        o.execute("delete from ss.app_users where email = %s", (EMAIL,))


@pytest.fixture(scope="module")
def probe(app):
    _wipe()
    sql("insert into sd.businesses(id, name, kind, demo_data) values (%s, 'TZ probe store', 'kirana', false)", BIZ)
    sql("""insert into ss.app_users(id, email, display_name, role, password_hash, active)
           select gen_random_uuid(), %s, 'TZ probe owner', role, password_hash, true from ss.app_users where email = %s""", EMAIL, RAVI)
    uid = sql("select id from ss.app_users where email = %s", EMAIL)[0][0]
    sql("insert into sd.business_members(business_id, user_id, role) values (%s, %s, 'owner')", BIZ, uid)
    pids = {}
    for sku, name, price, st, low in (("TZ-A", "Probe atta", 4000, 100_000, 5_000), ("TZ-B", "Probe besan", 9000, 50_000, 5_000),
                                      ("TZ-C", "Probe chana", 7000, 2_000, 5_000)):
        pids[sku] = sql("""insert into sd.products(business_id, sku, name, category, unit, price_paise, stock_milli, low_stock_milli)
                           values (%s, %s, %s, 'Staples', 'kg', %s, %s, %s) returning id""", BIZ, sku, name, price, st, low)[0][0]
    yield {"uid": str(uid), "pids": pids}
    _wipe()


def _order_at(ts: datetime, lines, channel="storefront"):
    """A completed order created at exactly `ts` with its lines (price × qty with the same rounding as the app)."""
    total = sum((pr * q + 500) // 1000 for _, q, pr in lines)
    oid = sql("""insert into sd.orders(business_id, channel, status, customer_name, total_paise, idempotency_key, created_at)
                 values (%s, %s, 'completed', 'probe', %s, %s, %s) returning id""", BIZ, channel, total, f"probe:{uuid.uuid4().hex}", ts)[0][0]
    for p, q, pr in lines:
        sql("""insert into sd.order_items(order_id, business_id, product_id, qty_milli, unit_price_paise, line_paise)
               values (%s, %s, %s, %s, %s, %s)""", oid, BIZ, p, q, pr, (pr * q + 500) // 1000)
    return oid, total


def _midnight(days_ago=0):
    return datetime.combine(datetime.now(IST).date() - timedelta(days=days_ago), time(0), IST)


@pytest.fixture(scope="module")
def backdated(probe):
    """Orders one second either side of IST midnights at the edges of the windows."""
    a, b = probe["pids"]["TZ-A"], probe["pids"]["TZ-B"]
    s = timedelta(seconds=1)
    rows = {
        "today_00": _order_at(_midnight(0), [(a, 1000, 100)]),                 # today, first second            100
        "yday_2359": _order_at(_midnight(0) - s, [(a, 1000, 200)]),           # yesterday, last second         200
        "d6_00": _order_at(_midnight(6), [(b, 1000, 400)]),                   # oldest day of this week         400
        "d7_2359": _order_at(_midnight(6) - s, [(b, 1000, 800)]),             # newest day of last week         800
        "d13_00": _order_at(_midnight(13), [(a, 1000, 1600)]),                # oldest day of last week        1600
        "d14_2359": _order_at(_midnight(13) - s, [(a, 1000, 3200)]),          # outside both weeks             3200
    }
    return rows


def test_summary_7_day_revenue_is_the_same_ist_window_as_its_daily_bars(app, probe, backdated):
    c = login(app, EMAIL)
    s = c.get(f"{PFX}/summary").json()
    assert s["revenue_today_paise"] == 100 and s["orders_today"] == 1
    bars = {d["day"]: d["revenue_paise"] for d in s["revenue_by_day"]}
    today = datetime.now(IST).date()
    assert bars[today.isoformat()] == 100 and bars[(today - timedelta(days=1)).isoformat()] == 200
    assert bars[(today - timedelta(days=6)).isoformat()] == 400 and len(bars) == 7
    # the 7-day figure is the sum of the 7 bars: the order at 23:59:59 IST eight days back is not in it
    assert s["revenue_7d_paise"] == sum(bars.values()) == 700
    top = {t["product_id"]: t["revenue_paise"] for t in s["top_products"]}
    assert top == {probe["pids"]["TZ-A"]: 300, probe["pids"]["TZ-B"]: 400}


def test_analytics_weeks_split_exactly_at_ist_midnight(app, probe, backdated):
    c = login(app, EMAIL)
    a = c.get(f"{PFX}/analytics", params={"days": 7}).json()
    t = a["sales_trend"]
    assert t["this_week"] == {"revenue_paise": 700, "orders": 3}
    assert t["last_week"] == {"revenue_paise": 2400, "orders": 2}
    assert t["change_paise"] == -1700 and t["change_pct"] == -70.8
    h = a["historical_comparison"]
    assert h["current"]["revenue_paise"] == 700 and h["previous"]["revenue_paise"] == 2400
    daily = {d["day"]: d["revenue_paise"] for d in t["daily"]}
    assert daily[datetime.now(IST).date().isoformat()] == 100
    hours = {x["hour"]: x["orders"] for x in a["demand_patterns"]["by_hour"]}
    assert hours.get(0) == 2 and hours.get(23) == 1  # today 00:00:00 and the 6-days-ago 00:00:00 vs yesterday 23:59:59 IST
    # independent SQL with explicit IST instants (not the app's expression)
    lo, hi = _midnight(6), _midnight(0) + timedelta(days=1)
    want = sql("select coalesce(sum(total_paise), 0) from sd.orders where business_id = %s and created_at >= %s and created_at < %s",
               BIZ, lo, hi)[0][0]
    assert want == 700
    perf = {x["product_id"]: x["revenue_paise"] for x in a["product_performance"]["items"]}
    assert perf[probe["pids"]["TZ-A"]] == 300 and perf[probe["pids"]["TZ-B"]] == 400


def test_low_stock_list_is_active_products_at_or_below_threshold(app, probe):
    c = login(app, EMAIL)
    low = [p["id"] for p in c.get(f"{PFX}/summary").json()["low_stock"]]
    assert low == [probe["pids"]["TZ-C"]]
    a = c.get(f"{PFX}/analytics", params={"days": 7}).json()
    assert a["summary"]["low_stock_count"] == 1


# ───────────── restock / product validation / reconciliation ─────────────

def test_restock_key_reused_for_a_different_quantity_is_refused(app, probe):
    c = login(app, EMAIL)
    p = probe["pids"]["TZ-B"]
    s0 = sql("select stock_milli from sd.products where id = %s", p)[0][0]
    key = k()
    assert c.post(f"{PFX}/products/{p}/restock", json={"qty_milli": 3000, "idempotency_key": key}).json()["stock_milli"] == s0 + 3000
    assert c.post(f"{PFX}/products/{p}/restock", json={"qty_milli": 3000, "idempotency_key": key}).json()["stock_milli"] == s0 + 3000
    r = c.post(f"{PFX}/products/{p}/restock", json={"qty_milli": 9000, "idempotency_key": key})
    assert r.status_code == 409 and r.json()["error"]["code"] == "key_reused", r.text
    assert sql("select stock_milli from sd.products where id = %s", p)[0][0] == s0 + 3000


def test_product_patch_validation(app, probe):
    c = login(app, EMAIL)
    p = probe["pids"]["TZ-A"]
    kirana_pid = sql("select id from sd.products where business_id = 'kirana' order by id limit 1")[0][0]
    for body in ({"price_paise": -100}, {"price_paise": 0}, {"low_stock_milli": -1}, {"price_paise": "abc"}):
        assert c.patch(f"{PFX}/products/{p}", json=body).status_code == 422, body
    assert c.patch(f"{PFX}/products/987654321", json={"price_paise": 100}).status_code == 404
    assert c.patch(f"{PFX}/products/{kirana_pid}", json={"price_paise": 100}).status_code == 404
    assert c.patch(f"/api/sunday/b/kirana/products/{kirana_pid}", json={"price_paise": 100}).status_code == 404  # not a member
    kp = sql("select price_paise from sd.products where id = %s", kirana_pid)[0][0]
    assert kp != 100
    r = c.patch(f"{PFX}/products/{p}", json={"price_paise": 4100, "reason": "supplier rate"})
    assert r.status_code == 200 and r.json()["price_paise"] == 4100
    h = c.get(f"{PFX}/products/{p}/history").json()["items"][0]
    assert (h["old_price_paise"], h["new_price_paise"], h["reason"]) == (4000, 4100, "supplier rate")
    assert c.patch(f"{PFX}/products/{p}", json={"price_paise": 4000}).status_code == 200


def test_orders_lines_and_stock_ledger_reconcile(app, probe):
    c = login(app, EMAIL)
    a, b = probe["pids"]["TZ-A"], probe["pids"]["TZ-B"]
    s0 = {p: sql("select stock_milli from sd.products where id = %s", p)[0][0] for p in (a, b)}
    mark = sql("select coalesce(max(id), 0) from sd.inventory_movements")[0][0]
    o = c.post(f"{PFX}/orders", json={"items": [{"product_id": a, "qty_milli": 1250}, {"product_id": b, "qty_milli": 333},
                                                {"product_id": a, "qty_milli": 750}], "idempotency_key": k()})
    assert o.status_code == 200, o.text
    o = o.json()
    # 2 kg atta at ₹40 = 8000; 0.333 kg besan at ₹90 = 2997
    assert {i["product_id"]: (i["qty_milli"], i["line_paise"]) for i in o["items"]} == {a: (2000, 8000), b: (333, 2997)}
    assert o["total_paise"] == 10997
    for od in c.get(f"{PFX}/orders").json()["items"]:
        assert od["total_paise"] == sum(i["line_paise"] for i in od["items"]), od
    moves = [m for m in c.get(f"{PFX}/inventory/movements").json()["items"] if m["id"] > mark]
    assert sorted((m["product_id"], m["delta_milli"]) for m in moves) == sorted([(a, -2000), (b, -333)])
    for p in (a, b):
        assert sql("select stock_milli from sd.products where id = %s", p)[0][0] - s0[p] == sum(m["delta_milli"] for m in moves if m["product_id"] == p)
    # insufficient stock: nothing at all is written
    big = c.post(f"{PFX}/orders", json={"items": [{"product_id": a, "qty_milli": 1000}, {"product_id": probe["pids"]["TZ-C"], "qty_milli": 999_000}],
                                       "idempotency_key": k()})
    assert big.status_code == 409 and big.json()["error"]["code"] == "insufficient_stock"
    assert sql("select coalesce(max(id), 0) from sd.inventory_movements")[0][0] == max([mark] + [m["id"] for m in moves])


# ───────────── pending decisions ─────────────

def _decision(probe, product="TZ-A", qty=1000, price=4000, total=None, status="pending", age_hours=0):
    p = probe["pids"][product]
    return sql("""insert into sd.decisions(business_id, kind, status, version, product_id, qty_milli, unit_price_paise, total_paise,
                  confidence, uncertainty, question, evidence, created_at)
                  values (%s, 'record_sale', %s, 1, %s, %s, %s, %s, 0.9, '{}', 'q?',
                          '[{"type": "utterance", "text": "one kg atta for 40", "speaker": "customer"}]', now() - make_interval(hours => %s))
                  returning id""", BIZ, status, p, qty, price, total if total is not None else (price * qty + 500) // 1000, age_hours)[0][0]


def _effects():
    return sql("""select (select count(*) from sd.orders where business_id = %s), (select count(*) from sd.inventory_movements where business_id = %s),
                         (select coalesce(sum(stock_milli), 0) from sd.products where business_id = %s)""", BIZ, BIZ, BIZ)[0]


def _act(c, did, action, version=1, key=None):
    body = {"idempotency_key": key or k()}
    if action in ("confirm", "edit"):
        body["expected_version"] = version
    if action == "edit":
        body["qty_milli"] = 2000
    if action == "clarify":
        body["note"] = "which brand?"
    return c.post(f"{PFX}/decisions/{did}/{action}", json=body)


def test_terminal_decisions_refuse_every_action_without_side_effects(app, probe):
    c = login(app, EMAIL)
    confirmed = _decision(probe)
    assert _act(c, confirmed, "confirm").status_code == 200
    rejected = _decision(probe)
    assert _act(c, rejected, "reject").status_code == 200
    stale = _decision(probe, product="TZ-C", qty=50_000, price=7000)  # more than the 2 kg in stock
    before = _effects()
    r = _act(c, stale, "confirm")
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale" and "not enough stock" in r.json()["error"]["message"]
    assert _effects() == before
    expired = _decision(probe, age_hours=49)
    r = _act(c, expired, "confirm")
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert _effects() == before
    d = c.get(f"{PFX}/decisions/{expired}").json()
    assert d["status"] == "stale" and "48 hours" in d["stale_reason"]
    for did, code in ((confirmed, "already_applied"), (rejected, "not_open"), (stale, "not_open"), (expired, "not_open")):
        for action in ("confirm", "reject", "defer", "clarify", "edit"):
            r = _act(c, did, action)
            assert r.status_code == 409 and r.json()["error"]["code"] == code, (did, action, r.text)
    assert _effects() == before
    assert sql("select count(*) from sd.orders where decision_id = %s", confirmed)[0][0] == 1
    assert sql("select count(*) from sd.orders where decision_id = any(%s)", [rejected, stale, expired])[0][0] == 0


def test_open_states_flow_and_edits_recalculate_money_exactly(app, probe):
    c = login(app, EMAIL)
    a = probe["pids"]["TZ-A"]
    did = _decision(probe)
    assert _act(c, did, "defer").json()["decision"]["status"] == "deferred"
    r = _act(c, did, "clarify").json()["decision"]
    assert r["status"] == "needs_clarification" and r["note"] == "which brand?"
    # evidence survives every step
    assert r["evidence"][0]["text"] == "one kg atta for 40"
    # edit: 1.5 kg at ₹33.33 = 4999.5 paise → 5000 (half up); version bumps; an approval of version 1 is now refused
    e = c.post(f"{PFX}/decisions/{did}/edit", json={"idempotency_key": k(), "expected_version": 1, "qty_milli": 1500,
                                                    "unit_price_paise": 3333}).json()["decision"]
    assert (e["version"], e["status"], e["proposal"]["total_paise"]) == (2, "pending", 5000)
    r = _act(c, did, "confirm", version=1)
    assert r.status_code == 409 and r.json()["error"]["code"] == "version_mismatch"
    r = c.post(f"{PFX}/decisions/{did}/confirm", json={"idempotency_key": k(), "expected_version": 2, "expected_total_paise": 4999})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_mismatch"
    s0 = sql("select stock_milli from sd.products where id = %s", a)[0][0]
    r = _act(c, did, "confirm", version=2).json()
    assert r["order"]["total_paise"] == 5000 and r["order"]["items"] == [
        {"product_id": a, "name": "Probe atta", "qty_milli": 1500, "unit": "kg", "unit_price_paise": 3333, "line_paise": 5000}]
    assert sql("select stock_milli from sd.products where id = %s", a)[0][0] == s0 - 1500
    assert sql("select delta_milli, reason from sd.inventory_movements where ref = %s", f"order:{r['order']['id']}") == [(-1500, "counter_sale")]
    assert r["decision"]["evidence"][0]["text"] == "one kg atta for 40"


def test_two_connections_racing_confirm_execute_exactly_once(app, probe):
    from secondseat.db import get_engine
    from secondseat.errors import ApiError
    from secondseat.sunday import core
    from secondseat.sunday import decisions as D
    a = probe["pids"]["TZ-A"]
    for _ in range(3):
        did = _decision(probe, qty=2000)
        s0 = sql("select stock_milli from sd.products where id = %s", a)[0][0]
        out, barrier = [], threading.Barrier(2)

        def go():
            with get_engine().connect() as conn:
                m = core.member(conn, {"id": probe["uid"]}, BIZ)
                conn.commit()
                barrier.wait()
                try:
                    out.append(("ok", D.confirm(conn, m, did, k(), 1)["order"]["id"]))
                except ApiError as e:
                    out.append((e.detail["code"], None))
        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        assert sorted(x[0] for x in out) == ["already_applied", "ok"], out
        oid = next(x[1] for x in out if x[0] == "ok")
        assert sql("select count(*) from sd.orders where decision_id = %s", did)[0][0] == 1
        assert sql("select count(*) from sd.inventory_movements where ref = %s", f"order:{oid}")[0][0] == 1
        assert sql("select stock_milli from sd.products where id = %s", a)[0][0] == s0 - 2000
        assert sql("select count(*) from sd.decision_events where decision_id = %s and action = 'confirmed'", did)[0][0] == 1


def test_the_approval_question_states_exact_amounts():
    from secondseat.sunday.decisions import question_for
    assert question_for("Potatoes", "kg", 1000, 5500, 5500) == "Should I record this sale: 1 kg of Potatoes at ₹55/kg = ₹55?"
    q = question_for("Ghee", "kg", 1_234_567, 123_456, 1_524_119)
    assert "1234.567 kg" in q and "₹1234.56/kg" in q and "₹15241.19" in q, q
    q = question_for("Gold", "piece", 1_000_000, 10_000_000, 1_000_000_000)
    assert "e+" not in q and "1000 piece" in q and "₹100000/piece" in q and "₹10000000?" in q, q
    assert question_for("Salt", "kg", 250, 2005, 501).endswith("0.25 kg of Salt at ₹20.05/kg = ₹5.01?")
