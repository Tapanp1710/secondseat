"""Proactive intelligence (secondseat/sunday/proactive.py): deterministic detectors with evidence, notifications deduplicated
per key within a cooldown (no spam), optional proposals (never executed without approval), per-business alert settings,
the notifications API, and per-business isolation of every scan."""
import uuid
from datetime import date, timedelta

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import proactive as _P  # noqa: E402
from conftest import scoped  # noqa: E402

P = scoped(_P)  # direct engine calls are scoped to their business like a request or job (0029)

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


@pytest.fixture(autouse=True)
def _fresh():
    """Start every test outside any cooldown / quiet window from earlier runs, with default settings."""
    owner("update sd.notifications set created_at = created_at - interval '400 days'")
    owner("update sd.actions set status = 'cancelled', updated_at = now() - interval '400 days' where status in ('proposed', 'approved')")
    owner("update sd.actions set updated_at = now() - interval '400 days'")
    owner("delete from sd.alert_settings")
    yield
    owner("delete from sd.alert_settings")


def scan(b):
    with get_engine().connect() as c:
        res = P.scan(c, b)
        c.commit()
    return res


def notes(b, kind):
    return owner("select id, severity, title, evidence from sd.notifications where business_id = %s and kind = %s and created_at > now() - interval '1 hour' order by id", b, kind)


def pid(name, b="kirana"):
    return owner("select id from sd.products where business_id = %s and name = %s", b, name)[0][0]


def test_notify_dedupes_within_the_cooldown_and_allows_after_it():
    key = "test:" + uuid.uuid4().hex
    with get_engine().connect() as c:
        a = P.notify(c, "kirana", "low_stock", "info", "t", "b", dedupe_key=key, cooldown_hours=6)
        b = P.notify(c, "kirana", "low_stock", "info", "t", "b", dedupe_key=key, cooldown_hours=6)
        other = P.notify(c, "wovenwhale", "low_stock", "info", "t", "b", dedupe_key=key, cooldown_hours=6)
        c.commit()
    assert a and b is None and other, "the same key in another business is independent"
    owner("update sd.notifications set created_at = now() - interval '7 hours' where id = %s", a)
    with get_engine().connect() as c:
        assert P.notify(c, "kirana", "low_stock", "info", "t", "b", dedupe_key=key, cooldown_hours=6)
        c.commit()


def test_low_stock_notifies_once_and_proposes_a_draft_po_without_touching_stock():
    p = pid("Paneer")
    owner("update sd.products set stock_milli = 0 where id = %s", p)
    mv0 = owner("select count(*) from sd.inventory_movements where business_id = 'kirana'")[0][0]
    w0 = owner("select count(*) from sd.notifications where business_id = 'wovenwhale'")[0][0]
    try:
        r1 = scan("kirana")
        ns = [n for n in notes("kirana", "low_stock") if "Paneer" in n[2]]
        assert len(ns) == 1 and ns[0][1] == "critical"
        assert {"type": "product", "id": p, "label": "Paneer"} in ns[0][3]
        acts = owner("""select id, kind, status, payload, evidence from sd.actions where business_id = 'kirana'
                        and dedupe_key = %s and status = 'proposed'""", f"low_stock:{p}")
        assert len(acts) == 1 and acts[0][1] == "purchase_order_draft"
        assert acts[0][3]["lines"][0]["product_id"] == p and acts[0][3]["lines"][0]["qty_milli"] > 0 and acts[0][3]["draft_only"]
        sup = owner("select supplier_id from sd.products where id = %s", p)[0][0]
        assert acts[0][3]["supplier_id"] == sup
        r2 = scan("kirana")  # no spam: same notification key inside the cooldown, same proposal terms
        assert len([n for n in notes("kirana", "low_stock") if "Paneer" in n[2]]) == 1
        assert owner("select count(*) from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{p}")[0][0] == 1
        assert r2["notifications"] < r1["notifications"] or r1["notifications"] >= 1
        assert owner("select count(*) from sd.inventory_movements where business_id = 'kirana'")[0][0] == mv0
        assert owner("select count(*) from sd.notifications where business_id = 'wovenwhale'")[0][0] == w0, "scan(A) never writes B"
        # rejecting the proposal keeps Sunday quiet about it during the cooldown
        K_ = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{p}")[0][0]
        owner("update sd.actions set status = 'rejected', updated_at = now() where id = %s", K_)
        scan("kirana")
        assert not owner("select 1 from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{p}")
    finally:
        owner("update sd.products set stock_milli = 200000 where id = %s", p)


def test_price_anomaly_flags_and_its_approval_records_a_memory_worthy_note(K):
    p = pid("Basmati rice")
    cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                   (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
    did = owner("""insert into sd.decisions(business_id, conversation_id, kind, product_id, qty_milli, unit_price_paise, total_paise, confidence,
                   question) values ('kirana', %s, 'record_sale', %s, 1000, 6000, 6000, 0.9, 'q?') returning id""", cid, p)[0][0]
    scan("kirana")
    ns = [n for n in notes("kirana", "price_anomaly") if f"#{did}" in n[2] or any(e.get("id") == did for e in n[3])]
    assert len(ns) == 1 and "50% below list" in ns[0][2]
    a = K.get(f"{KB}/operations").json()["items"]
    flag = next(x for x in a if x["kind"] == "price_flag" and x["payload"]["decision_id"] == did)
    assert flag["payload"]["deviation_pct"] == -50 and flag["payload"]["list_price_paise"] == 12000
    r = K.post(f"{KB}/operations/{flag['id']}/approve", json={"expected_version": flag["version"], "idempotency_key": k(),
                                                              "expected_payload_hash": flag["payload_hash"]})
    done = r.json()["action"]
    assert done["status"] == "executed" and done["result"]["memory_record"]["type"] == "price_flag"
    assert owner("select kind from sd.notifications where action_id = %s", flag["id"]) == [("price_flag",)]
    owner("update sd.decisions set status = 'rejected' where id = %s", did)


def test_ageing_and_repeatedly_deferred_decisions_are_flagged():
    p = pid("Sugar")
    cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                   (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
    did = owner("""insert into sd.decisions(business_id, conversation_id, kind, product_id, qty_milli, unit_price_paise, total_paise, confidence,
                   question, created_at) values ('kirana', %s, 'record_sale', %s, 1000, 4400, 4400, 0.9, 'q?', now() - interval '3 days')
                   returning id""", cid, p)[0][0]
    scan("kirana")
    ns = notes("kirana", "decision_ageing")
    assert len(ns) == 1 and any(e["type"] == "decision" and e["id"] == did for e in ns[0][3])
    owner("update sd.decisions set status = 'stale', note = 'test' where id = %s", did)


def test_recurring_demand_for_an_unavailable_product_is_noticed():
    p = pid("Mustard oil")
    owner("update sd.products set stock_milli = 0 where id = %s", p)
    try:
        cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                       (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
        for i, t in enumerate(["do you have sarson ka tel?", "I need mustard oil, 1 litre", "bhaiya sarson ka tel hai?"]):
            owner("""insert into sd.utterances(conversation_id, business_id, speaker_role, text, transcript_origin, idempotency_key)
                     values (%s, 'kirana', 'customer', %s, 'typed', %s)""", cid, t, k())
        scan("kirana")
        ns = [n for n in notes("kirana", "unavailable_demand") if "Mustard oil" in n[2]]
        assert len(ns) == 1
        assert sum(1 for e in ns[0][3] if e["type"] == "utterance") >= 3
    finally:
        owner("update sd.products set stock_milli = 200000 where id = %s", p)


def test_overdue_meeting_action_items_become_follow_ups():
    cid = owner("""insert into sd.conversations(business_id, kind, title, consent, started_by) values ('wovenwhale', 'meeting', 'Supplier sync', true,
                   (select id from ss.app_users where email = %s)) returning id""", ANANYA)[0][0]
    txt = f"Send the autumn linen order to the mill {uuid.uuid4().hex[:6]}"
    owner("""insert into sd.meeting_outputs(business_id, conversation_id, kind, text, owner, due_on) values ('wovenwhale', %s, 'action_item', %s, 'Ananya', %s)""",
          cid, txt, date.today() - timedelta(days=3))
    k0 = owner("select count(*) from sd.notifications where business_id = 'kirana'")[0][0]
    scan("wovenwhale")
    ns = [n for n in notes("wovenwhale", "follow_up") if txt in n[2]]
    assert len(ns) == 1 and any(e["type"] == "conversation" and e["id"] == str(cid) for e in ns[0][3])
    fu = owner("select status, payload from sd.actions where business_id = 'wovenwhale' and kind = 'follow_up' and payload->>'text' = %s", txt)
    assert len(fu) == 1 and fu[0][0] == "proposed"
    scan("wovenwhale")
    assert owner("select count(*) from sd.actions where business_id = 'wovenwhale' and kind = 'follow_up' and payload->>'text' = %s", txt)[0][0] == 1
    assert owner("select count(*) from sd.notifications where business_id = 'kirana'")[0][0] == k0
    owner("delete from sd.meeting_outputs where conversation_id = %s", cid)


def test_alert_settings_defaults_owner_update_validation_and_effect(K, W):
    s = K.get(f"{KB}/alert-settings").json()
    assert s["defaults"] is True and s["low_stock_days_cover"] == 3 and "low_stock" in s["enabled_kinds"]
    r = K.post(f"{KB}/alert-settings", json={"enabled_kinds": ["sales_change"], "cooldown_hours": 48})
    assert r.status_code == 200 and r.json()["enabled_kinds"] == ["sales_change"] and r.json()["cooldown_hours"] == 48
    assert r.json()["low_stock_days_cover"] == 3, "unspecified fields keep their value"
    assert K.post(f"{KB}/alert-settings", json={"enabled_kinds": ["nope"]}).status_code == 422
    assert K.post(f"{KB}/alert-settings", json={"cooldown_hours": 0}).status_code == 422
    assert W.get(f"{WB}/alert-settings").json()["defaults"] is True, "settings are per business"
    p = pid("Paneer")
    owner("update sd.products set stock_milli = 0 where id = %s", p)
    try:
        scan("kirana")
        assert not [n for n in notes("kirana", "low_stock") if "Paneer" in n[2]], "a disabled detector stays quiet"
    finally:
        owner("update sd.products set stock_milli = 200000 where id = %s", p)
    assert K.post(f"{WB}/alert-settings", json={"cooldown_hours": 5}).status_code == 404


def test_notifications_api_lists_counts_and_marks_read_per_business(K, W):
    with get_engine().connect() as c:
        ids = [P.notify(c, "kirana", "low_stock", "info", f"t{i}", "b", dedupe_key=f"t:{uuid.uuid4().hex}", cooldown_hours=1) for i in range(3)]
        wid = P.notify(c, "wovenwhale", "low_stock", "info", "secret-w", "b", dedupe_key=f"t:{uuid.uuid4().hex}", cooldown_hours=1)
        c.commit()
    body = K.get(f"{KB}/notifications?unread=1").json()
    got = {n["id"] for n in body["items"]}
    assert set(ids) <= got and wid not in got and body["unread_count"] >= 3 and "secret-w" not in str(body)
    r = K.post(f"{KB}/notifications/{ids[0]}/read")
    assert r.status_code == 200 and r.json()["read_at"]
    assert ids[0] not in {n["id"] for n in K.get(f"{KB}/notifications?unread=1").json()["items"]}
    assert K.post(f"{KB}/notifications/{wid}/read").status_code == 404
    assert owner("select read_at from sd.notifications where id = %s", wid)[0][0] is None
    assert K.post(f"{KB}/notifications/read-all").json()["marked"] >= 2
    assert K.get(f"{KB}/notifications?unread=1").json()["unread_count"] == 0
    assert owner("select read_at from sd.notifications where id = %s", wid)[0][0] is None, "read-all is per business"
    assert K.get(f"{WB}/notifications").status_code == 404


def test_scan_job_through_the_queue_is_scoped_to_its_business():
    from secondseat.sunday import jobs as J
    with get_engine().connect() as c:
        jid = J.enqueue(c, "proactive.scan", "kirana", {"trigger": "test"})
        c.commit()
        owner("update sd.jobs set status = 'running', attempts = 1, locked_by = 't', locked_at = now() where id = %s", jid)
        job = {"id": jid, "business_id": "kirana", "kind": "proactive.scan", "payload": {}, "attempts": 1, "max_attempts": 5}
        assert J.run_job(c, job, "t") == "done"


def test_mention_pattern_handles_devanagari_telugu_and_short_aliases():
    rx = P._mention_rx(["Ghee", "desi ghee", "घी", "నెయ్యి"])
    assert rx.search("मुझे घी चाहिए") and rx.search("घी है क्या?") and rx.search("నెయ్యి కావాలి")
    assert rx.search("GHEE please") and rx.search("desi ghee hai?")
    assert not rx.search("घीया दो") and not rx.search("ghees") and not rx.search("aghee")
    assert P._mention_rx(["ab", "x", "", None]) is None, "all-short names must not become an empty match-everything pattern"
    assert P._mention_rx([]) is None


def test_unavailable_demand_matches_devanagari_aliases_and_skips_unnamed_products():
    p = pid("Ghee")
    aliases, stock = owner("select aliases, stock_milli from sd.products where id = %s", p)[0]
    owner("update sd.products set stock_milli = 0, aliases = %s where id = %s", list(aliases or []) + ["घी"], p)
    try:
        cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                       (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
        for t in ["मुझे घी चाहिए", "भैया घी है क्या?"]:
            owner("""insert into sd.utterances(conversation_id, business_id, speaker_role, text, transcript_origin, idempotency_key)
                     values (%s, 'kirana', 'customer', %s, 'typed', %s)""", cid, t, k())
        with get_engine().connect() as c:
            found = P._unavailable_demand(c, "kirana", {})
        g = [f for f in found if f["key"] == f"unavailable:{p}"]
        assert len(g) == 1
        labels = [e["label"] for e in g[0]["evidence"] if e["type"] == "utterance"]
        assert "मुझे घी चाहिए" in labels and "भैया घी है क्या?" in labels
    finally:
        owner("update sd.products set stock_milli = %s, aliases = %s where id = %s", stock, aliases, p)
