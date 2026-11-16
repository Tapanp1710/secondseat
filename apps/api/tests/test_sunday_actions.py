"""Autonomous Action Engine (secondseat/sunday/actions.py, routes in routers/sunday_ops.py): proposals execute only after an
owner's approval bound to the exact version and payload hash shown; approval is idempotent and race-safe; purchase orders
are drafts that never touch stock; inventory adjustments go through the ledger and never below zero; execution is
verified and recorded in an append-only history; everything is scoped to the caller's business."""
import threading
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import actions as _A  # noqa: E402
from conftest import scoped  # noqa: E402

A = scoped(_A)  # direct engine calls are scoped to their business like a request or job (0029)

KB, WB = "/api/sunday/b/kirana", "/api/sunday/b/wovenwhale"


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


@pytest.fixture(scope="module")
def K(app):
    return login(app, RAVI)


@pytest.fixture(scope="module")
def W(app):
    return login(app, ANANYA)


def pid(c, name, base=KB):
    return next(p for p in c.get(f"{base}/products").json()["items"] if p["name"] == name)["id"]


def stock(p):
    return owner("select stock_milli from sd.products where id = %s", p)[0][0]


def request(c, base=KB, **body):
    r = c.post(f"{base}/operations", json={"idempotency_key": k(), **body})
    assert r.status_code == 200, r.text
    return r.json()["action"]


def approve(c, a, base=KB, key=None, **over):
    body = {"expected_version": a["version"], "idempotency_key": key or k(), "expected_payload_hash": a["payload_hash"], **over}
    return c.post(f"{base}/operations/{a['id']}/approve", json=body)


def events(aid):
    return [r[0] for r in owner("select event from sd.action_events where action_id = %s order by id", aid)]


# ───────────── purchase-order drafts ─────────────

def test_po_draft_lifecycle_never_changes_stock_and_is_never_sent(K):
    p1, p2 = pid(K, "Potatoes"), pid(K, "Onions")
    sup = owner("select id from sd.suppliers where business_id = 'kirana' order by id limit 1")[0][0]
    s0 = {p: stock(p) for p in (p1, p2)}
    mv0 = owner("select count(*) from sd.inventory_movements where business_id = 'kirana'")[0][0]
    a = request(K, kind="purchase_order_draft", supplier_id=sup, lines=[{"product_id": p1, "qty_milli": 5000}, {"product_id": p2, "qty_milli": 2500}])
    assert a["status"] == "proposed" and a["version"] == 1 and len(a["payload_hash"]) == 64
    assert a["payload"]["draft_only"] is True and a["payload"]["est_total_paise"] == 5 * 4000 + 2.5 * 4500
    assert a["events"][0]["event"] == "proposed"
    r = approve(K, a)
    assert r.status_code == 200, r.text
    done = r.json()["action"]
    assert done["status"] == "executed" and done["verified"] is True
    assert done["result"]["sent"] is False and "DRAFT" in done["result"]["label"]
    assert events(a["id"]) == ["proposed", "approved", "executing", "executed", "verified"]
    assert {p: stock(p) for p in (p1, p2)} == s0, "a purchase-order draft never changes stock"
    assert owner("select count(*) from sd.inventory_movements where business_id = 'kirana'")[0][0] == mv0
    pos = K.get(f"{KB}/purchase-orders").json()["items"]
    po = next(x for x in pos if x["action_id"] == a["id"])
    assert po["status"] == "draft" and po["sent"] is False and po["supplier_id"] == sup
    assert [(ln["product_id"], ln["qty_milli"]) for ln in po["lines"]] == sorted([(p1, 5000), (p2, 2500)])
    # the stored draft is immutable
    with pytest.raises(psycopg.Error):
        owner("update sd.purchase_orders set status = 'draft' where id = %s", po["id"])


def test_po_with_another_business_product_or_supplier_is_refused(K, W):
    wp = pid(W, "Canvas tote", WB)
    wsup = owner("select id from sd.suppliers where business_id = 'wovenwhale' limit 1")[0][0]
    n0 = owner("select count(*) from sd.actions")[0][0]
    for body in ({"lines": [{"product_id": wp, "qty_milli": 1000}]},
                 {"lines": [{"product_id": pid(K, "Potatoes"), "qty_milli": 1000}], "supplier_id": wsup}):
        r = K.post(f"{KB}/operations", json={"kind": "purchase_order_draft", "idempotency_key": k(), **body})
        assert r.status_code == 404, r.text
        assert "Canvas" not in r.text
    assert owner("select count(*) from sd.actions")[0][0] == n0


def test_request_replay_returns_the_same_proposal_and_a_reused_key_is_refused(K):
    key = k()
    body = {"kind": "daily_report", "idempotency_key": key}
    a = K.post(f"{KB}/operations", json=body).json()
    b = K.post(f"{KB}/operations", json=body).json()
    assert a["action"]["id"] == b["action"]["id"] and b["replayed"] is True
    r = K.post(f"{KB}/operations", json={"kind": "reminder", "text": "x", "idempotency_key": key})
    assert r.status_code == 409 and r.json()["error"]["code"] == "key_reused"


# ───────────── approval binding ─────────────

def test_version_and_payload_hash_mismatch_are_409_without_side_effects(K):
    a = request(K, kind="purchase_order_draft", lines=[{"product_id": pid(K, "Garlic"), "qty_milli": 1000}])
    pos = owner("select count(*) from sd.purchase_orders")[0][0]
    r = approve(K, a, expected_payload_hash="0" * 64)
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_mismatch"
    r = approve(K, a, expected_version=2)
    assert r.status_code == 409 and r.json()["error"]["code"] == "version_mismatch"
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "proposed"
    assert owner("select count(*) from sd.purchase_orders")[0][0] == pos
    assert events(a["id"]) == ["proposed"]
    K.post(f"{KB}/operations/{a['id']}/cancel", json={"idempotency_key": k()})


def test_detector_refresh_bumps_version_so_an_old_approval_cannot_apply(K):
    p = pid(K, "Ginger")
    key = f"test-refresh:{k()}"
    seen = []
    with get_engine().connect() as c:
        for q in (1000, 1000, 3000):  # same terms twice (no new version), then new terms
            payload, t, r, ev, _ = A.normalise(c, "kirana", "purchase_order_draft", {"lines": [{"product_id": p, "qty_milli": q}]})
            res = A.propose(c, "kirana", "purchase_order_draft", t, r, ev, payload, detector="test", dedupe_key=key)
            c.commit()
            seen.append(owner("select version, payload_hash from sd.actions where id = %s", res["id"])[0])
    assert seen[0] == seen[1] and seen[2][0] == 2 and seen[2][1] != seen[0][1]
    assert owner("select count(*) from sd.actions where dedupe_key = %s", key)[0][0] == 1
    cur = K.get(f"{KB}/operations/{res['id']}").json()
    assert cur["payload"]["lines"][0]["qty_milli"] == 3000 and "updated" in [e["event"] for e in cur["events"]]
    r = approve(K, {**cur, "version": 1, "payload_hash": seen[0][1]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "version_mismatch"
    r = approve(K, {**cur, "version": 2, "payload_hash": seen[0][1]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terms_mismatch"
    assert approve(K, cur).json()["action"]["status"] == "executed"


def test_approve_twice_with_the_same_key_executes_once(K):
    a = request(K, kind="daily_report")
    key = k()
    r1, r2 = approve(K, a, key=key), approve(K, a, key=key)
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert r2.json()["replayed"] is True and r2.json()["action"]["status"] == "executed"
    assert owner("select count(*) from sd.reports where action_id = %s", a["id"])[0][0] == 1
    assert events(a["id"]).count("approved") == 1 and events(a["id"]).count("executed") == 1
    r3 = approve(K, a)  # a different key after execution
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "not_open"
    # the key cannot be reused for another action
    b = request(K, kind="daily_report")
    r4 = approve(K, b, key=key)
    assert r4.status_code == 409 and r4.json()["error"]["code"] == "key_reused"


def test_concurrent_approvals_execute_exactly_once(app):
    clients = [login(app, RAVI) for _ in range(6)]
    p = pid(clients[0], "Bananas")
    s0 = stock(p)
    a = request(clients[0], kind="inventory_adjustment", product_id=p, delta_milli=1000, reason="found a crate in the back")
    shared = k()
    keys = [shared, shared, shared, k(), k(), k()]
    out = [None] * 6
    barrier = threading.Barrier(6)

    def go(i):
        barrier.wait()
        out[i] = approve(clients[i], a, key=keys[i])
    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    codes = sorted(r.status_code for r in out)
    assert codes.count(200) >= 1 and all(c in (200, 409) for c in codes), [(r.status_code, r.text) for r in out]
    for r in out:
        if r.status_code == 409:
            assert r.json()["error"]["code"] in ("not_open", "conflict")
    assert owner("select count(*) from sd.inventory_movements where ref = %s", f"action:{a['id']}")[0][0] == 1
    assert stock(p) == s0 + 1000
    ev = events(a["id"])
    assert ev.count("approved") == 1 and ev.count("executed") == 1


# ───────────── inventory adjustments ─────────────

def test_inventory_adjustment_goes_through_the_ledger_and_cannot_go_negative(K):
    p = pid(K, "Tomatoes")
    owner("update sd.products set stock_milli = 5000 where id = %s", p)
    bad = request(K, kind="inventory_adjustment", product_id=p, delta_milli=-6000, reason="spoiled in the heat")
    r = approve(K, bad)
    assert r.status_code == 200
    f = r.json()["action"]
    assert f["status"] == "failed" and f["verified"] is False and "below zero" in f["error"]
    assert stock(p) == 5000
    assert not owner("select 1 from sd.inventory_movements where ref = %s", f"action:{bad['id']}")
    assert events(bad["id"])[-1] == "failed"
    ok = request(K, kind="inventory_adjustment", product_id=p, delta_milli=-2000, reason="spoiled in the heat")
    r = approve(K, ok).json()["action"]
    assert r["status"] == "executed" and r["verified"] is True
    assert r["result"]["stock_before_milli"] == 5000 and r["result"]["stock_after_milli"] == 3000
    mv = owner("select delta_milli, reason, actor::text from sd.inventory_movements where ref = %s", f"action:{ok['id']}")
    assert mv == [(-2000, "adjustment", owner("select id::text from ss.app_users where email = %s", RAVI)[0][0])]
    assert stock(p) == 3000
    # running it again (a retried job) changes nothing
    with get_engine().connect() as c:
        assert A.run(c, "kirana", ok["id"])["ran"] is False
    assert stock(p) == 3000 and owner("select count(*) from sd.inventory_movements where ref = %s", f"action:{ok['id']}")[0][0] == 1
    owner("update sd.products set stock_milli = 200000 where id = %s", p)


def test_inventory_adjustment_needs_a_reason_and_a_nonzero_change(K):
    p = pid(K, "Tomatoes")
    for body in ({"delta_milli": 1000}, {"delta_milli": 0, "reason": "count"}, {"delta_milli": 1000, "reason": "  "}):
        r = K.post(f"{KB}/operations", json={"kind": "inventory_adjustment", "product_id": p, "idempotency_key": k(), **body})
        assert r.status_code == 422, r.text


def test_rerun_of_an_interrupted_execution_is_idempotent(K):
    a = request(K, kind="purchase_order_draft", lines=[{"product_id": pid(K, "Salt"), "qty_milli": 1000}])
    owner("update sd.actions set status = 'approved', approved_at = now() where id = %s", a["id"])
    with get_engine().connect() as c:
        assert A.run(c, "kirana", a["id"])["status"] == "executed"
        owner("update sd.actions set status = 'executing' where id = %s", a["id"])  # as if the process died before recording
        assert A.run(c, "kirana", a["id"])["status"] == "executed"
    assert owner("select count(*) from sd.purchase_orders where action_id = %s", a["id"])[0][0] == 1


# ───────────── reports, reminders, rejection, expiry ─────────────

def test_daily_report_is_computed_from_sql_and_listed(K):
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    a = request(K, kind="daily_report", date=today)
    done = approve(K, a).json()["action"]
    rid = done["result"]["report_id"]
    rep = K.get(f"{KB}/reports/{rid}").json()
    exp = owner("""select count(*), coalesce(sum(total_paise), 0) from sd.orders where business_id = 'kirana' and status = 'completed'
                   and (created_at at time zone 'Asia/Kolkata')::date = %s""", today)[0]
    assert rep["data"]["orders"] == exp[0] and rep["data"]["revenue_paise"] == exp[1]
    assert rep["report_date"] == today and "SQL" in rep["data"]["basis"]
    assert any(x["id"] == rid for x in K.get(f"{KB}/reports?kind=daily").json()["items"])
    assert K.get(f"{KB}/reports/987654321").status_code == 404


def test_scheduled_daily_report_runs_under_policy_once(K):
    from secondseat.sunday import jobs as J
    d = "2026-01-02"
    owner("""update sd.actions set status = 'cancelled' where business_id = 'kirana' and source = 'schedule' and payload->>'date' = %s
             and status <> 'cancelled'""", d)  # earlier runs on this persistent test database
    with get_engine().connect() as c:
        J.set_business_context(c, "kirana")
        r1 = A.scheduled_daily_report(c, "kirana", d)
        r2 = A.scheduled_daily_report(c, "kirana", d)
    assert r1["created"] is True and r2["created"] is False and r1["action_id"] == r2["action_id"]
    ev = owner("select event, actor_label from sd.action_events where action_id = %s order by id", r1["action_id"])
    assert ("approved", "policy") in ev
    assert owner("select count(*) from sd.reports where action_id = %s", r1["action_id"])[0][0] == 1


def test_future_reminder_waits_for_its_due_time_then_notifies(K):
    due = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    a = request(K, kind="reminder", text="Call the dairy about Sunday delivery", due_at=due)
    r = approve(K, a).json()["action"]
    assert r["status"] == "approved"
    job = owner("select run_after from sd.jobs where dedupe_key = %s and status = 'queued'", f"kirana:action.execute:{a['id']}")
    assert job and job[0][0] > datetime.now(timezone.utc) + timedelta(minutes=100)
    with get_engine().connect() as c:
        assert A.run(c, "kirana", a["id"])["ran"] is False  # not due yet
    owner("update sd.actions set due_at = now() - interval '1 minute' where id = %s", a["id"])
    with get_engine().connect() as c:
        assert A.run(c, "kirana", a["id"])["status"] == "executed"
    n = owner("select kind, title from sd.notifications where action_id = %s", a["id"])
    assert n == [("reminder", "Reminder: Call the dairy about Sunday delivery")]
    owner("update sd.jobs set status = 'dead' where dedupe_key = %s and status = 'queued'", f"kirana:action.execute:{a['id']}")


def test_reject_and_cancel_are_idempotent_and_final(K):
    a = request(K, kind="daily_report")
    key = k()
    r1 = K.post(f"{KB}/operations/{a['id']}/reject", json={"idempotency_key": key, "reason": "not needed"})
    r2 = K.post(f"{KB}/operations/{a['id']}/reject", json={"idempotency_key": key})
    assert r1.json()["action"]["status"] == "rejected" and r2.json()["replayed"] is True
    assert approve(K, a).status_code == 409
    assert K.post(f"{KB}/operations/{a['id']}/cancel", json={"idempotency_key": k()}).status_code == 409
    b = request(K, kind="daily_report")
    assert K.post(f"{KB}/operations/{b['id']}/cancel", json={"idempotency_key": k()}).json()["action"]["status"] == "cancelled"
    assert any(x["id"] == a["id"] for x in K.get(f"{KB}/operations?status=rejected").json()["items"])
    assert all(x["status"] in ("proposed", "approved", "executing") for x in K.get(f"{KB}/operations").json()["items"])


def test_expired_proposals_cannot_be_approved(K):
    a = request(K, kind="daily_report")
    owner("update sd.actions set expires_at = now() - interval '1 minute' where id = %s", a["id"])
    r = approve(K, a)
    assert r.status_code == 409 and r.json()["error"]["code"] == "expired"
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "expired"
    b = request(K, kind="daily_report")
    owner("update sd.actions set expires_at = now() - interval '1 minute' where id = %s", b["id"])
    with get_engine().connect() as c:
        assert A.expire_stale(c) >= 1
        c.commit()
    assert events(b["id"])[-1] == "expired"


def test_action_history_is_append_only(K):
    a = request(K, kind="daily_report")
    with pytest.raises(psycopg.Error):
        owner("update sd.action_events set detail = '{}' where action_id = %s", a["id"])
    with pytest.raises(psycopg.Error):
        owner("delete from sd.action_events where action_id = %s", a["id"])


# ───────────── isolation ─────────────

def test_operations_of_another_business_are_404_everywhere(K, W):
    wa = request(W, base=WB, kind="daily_report")
    for method, path, body in (("GET", f"{KB}/operations/{wa['id']}", None),
                               ("POST", f"{KB}/operations/{wa['id']}/approve", {"expected_version": 1, "idempotency_key": k(), "expected_payload_hash": wa["payload_hash"]}),
                               ("POST", f"{KB}/operations/{wa['id']}/reject", {"idempotency_key": k()}),
                               ("POST", f"{KB}/operations/{wa['id']}/cancel", {"idempotency_key": k()}),
                               ("GET", f"{WB}/operations/{wa['id']}", None),
                               ("GET", f"{WB}/operations", None), ("GET", f"{WB}/reports", None), ("GET", f"{WB}/purchase-orders", None),
                               ("POST", f"{WB}/operations", {"kind": "daily_report", "idempotency_key": k()})):
        r = K.request(method, path, json=body)
        assert r.status_code == 404, (path, r.status_code, r.text)
    assert owner("select status from sd.actions where id = %s", wa["id"])[0][0] == "proposed"
    assert all(x["id"] != wa["id"] for x in K.get(f"{KB}/operations?status=all").json()["items"])
    W.post(f"{WB}/operations/{wa['id']}/cancel", json={"idempotency_key": k()})


def test_the_same_approval_key_in_two_businesses_does_not_collide(K, W):
    key = k()
    ka, wa = request(K, kind="daily_report"), request(W, base=WB, kind="daily_report")
    assert approve(K, ka, key=key).json()["action"]["status"] == "executed"
    r = approve(W, wa, base=WB, key=key)
    assert r.status_code == 200 and r.json()["replayed"] is False and r.json()["action"]["id"] == wa["id"]
