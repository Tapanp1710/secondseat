"""Integrity of the pending-decision → stock/revenue path (adversarial): approvals bind to the displayed terms, every retry or
concurrent approval executes once, confirm racing reject/edit/defer/re-analysis ends consistent, stale decisions never execute
and say why, the stock ledger always explains the stock, and every action leaves exactly one audited event.
Real database, real HTTP (TestClient), same seed and helpers as test_sunday_api.py."""
import threading
import time

import psycopg
import pytest

from test_sunday_api import (ANANYA, FOUNDER, OWNER_URL, RAVI, _enough_stock, counter, k, login, open_decisions,  # noqa: F401
                             pid, seeded, stock)

URL = "/api/sunday/b/kirana/decisions"


def _sql(q, args=(), fetch="all"):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, args)
        if fetch is None:
            return None
        return cur.fetchall() if fetch == "all" else cur.fetchone()


def _uid(email):
    return str(_sql("select id from ss.app_users where email = %s", (email,), "one")[0])


def _ledger_mark():
    return _sql("select coalesce(max(id), 0) from sd.inventory_movements", fetch="one")[0]


def _assert_ledger_explains(stock_before: dict, mark: int):
    """For every product touched since `mark`: stock change == sum of the new ledger rows; stock never negative."""
    for p, s0 in stock_before.items():
        moved = _sql("select coalesce(sum(delta_milli), 0) from sd.inventory_movements where product_id = %s and id > %s", (p, mark), "one")[0]
        assert stock(p) - s0 == moved, (p, stock(p), s0, moved)
    assert _sql("select count(*) from sd.products where stock_milli < 0", fetch="one")[0] == 0


def _assert_orders_balanced():
    bad = _sql("""select o.id from sd.orders o left join sd.order_items i on i.order_id = o.id
                  group by o.id, o.total_paise having o.total_paise <> coalesce(sum(i.line_paise), 0)""")
    assert bad == []
    # every counter sale has exactly its stock movement(s), and they match its lines
    bad = _sql("""select o.id from sd.orders o
                  where o.channel = 'counter' and (select coalesce(sum(qty_milli), 0) from sd.order_items i where i.order_id = o.id)
                        <> -(select coalesce(sum(delta_milli), 0) from sd.inventory_movements v where v.ref = 'order:' || o.id)""")
    assert bad == []
    # a confirmed decision and its order point at each other, one to one
    bad = _sql("""select d.id from sd.decisions d left join sd.orders o on o.id = d.applied_order_id
                  where d.status = 'confirmed' and (o.id is null or o.decision_id <> d.id)""")
    assert bad == []


def _counts(did):
    oids = [r[0] for r in _sql("select id from sd.orders where decision_id = %s", (did,))]
    moves = _sql("select count(*) from sd.inventory_movements where ref = any(%s)", ([f"order:{o}" for o in oids],), "one")[0]
    conf = _sql("select count(*) from sd.decision_events where decision_id = %s and action = 'confirmed'", (did,), "one")[0]
    return len(oids), moves, conf


def _decision(c, cid=None, lines=None):
    cid, _ = counter(c, lines or [("customer", "one kg potatoes for 50"), ("shopkeeper", "okay 50")])
    return cid, open_decisions(c, cid)[0]


def _confirm(c, d, key=None, **extra):
    return c.post(f"{URL}/{d['id']}/confirm", json={"idempotency_key": key or k(), "expected_version": d["version"], **extra})


def _member_conn(email, biz="kirana"):
    from secondseat.db import get_engine
    from secondseat.sunday import core
    conn = get_engine().connect()
    return conn, core.member(conn, {"id": _uid(email)}, biz)


def _wait_for_lock_waiters(n, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        w = _sql("""select count(*) from pg_stat_activity where datname = current_database() and usename = 'ss_api'
                    and wait_event_type = 'Lock'""", fetch="one")[0]
        if w >= n:
            return
        time.sleep(0.05)
    raise AssertionError(f"expected {n} requests waiting on a lock")


# ───────────── 1. an approval binds to the displayed transaction ─────────────

@seeded
def test_1_confirm_binds_to_the_displayed_version_and_terms(app):
    from secondseat.errors import ApiError
    from secondseat.sunday import decisions as D
    c = login(app, RAVI)
    _, d = _decision(c)
    s0 = stock(d["proposal"]["product_id"])
    conn, m = _member_conn(RAVI)
    try:
        for bad in ({"expected_total_paise": d["proposal"]["total_paise"] + 1}, {"expected_qty_milli": d["proposal"]["qty_milli"] * 2},
                    {"expected_unit_price_paise": 1}, {"expected_product_id": d["proposal"]["product_id"] + 1}):
            with pytest.raises(ApiError) as e:
                D.confirm(conn, m, d["id"], k(), d["version"], **bad)
            assert e.value.status_code == 409 and e.value.detail["code"] == "terms_mismatch", bad
        assert stock(d["proposal"]["product_id"]) == s0 and _counts(d["id"]) == (0, 0, 0)
        assert _sql("select status from sd.decisions where id = %s", (d["id"],), "one")[0] == "pending"  # a refusal changes nothing
        out = D.confirm(conn, m, d["id"], k(), d["version"], expected_total_paise=d["proposal"]["total_paise"],
                        expected_qty_milli=d["proposal"]["qty_milli"], expected_unit_price_paise=d["proposal"]["unit_price_paise"],
                        expected_product_id=d["proposal"]["product_id"])
        assert out["order"]["total_paise"] == d["proposal"]["total_paise"]
    finally:
        conn.close()
    # existing clients (no expected_* fields) keep working over HTTP; a stale version never applies
    _, d2 = _decision(c)
    assert _confirm(c, {**d2, "version": d2["version"] + 1}).json()["error"]["code"] == "version_mismatch"
    assert _confirm(c, d2, expected_total_paise=d2["proposal"]["total_paise"]).status_code == 200


# ───────────── 2. retries and concurrency: exactly one sale ─────────────

@seeded
def test_2_duplicates_retries_and_concurrent_approvals_execute_exactly_once(app):
    c = login(app, RAVI)
    _, d = _decision(c)
    p = d["proposal"]["product_id"]
    s0, mark = stock(p), _ledger_mark()
    key = k()
    a, b = _confirm(c, d, key), _confirm(c, d, key)  # retry after a lost response
    assert a.status_code == b.status_code == 200 and b.json()["replayed"] is True and a.json()["order"]["id"] == b.json()["order"]["id"]
    assert _confirm(c, d).json()["error"]["code"] == "already_applied"  # a retry with a new key
    assert _confirm(login(app, FOUNDER), d).status_code == 409  # another member approving too
    assert _counts(d["id"]) == (1, 1, 1) and stock(p) == s0 - d["proposal"]["qty_milli"]

    # N concurrent approvals of a fresh decision: half retry one key, half use their own
    _, d2 = _decision(c)
    s1 = stock(p)
    shared, n = k(), 6
    results, barrier = [], threading.Barrier(n)

    def go(i):
        cc = login(app, RAVI)
        my_key = shared if i % 2 == 0 else k()
        barrier.wait()
        r = _confirm(cc, d2, my_key)
        results.append((my_key, r.status_code, r.json()))
    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert len(results) == n
    ok = [x for x in results if x[1] == 200]
    originals = [x for x in ok if not x[2]["replayed"]]
    assert len(originals) == 1 and len({x[2]["order"]["id"] for x in ok}) == 1
    winner = originals[0][0]
    for key_, code, body in results:  # same key as the winner → its outcome; any other key → 409, never a second sale
        assert (code == 200) == (key_ == winner), (key_ == winner, code, body)
    assert _counts(d2["id"]) == (1, 1, 1) and stock(p) == s1 - d2["proposal"]["qty_milli"]
    _assert_ledger_explains({p: s0}, mark)
    _assert_orders_balanced()


# ───────────── 3. confirm racing reject / edit / defer / re-analysis ─────────────

@seeded
def test_3a_confirm_racing_reject_ends_with_exactly_one_outcome(app):
    for _ in range(3):
        c = login(app, RAVI)
        _, d = _decision(c)
        p = d["proposal"]["product_id"]
        s0, out, barrier = stock(p), {}, threading.Barrier(2)

        def conf():
            cc = login(app, RAVI)
            barrier.wait()
            out["confirm"] = _confirm(cc, d).status_code

        def rej():
            cc = login(app, RAVI)
            barrier.wait()
            out["reject"] = cc.post(f"{URL}/{d['id']}/reject", json={"idempotency_key": k(), "reason": "customer left"}).status_code
        ts = [threading.Thread(target=conf), threading.Thread(target=rej)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        status = c.get(f"{URL}/{d['id']}").json()["status"]
        assert sorted(out.values()) == [200, 409]
        if status == "rejected":  # never a stock change after a reject
            assert out["reject"] == 200 and stock(p) == s0 and _counts(d["id"]) == (0, 0, 0)
        else:
            assert status == "confirmed" and out["confirm"] == 200 and _counts(d["id"]) == (1, 1, 1)


@seeded
def test_3b_confirm_racing_edit_never_sells_terms_nobody_saw(app):
    c = login(app, RAVI)
    _, d = _decision(c)
    p = d["proposal"]["product_id"]
    out, barrier = {}, threading.Barrier(2)

    def conf():
        cc = login(app, RAVI)
        barrier.wait()
        out["confirm"] = _confirm(cc, d)

    def ed():
        cc = login(app, RAVI)
        barrier.wait()
        out["edit"] = cc.post(f"{URL}/{d['id']}/edit", json={"idempotency_key": k(), "expected_version": d["version"], "qty_milli": 3000})
    ts = [threading.Thread(target=conf), threading.Thread(target=ed)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert sorted([out["confirm"].status_code, out["edit"].status_code]) == [200, 409]
    if out["confirm"].status_code == 200:  # the displayed terms were sold; the edit was refused
        assert out["confirm"].json()["order"]["items"][0]["qty_milli"] == d["proposal"]["qty_milli"]
    else:  # the edit won: nothing sold, the new version waits for its own confirmation
        assert out["confirm"].json()["error"]["code"] == "version_mismatch" and _counts(d["id"]) == (0, 0, 0)
        e = c.get(f"{URL}/{d['id']}").json()
        assert e["status"] == "pending" and e["version"] == d["version"] + 1 and e["proposal"]["qty_milli"] == 3000
    assert stock(p) >= 0


@seeded
def test_3c_confirm_racing_conversation_reanalysis_neither_deadlocks_nor_reopens_a_recorded_sale(app):
    """Deterministic interleaving: the confirm is queued first, the re-analysis (new speech in the same conversation) second.
    Before the fix the confirm took decision → negotiation locks while the re-analysis took negotiation → decision: deadlock
    (one request 500), or a fresh open decision for a sale that had just been recorded."""
    c = login(app, RAVI)
    cid, d = _decision(c, lines=[("customer", "one kg potatoes for 50"), ("shopkeeper", "okay 50")])
    out = {}
    with psycopg.connect(OWNER_URL) as gate:  # hold the decision row so both requests queue up behind it
        gate.execute("select 1 from sd.decisions where id = %s for update", (d["id"],))
        t1 = threading.Thread(target=lambda: out.__setitem__("confirm", _confirm(login(app, RAVI), d)))
        t1.start()
        _wait_for_lock_waiters(1)
        t2 = threading.Thread(target=lambda: out.__setitem__("speech", login(app, RAVI).post(
            f"/api/sunday/b/kirana/conversations/{cid}/utterances",
            json={"text": "actually make it 2 kg", "speaker_role": "customer", "client_key": k()})))
        t2.start()
        _wait_for_lock_waiters(2)
        gate.rollback()
    t1.join(30)
    t2.join(30)
    assert out["confirm"].status_code == 200, out["confirm"].text
    assert out["speech"].status_code == 200, out["speech"].text
    assert open_decisions(c, cid) == []  # the recorded sale did not grow a second open decision
    conv = c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()
    assert conv["transactions"][0]["state"] == "COMPLETED" and _counts(d["id"]) == (1, 1, 1)
    assert out["confirm"].json()["order"]["items"][0]["qty_milli"] == d["proposal"]["qty_milli"]  # the terms that were shown


@seeded
def test_3d_new_terms_from_the_conversation_invalidate_an_old_approval(app):
    c = login(app, RAVI)
    cid, d = _decision(c, lines=[("customer", "one kg potatoes"), ("shopkeeper", "40 per kg"), ("customer", "okay")])
    s0 = stock(d["proposal"]["product_id"])
    c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json={"text": "make it 2 kg", "speaker_role": "customer", "client_key": k()})
    now = open_decisions(c, cid)
    assert len(now) == 1 and now[0]["id"] == d["id"]
    if now[0]["proposal"] != d["proposal"]:  # the conversation changed the terms → a new version; the old approval cannot apply
        assert now[0]["version"] == d["version"] + 1
        r = _confirm(c, d)
        assert r.json()["error"]["code"] == "version_mismatch" and stock(d["proposal"]["product_id"]) == s0
        hist = [e["action"] for e in c.get(f"{URL}/{d['id']}").json()["history"]]
        assert "updated_by_conversation" in hist


@seeded
def test_3e_defer_and_clarify_racing_confirm_are_consistent(app):
    c = login(app, RAVI)
    for action, body in (("defer", {}), ("clarify", {"note": "check the price"})):
        _, d = _decision(c)
        out, barrier = {}, threading.Barrier(2)

        def conf():
            cc = login(app, RAVI)
            barrier.wait()
            out["confirm"] = _confirm(cc, d).status_code

        def other():
            cc = login(app, RAVI)
            barrier.wait()
            out["other"] = cc.post(f"{URL}/{d['id']}/{action}", json={"idempotency_key": k(), **body}).status_code
        ts = [threading.Thread(target=conf), threading.Thread(target=other)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        # defer/clarify do not change the terms, so the confirm is valid either way; a defer after the sale is refused
        assert out["confirm"] == 200 and out["other"] in (200, 409)
        assert c.get(f"{URL}/{d['id']}").json()["status"] == "confirmed" and _counts(d["id"]) == (1, 1, 1)


# ───────────── 4. stale decisions never execute and say why ─────────────

@seeded
def test_4a_a_deferred_decision_older_than_48h_is_stale_not_sold_and_cannot_be_revived_by_an_edit(app):
    c = login(app, RAVI)
    _, d = _decision(c)
    _, d2 = _decision(c)
    p = d["proposal"]["product_id"]
    assert c.post(f"{URL}/{d['id']}/defer", json={"idempotency_key": k()}).status_code == 200
    _sql("update sd.decisions set created_at = now() - interval '49 hours' where id = any(%s)", ([d["id"], d2["id"]],), None)
    listed = {x["id"]: x for x in c.get(URL).json()["items"]}
    assert listed[d["id"]]["stale_reason"] == "older than 48 hours"  # visible before anyone tries
    s0, key = stock(p), k()
    r = _confirm(c, d, key)
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale" and stock(p) == s0
    again = _confirm(c, d, key)  # the same request retried: the same refusal, not a different error
    assert again.status_code == 409 and again.json()["error"]["code"] == "stale"
    got = c.get(f"{URL}/{d['id']}").json()
    assert got["status"] == "stale" and "48 hours" in got["stale_reason"] and got["history"][-1]["action"] == "stale"
    r = c.post(f"{URL}/{d2['id']}/edit", json={"idempotency_key": k(), "expected_version": d2["version"], "qty_milli": 500})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert c.get(f"{URL}/{d2['id']}").json()["status"] == "stale" and _confirm(c, d2).status_code == 409
    assert _counts(d["id"]) == (0, 0, 0) and _counts(d2["id"]) == (0, 0, 0)


@seeded
def test_4b_an_inactive_product_or_a_changed_list_price_makes_the_decision_stale(app):
    c = login(app, RAVI)
    _, d = _decision(c, lines=[("customer", "one kg onions for 45"), ("shopkeeper", "okay 45")])
    _, d2 = _decision(c, lines=[("customer", "one kg onions for 44"), ("shopkeeper", "okay 44")])
    p = d["proposal"]["product_id"]
    price0, s0 = c.get(f"/api/sunday/b/kirana/products/{p}").json()["price_paise"], stock(p)
    try:
        assert c.patch(f"/api/sunday/b/kirana/products/{p}", json={"active": False}).status_code == 200
        r = _confirm(c, d)
        assert r.json()["error"]["code"] == "stale" and "no longer available" in c.get(f"{URL}/{d['id']}").json()["stale_reason"]
        assert c.patch(f"/api/sunday/b/kirana/products/{p}", json={"active": True, "price_paise": price0 + 500}).status_code == 200
        r = _confirm(c, d2)
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
        got = c.get(f"{URL}/{d2['id']}").json()
        assert "list price changed" in got["stale_reason"]
        assert got["history"][-1]["detail"]["list_price_was"] == price0 and got["history"][-1]["detail"]["list_price_now"] == price0 + 500
        assert stock(p) == s0 and _counts(d["id"]) == (0, 0, 0) and _counts(d2["id"]) == (0, 0, 0)
    finally:
        c.patch(f"/api/sunday/b/kirana/products/{p}", json={"active": True, "price_paise": price0})


@seeded
def test_4c_insufficient_stock_is_stale_and_nothing_moves(app):
    c = login(app, RAVI)
    _, d = _decision(c, lines=[("customer", "two kg tomatoes for 60"), ("shopkeeper", "ok 60")])
    p, mark = d["proposal"]["product_id"], _ledger_mark()
    _sql("update sd.products set stock_milli = %s where id = %s", (d["proposal"]["qty_milli"] - 1, p), None)
    s0 = stock(p)
    r = _confirm(c, d)
    assert r.json()["error"]["code"] == "stale" and stock(p) == s0
    assert c.get(f"{URL}/{d['id']}").json()["stale_reason"] == "not enough stock"
    _assert_ledger_explains({p: s0}, mark)


# ───────────── 5. inventory atomicity ─────────────

@seeded
def test_5_the_ledger_explains_every_stock_change_and_orders_balance(app):
    c = login(app, RAVI)
    rice, soap = pid(c, "Rice (Sona Masoori)"), pid(c, "Soap")
    before = {rice["id"]: stock(rice["id"]), soap["id"]: stock(soap["id"])}
    mark = _ledger_mark()
    _, d = _decision(c, lines=[("customer", "3 soap"), ("shopkeeper", "100 rupees"), ("customer", "ok deal")])  # unrounded total
    _, d2 = _decision(c, lines=[("customer", "do kilo chawal 50 ka kilo"), ("shopkeeper", "theek hai")])
    _, d3 = _decision(c, lines=[("customer", "one soap for 35"), ("shopkeeper", "ok")])
    assert _confirm(c, d).status_code == 200
    _confirm(c, d2)
    c.post(f"{URL}/{d3['id']}/reject", json={"idempotency_key": k()})
    c.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": rice["id"], "qty_milli": 1500}, {"product_id": soap["id"], "qty_milli": 1000}],
                                                "idempotency_key": k()})
    o = _sql("select total_paise from sd.orders where decision_id = %s", (d["id"],), "one")[0]
    assert o == 10000  # the agreed total exactly, line == total
    _assert_ledger_explains(before, mark)
    _assert_orders_balanced()


# ───────────── 6. audit and provenance ─────────────

@seeded
def test_6_every_action_leaves_exactly_one_attributed_keyed_event_and_provenance_links(app):
    c = login(app, RAVI)
    ravi = _uid(RAVI)
    cid, d = _decision(c)
    keys = {"deferred": k(), "clarification_requested": k(), "edited": k(), "confirmed": k()}
    for _ in range(2):  # every action twice with the same key: still one event each
        c.post(f"{URL}/{d['id']}/defer", json={"idempotency_key": keys["deferred"]})
        c.post(f"{URL}/{d['id']}/clarify", json={"idempotency_key": keys["clarification_requested"], "note": "price?"})
    e = c.post(f"{URL}/{d['id']}/edit", json={"idempotency_key": keys["edited"], "expected_version": d["version"], "unit_price_paise": 4800}).json()
    c.post(f"{URL}/{d['id']}/edit", json={"idempotency_key": keys["edited"], "expected_version": d["version"], "unit_price_paise": 4800})
    out = _confirm(c, e["decision"], keys["confirmed"]).json()
    _confirm(c, e["decision"], keys["confirmed"])
    for action, key in keys.items():
        ev = _sql("select actor::text, idempotency_key from sd.decision_events where decision_id = %s and action = %s", (d["id"], action))
        assert ev == [(ravi, key)], action
    oid = out["order"]["id"]
    assert out["decision"]["applied_order_id"] == oid and out["order"]["decision_id"] == d["id"]
    conf = _sql("select detail from sd.decision_events where decision_id = %s and action = 'confirmed'", (d["id"],), "one")[0]
    assert conf["order_id"] == oid and conf["version"] == e["decision"]["version"] and conf["total_paise"] == out["order"]["total_paise"]
    # evidence keeps the utterance ids and their words
    utt = {u["id"]: u["text"] for u in c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()["utterances"]}
    ev = out["decision"]["evidence"]
    assert ev and all(x["utterance_id"] in utt and x["text"] == utt[x["utterance_id"]][:300] for x in ev)


# ───────────── 7. "not now" ─────────────

@seeded
def test_7_deferred_leaves_inventory_untouched_and_stays_in_the_queue(app):
    c = login(app, RAVI)
    _, d = _decision(c)
    p = d["proposal"]["product_id"]
    s0, mark, pending0 = stock(p), _ledger_mark(), c.get("/api/sunday/b/kirana/summary").json()["pending_decisions"]
    r = c.post(f"{URL}/{d['id']}/defer", json={"idempotency_key": k()}).json()
    assert r["decision"]["status"] == "deferred" and r["order"] is None
    assert stock(p) == s0 and _ledger_mark() == mark
    assert any(x["id"] == d["id"] and x["status"] == "deferred" for x in c.get(URL).json()["items"])
    assert c.get("/api/sunday/b/kirana/summary").json()["pending_decisions"] == pending0
    assert _confirm(c, d).status_code == 200  # it can still be recorded later, exactly as shown


# ───────────── 8. idempotency keys are scoped ─────────────

@seeded
def test_8_idempotency_keys_cannot_be_replayed_across_businesses_actions_or_decisions(app):
    f = login(app, FOUNDER)
    _, d = _decision(f)
    _, d2 = _decision(f)
    # a wovenwhale decision (no counter there: inserted directly) for the cross-business replay
    ww = pid(login(app, ANANYA), "Linen kurta (autumn)", "wovenwhale")
    wd = _sql("""insert into sd.decisions(business_id, kind, product_id, qty_milli, unit_price_paise, total_paise, confidence, question)
                 values ('wovenwhale', 'record_sale', %s, 1000, %s, %s, 1, 'test') returning id, version""",
              (ww["id"], ww["price_paise"], ww["price_paise"]), "one")
    _sql("update sd.products set stock_milli = greatest(stock_milli, 5000) where id = %s", (ww["id"],), None)
    key = k()
    a = _confirm(f, d, key).json()
    # the same key in another business is a different request there: it never returns kirana's order
    w = f.post(f"/api/sunday/b/wovenwhale/decisions/{wd[0]}/confirm", json={"idempotency_key": key, "expected_version": wd[1]})
    assert w.status_code == 200 and w.json()["order"]["id"] != a["order"]["id"] and w.json()["replayed"] is False
    # ... and a member of only the other business cannot use or probe it
    assert login(app, ANANYA).post(f"{URL}/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]}).status_code == 404
    # the same key for another decision or another action is refused and changes nothing
    s0 = stock(d2["proposal"]["product_id"])
    r = _confirm(f, d2, key)
    assert r.status_code == 409 and r.json()["error"]["code"] == "key_reused" and stock(d2["proposal"]["product_id"]) == s0
    assert f.post(f"{URL}/{d['id']}/reject", json={"idempotency_key": key}).json()["error"]["code"] == "key_reused"
    dk = k()
    f.post(f"{URL}/{d2['id']}/defer", json={"idempotency_key": dk})
    assert _confirm(f, d2, dk).json()["error"]["code"] == "key_reused"
    assert _counts(d2["id"]) == (0, 0, 0) and _counts(d["id"]) == (1, 1, 1)


@seeded
def test_2b_a_retry_that_races_its_own_original_gets_the_original_outcome(app):
    """Deterministic: two copies of the same request (a client retry while the first is still running) both wait behind a
    lock. Before the fix the copy that ran second answered 409 already_applied for a sale its own request had made."""
    c = login(app, RAVI)
    _, d = _decision(c)
    key, out = k(), []
    with psycopg.connect(OWNER_URL) as gate:
        gate.execute("select 1 from sd.decisions where id = %s for update", (d["id"],))
        ts = [threading.Thread(target=lambda: out.append(_confirm(login(app, RAVI), d, key))) for _ in range(2)]
        for i, t in enumerate(ts):
            t.start()
            _wait_for_lock_waiters(i + 1)
        gate.rollback()
    [t.join(30) for t in ts]
    assert [r.status_code for r in out] == [200, 200], [r.text for r in out]
    assert out[0].json()["order"]["id"] == out[1].json()["order"]["id"] and sorted(r.json()["replayed"] for r in out) == [False, True]
    assert _counts(d["id"]) == (1, 1, 1)
