"""R3 privacy: per-conversation redaction when a customer or meeting participant withdraws consent (migration 0037,
sunday/privacy.py, POST /api/sunday/b/{biz}/conversations/{cid}/redact).

Two synthetic conversations carry a fake sensitive sentence (a made-up name and a made-up phone number, random per run):
a Kirana counter conversation with a confirmed sale, a pending decision and a notification quoting it, and a WovenWhale
meeting with decisions, an overdue action, memories, a follow-up notification and a follow-up operation. After the owner
redacts each one, the WHOLE database (every text / varchar / jsonb / json / array / tsvector column of schemas sd and ss,
read as the table owner) contains neither the sentence, nor the name, nor the phone number; orders, order items, stock
movements, stock and revenue are unchanged to the paisa; the pending decision is rejected ("consent withdrawn", no sale);
a second request is a no-op returning the same result; another business's id is a 404; staff get 403; the audit row exists
without the removed text. Retention (SUNDAY_TRANSCRIPT_RETENTION_DAYS) now also redacts decision evidence quotes."""
from __future__ import annotations

import random
import string
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402
from secondseat.sunday import privacy as P  # noqa: E402

MARK = "[removed at the owner's request: consent withdrawn]"
_rnd = random.Random()
SURNAME = "Pillai" + "".join(_rnd.choice(string.ascii_lowercase) for _ in range(7))
NAME = f"Zorawar {SURNAME}"
PHONE = "9" + "".join(_rnd.choice(string.digits) for _ in range(4)) + " " + "".join(_rnd.choice(string.digits) for _ in range(5))
PHONE_DIGITS = PHONE.replace(" ", "")
KIRANA_SENTENCE = f"I am {NAME}, do you have ghee, call me on {PHONE} when it comes"
MEETING_SENTENCE = f"Kabir will send the courier rate card to {NAME} at {PHONE} by Friday."
NEEDLES = [KIRANA_SENTENCE, MEETING_SENTENCE, SURNAME, PHONE, PHONE_DIGITS]  # all unique per run


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def grep_db(needles=NEEDLES) -> list[tuple]:
    """Every row of every textual column of sd and ss (as the table owner, so row-level security hides nothing)."""
    import re
    rx = "|".join(re.escape(n) for n in needles)
    hits = []
    with psycopg.connect(OWNER_URL) as o:
        cols = o.execute("""select c.table_schema, c.table_name, c.column_name from information_schema.columns c
                            join information_schema.tables t on t.table_schema = c.table_schema and t.table_name = c.table_name
                            where c.table_schema in ('sd', 'ss') and t.table_type = 'BASE TABLE'
                              and (c.data_type in ('text', 'character varying', 'character', 'jsonb', 'json', 'ARRAY')
                                   or c.udt_name = 'tsvector')
                            order by 1, 2, 3""").fetchall()
        assert len(cols) > 100
        for s, t, c in cols:
            n = o.execute(f'select count(*) from {s}.{t} where "{c}"::text ~* %s', (rx,)).fetchone()[0]
            if n:
                hits.append((s, t, c, n))
    return hits


def ledger(biz):
    """Everything money and stock: orders, order lines, stock movements, stock and prices (exact values)."""
    return {
        "orders": owner("select id, status, total_paise, customer_name, decision_id, channel from sd.orders where business_id = %s order by id", biz),
        "items": owner("select id, order_id, product_id, qty_milli, unit_price_paise, line_paise from sd.order_items where business_id = %s order by id", biz),
        "moves": owner("select id, product_id, delta_milli, reason, ref from sd.inventory_movements where business_id = %s order by id", biz),
        "stock": owner("select id, stock_milli, price_paise from sd.products where business_id = %s order by id", biz),
        "revenue": owner("select coalesce(sum(total_paise), 0) from sd.orders where business_id = %s and status = 'completed'", biz),
    }


def redact(c, biz, cid, key=None, **kw):
    body = {"reason": "the customer withdrew consent", "idempotency_key": key or k(), "confirm": True, **kw}
    return c.post(f"/api/sunday/b/{biz}/conversations/{cid}/redact", json=body)


def utter(c, biz, cid, role, text, label=None):
    body = {"text": text, "speaker_role": role, "client_key": k()}
    if label:
        body["speaker_label"] = label
    r = c.post(f"/api/sunday/b/{biz}/conversations/{cid}/utterances", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def ghee_out_of_stock():
    """Ghee out of stock so customers asking for it twice becomes an 'unavailable demand' notification quoting them."""
    pid, stock = owner("select id, stock_milli from sd.products where business_id = 'kirana' and name = 'Ghee'")[0]
    owner("update sd.products set stock_milli = 0 where id = %s", pid)
    yield pid
    owner("update sd.products set stock_milli = %s where id = %s", stock, pid)


@pytest.fixture(scope="module")
def kirana(app, ghee_out_of_stock):
    """A counter conversation: a confirmed potato sale, the sensitive sentence (asking for ghee), a pending tomato decision,
    and the proactive scan's notification that quotes the customer."""
    owner("update sd.products set stock_milli = greatest(stock_milli, 200000) where business_id = 'kirana' and name in ('Potatoes', 'Tomatoes')")
    c = login(app, RAVI)
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    utter(c, "kirana", cid, "customer", "one kg potatoes for 55")
    r = utter(c, "kirana", cid, "shopkeeper", "okay 55")
    d = next(d for d in r["decisions"] if d["status"] == "pending")
    ok = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert ok.status_code == 200, ok.text
    utter(c, "kirana", cid, "customer", KIRANA_SENTENCE)
    utter(c, "kirana", cid, "customer", f"ghee please, {NAME} here, {PHONE}")
    utter(c, "kirana", cid, "customer", f"2 kg tomatoes for 60 please, I am {NAME}")
    r = utter(c, "kirana", cid, "shopkeeper", "ok 60")
    pending = [x for x in r["decisions"] if x["status"] == "pending"]
    assert pending, r["decisions"]
    # an earlier run's notification would be inside its cooldown: start from none, so this run's lines are quoted
    owner("delete from sd.notifications where business_id = 'kirana' and dedupe_key = %s", f"unavailable:{ghee_out_of_stock}")
    with get_engine().connect() as conn:  # the scheduler's proactive scan (unavailable demand quotes customer lines)
        from secondseat.db import acting_for
        with acting_for(conn, "kirana"):
            J.HANDLERS["proactive.scan"](conn, "kirana", {})
        conn.commit()
    return {"client": c, "cid": cid, "confirmed": d["id"], "pending": [x["id"] for x in pending]}


@pytest.fixture(scope="module")
def meeting(app):
    """A WovenWhale meeting (backdated a month so 'by Friday' is overdue) with decisions, an action quoting the sensitive
    sentence, memories from it, and the proactive follow-up notification and operation."""
    c = login(app, ANANYA)
    cid = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "title": "Courier review", "consent": True}).json()["id"]
    for who, line in (("Ananya", f"We decided to switch the Pune courier to Shiprocket, and {NAME} is our new contact."),
                      ("Kabir", MEETING_SENTENCE),
                      ("Meera", f"For the record, {NAME} can be reached on {PHONE}."),
                      ("Ananya", f"Agreed, we will pay {NAME} an advance of 4500 rupees.")):
        utter(c, "wovenwhale", cid, "participant", line, label=who)
    started = datetime.now(timezone.utc) - timedelta(days=30)
    owner("update sd.conversations set started_at = %s where id = %s", started, cid)
    assert c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/analyse").status_code == 200
    assert c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/end").status_code == 200
    with get_engine().connect() as conn:
        from secondseat.db import acting_for
        from secondseat.sunday import memory_engine as ME
        with acting_for(conn, "wovenwhale"):
            # the extraction the meeting_analysed job runs (extract_recent only visits the 20 newest conversations, and
            # this one is backdated a month)
            assert ME.extract_from_meeting(conn, "wovenwhale", cid) >= 1
            J.HANDLERS["proactive.scan"](conn, "wovenwhale", {})
        conn.commit()
    return {"client": c, "cid": cid}


# ───────────── the seeded copies exist (so the test is not vacuous) ─────────────

def test_the_sensitive_sentence_was_copied_into_derived_records_before_redaction(kirana, meeting):
    tables = {(s, t) for s, t, _c, _n in grep_db()}
    assert ("sd", "utterances") in tables
    assert ("sd", "decisions") in tables, tables              # decision evidence quotes
    assert ("sd", "meeting_outputs") in tables, tables        # meeting decisions / actions / summary
    assert ("sd", "memories") in tables, tables               # meeting memories
    assert ("sd", "notifications") in tables, tables          # unavailable demand / overdue follow-up labels
    assert ("sd", "actions") in tables, tables                # the proposed follow-up operation
    for biz in ("kirana", "wovenwhale"):  # each business's notification quotes its own conversation
        assert owner("select count(*) from sd.notifications where business_id = %s and evidence::text ~ %s", biz, SURNAME)[0][0] >= 1, biz


# ───────────── redaction ─────────────

def test_redaction_removes_every_copy_and_keeps_every_business_record(app, kirana, meeting):
    kc, mc = kirana["client"], meeting["client"]
    led_k, led_w = ledger("kirana"), ledger("wovenwhale")
    confirmed_before = owner("""select status, version, product_id, qty_milli, unit_price_paise, total_paise, applied_order_id, decided_by, decided_at
                                from sd.decisions where id = %s""", kirana["confirmed"])
    outputs_before = owner("""select id, kind, status, owner, due_on, speaker, utterance_id, ref_utterance_id, evidence_utterance_ids
                              from sd.meeting_outputs where conversation_id = %s order by id""", meeting["cid"])
    n_utt = {cid: owner("select count(*) from sd.utterances where conversation_id = %s", cid)[0][0] for cid in (kirana["cid"], meeting["cid"])}

    r = redact(kc, "kirana", kirana["cid"])
    assert r.status_code == 200, r.text
    rk = r.json()
    assert rk["redacted"] is True and rk["replayed"] is False and rk["counts"]["utterances"] == n_utt[kirana["cid"]]
    assert rk["counts"]["decisions_rejected"] == len(kirana["pending"]) and rk["counts"]["ended_now"] == 1
    r = redact(mc, "wovenwhale", meeting["cid"], reason="a participant withdrew consent")
    assert r.status_code == 200, r.text
    rw = r.json()
    assert rw["counts"]["utterances"] == n_utt[meeting["cid"]] and rw["counts"]["meeting_outputs"] == len(outputs_before)
    assert rw["counts"]["memories_outdated"] >= 1 and rw["counts"]["ended_now"] == 0

    # zero hits anywhere in the database
    assert grep_db() == []

    # business records exactly as they were (to the paisa); the confirmed sale and its order untouched
    assert ledger("kirana") == led_k and ledger("wovenwhale") == led_w
    assert owner("""select status, version, product_id, qty_milli, unit_price_paise, total_paise, applied_order_id, decided_by, decided_at
                    from sd.decisions where id = %s""", kirana["confirmed"]) == confirmed_before
    # the pending decision became rejected with the reason, no sale
    for did in kirana["pending"]:
        st, note, order = owner("select status, note, applied_order_id from sd.decisions where id = %s", did)[0]
        assert (st, note, order) == ("rejected", "consent withdrawn", None)
        assert owner("select count(*) from sd.orders where decision_id = %s", did)[0][0] == 0
        ev = owner("select detail from sd.decision_events where decision_id = %s and action = 'rejected'", did)[0][0]
        assert ev["reason"] == "consent withdrawn" and ev["by"] == "consent_withdrawal"
    # meeting outputs keep kind / status / owner / due date / links; only the words are gone
    assert owner("""select id, kind, status, owner, due_on, speaker, utterance_id, ref_utterance_id, evidence_utterance_ids
                    from sd.meeting_outputs where conversation_id = %s order by id""", meeting["cid"]) == outputs_before
    assert {t for (t,) in owner("select text from sd.meeting_outputs where conversation_id = %s", meeting["cid"])} == {MARK}
    assert {t for (t,) in owner("select text from sd.utterances where conversation_id in (%s, %s)", kirana["cid"], meeting["cid"])} == {MARK}
    # memories whose only source was the meeting are outdated
    mems = owner("select status, content from sd.memories where source_type = 'meeting' and source_id like %s", f"{meeting['cid']}:%")
    assert mems and all(m == ("outdated", MARK) for m in mems)
    # both conversations are ended and say so
    for c, biz, cid in ((kc, "kirana", kirana["cid"]), (mc, "wovenwhale", meeting["cid"])):
        g = c.get(f"/api/sunday/b/{biz}/conversations/{cid}").json()
        assert g["status"] == "ended" and g["redacted_at"]
    # the audit row: who, when, reason, counts; never the text
    rows = owner("""select r.actor::text, r.reason, r.counts, r.at, u.email from sd.conversation_redactions r join ss.app_users u on u.id = r.actor
                    where r.conversation_id in (%s, %s) order by r.id""", kirana["cid"], meeting["cid"])
    assert [(x[1], x[4]) for x in rows] == [("the customer withdrew consent", RAVI), ("a participant withdrew consent", ANANYA)]
    assert rows[0][2] == {k_: v for k_, v in rk["counts"].items()}
    assert all(SURNAME not in str(x) and PHONE_DIGITS not in str(x) for x in rows)


def test_a_second_request_is_a_no_op_with_the_same_result(kirana):
    c = kirana["client"]
    snap = owner("select count(*) from sd.decision_events where business_id = 'kirana'")
    first = owner("select counts, at from sd.conversation_redactions where conversation_id = %s", kirana["cid"])[0]
    again = redact(c, "kirana", kirana["cid"])
    assert again.status_code == 200
    j = again.json()
    assert j["replayed"] is True and j["counts"] == first[0]
    assert owner("select count(*) from sd.decision_events where business_id = 'kirana'") == snap
    assert owner("select count(*) from sd.conversation_redactions where conversation_id = %s", kirana["cid"])[0][0] == 1
    # an idempotency key already spent on another conversation is refused
    key = owner("select idempotency_key from sd.conversation_redactions where conversation_id = %s", kirana["cid"])[0][0]
    cid2 = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    r = redact(c, "kirana", cid2, key=key)
    assert r.status_code == 409 and r.json()["error"]["code"] == "key_reused"
    assert owner("select status, redacted_at from sd.conversations where id = %s", cid2)[0] == ("active", None)


def test_a_redacted_meeting_is_never_analysed_or_remembered_again(meeting):
    c = meeting["client"]
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{meeting['cid']}/analyse")
    assert r.status_code == 409 and r.json()["error"]["code"] == "redacted"
    assert c.post("/api/sunday/b/wovenwhale/memories/extract").status_code == 200
    with get_engine().connect() as conn:
        from secondseat.db import acting_for
        from secondseat.sunday import memory_engine as ME
        with acting_for(conn, "wovenwhale"):
            assert ME.extract_from_meeting(conn, "wovenwhale", meeting["cid"]) == 0
            assert ME.extract_from_conversation(conn, "wovenwhale", meeting["cid"]) == 0
        conn.commit()
    assert owner("""select count(*) from sd.memories where source_type = 'meeting' and source_id like %s and status <> 'outdated'""",
                 f"{meeting['cid']}:%")[0][0] == 0
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{meeting['cid']}/utterances",
               json={"text": "new words", "speaker_role": "participant", "client_key": k()})
    assert r.status_code == 409
    # the overdue action item still exists (owner, due date) but is never chased again with a "[removed ...]" follow-up
    refs = "select count(*) from sd.{t} where business_id = 'wovenwhale' and evidence::text like %s"
    before = [owner(refs.format(t=t), f"%{meeting['cid']}%")[0][0] for t in ("notifications", "actions")]
    owner("delete from sd.notifications where business_id = 'wovenwhale' and dedupe_key like %s", f"follow_up:{meeting['cid']}:%")
    with get_engine().connect() as conn:
        from secondseat.db import acting_for
        with acting_for(conn, "wovenwhale"):
            J.HANDLERS["proactive.scan"](conn, "wovenwhale", {})
        conn.commit()
    after = [owner(refs.format(t=t), f"%{meeting['cid']}%")[0][0] for t in ("notifications", "actions")]
    assert after[0] == before[0] - 1 and after[1] == before[1]
    assert grep_db() == []


def test_isolation_role_and_confirmation(app, kirana, meeting):
    kc, mc = kirana["client"], meeting["client"]
    fresh = mc.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()["id"]
    utter(mc, "wovenwhale", fresh, "participant", "these words belong to wovenwhale", label="Ananya")
    # another business's conversation id through my business: 404, identical to a nonexistent id, nothing changes
    a = redact(kc, "kirana", fresh)
    b = redact(kc, "kirana", str(uuid.uuid4()))
    assert a.status_code == 404 and a.json() == b.json()
    # my membership does not reach the other business at all
    assert redact(kc, "wovenwhale", fresh).status_code == 404
    assert owner("select text from sd.utterances where conversation_id = %s", fresh)[0][0] == "these words belong to wovenwhale"
    # confirm is required
    r = redact(mc, "wovenwhale", fresh, confirm=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "confirmation_required"
    assert owner("select redacted_at from sd.conversations where id = %s", fresh)[0][0] is None
    # staff (non-owner) member: 403, nothing changes
    email = f"staff.privacy.{uuid.uuid4().hex[:6]}@demo.sunday.app"
    owner("""insert into ss.app_users(id, email, display_name, role, password_hash, active)
             select gen_random_uuid(), %s, 'Staff (privacy test)', role, password_hash, true from ss.app_users where email = %s""", email, ANANYA)
    uid = owner("select id from ss.app_users where email = %s", email)[0][0]
    owner("insert into sd.business_members(business_id, user_id, role) values ('wovenwhale', %s, 'staff')", uid)
    try:
        s = login(app, email)
        r = redact(s, "wovenwhale", fresh)
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
        assert owner("select text from sd.utterances where conversation_id = %s", fresh)[0][0] == "these words belong to wovenwhale"
        assert owner("select count(*) from sd.conversation_redactions where conversation_id = %s", fresh)[0][0] == 0
    finally:
        owner("delete from sd.business_members where user_id = %s", uid)
        owner("delete from ss.app_users where id = %s", uid)


def test_the_redaction_path_is_narrow():
    """ss_api cannot use the redaction functions to rewrite records: only an ENDED conversation of its own business, only the
    marker, only whitelisted columns; the owner role itself still cannot rewrite event history."""
    from test_sunday_rls import API_URL
    ww = owner("select id, conversation_id from sd.meeting_outputs where business_id = 'wovenwhale' and conversation_id in "
               "(select id from sd.conversations where redacted_at is null) limit 1")[0]
    with psycopg.connect(API_URL) as a:
        a.execute("select set_config('sunday.business_id', 'kirana', true)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # another business
            a.execute("select sd.redact_conversation_transcript('wovenwhale', %s)", (ww[1],))
        a.rollback()
        a.execute("select set_config('sunday.business_id', 'wovenwhale', true)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # conversation not redacted
            a.execute("select sd.redact_value('wovenwhale', %s, 'meeting_outputs', %s, 'text', to_jsonb(%s::text))", (ww[1], ww[0], MARK))
        a.rollback()
    red = owner("select id, business_id from sd.conversations where redacted_at is not null and business_id = 'wovenwhale' limit 1")[0]
    o_id = owner("select id from sd.meeting_outputs where business_id = 'wovenwhale' and conversation_id <> %s limit 1", red[0])[0][0]
    with psycopg.connect(API_URL) as a:
        a.execute("select set_config('sunday.business_id', 'wovenwhale', true)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # not the marker: a rewrite
            a.execute("select sd.redact_value('wovenwhale', %s, 'meeting_outputs', %s, 'text', to_jsonb('rewritten'::text))", (red[0], o_id))
        a.rollback()
        a.execute("select set_config('sunday.business_id', 'wovenwhale', true)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # a column outside the whitelist (an amount)
            a.execute("select sd.redact_value('wovenwhale', %s, 'orders', 1, 'total_paise', to_jsonb(1))", (red[0],))
        a.rollback()
        a.execute("select set_config('sunday.business_id', 'wovenwhale', true)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # ss_api still cannot update an utterance directly
            a.execute("update sd.utterances set text = %s where conversation_id = %s", (MARK, red[0]))
        a.rollback()
    ev = owner("select id from sd.decision_events order by id limit 1")[0][0]
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):  # event history: no rewrite
            o.execute("update sd.decision_events set detail = jsonb_build_object('x', 'rewritten') where id = %s", (ev,))
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):
            o.execute("update sd.decision_events set action = 'confirmed', detail = detail where id = %s", (ev,))
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):
            o.execute("delete from sd.decision_events where id = %s", (ev,))
    with psycopg.connect(OWNER_URL) as o:
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):
            o.execute("update sd.conversation_redactions set reason = 'x'")


def test_the_quote_detector():
    q = P.Quotes([f"I am {NAME}, call me on {PHONE} when it comes", "ok 60"])
    assert q(f"Customer said: I am {NAME}, call me")         # 4 consecutive words
    assert q(f"I am {NAME}, cal")                             # a truncated copy
    assert q(f"number {PHONE_DIGITS}") and q(f"number {PHONE[:5]}-{PHONE[6:]}")
    assert not q("final price was not agreed") and not q("ok") and not q(MARK)
    assert P.mask({"a": [f"call me on {PHONE}", 5], "text": "x"}, q, lambda key, p: key == "text") == {"a": [MARK, 5], "text": MARK}


# ───────────── retention also redacts decision evidence ─────────────

def test_retention_redacts_decision_evidence_quotes_too(app):
    from test_sunday_rls import _old_ended_conversation
    cid, uid_ = _old_ended_conversation(40, f"retention quote {SURNAME}x for 55 rupees")
    gone, _u = _old_ended_conversation(40, "withdrawn words, removed before retention runs")
    assert redact(login(app, RAVI), "kirana", gone).status_code == 200
    pid = owner("select id from sd.products where business_id = 'kirana' and name = 'Potatoes'")[0][0]
    import json
    did = owner("""insert into sd.decisions(business_id, conversation_id, kind, status, version, product_id, qty_milli, unit_price_paise,
                   total_paise, confidence, uncertainty, question, evidence) values ('kirana', %s, 'record_sale', 'rejected', 1, %s, 1000,
                   5500, 5500, 0.9, '{}', 'q?', %s::jsonb) returning id""",
                cid, pid, json.dumps([{"utterance_id": uid_, "speaker_role": "customer", "text": f"retention quote {SURNAME}x for 55 rupees",
                                       "start_ms": None}]))[0][0]
    with get_engine().connect() as c:
        res = J.HANDLERS["transcripts.redact_all"](c, None, {"days": 30})
        c.commit()
    assert res["decision_quotes"]["kirana"] >= 1
    ev, amount = owner("select evidence, total_paise from sd.decisions where id = %s", did)[0]
    assert ev == [{"utterance_id": uid_, "speaker_role": "customer", "text": "[redacted after 30 days]", "start_ms": None}]
    assert amount == 5500
    assert grep_db([f"retention quote {SURNAME}x"]) == []
    # an utterance removed at the owner's request keeps its own marker (retention does not overwrite it)
    assert owner("select text from sd.utterances where conversation_id = %s", gone) == [(MARK,)]
