"""Round-3 integration QA: interactions between the round-3 workstreams (owner decisions x redaction x meetings x
reorder x security). Each test drives the integrated code through HTTP (TestClient) on the seeded test database."""
from __future__ import annotations

import threading
import uuid

import psycopg
import pytest

from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, open_decisions, pid, revenue, seeded, stock

pytestmark = [seeded]

C, S = "customer", "shopkeeper"
KB = "/api/sunday/b/kirana"
WB = "/api/sunday/b/wovenwhale"
MARK = "[removed at the owner's request: consent withdrawn]"


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def new_counter(c):
    r = c.post(f"{KB}/conversations", json={"kind": "counter", "consent": True})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def say(c, cid, role, text_, base=KB, label=None):
    body = {"text": text_, "speaker_role": role, "client_key": k()}
    if label:
        body["speaker_label"] = label
    r = c.post(f"{base}/conversations/{cid}/utterances", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def dec(c, did):
    r = c.get(f"{KB}/decisions/{did}")
    assert r.status_code == 200, r.text
    return r.json()


def shown(d):
    p = d["proposal"]
    return {"expected_product_id": p["product_id"], "expected_qty_milli": p["qty_milli"],
            "expected_unit_price_paise": p["unit_price_paise"], "expected_total_paise": p["total_paise"]}


def confirm(c, d, key=None, **terms):
    return c.post(f"{KB}/decisions/{d['id']}/confirm", json={"idempotency_key": key or k(), "expected_version": d["version"], **terms})


def redact(c, cid, base=KB, key=None, reason="the customer withdrew consent"):
    return c.post(f"{base}/conversations/{cid}/redact", json={"reason": reason, "idempotency_key": key or k(), "confirm": True})


def orders_for(did):
    return owner("select count(*) from sd.orders where decision_id = %s", did)[0][0]


def code(r):
    return r.json()["error"]["code"]


# ───────────── owner decision 2 x owner edit ─────────────

def test_owner_edit_of_a_revised_unaccepted_decision_keeps_it_needs_clarification(app):
    """A revised price not yet accepted by the customer is `needs_clarification` (owner decision 2). An owner correction
    of the card must not silently turn it into an ordinary `pending` card that can still never be confirmed."""
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0 = stock(tom["id"])
    cid = new_counter(c)
    for role, line in [(C, "1 kg tomato"), (S, "35"), (C, "ok")]:
        say(c, cid, role, line)
    say(c, cid, S, "Wait, 40 now.")
    [d] = open_decisions(c, cid)
    assert (d["status"], d["agreement"]) == ("needs_clarification", "revised_unaccepted")
    r = c.post(f"{KB}/decisions/{d['id']}/edit", json={"idempotency_key": k(), "expected_version": d["version"],
                                                        "qty_milli": 2000})
    assert r.status_code == 200, r.text
    e = r.json()["decision"]
    assert e["agreement"] == "revised_unaccepted"
    assert e["status"] == "needs_clarification", e["status"]  # still waiting for the customer
    r = confirm(c, e, **shown(e))
    assert r.status_code == 409 and code(r) == "revision_not_accepted"
    assert stock(tom["id"]) == s0 and orders_for(d["id"]) == 0
    # the customer accepts: the card becomes confirmable (owner's corrected terms kept), confirmed exactly once
    say(c, cid, C, "ok fine")
    [d2] = open_decisions(c, cid)
    assert (d2["status"], d2["agreement"]) == ("pending", "agreed") and d2["proposal"]["qty_milli"] == 2000
    ok = confirm(c, d2)
    assert ok.status_code == 200, ok.text
    assert stock(tom["id"]) == s0 - 2000 and orders_for(d["id"]) == 1


# ───────────── redaction x decisions ─────────────

def test_redaction_during_a_live_counter_conversation_rejects_open_decisions_and_blocks_later_confirms(app):
    c = login(app, RAVI)
    pot = pid(c, "Potatoes")
    s0, r0 = stock(pot["id"]), revenue()
    cid = new_counter(c)
    for role, line in [(C, "2 kg potatoes for 50"), (S, "okay 50")]:
        say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert d["status"] == "pending"
    r = redact(c, cid)  # still active: ended without re-analysis
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["ended_now"] == 1 and r.json()["counts"]["decisions_rejected"] == 1
    # the stream keeps sending: refused, nothing persisted
    late = c.post(f"{KB}/conversations/{cid}/utterances", json={"text": "and 1 kg onions", "speaker_role": C, "client_key": k()})
    assert late.status_code == 409
    # an approval prepared before the redaction can never record the sale
    for terms in ({}, shown(d)):
        x = confirm(c, d, **terms)
        assert x.status_code == 409 and code(x) == "not_open", x.text
    e = c.post(f"{KB}/decisions/{d['id']}/edit", json={"idempotency_key": k(), "expected_version": d["version"], "qty_milli": 1000})
    assert e.status_code == 409
    assert stock(pot["id"]) == s0 and revenue() == r0 and orders_for(d["id"]) == 0
    conv = c.get(f"{KB}/conversations/{cid}").json()
    assert conv["status"] == "ended" and conv["redacted_at"] and all(u["text"] == MARK for u in conv["utterances"])
    # re-ending / re-analysis do not bring a decision back
    assert c.post(f"{KB}/conversations/{cid}/end").status_code == 200
    assert open_decisions(c, cid) == []


def test_confirm_racing_a_redaction_records_at_most_one_sale(app):
    c = login(app, RAVI)
    oni = pid(c, "Onions")
    for _ in range(3):
        s0, r0 = stock(oni["id"]), revenue()
        cid = new_counter(c)
        for role, line in [(C, "1 kg onion for 40"), (S, "ok 40")]:
            say(c, cid, role, line)
        [d] = open_decisions(c, cid)
        c2 = login(app, RAVI)
        out = {}
        t1 = threading.Thread(target=lambda: out.__setitem__("c", confirm(c, d)))
        t2 = threading.Thread(target=lambda: out.__setitem__("r", redact(c2, cid)))
        t1.start(); t2.start(); t1.join(); t2.join()
        assert out["r"].status_code == 200, out["r"].text
        final = dec(c, d["id"])
        if out["c"].status_code == 200:
            assert final["status"] == "confirmed" and stock(oni["id"]) == s0 - 1000 and revenue() == r0 + 4000
        else:
            assert code(out["c"]) in ("not_open", "conflict"), out["c"].text
            assert final["status"] == "rejected" and stock(oni["id"]) == s0 and revenue() == r0
        assert orders_for(d["id"]) == (1 if final["status"] == "confirmed" else 0)


def test_redaction_failure_midway_rolls_back_everything(app, monkeypatch):
    from fastapi.testclient import TestClient

    from secondseat.sunday import privacy as P
    c = login(app, RAVI)
    cid = new_counter(c)
    for role, line in [(C, "1 kg sugar for 44"), (S, "okay 44")]:
        say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    before = owner("select text from sd.utterances where conversation_id = %s order by id", cid)
    real = P._set
    calls = {"n": 0}

    def boom(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("injected mid-redaction failure")
        return real(*a, **kw)
    monkeypatch.setattr(P, "_set", boom)
    c2 = TestClient(app, raise_server_exceptions=False)
    c2.cookies = c.cookies
    r = redact(c2, cid)
    assert r.status_code == 500
    monkeypatch.setattr(P, "_set", real)
    assert calls["n"] >= 2
    assert owner("select text from sd.utterances where conversation_id = %s order by id", cid) == before
    assert owner("select status, redacted_at from sd.conversations where id = %s", cid)[0] == ("active", None)
    assert dec(c, d["id"])["status"] == "pending"
    assert owner("select count(*) from sd.conversation_redactions where conversation_id = %s", cid)[0][0] == 0
    # and the retry succeeds once
    r = redact(c, cid)
    assert r.status_code == 200 and r.json()["replayed"] is False


def test_redacting_a_conversation_with_a_completed_sale_changes_no_business_figure(app):
    c = login(app, RAVI)
    ric = pid(c, "Toor dal")
    cid = new_counter(c)
    for role, line in [(C, "1 kg toor dal for 150"), (S, "ok 150")]:
        say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert confirm(c, d).status_code == 200
    c.post(f"{KB}/conversations/{cid}/end")

    def figures():
        an = c.get(f"{KB}/analytics", params={"days": 7}).json()
        ins = c.get(f"{KB}/insights").json()
        reorder = {r["product_id"]: r["reorder"]["suggested_qty_milli"] for r in an.get("reorder", an.get("restock", [])) or []} \
            if isinstance(an, dict) else None
        return {"revenue": revenue(), "stock": stock(ric["id"]), "an_revenue": (an.get("revenue") if isinstance(an, dict) else None),
                "reorder": reorder, "ins_reorder": ins.get("reorder") if isinstance(ins, dict) else None}
    f0 = figures()
    assert redact(c, cid).status_code == 200
    assert figures() == f0


# ───────────── meetings: supersession x redaction ─────────────

CREATED: list[str] = []


@pytest.fixture()
def meetings_cleanup():
    yield
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")
        for cid in CREATED:
            for t in ("meeting_outputs", "utterances", "conversation_redactions"):
                o.execute(f"delete from sd.{t} where conversation_id = %s", (cid,))
            o.execute("delete from sd.memories where source_type = 'meeting' and source_id like %s", (f"{cid}:%",))
            o.execute("delete from sd.conversations where id = %s", (cid,))
    CREATED.clear()


def make_meeting(c, title, lines, started):
    m = c.post(f"{WB}/conversations", json={"kind": "meeting", "title": title, "consent": True}).json()
    for spk, line in lines:
        say(c, m["id"], "participant", line, base=WB, label=spk)
    owner("update sd.conversations set started_at = %s where id = %s", started, m["id"])
    CREATED.append(m["id"])
    return m["id"]


def analyse(c, cid):
    r = c.post(f"{WB}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


EARLY = [("Ananya", "We're going with Delhivery for the okapi capsule orders.")]
LATE = [("Ananya", "We're switching the okapi capsule orders to Shiprocket instead of Delhivery, that's final.")]


def test_redacting_the_earlier_of_two_linked_meetings_keeps_it_superseded_after_reanalysis(app, meetings_cleanup):
    c = login(app, ANANYA)
    a = make_meeting(c, "Okapi courier", EARLY, "2025-03-04T05:00:00+00:00")
    analyse(c, a)
    b = make_meeting(c, "Okapi courier change", LATE, "2025-03-11T05:00:00+00:00")
    analyse(c, b)
    ia = c.get(f"{WB}/conversations/{a}/insights").json()
    assert ia["decisions"] == [] and ia["withdrawn_decisions"][0]["status"] == "superseded"
    assert redact(c, a, base=WB, reason="a participant withdrew consent").status_code == 200
    analyse(c, b)  # the later meeting is re-analysed after the earlier one was removed
    kinds = owner("select kind, status from sd.meeting_outputs where conversation_id = %s and kind in ('decision', 'withdrawn_decision')", a)
    assert kinds == [("withdrawn_decision", "superseded")], kinds  # history kept; the removed decision is not current again
    ia = c.get(f"{WB}/conversations/{a}/insights").json()
    assert ia["decisions"] == []
    hits = c.get(f"{WB}/memory", params={"q": "removed owner request consent"}).json()["items"]
    assert not [h for h in hits if h.get("kind") == "decision" and h.get("conversation_id") == a]


def test_redacting_the_later_meeting_keeps_the_earlier_decision_superseded(app, meetings_cleanup):
    c = login(app, ANANYA)
    a = make_meeting(c, "Okapi courier", EARLY, "2025-03-04T05:00:00+00:00")
    analyse(c, a)
    b = make_meeting(c, "Okapi courier change", LATE, "2025-03-11T05:00:00+00:00")
    analyse(c, b)
    assert redact(c, b, base=WB, reason="a participant withdrew consent").status_code == 200
    analyse(c, a)
    ia = c.get(f"{WB}/conversations/{a}/insights").json()
    assert ia["decisions"] == [] and [w["status"] for w in ia["withdrawn_decisions"]] == ["superseded"]
    r = c.post(f"{WB}/conversations/{b}/analyse")
    assert r.status_code == 409 and code(r) == "redacted"


# ───────────── security spot checks of the new routes ─────────────

def test_new_routes_role_tenant_size_and_nul(app):
    from secondseat.sunday import core
    c = login(app, RAVI)
    w = login(app, ANANYA)
    cid = new_counter(c)
    # another business: 404, never 403 / 200
    assert redact(w, cid, base=WB).status_code == 404
    assert redact(c, str(uuid.uuid4())).status_code == 404
    assert redact(c, "not-a-uuid").status_code == 404
    # body limits and NUL characters: 422 with the API's error shape
    for body in ({"reason": "x" * 301, "idempotency_key": k(), "confirm": True},
                 {"reason": "", "idempotency_key": k(), "confirm": True},
                 {"reason": "ok", "idempotency_key": "short", "confirm": True},
                 {"reason": "consent\x00withdrawn", "idempotency_key": k(), "confirm": True},
                 {"reason": "ok", "idempotency_key": k()}):
        r = c.post(f"{KB}/conversations/{cid}/redact", json=body)
        assert r.status_code == 422 and "error" in r.json() and r.json()["error"]["code"], (body, r.status_code, r.text)
    assert owner("select redacted_at from sd.conversations where id = %s", cid)[0][0] is None
    # product reorder PATCH: ranges, pack of a countable unit, another business, NUL in the reason
    p = pid(c, "Toor dal")
    for patch in ({"reorder_cover_days": 0}, {"reorder_cover_days": 91}, {"reorder_level_multiplier": 10.5},
                  {"reorder_level_multiplier": 1.25}, {"pack_size_milli": 0}, {"pack_size_milli": -5},
                  {"reason": "x\x00y", "price_paise": 6000}):
        r = c.patch(f"{KB}/products/{p['id']}", json=patch)
        assert r.status_code == 422 and r.json()["error"]["code"], (patch, r.status_code, r.text)
    assert w.patch(f"{WB}/products/{p['id']}", json={"pack_size_milli": 5000}).status_code == 404
    piece = owner("select id from sd.products where business_id = 'kirana' and unit in ('piece', 'pack') order by id limit 1")
    if piece:
        r = c.patch(f"{KB}/products/{piece[0][0]}", json={"pack_size_milli": 1500})
        assert r.status_code == 422, r.text
    # Ask: NUL and size
    r = c.post(f"{KB}/ask", json={"question": "how much rice\x00?"})
    assert r.status_code in (200, 422) and (r.status_code == 200 or r.json()["error"]["code"])
    r = c.post(f"{KB}/ask", json={"question": "x" * 5000})
    assert r.status_code == 422
    # clarify note with a NUL character
    cid2 = new_counter(c)
    for role, line in [(C, "2 kg sugar for 88"), (S, "ok 88")]:
        say(c, cid2, role, line)
    [d] = open_decisions(c, cid2)
    r = c.post(f"{KB}/decisions/{d['id']}/clarify", json={"idempotency_key": k(), "note": "ask\x00again"})
    assert r.status_code == 422, (r.status_code, r.text)
    assert core  # imported for symmetry with other tests


def test_staff_cannot_use_owner_only_routes(app):
    email = f"staff.qa3.{uuid.uuid4().hex[:6]}@demo.sunday.app"
    owner("""insert into ss.app_users(id, email, display_name, role, password_hash, active)
             select gen_random_uuid(), %s, 'Staff (qa3 test)', role, password_hash, true from ss.app_users where email = %s""", email, RAVI)
    uid = owner("select id from ss.app_users where email = %s", email)[0][0]
    owner("insert into sd.business_members(business_id, user_id, role) values ('kirana', %s, 'staff')", uid)
    try:
        s = login(app, email)
        c = login(app, RAVI)
        cid = new_counter(c)
        p = pid(c, "Toor dal")
        before = owner("select pack_size_milli, reorder_cover_days from sd.products where id = %s", p["id"])
        r = redact(s, cid)
        assert r.status_code == 403 and code(r) == "forbidden"
        r = s.patch(f"{KB}/products/{p['id']}", json={"pack_size_milli": 5000})
        assert r.status_code == 403 and code(r) == "forbidden"
        assert owner("select pack_size_milli, reorder_cover_days from sd.products where id = %s", p["id"]) == before
        r = s.post(f"{KB}/alert-settings", json={"reorder_cover_days": 20})
        assert r.status_code == 403, r.text
    finally:
        owner("delete from sd.business_members where user_id = %s", uid)
        owner("delete from ss.app_users where id = %s", uid)


# ───────────── sessions, cross-site, fault injection ─────────────

def test_logout_revokes_only_its_own_session_and_every_copy_of_it(app):
    from fastapi.testclient import TestClient
    a = login(app, RAVI)
    b = login(app, RAVI)  # a second sign-in (another device): its own session
    copy = TestClient(app)
    copy.cookies = a.cookies  # a second tab of the first browser shares its cookie
    assert copy.get("/api/auth/me").status_code == 200
    assert a.post("/api/auth/logout").status_code == 200
    assert copy.get("/api/auth/me").status_code == 401
    assert b.get("/api/auth/me").status_code == 200
    assert copy.post("/api/auth/logout").status_code == 200  # a second logout of the revoked token is harmless


def test_cross_site_refusal_spares_same_origin_and_server_calls(app):
    c = login(app, RAVI)
    cid = new_counter(c)
    body = {"text": "1 kg sugar", "speaker_role": C, "client_key": k()}
    r = c.post(f"{KB}/conversations/{cid}/utterances", json=body, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and code(r) == "cross_site_request"
    assert owner("select count(*) from sd.utterances where conversation_id = %s", cid)[0][0] == 0
    for h in ({"sec-fetch-site": "same-origin"}, {"sec-fetch-site": "same-site"}, {"sec-fetch-site": "none"}, {}):
        r = c.post(f"{KB}/conversations/{cid}/utterances", json={**body, "client_key": k()}, headers=h)
        assert r.status_code == 200, (h, r.text)
    r = c.get(f"{KB}/conversations/{cid}", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 200  # reads are not refused (SameSite=Lax + CORS cover them)
    r = c.post("/api/sunday/internal/scheduled")  # the cron route: no Sec-Fetch-Site, no token configured: 404 not 403
    assert r.status_code in (401, 404)


def test_fault_injection_is_inert_by_default_and_in_production(monkeypatch):
    from secondseat.sunday import faults as F
    F.disarm()
    monkeypatch.delenv("SUNDAY_FAULT_INJECT", raising=False)
    F._ENV_LOADED = None
    for st in F.STAGES:
        F.fault(st)  # nothing armed: never raises
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SUNDAY_FAULT_INJECT", "enqueue:raise:5,claim:exit")
    F.fault("enqueue")
    F.fault("enqueue")
    assert F._ARMED == []
    monkeypatch.setenv("APP_ENV", "Production")  # case does not re-enable it
    monkeypatch.setenv("SUNDAY_FAULT_INJECT", "enqueue:raise:5")
    F.fault("enqueue")
    assert F._ARMED == []
    monkeypatch.delenv("SUNDAY_FAULT_INJECT")
    F._ENV_LOADED = None
    F.disarm()
