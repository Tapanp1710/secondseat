"""Round 7: shared decision lifecycle (Kirana decisions and WovenWhale meeting outputs). docs/sunday/DECISION_LIFECYCLE.md.

Every example here is ENGINEER-WRITTEN (synthetic topic words that occur in no seeded meeting: quokka, wombat, kakapo,
dugong, tapir, ...). They check the lifecycle invariants end to end through the API and the database:
* transitions are auditable (an event row / a link with the evidence line or the actor);
* replays, retries and duplicate processing never create a second decision, sale, stock movement or revenue row;
* a withdrawn or superseded decision is not current anywhere (insights, memory search, Ask, the memory store);
* a conditional decision is never accepted without confirmation evidence, and loses it when that evidence is redacted;
* a revised price invalidates the earlier approval;
* blocked tasks are never open or overdue;
* a later meeting changes an earlier meeting's decision only when it names that decision's subject unambiguously;
  otherwise it leaves a needs_clarification item and changes nothing;
* history is never deleted.
"""
from __future__ import annotations

import psycopg
import pytest

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, open_decisions, pid, revenue, seeded, stock  # noqa: F401
from test_sunday_meetings_intel import CREATED, make, purge  # noqa: F401
from test_sunday_meetings_intel import _cleanup  # noqa: F401  autouse: leaves no meetings behind
from test_sunday_r4_qa import BASE, _confirm, _new, _orders, _say

W = "wovenwhale"
C, S, U = "customer", "shopkeeper", "unknown"


def analyse(c, cid):
    r = c.post(f"/api/sunday/b/{W}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


def insights(c, cid):
    return c.get(f"/api/sunday/b/{W}/conversations/{cid}/insights").json()


def ask(c, q, biz=W):
    r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()["answer"]


def meeting(c, title, lines, days_ago):
    cid = make(c, W, title, lines, "2025-03-04T05:00:00+00:00")
    with psycopg.connect(OWNER_URL) as o:
        o.execute(f"update sd.conversations set started_at = now() - interval '{int(days_ago)} days' where id = %s", (cid,))
    return cid


def outputs(cid):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("""select kind, status, text, utterance_id, supersedes_utterance_id, superseded_by_utterance_id,
                                   clarification, evidence_utterance_ids
                            from sd.meeting_outputs where conversation_id = %s order by id""", (cid,)).fetchall()


def memory_hits(c, q):
    return c.get(f"/api/sunday/b/{W}/memory", params={"q": q}).json()["items"]


# ───────────── WovenWhale: cross-meeting follow-ups ─────────────

@seeded
def test_later_meeting_withdraws_an_earlier_decision_by_name_and_it_is_current_nowhere(app):
    from conftest import scoped
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    c = login(app, ANANYA)
    a = meeting(c, "Quokka launch plan", [("Ananya", "We'll launch the quokka tote at Phoenix mall on the fifth."),
                                          ("Kabir", "Agreed, quokka tote at Phoenix mall.")], 6)
    ia = analyse(c, a)
    assert len(ia["decisions"]) == 1 and "quokka tote" in ia["decisions"][0]["text"]
    with get_engine().connect() as conn:
        scoped(ME).extract_from_meeting(conn, W, a)
        conn.commit()
    b = meeting(c, "Quokka rethink", [("Ananya", "We're dropping the quokka tote launch.")], 1)
    ib = analyse(c, b)
    assert [w["withdraws"]["conversation_id"] for w in ib["withdrawals"]] == [a]
    with get_engine().connect() as conn:
        scoped(ME).extract_from_meeting(conn, W, b)
        conn.commit()
    ia = insights(c, a)
    assert ia["decisions"] == []
    wd, = ia["withdrawn_decisions"]
    assert wd["status"] == "withdrawn" and wd["by_later_meeting"] is True and wd["superseded_by"]["conversation_id"] == b
    # history kept: the earlier row is still there, re-labelled, never deleted
    assert [r[0] for r in outputs(a)].count("withdrawn_decision") == 1
    assert not any(h["kind"] == "decision" and "quokka tote" in h["text"] for h in memory_hits(c, "quokka tote"))
    with psycopg.connect(OWNER_URL) as o:
        st = o.execute("""select status from sd.memories where business_id = %s and source_type = 'meeting' and source_id like %s
                          and content ilike '%%quokka tote%%'""", (W, f"{a}:%")).fetchall()
    assert st and all(s == "outdated" for s, in st)
    ans = ask(c, "What did we decide about the quokka tote?")
    assert not any(ln.startswith("• [decision]") and "quokka tote" in ln for ln in ans.splitlines()), ans
    # replaying the later meeting (retry / duplicate job) changes nothing and duplicates nothing
    before = outputs(a), [r for r in outputs(b) if r[0] != "summary"]
    analyse(c, b)
    analyse(c, a)
    analyse(c, b)
    assert (outputs(a), [r for r in outputs(b) if r[0] != "summary"]) == before


@seeded
def test_ambiguous_cross_meeting_withdrawal_withdraws_nothing_and_asks_for_clarification(app):
    c = login(app, ANANYA)
    a = meeting(c, "Wombat discounts", [("Ananya", "Decision: the wombat discount is 10 percent at the Jaipur store."),
                                        ("Ananya", "Decision: the wombat discount is 15 percent at the Surat store.")], 5)
    ia = analyse(c, a)
    assert len(ia["decisions"]) == 2
    b = meeting(c, "Wombat review", [("Kabir", "Cancel the wombat discount.")], 1)
    ib = analyse(c, b)
    # both earlier decisions name the wombat discount: which one is meant is not said. Nothing is withdrawn.
    assert len(insights(c, a)["decisions"]) == 2 and insights(c, a)["withdrawn_decisions"] == []
    cl, = ib["withdrawals"]
    assert cl["status"] == "needs_clarification" and cl["withdraws"] is None and cl["clarification"]
    assert {x["utterance_id"] for x in cl["candidates"]} == {d["utterance_id"] for d in ia["decisions"]}
    # idempotent
    analyse(c, b)
    assert len(insights(c, a)["decisions"]) == 2 and len(insights(c, b)["withdrawals"]) == 1


@seeded
def test_cross_meeting_withdrawal_naming_one_of_two_similar_decisions_withdraws_only_that_one(app):
    c = login(app, ANANYA)
    a = meeting(c, "Kakapo discounts", [("Ananya", "Decision: the kakapo discount is 10 percent at the Jaipur store."),
                                        ("Ananya", "Decision: the kakapo discount is 15 percent at the Surat store.")], 5)
    analyse(c, a)
    b = meeting(c, "Kakapo review", [("Kabir", "Cancel the kakapo discount at the Jaipur store.")], 1)
    ib = analyse(c, b)
    # round 6 withdrew the LATEST matching decision (the Surat one) although the line names Jaipur
    assert [d["text"] for d in insights(c, a)["decisions"]] == ["Decision: the kakapo discount is 15 percent at the Surat store."]
    w, = ib["withdrawals"]
    assert w["status"] == "withdrawn" and "Jaipur" in w["withdraws"]["text"]


@seeded
def test_later_meeting_revision_supersedes_and_a_mere_mention_or_restatement_changes_nothing(app):
    c = login(app, ANANYA)
    a = meeting(c, "Dugong shipping", [("Ananya", "We'll ship dugong orders with Delhivery from Monday.")], 6)
    analyse(c, a)
    m = meeting(c, "Dugong numbers", [("Kabir", "Dugong orders were good this week."),
                                      ("Ananya", "We'll ship dugong orders with Delhivery, as planned.")], 3)
    analyse(c, m)
    assert len(insights(c, a)["decisions"]) == 1  # a mention and a restatement are not revisions
    b = meeting(c, "Dugong courier change", [("Ananya", "We're switching dugong orders to Shiprocket instead of Delhivery.")], 1)
    ib = analyse(c, b)
    d, = [x for x in ib["decisions"] if "Shiprocket" in x["text"]]
    # the restatement in meeting m is the same decision said again: BOTH copies are replaced (round 6 replaced only the
    # latest copy and left meeting a's Delhivery decision current next to the Shiprocket one)
    assert d["supersedes"]["conversation_id"] == m
    for x in (a, m):
        ix = insights(c, x)
        assert ix["decisions"] == [] and ix["withdrawn_decisions"][0]["status"] == "superseded", x
        assert ix["withdrawn_decisions"][0]["superseded_by"]["conversation_id"] == b
    analyse(c, b)  # idempotent
    assert insights(c, a)["decisions"] == [] and insights(c, m)["decisions"] == []


@seeded
def test_cross_meeting_confirmed_conditional_is_a_current_decision_in_memory_search(app):
    c = login(app, ANANYA)
    a = meeting(c, "Tapir print sync", [("Ananya", "If the tapir samples look good, we're going with the okapi printer for the tapir prints.")], 4)
    analyse(c, a)
    hits = [h for h in memory_hits(c, "okapi printer") if "okapi" in h["text"]]
    assert hits and all(h["kind"] == "conditional_decision" for h in hits)
    b = meeting(c, "Tapir samples back", [("Meera", "The tapir samples came in great."),
                                          ("Ananya", "Then we're going with the okapi printer for the tapir prints.")], 1)
    ib = analyse(c, b)
    assert [r["status"] for r in ib["condition_resolutions"]] == ["accepted"]
    k_, = insights(c, a)["conditional_decisions"]
    assert k_["status"] == "accepted"
    hits = [h for h in memory_hits(c, "okapi printer") if "okapi" in h["text"] and h["conversation_id"] == a]
    assert hits, "a conditional decision confirmed by a later meeting disappears from memory search"
    assert hits[0]["kind"] == "decision" and hits[0]["condition_met"]["resolved_by_conversation_id"] == b


@seeded
def test_withdrawing_meeting_redacted_keeps_the_earlier_decision_withdrawn_but_a_redacted_confirmation_is_undone(app):
    c = login(app, ANANYA)
    # withdrawal by a later meeting, then that later meeting is redacted: the earlier decision is NOT revived (a decision
    # people dropped is never made current again on missing evidence); history stays
    a = meeting(c, "Numbat stall", [("Ananya", "Decision: we book the numbat stall at the Kala Ghoda fair.")], 6)
    analyse(c, a)
    b = meeting(c, "Numbat stall dropped", [("Ananya", "Cancel the numbat stall booking at Kala Ghoda.")], 2)
    analyse(c, b)
    assert insights(c, a)["decisions"] == []
    r = c.post(f"/api/sunday/b/{W}/conversations/{b}/redact", json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    x = meeting(c, "Unrelated", [("Kabir", "Numbat stall photos are on the drive.")], 0)
    analyse(c, x)  # any later analysis re-derives the cross-meeting lifecycle
    ia = insights(c, a)
    assert ia["decisions"] == [] and ia["withdrawn_decisions"][0]["status"] == "withdrawn"
    # a conditional decision confirmed by a later meeting goes back to conditional when that meeting is redacted
    p = meeting(c, "Bilby print sync", [("Ananya", "If the bilby samples look good, we're going with the serow printer for the bilby prints."),
                                        ("Ananya", "Kabir, send the bilby purchase order to the serow printer by tomorrow.")], 6)
    analyse(c, p)
    q = meeting(c, "Bilby samples back", [("Meera", "The bilby samples came in great."),
                                          ("Ananya", "Then we're going with the serow printer for the bilby prints.")], 1)
    analyse(c, q)
    assert insights(c, p)["conditional_decisions"][0]["status"] == "accepted"
    assert any("bilby purchase order" in i["text"] for i in c.get(f"/api/sunday/b/{W}/actions/open").json()["items"])
    r = c.post(f"/api/sunday/b/{W}/conversations/{q}/redact", json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    ip = insights(c, p)
    assert ip["conditional_decisions"][0]["status"] == "conditional" and ip["conditional_decisions"][0]["resolved_by"] is None
    po = next(x for x in ip["action_items"] if "bilby purchase order" in x["text"])
    assert po["status"] == "blocked"
    items = c.get(f"/api/sunday/b/{W}/actions/open").json()["items"]
    assert not any("bilby purchase order" in i["text"] for i in items)  # blocked: neither open nor overdue
    assert not any(h["kind"] == "decision" and "serow" in h["text"] for h in memory_hits(c, "serow printer"))


@seeded
def test_blocked_task_with_a_passed_date_is_never_overdue(app):
    c = login(app, ANANYA)
    a = meeting(c, "Zorilla launch", [("Ananya", "If the zorilla samples pass, we'll launch the zorilla scarf."),
                                      ("Ananya", "Kabir, then put the zorilla scarf page live by the 2nd.")], 20)
    ia = analyse(c, a)
    blocked = [x for x in ia["action_items"] if x["status"] == "blocked"]
    assert blocked and all(x["due"] for x in blocked)  # a stated date that has passed
    items = c.get(f"/api/sunday/b/{W}/actions/open").json()["items"]
    assert not any(i["source"]["conversation_id"] == a and i["source"]["utterance_id"] in {x["utterance_id"] for x in blocked}
                   for i in items)
    ans = ask(c, "Which action items are overdue?")
    assert "zorilla scarf page" not in ans


# ───────────── Kirana: decisions, sales, stock, revenue ─────────────

def _events(did):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select action, actor, idempotency_key, detail from sd.decision_events where decision_id = %s order by id",
                         (did,)).fetchall()


def _counts(cid, product_id):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("""select (select count(*) from sd.decisions where conversation_id = %(c)s),
                                   (select count(*) from sd.counter_transactions where conversation_id = %(c)s),
                                   (select count(*) from sd.orders o join sd.decisions d on d.id = o.decision_id where d.conversation_id = %(c)s),
                                   (select count(*) from sd.inventory_movements v where v.product_id = %(p)s and v.ref in
                                      (select 'order:' || o.id from sd.orders o join sd.decisions d on d.id = o.decision_id
                                       where d.conversation_id = %(c)s))""", {"c": cid, "p": product_id}).fetchone()


@seeded
def test_kirana_replays_retries_and_duplicate_processing_never_duplicate_anything(app):
    from conftest import scoped
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    keys = [k() for _ in range(3)]
    lines = [(C, "1 kg tomatoes"), (S, "35"), (C, "ok")]
    for (role, line), key in zip(lines, keys):
        r = c.post(f"{BASE}/{cid}/utterances", json={"text": line, "speaker_role": role, "client_key": key})
        assert r.status_code == 200 and not r.json()["duplicate"]
    for (role, line), key in zip(lines, keys):  # the client retries every line (network replay)
        r = c.post(f"{BASE}/{cid}/utterances", json={"text": line, "speaker_role": role, "client_key": key})
        assert r.status_code == 200 and r.json()["duplicate"]
    [d] = open_decisions(c, cid)
    assert _counts(cid, tom["id"])[:2] == (1, 1)
    assert c.post(f"{BASE}/{cid}/end").status_code == 200 and c.post(f"{BASE}/{cid}/end").status_code == 200
    [d2] = open_decisions(c, cid)
    assert d2["id"] == d["id"]
    key = k()
    assert _confirm(c, d2, key=key).status_code == 200
    r2 = _confirm(c, d2, key=key)
    assert r2.status_code == 200 and r2.json()["replayed"]
    assert _confirm(c, d2).status_code == 409  # a second approval with another key never records a second sale
    assert _counts(cid, tom["id"]) == (1, 1, 1, 1)
    assert stock(tom["id"]) == s0 - 1000 and revenue() == r0 + 3500
    with get_engine().connect() as conn:  # the memory jobs run twice (duplicate processing)
        for _ in range(2):
            scoped(ME).extract_from_conversation(conn, "kirana", cid)
            scoped(ME).extract_from_decision(conn, "kirana", d["id"])
        conn.commit()
    with psycopg.connect(OWNER_URL) as o:
        n = o.execute("""select count(*) from sd.memories where business_id = 'kirana' and
                         (source_id = %s or source_id = %s) and status <> 'outdated'""", (cid, str(d["id"]))).fetchone()[0]
        dup = o.execute("""select count(*) - count(distinct dedupe_key) from sd.memories where business_id = 'kirana'
                           and status <> 'outdated'""").fetchone()[0]
    assert n >= 1 and dup == 0
    ev = _events(d["id"])
    assert [e[0] for e in ev].count("confirmed") == 1
    conf = next(e for e in ev if e[0] == "confirmed")
    assert conf[1] is not None and conf[2] == key  # who approved, under which key


@seeded
def test_kirana_withdrawal_is_audited_never_agreed_and_never_remembered_as_agreed(app):
    from conftest import scoped
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    c = login(app, RAVI)
    sug = pid(c, "Sugar")
    s0, r0 = stock(sug["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "2 kg sugar"), (S, "44 kilo"), (C, "theek hai, de do")]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert (d["status"], d["agreement"]) == ("pending", "agreed")
    out = _say(c, cid, C, "nahi bhaiya, rehne do, nahi chahiye")
    [w] = open_decisions(c, cid)
    assert w["id"] == d["id"] and (w["status"], w["agreement"]) == ("needs_clarification", "not_agreed") and w["version"] > d["version"]
    wev = [e for e in _events(d["id"]) if (e[3] or {}).get("withdrawn")]
    assert len(wev) == 1 and wev[0][3]["utterance_id"] == out["utterance"]["id"]  # evidence: the withdrawing line
    assert _confirm(c, d).status_code == 409  # the earlier approval (old version) never applies
    assert _confirm(c, w).status_code == 422  # not agreed: only exact terms the owner states
    _say(c, cid, S, "chalo theek hai")  # later speech re-analyses: the withdrawal is applied once
    c.post(f"{BASE}/{cid}/end")
    assert len([e for e in _events(d["id"]) if (e[3] or {}).get("withdrawn")]) == 1
    assert stock(sug["id"]) == s0 and revenue() == r0 and _orders(cid) == 0
    with get_engine().connect() as conn:
        scoped(ME).extract_from_conversation(conn, "kirana", cid)
        conn.commit()
    with psycopg.connect(OWNER_URL) as o:
        agreed = o.execute("""select count(*) from sd.memories where business_id = 'kirana' and source_id = %s
                              and content ilike 'Agreed%%'""", (cid,)).fetchone()[0]
    assert agreed == 0
    q = c.get("/api/sunday/b/kirana/decisions", params={"status": "open"}).json()["items"]
    mine = [x for x in q if x["id"] == d["id"]]
    assert mine and (mine[0]["status"], mine[0]["agreement"]) == ("needs_clarification", "not_agreed")


@seeded
def test_kirana_every_transition_carries_evidence_and_old_price_approval_never_authorises_the_new_price(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg tomatoes"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [v1] = open_decisions(c, cid)
    rev_uid = _say(c, cid, S, "wait, 40 now")["utterance"]["id"]
    [v2] = open_decisions(c, cid)
    assert (v2["status"], v2["agreement"], v2["proposal"]["unit_price_paise"]) == ("needs_clarification", "revised_unaccepted", 4000)
    # an old-price approval is refused whatever form it takes
    assert _confirm(c, v1).status_code == 409
    assert _confirm(c, v1, expected_unit_price_paise=3500, expected_total_paise=3500).status_code == 409
    assert _confirm(c, v2, expected_product_id=tom["id"], expected_qty_milli=1000, expected_unit_price_paise=3500,
                    expected_total_paise=3500).status_code == 409
    acc_uid = _say(c, cid, C, "achha theek hai, 40")["utterance"]["id"]
    [v3] = open_decisions(c, cid)
    assert (v3["status"], v3["agreement"]) == ("pending", "agreed") and v3["version"] > v2["version"]
    assert _confirm(c, v3).status_code == 200
    ev = _events(v1["id"])
    acts = [e[0] for e in ev]
    assert acts[0] == "created" and "price_revised" in acts and "revision_accepted" in acts and acts[-1] == "confirmed"
    pr = next(e[3] for e in ev if e[0] == "price_revised")
    assert pr["revision"]["utterance_id"] == rev_uid and (pr["revision"]["from_price_paise"], pr["revision"]["to_price_paise"]) == (3500, 4000)
    ra = next(e[3] for e in ev if e[0] == "revision_accepted")
    assert ra["accepted_utterance_id"] == acc_uid
    assert next(e for e in ev if e[0] == "confirmed")[1] is not None
    h = c.get(f"/api/sunday/b/kirana/decisions/{v1['id']}").json()
    assert [p["action"] for p in h["price_history"]] == ["price_revised", "revision_accepted"]
    assert stock(tom["id"]) == s0 - 1000 and revenue() == r0 + 4000 and _orders(cid) == 1


@seeded
def test_kirana_redaction_rejects_open_decisions_and_never_touches_a_recorded_sale(app):
    c = login(app, RAVI)
    tom, sug = pid(c, "Tomatoes"), pid(c, "Sugar")
    cid = _new(c)
    for role, line in [(C, "1 kg tomatoes"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert _confirm(c, d).status_code == 200
    for role, line in [(C, "2 kg sugar"), (S, "44 kilo"), (C, "theek hai")]:
        _say(c, cid, role, line)
    [o] = open_decisions(c, cid)
    s_t, s_s, r0 = stock(tom["id"]), stock(sug["id"]), revenue()
    body = {"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True}
    r1 = c.post(f"{BASE}/{cid}/redact", json=body)
    r2 = c.post(f"{BASE}/{cid}/redact", json={**body, "idempotency_key": k()})
    assert r1.status_code == 200 and r2.status_code == 200 and r2.json()["replayed"]
    st = {x["id"]: x["status"] for x in c.get(f"{BASE}/{cid}").json()["decisions"]}
    assert st == {d["id"]: "confirmed", o["id"]: "rejected"}
    rej = [e for e in _events(o["id"]) if e[0] == "rejected"]
    assert len(rej) == 1 and rej[0][3]["by"] == "consent_withdrawal" and rej[0][1] is not None
    assert stock(tom["id"]) == s_t and stock(sug["id"]) == s_s and revenue() == r0 and _orders(cid) == 1
    assert _confirm(c, o).status_code == 409


@seeded
def test_kirana_withdrawn_decision_is_not_revived_by_later_speech_and_needs_the_owners_exact_terms(app):
    c = login(app, RAVI)
    sug = pid(c, "Sugar")
    s0, r0 = stock(sug["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "2 kg sugar"), (S, "44 kilo"), (C, "theek hai, de do")]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    _say(c, cid, C, "nahi bhaiya, rehne do, nahi chahiye")
    _say(c, cid, C, "achha theek hai, de do 2 kg")  # a cancelled negotiation is not silently re-agreed
    [b] = open_decisions(c, cid)
    assert b["id"] == d["id"] and (b["status"], b["agreement"]) == ("needs_clarification", "not_agreed")
    assert b["requires_explicit_terms"] and b["uncertainty"][0].startswith("Not agreed")
    assert _confirm(c, b).status_code == 422
    terms = dict(expected_product_id=sug["id"], expected_qty_milli=2000, expected_unit_price_paise=4400, expected_total_paise=8800)
    key = k()
    assert _confirm(c, b, key=key, **terms).status_code == 200
    assert _confirm(c, b, key=key, **terms).json()["replayed"]
    assert _orders(cid) == 1 and stock(sug["id"]) == s0 - 2000 and revenue() == r0 + 8800
    assert len([e for e in _events(d["id"]) if (e[3] or {}).get("withdrawn")]) == 1


# ───────────── dev18 cross_meeting entries (development data, author A7-dm18): what is missed, and where ─────────────
# Run through the real pipeline (scratchpad life7_dev18_cross.py): 0 of 7 entries produce a cross-meeting link, before
# and after round 7. The two withdraw/revise misses below originate in meeting_extract (candidate generation: the later
# line yields no decision / withdrawal at all), which this round's lifecycle work may not edit; they are recorded as
# strict xfails so the fix is visible when it lands. The conditional confirmation miss is an evidence-matching abstention
# in conditional.py, kept on purpose (precision first): the condition "Rent 40 వేల లోపల వస్తే" is met by "38 ante mana 40
# limit lopale", which shares no topic word with the condition once inflected; inferring it needs a numeric-threshold
# matcher across scripts, so the decision stays conditional and its task blocked.

def _dev18(mid):
    import datetime as dt
    import json
    from pathlib import Path

    from secondseat.sunday.meeting_extract import analyse_meeting
    d = json.loads((Path(__file__).resolve().parents[1] / "secondseat/sunday/fixtures/wovenwhale_meetings_dev18.json")
                   .read_text(encoding="utf-8"))
    m = next(x for x in d["meetings"] if x["id"] == mid)
    return analyse_meeting([{"id": i, "speaker": s, "text": t} for i, (s, t) in enumerate(m["utterances"], 1)],
                           dt.date.fromisoformat(m["date"]))


@pytest.mark.xfail(strict=True, reason="meeting_extract: a Hindi instruction cancelling an earlier meeting's decision "
                                       "('Jaipur वाला reorder, जो 6 August को ... fix किया था, उसको cancel करो') is not an "
                                       "external withdrawal; candidate generation, not the lifecycle")
def test_dev18_m11_cancel_of_an_earlier_meeting_decision_is_a_withdrawal_candidate():
    assert 1 in [w["utterance_id"] for w in _dev18("d18-m11")["external_withdrawals"]]


@pytest.mark.xfail(strict=True, reason="meeting_extract: 'हाँ, threshold 2500 कर देते हैं, आज से।' (agreeing to a new "
                                       "free-shipping threshold) yields no decision, so it cannot supersede d18-m05's 3000")
def test_dev18_m17_revised_threshold_is_a_changing_decision():
    assert any(d["utterance_id"] == 4 for d in _dev18("d18-m17")["decisions"])
