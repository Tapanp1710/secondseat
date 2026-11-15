"""Sunday end to end through the HTTP API (migration 0021 + scripts/seed_sunday.py): tenancy, storefront, the counter
negotiation → pending decision → explicit confirmation lifecycle (scenarios A-G), idempotency and stale decisions.
Transcripts here are typed/scripted (the same pipeline the live audio path feeds); no speech recognition is involved."""
import os
import threading
import uuid

import psycopg
import pytest

from conftest import DEMO_PASSWORD, requires_db

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)
RAVI, ANANYA, FOUNDER = "ravi.kirana@demo.sunday.app", "ananya.wovenwhale@demo.sunday.app", "founder@demo.sunday.app"


def _seeded() -> bool:
    try:
        with psycopg.connect(OWNER_URL, connect_timeout=3) as c:
            return c.execute("select count(*) from sd.products where business_id = 'kirana'").fetchone()[0] > 0
    except Exception:
        return False


seeded = pytest.mark.skipif(not _seeded(), reason="Sunday seed not loaded (scripts/seed_sunday.py)")


@pytest.fixture(autouse=True)
def _enough_stock():
    """Tests sell real stock in a persistent test database; top it up so a test never depends on earlier runs.
    (Insufficient stock itself is tested explicitly in test_invalid_and_stale_approvals_are_refused_without_side_effects.)"""
    if _seeded():
        with psycopg.connect(OWNER_URL) as o:
            o.execute("update sd.products set stock_milli = greatest(stock_milli, 200000) where business_id = 'kirana'")
    yield


def login(app, email):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    return c


def k():
    return uuid.uuid4().hex


def pid(c, name, biz="kirana"):
    return next(p for p in c.get(f"/api/sunday/b/{biz}/products").json()["items"] if p["name"] == name)


def stock(product_id):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select stock_milli from sd.products where id = %s", (product_id,)).fetchone()[0]


def revenue(biz="kirana"):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select coalesce(sum(total_paise), 0) from sd.orders where business_id = %s", (biz,)).fetchone()[0]


def counter(c, lines, end=False):
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    last = None
    for role, text in lines:
        r = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances",
                   json={"text": text, "speaker_role": role if role != "unknown?" else "unknown", "client_key": k(),
                         "speaker_confidence": 0.3 if role == "unknown?" else 1.0})
        assert r.status_code == 200, r.text
        last = r.json()
    if end:
        last = c.post(f"/api/sunday/b/kirana/conversations/{conv['id']}/end").json()
    return conv["id"], last


def open_decisions(c, cid):
    return [d for d in c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()["decisions"]
            if d["status"] in ("pending", "deferred", "needs_clarification")]


# ───────────── tenancy ─────────────

@seeded
def test_members_see_only_their_businesses_and_everything_else_is_404(app):
    r, a, f = login(app, RAVI), login(app, ANANYA), login(app, FOUNDER)
    assert [b["id"] for b in r.get("/api/sunday/businesses").json()["items"]] == ["kirana"]
    assert [b["id"] for b in a.get("/api/sunday/businesses").json()["items"]] == ["wovenwhale"]
    assert sorted(b["id"] for b in f.get("/api/sunday/businesses").json()["items"]) == ["kirana", "wovenwhale"]
    ww_product = pid(a, "Linen kurta (autumn)", "wovenwhale")
    for path in ("summary", "products", f"products/{ww_product['id']}", "orders", "decisions", "conversations", "inventory/movements", "speaker"):
        assert r.get(f"/api/sunday/b/wovenwhale/{path}").status_code == 404, path
    assert r.post("/api/sunday/b/wovenwhale/orders", json={"items": [{"product_id": ww_product["id"], "qty_milli": 1000}],
                                                          "idempotency_key": k()}).status_code == 404
    # a kirana member cannot reach a wovenwhale product through the kirana path either
    assert r.get(f"/api/sunday/b/kirana/products/{ww_product['id']}").status_code == 404
    assert r.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": ww_product["id"], "qty_milli": 1000}],
                                                      "idempotency_key": k()}).status_code == 404
    assert login(app, RAVI).get("/api/sunday/b/nope/summary").status_code == 404
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/sunday/businesses").status_code == 401


# ───────────── storefront ─────────────

@seeded
def test_storefront_checkout_is_atomic_priced_by_the_server_and_idempotent(app):
    c = login(app, RAVI)
    rice, sugar = pid(c, "Rice (Sona Masoori)"), pid(c, "Sugar")
    s_rice, s_sugar = stock(rice["id"]), stock(sugar["id"])
    key = k()
    body = {"items": [{"product_id": rice["id"], "qty_milli": 2000}, {"product_id": sugar["id"], "qty_milli": 500}], "idempotency_key": key}
    o1 = c.post("/api/sunday/b/kirana/orders", json=body).json()
    o2 = c.post("/api/sunday/b/kirana/orders", json=body).json()  # retry after a lost response
    assert o1["id"] == o2["id"] and o1["total_paise"] == rice["price_paise"] * 2 + sugar["price_paise"] // 2
    assert stock(rice["id"]) == s_rice - 2000 and stock(sugar["id"]) == s_sugar - 500
    # one line short of stock: nothing at all is sold
    too_much = {"items": [{"product_id": rice["id"], "qty_milli": 1000}, {"product_id": sugar["id"], "qty_milli": 999_000}],
                "idempotency_key": k()}
    r = c.post("/api/sunday/b/kirana/orders", json=too_much)
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_stock"
    assert stock(rice["id"]) == s_rice - 2000 and stock(sugar["id"]) == s_sugar - 500
    assert c.post("/api/sunday/b/kirana/orders", json={"items": [], "idempotency_key": k()}).status_code == 422


# ───────────── counter lifecycle: scenarios A–G ─────────────

@seeded
def test_A_counteroffer_extracts_the_final_price_and_nothing_changes_until_confirmed(app):
    c = login(app, RAVI)
    pot = pid(c, "Potatoes")
    s0, r0 = stock(pot["id"]), revenue()
    cid, _ = counter(c, [("customer", "I need one kg of potatoes for 50 rupees"), ("shopkeeper", "It is 60"),
                         ("customer", "55?"), ("shopkeeper", "Okay, 55")])
    conv = c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()
    t = conv["transactions"][0]
    assert t["state"] == "AGREED" and t["agreed_price_paise"] == 5500 and t["qty_milli"] == 1000
    assert [o["price_paise"] for o in t["offers"]] == [5000, 6000, 5500]
    d = open_decisions(c, cid)[0]
    assert d["proposal"]["unit_price_paise"] == 5500 and d["proposal"]["qty_milli"] == 1000 and d["proposal"]["total_paise"] == 5500
    assert "1 kg of Potatoes at ₹55/kg = ₹55" in d["question"]
    assert stock(pot["id"]) == s0 and revenue() == r0  # agreement is not a sale
    out = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]}).json()
    assert out["decision"]["status"] == "confirmed" and out["order"]["total_paise"] == 5500
    assert stock(pot["id"]) == s0 - 1000 and revenue() == r0 + 5500
    assert c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()["transactions"][0]["state"] == "COMPLETED"
    hist = [e["action"] for e in c.get(f"/api/sunday/b/kirana/decisions/{d['id']}").json()["history"]]
    assert hist[0] == "created" and hist[-1] == "confirmed"


@seeded
def test_B_unclear_price_becomes_a_pending_decision_with_no_stock_or_revenue_change(app):
    c = login(app, RAVI)
    rice = pid(c, "Rice (Sona Masoori)")
    s0, r0 = stock(rice["id"]), revenue()
    cid, _ = counter(c, [("customer", "do kilo chawal dena"), ("shopkeeper", "55 ka kilo"), ("customer", "thoda kam karo")], end=True)
    d = open_decisions(c, cid)
    assert len(d) == 1 and d[0]["status"] == "pending" and d[0]["proposal"]["qty_milli"] == 2000
    assert any("price" in u for u in d[0]["uncertainty"]) and d[0]["evidence"]
    assert stock(rice["id"]) == s0 and revenue() == r0


@seeded
def test_C_not_now_defers_and_the_decision_stays_in_the_queue(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "one kg onions for 45"), ("shopkeeper", "okay 45"), ("shopkeeper", "not now")])
    d = open_decisions(c, cid)
    assert len(d) == 1 and d[0]["status"] == "deferred"
    assert any(x["id"] == d[0]["id"] for x in c.get("/api/sunday/b/kirana/decisions").json()["items"])  # still in the queue later
    # the explicit defer action is idempotent too
    key = k()
    a = c.post(f"/api/sunday/b/kirana/decisions/{d[0]['id']}/clarify", json={"idempotency_key": key, "note": "check the price"}).json()
    b = c.post(f"/api/sunday/b/kirana/decisions/{d[0]['id']}/clarify", json={"idempotency_key": key, "note": "check the price"}).json()
    assert a["decision"]["status"] == b["decision"]["status"] == "needs_clarification" and b["replayed"] is True


@seeded
def test_D_rejection_records_it_and_changes_nothing(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid, _ = counter(c, [("customer", "2 kg tomatoes for 60"), ("shopkeeper", "ok 60")])
    d = open_decisions(c, cid)[0]
    out = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/reject", json={"idempotency_key": k(), "reason": "customer left"}).json()
    assert out["decision"]["status"] == "rejected"
    assert stock(tom["id"]) == s0 and revenue() == r0
    r = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert r.status_code == 409 and stock(tom["id"]) == s0
    # more talk in the same conversation does not resurrect a rejected sale
    c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json={"text": "okay 60 then", "speaker_role": "shopkeeper", "client_key": k()})
    assert open_decisions(c, cid) == []


@seeded
def test_E_quantity_change_uses_the_final_quantity(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "one kg potatoes"), ("customer", "make it 2 kg"), ("shopkeeper", "40 per kg"), ("customer", "okay")])
    d = open_decisions(c, cid)[0]
    assert d["proposal"]["qty_milli"] == 2000 and d["proposal"]["unit_price_paise"] == 4000 and d["proposal"]["total_paise"] == 8000


@seeded
def test_F_the_same_approval_twice_applies_once_even_concurrently(app):
    c = login(app, RAVI)
    egg = pid(c, "Eggs (tray of 6)")
    cid, _ = counter(c, [("customer", "two packs of eggs for 90"), ("shopkeeper", "okay 90")])
    d = open_decisions(c, cid)[0]
    s0, r0 = stock(egg["id"]), revenue()
    key = k()
    a = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]}).json()
    b = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": key, "expected_version": d["version"]}).json()
    assert a["order"]["id"] == b["order"]["id"] and b["replayed"] is True
    other = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert other.status_code == 409 and other.json()["error"]["code"] == "already_applied"
    assert stock(egg["id"]) == s0 - d["proposal"]["qty_milli"] and revenue() == r0 + d["proposal"]["total_paise"]
    # concurrent: two different clients confirm a new decision at the same instant → exactly one sale
    cid2, _ = counter(c, [("customer", "one pack eggs for 48"), ("shopkeeper", "done")])
    d2 = open_decisions(c, cid2)[0]
    s1, r1 = stock(egg["id"]), revenue()
    codes, barrier = [], threading.Barrier(4)

    def go():
        cc = login(app, RAVI)
        barrier.wait()
        codes.append(cc.post(f"/api/sunday/b/kirana/decisions/{d2['id']}/confirm",
                             json={"idempotency_key": k(), "expected_version": d2["version"]}).status_code)
    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert sorted(codes) == [200, 409, 409, 409]
    assert stock(egg["id"]) == s1 - d2["proposal"]["qty_milli"] and revenue() == r1 + d2["proposal"]["total_paise"]
    with psycopg.connect(OWNER_URL) as o:
        assert o.execute("select count(*) from sd.orders where decision_id = %s", (d2["id"],)).fetchone()[0] == 1


@seeded
def test_G_an_uncertain_speaker_never_makes_anything_execute_and_its_commands_are_ignored(app):
    c = login(app, RAVI)
    ban = pid(c, "Bananas")
    s0 = stock(ban["id"])
    cid, _ = counter(c, [("customer", "one kg bananas for 50"), ("unknown?", "okay 50"), ("unknown?", "not now")])
    d = open_decisions(c, cid)
    assert d and d[0]["status"] == "pending"  # the 'not now' of an unidentified voice was ignored
    assert any("speaker" in u for u in d[0]["uncertainty"]) and d[0]["confidence"] <= 0.5
    assert stock(ban["id"]) == s0  # nothing executes without an explicit confirmation


# ───────────── invalid, stale, edits, session end ─────────────

@seeded
def test_invalid_and_stale_approvals_are_refused_without_side_effects(app):
    c = login(app, RAVI)
    paneer = pid(c, "Paneer")
    cid, _ = counter(c, [("customer", "one kg paneer for 360"), ("shopkeeper", "okay 360")])
    d = open_decisions(c, cid)[0]
    assert c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"] + 1}).status_code == 409
    assert c.post("/api/sunday/b/kirana/decisions/99999999/confirm", json={"idempotency_key": k(), "expected_version": 1}).status_code == 404
    assert login(app, ANANYA).post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm",
                                   json={"idempotency_key": k(), "expected_version": d["version"]}).status_code == 404
    assert c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": "x", "expected_version": 1}).status_code == 422
    # the edit makes a new version; the old version can no longer be confirmed
    e = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/edit",
               json={"idempotency_key": k(), "expected_version": d["version"], "qty_milli": 500}).json()["decision"]
    assert e["version"] == d["version"] + 1 and e["proposal"]["qty_milli"] == 500 and e["proposal"]["total_paise"] == 18000
    assert c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]}).status_code == 409
    # stock fell below the quantity in the meantime → stale, nothing sold
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.products set stock_milli = 100 where id = %s", (paneer["id"],))
    try:
        r = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": e["version"]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
        assert c.get(f"/api/sunday/b/kirana/decisions/{d['id']}").json()["status"] == "stale" and stock(paneer["id"]) == 100
    finally:
        with psycopg.connect(OWNER_URL) as o:
            o.execute("update sd.products set stock_milli = 5000 where id = %s", (paneer["id"],))


@seeded
def test_session_end_turns_open_negotiations_into_decisions_and_closes_the_conversation(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "half kg ginger"), ("shopkeeper", "80 rupees")])
    assert open_decisions(c, cid) == []  # still negotiating: nothing proposed yet
    ended = c.post(f"/api/sunday/b/kirana/conversations/{cid}/end").json()
    assert ended["status"] == "ended" and ended["state"] == "CONVERSATION_ENDED"
    d = open_decisions(c, cid)
    assert len(d) == 1 and d[0]["proposal"]["qty_milli"] == 500
    r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances", json={"text": "hello", "speaker_role": "customer", "client_key": k()})
    assert r.status_code == 409
    assert c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": False}).status_code == 422


@seeded
def test_empty_malformed_and_duplicate_statements(app):
    c = login(app, RAVI)
    conv = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()
    url = f"/api/sunday/b/kirana/conversations/{conv['id']}/utterances"
    assert c.post(url, json={"text": "   ", "speaker_role": "customer", "client_key": k()}).status_code == 422
    assert c.post(url, json={"text": "hi", "speaker_role": "boss", "client_key": k()}).status_code == 422
    assert c.post(url, json={"text": "%%%% ₹₹₹ ????", "speaker_role": "customer", "client_key": k()}).status_code == 200
    key = k()
    a = c.post(url, json={"text": "one kg sugar", "speaker_role": "customer", "client_key": key}).json()
    b = c.post(url, json={"text": "one kg sugar", "speaker_role": "customer", "client_key": key}).json()
    assert a["utterance"]["id"] == b["utterance"]["id"] and b["duplicate"] is True


@seeded
def test_dashboard_summary_and_audit_trail(app):
    c = login(app, FOUNDER)
    s = c.get("/api/sunday/b/kirana/summary").json()
    assert s["demo_data"] is True and len(s["revenue_by_day"]) == 7 and s["revenue_7d_paise"] > 0
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):  # decision history and the stock ledger are append-only
            o.execute("update sd.decision_events set action = 'confirmed' where id = (select min(id) from sd.decision_events)")
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):
            o.execute("delete from sd.inventory_movements where id = (select min(id) from sd.inventory_movements)")
