"""Round 4 independent QA: adversarial checks of the round-4 Kirana rules (shared per-unit price, bundle inside a
multi-price turn, one acceptance covering a turn's offers, retraction after agreement, leading acceptance) and of the
product safeguards around them, through the engine and through the API (conversation -> decision -> confirm).

Each ``test_defect_*`` failed on 6f1153d (the round-4 merge) before the QA fix on r4/qa.
Typed transcripts only: nothing here measures speech recognition.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import RAVI, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_kirana_fixtures import CAT, SKU

C, S, U = "customer", "shopkeeper", "unknown"
BASE = "/api/sunday/b/kirana/conversations"


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state) for t in a.transactions]
    return ts[0]


# --------------------------------------------------------------------------- engine: false agreements (defects)
@pytest.mark.parametrize("said", [
    "is that ok? and 1 kg salt",     # the lead is a question
    "ok? and 1 kg salt",
    "not ok, and 1 kg salt",         # negated
    "ok but too costly, 1 kg salt",  # price complaint before the products
    "okay, and what about rice?",    # asking about another product, not ordering it
    "ok, and rice?",
    "theek hai, aur chawal kitna?",
])
def test_defect_leading_ok_that_is_not_an_acceptance_agrees_nothing(said):
    a = run((C, "1 kg sugar"), (S, "44"), (C, said))
    sug = one(a, "SPC-SUG")
    assert sug.state == "NEGOTIATING" and sug.agreed_price_paise is None and sug.agreement == "not_agreed"


def test_defect_bare_not_ok_is_a_refusal():
    a = run((C, "1 kg sugar"), (S, "44"), (C, "not ok"))
    assert one(a, "SPC-SUG").state == "NEGOTIATING" and one(a, "SPC-SUG").agreed_price_paise is None


@pytest.mark.parametrize("said", ["skip the bag, I have one", "skip the receipt", "ok skip"])
def test_defect_skip_without_a_product_never_withdraws_an_agreed_sale(said):
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (C, said))
    assert one(a, "VEG-ONI").state == "AGREED" and one(a, "VEG-ONI").agreed_total_paise == 4500


def test_skip_naming_the_product_still_declines_it():
    a = run((C, "1 kg onions and 1 kg potatoes"), (S, "onions 45, potatoes 40"), (C, "onions ok, skip the potatoes"))
    assert one(a, "VEG-ONI").state == "AGREED" and one(a, "VEG-POT").state == "CANCELLED"


@pytest.mark.parametrize("said", ["no, here is 500, give 455 change", "nahi bas, 500 ka note hai"])
def test_defect_no_plus_cash_after_agreement_does_not_reopen_the_sale(said):
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (S, "anything else?"), (C, said))
    t = one(a, "VEG-ONI")
    assert (t.state, t.agreed_total_paise, t.agreement) == ("AGREED", 4500, "agreed") and not t.revisions


def test_plausible_retraction_still_reopens():
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (S, "no no, 50 only"))
    t = one(a, "VEG-ONI")
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted"


# --------------------------------------------------------------------------- engine: probes that must keep holding
def test_lead_ok_accepts_only_the_latest_turns_offers_never_older_ones():
    a = run((C, "1 kg sugar"), (S, "44"), (C, "1 kg salt"), (S, "salt 20"), (C, "ok, and 1 kg dal"))
    assert one(a, "SPC-SUG").state == "NEGOTIATING" and one(a, "SPC-SAL").state == "AGREED"


def test_lead_ok_never_accepts_the_speakers_own_offer():
    a = run((C, "1 kg sugar"), (S, "44"), (C, "40"), (C, "ok, and 1 kg salt"))
    assert one(a, "SPC-SUG").state == "NEGOTIATING"
    a = run((C, "1 kg sugar"), (S, "44"), (S, "ok, and 1 kg salt?"))
    assert one(a, "SPC-SUG").state == "NEGOTIATING"


def test_both_never_reprices_an_already_agreed_product():
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (C, "1 kg potatoes"), (S, "both 40 a kilo"), (C, "ok"))
    assert one(a, "VEG-ONI").agreed_total_paise == 4500 and one(a, "VEG-POT").agreed_total_paise == 4000


def test_customer_both_counter_is_not_accepted_by_the_customer():
    a = run((C, "1 kg onions and 1 kg potatoes"), (S, "onions 45, potatoes 40"), (C, "both 35 a kilo"), (C, "ok"))
    assert all(t.state == "NEGOTIATING" and t.agreed_price_paise is None for t in a.transactions)


def test_rehne_do_after_a_multi_offer_acceptance_is_not_guessed():
    a = run((C, "1 kg onions and 1 kg potatoes"), (S, "onions 45, potatoes 40"), (C, "ok"), (C, "rehne do"))
    assert [t.state for t in a.transactions] == ["AGREED", "AGREED"] and len(a.unresolved) == 1


# --------------------------------------------------------------------------- API: safeguards around the new rules
def _say(c, cid, role, text_, conf=1.0):
    r = c.post(f"{BASE}/{cid}/utterances", json={"text": text_, "speaker_role": role, "client_key": k(),
                                                 "speaker_confidence": conf})
    assert r.status_code == 200, r.text
    return r.json()


def _new(c):
    return c.post(BASE, json={"kind": "counter", "consent": True}).json()["id"]


def _confirm(c, d, **kw):
    return c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/confirm",
                  json={"idempotency_key": kw.pop("key", k()), "expected_version": d["version"], **kw})


def _orders(cid):
    import psycopg
    from test_sunday_api import OWNER_URL
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select count(*) from sd.orders o join sd.decisions d on d.id = o.decision_id "
                         "where d.conversation_id = %s", (cid,)).fetchone()[0]


@seeded
def test_api_both_price_one_ok_two_decisions_exact_terms_idempotent_confirm(app):
    c = login(app, RAVI)
    oni, pot = pid(c, "Onions"), pid(c, "Potatoes")
    s0, r0 = (stock(oni["id"]), stock(pot["id"])), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg onions and 2 kg potatoes"), (S, "both 45 a kilo")]:
        _say(c, cid, role, line)
    assert open_decisions(c, cid) == []  # quoted prices are not accepted prices
    _say(c, cid, C, "okay")
    ds = {d["proposal"]["product_id"]: d for d in open_decisions(c, cid)}
    assert set(ds) == {oni["id"], pot["id"]}
    assert ds[pot["id"]]["proposal"]["total_paise"] == 9000 and ds[oni["id"]]["proposal"]["total_paise"] == 4500
    assert (stock(oni["id"]), stock(pot["id"])) == s0 and revenue() == r0  # agreement is not completion
    d = ds[pot["id"]]
    for bad in ({"expected_qty_milli": 1000}, {"expected_total_paise": 4500}, {"expected_product_id": oni["id"]},
                {"expected_unit_price_paise": 4000}):
        r = _confirm(c, d, **bad)
        assert r.status_code == 409, (bad, r.text)
    assert revenue() == r0
    key = k()
    first = _confirm(c, d, key=key, expected_qty_milli=2000, expected_total_paise=9000)
    assert first.status_code == 200, first.text
    again = _confirm(c, d, key=key, expected_qty_milli=2000, expected_total_paise=9000)  # retried request
    assert again.status_code == 200 and again.json()["order"]["id"] == first.json()["order"]["id"]
    assert _confirm(c, d).status_code in (409, 422)  # a second, different confirmation never sells twice
    assert revenue() == r0 + 9000 and _orders(cid) == 1
    # re-analysis after completion (another utterance, then an explicit analyse) never overwrites the completed sale
    _say(c, cid, S, "no no, 50 only")
    c.post(f"{BASE}/{cid}/analyse")
    c.post(f"{BASE}/{cid}/analyse")
    assert revenue() == r0 + 9000 and _orders(cid) == 1
    conv = c.get(f"{BASE}/{cid}").json()
    done = [d for d in conv["decisions"] if d["status"] == "confirmed"]
    assert len(done) == 1 and done[0]["proposal"]["total_paise"] == 9000


@seeded
def test_api_retraction_after_uncertain_ok_cannot_be_confirmed_at_either_price(app):
    c = login(app, RAVI)
    cid = _new(c)
    r0 = revenue()
    for role, line, conf in [(C, "1 kg onions", 1.0), (S, "45", 1.0), (U, "ok", 0.4), (S, "no no, 50 only", 1.0)]:
        _say(c, cid, role, line, conf)
    [d] = open_decisions(c, cid)
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance: the unknown "ok" never agreed
    # 45, so the card is "Not agreed" (was: needs_clarification / revised_unaccepted). Either way it can never be
    # confirmed without the exact terms (was 409 revision_not_accepted; now 422 terms_required) or at the old price
    # (409 terms_mismatch, as before).
    assert (d["status"], d["agreement"]) == ("pending", "not_agreed")
    assert _confirm(c, d).status_code == 422
    assert _confirm(c, d, expected_unit_price_paise=4500).status_code == 409
    assert revenue() == r0 and _orders(cid) == 0


@seeded
def test_api_withdrawal_after_lead_acceptance_cancels_and_sells_nothing(app):
    c = login(app, RAVI)
    cid = _new(c)
    r0 = revenue()
    for role, line in [(C, "1 kg sugar"), (S, "44"), (C, "ok, and 1 kg salt")]:
        _say(c, cid, role, line)
    sug = pid(c, "Sugar")
    [d] = [d for d in open_decisions(c, cid) if d["proposal"]["product_id"] == sug["id"]]
    _say(c, cid, C, "sugar rehne do")
    # the withdrawal cancels the sale; the card stays as "Not agreed" (owner decision 1): never confirmable without the
    # exact terms, and never on the old version
    [w] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == sug["id"]]
    assert (w["id"], w["status"], w["agreement"]) == (d["id"], "needs_clarification", "not_agreed")
    conv = c.get(f"{BASE}/{cid}").json()
    assert [t["state"] for t in conv["transactions"] if t["product_id"] == sug["id"]] == ["CANCELLED"]
    assert _confirm(c, d).status_code == 409  # old version
    r = _confirm(c, w)
    assert r.status_code == 422 and r.json()["error"]["code"] == "terms_required"
    assert revenue() == r0 and _orders(cid) == 0


@seeded
def test_api_defect_question_lead_creates_no_agreed_decision(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(C, "1 kg sugar"), (S, "44"), (C, "is that ok? and 1 kg salt")]:
        _say(c, cid, role, line)
    sug = pid(c, "Sugar")
    assert not [d for d in open_decisions(c, cid)
                if d["proposal"]["product_id"] == sug["id"] and d["agreement"] == "agreed"]


# =========================================================================== meetings (round-4 decision acts)
import datetime as _dt  # noqa: E402

from secondseat.sunday.meeting_extract import analyse_meeting  # noqa: E402

DAY = _dt.date(2026, 12, 2)  # a Wednesday


def meet(*utts):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(utts)], DAY)


@pytest.mark.parametrize("utts", [
    # reported speech carrying a plan: someone else's words, not this meeting's decision
    (("Ananya", "Rohan said we're moving the launch to January."), ("Kabir", "Interesting.")),
    (("Ananya", "Priya ne kaha ki hum Diwali sale band kar denge."), ("Kabir", "Achha.")),
    # a joke / a hope
    (("Ananya", "Ha, we'll just sell everything at 50% off and retire to Goa!"), ("Kabir", "Haha, sure.")),
    (("Ananya", "Hopefully we'll introduce gift cards next year."), ("Kabir", "Fingers crossed.")),
    # the meeting's own logistics
    (("Ananya", "Let's take a five minute break."), ("Kabir", "Sure, and let's meet again Thursday at 3.")),
    (("Ananya", "We'll continue this discussion next week."), ("Kabir", "Agreed.")),
])
def test_defect_reported_joke_hope_and_logistics_are_not_decisions(utts):
    r = meet(*utts)
    assert r["decisions"] == [], [d["text"] for d in r["decisions"]]


@pytest.mark.parametrize("utts,expect", [
    ((("Ananya", "Maybe we should raise the saree price to 4,500."), ("Kabir", "Let me think about the margins first.")), []),
    ((("Ananya", "If the supplier delays again, we'll switch to Surat mills."), ("Kabir", "Makes sense.")), []),
    ((("Ananya", "Unless sales pick up, we'll cut the ad spend next month."), ("Kabir", "Okay.")), []),
    ((("Ananya", "FabIndia is launching a gift card next month."), ("Kabir", "Hmm.")), []),
    ((("Ananya", "Are we introducing a gift card before Christmas?"), ("Kabir", "Not sure.")), []),
    ((("Ananya", "We'll introduce a gift card at 2,000 rupees before Christmas."), ("Kabir", "Good.")), [1]),
])
def test_meeting_precision_probes_hold(utts, expect):
    assert sorted(d["utterance_id"] for d in meet(*utts)["decisions"]) == expect


def test_no_owner_is_invented_from_an_unknown_capitalised_word():
    for text_ in ("Zorblax will send the lookbook by Friday.", "Myntra will send the payout by Monday.",
                  "Diwali will need extra packers by Friday."):
        assert all(a["owner"] is None for a in meet(("Ananya", text_), ("Kabir", "ok"))["action_items"]), text_
    assert all(a["due"] is None for a in meet(("Ananya", "Kabir will send the invoice by the 45th."))["action_items"])


# --------------------------------------------------------------------------- meetings through the API
_CREATED: list[str] = []


@pytest.fixture(autouse=True)
def _cleanup_meetings():
    """Meetings made here are removed afterwards so their (overdue) tasks never leak into other tests' expectations."""
    yield
    if not _CREATED:
        return
    import psycopg
    from test_sunday_api import OWNER_URL
    with psycopg.connect(OWNER_URL) as o:
        o.execute("set session_replication_role = replica")  # utterances are append-only by trigger: test-database cleanup
        for cid in _CREATED:
            for t in ("meeting_outputs", "utterances"):
                o.execute(f"delete from sd.{t} where conversation_id = %s", (cid,))
            o.execute("delete from sd.memories where source_type = 'meeting' and source_id like %s", (f"{cid}:%",))
            o.execute("delete from sd.conversations where id = %s", (cid,))
    _CREATED.clear()


def _make_meeting(c, biz, title, lines, started):
    import psycopg
    from test_sunday_api import OWNER_URL
    m = c.post(f"/api/sunday/b/{biz}/conversations", json={"kind": "meeting", "title": title, "consent": True}).json()
    for spk, text_ in lines:
        assert c.post(f"/api/sunday/b/{biz}/conversations/{m['id']}/utterances",
                      json={"text": text_, "speaker_role": "participant", "client_key": k(),
                            "speaker_label": spk}).status_code == 200
    with psycopg.connect(OWNER_URL) as o:
        o.execute("update sd.conversations set started_at = %s where id = %s", (started, m["id"]))
    _CREATED.append(m["id"])
    r = c.post(f"/api/sunday/b/{biz}/conversations/{m['id']}/analyse")
    assert r.status_code == 200, r.text
    return m["id"], r.json()


def _ask(c, q, biz="wovenwhale"):
    r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


@seeded
def test_api_withdrawn_plan_is_not_current_in_insights_memory_ask_or_overdue(app):
    from conftest import scoped
    from secondseat.db import get_engine
    from secondseat.sunday import memory_engine as ME
    from test_sunday_api import ANANYA
    c = login(app, ANANYA)
    tag = "qz" + k()[:6].lower()
    lines = [("Ananya", f"We'll introduce a {tag} gift card at 2,000 rupees before Christmas."),
             ("Kabir", f"I'll print the {tag} gift cards by 1 November."),
             ("Ananya", f"Actually, scrap the {tag} gift card, we keep things as they are.")]
    cid, ins = _make_meeting(c, "wovenwhale", f"QA {tag}", lines, "2026-10-20T05:00:00+00:00")
    assert not any("2,000" in d["text"] for d in ins["decisions"]), ins["decisions"]
    with get_engine().connect() as conn:
        scoped(ME).extract_from_meeting(conn, "wovenwhale", cid)
        conn.commit()
    # transcript search may show the spoken line (kind "utterance"); no decision or memory item may present it as current
    mem = c.get("/api/sunday/b/wovenwhale/memory", params={"q": tag}).json()["items"]
    assert not [m for m in mem if "2,000" in (m.get("text") or "") and m.get("kind") != "utterance"
                and m.get("status") not in ("outdated", "withdrawn", "superseded")], mem
    import psycopg
    from test_sunday_api import OWNER_URL
    with psycopg.connect(OWNER_URL) as o:
        rows_ = o.execute("select status, content from sd.memories where business_id = 'wovenwhale' and source_type = 'meeting' "
                          "and source_id like %s", (f"{cid}:%",)).fetchall()
    assert not [r for r in rows_ if r[0] == "active" and "2,000" in str(r[1])], rows_
    acts = c.get("/api/sunday/b/wovenwhale/actions/open").json()
    acts = acts.get("items", acts) if isinstance(acts, dict) else acts
    assert not [a for a in acts if tag in (a.get("text") or "")], "a task of a withdrawn plan is never open or overdue"
    ans = _ask(c, f"What did we decide about the {tag} gift card?")["answer"]
    assert not any(ln.lstrip("• ").lower().startswith(("decision", "decided")) and "2,000" in ln for ln in ans.splitlines()), ans


@seeded
def test_api_reported_plan_creates_no_decision_and_unknown_name_answer_invents_nothing(app):
    from test_sunday_api import ANANYA
    c = login(app, ANANYA)
    tag = "qz" + k()[:6].lower()
    _cid, ins = _make_meeting(c, "wovenwhale", f"QA rep {tag}",
                              [("Ananya", f"Rohan said we're moving the {tag} launch to January."), ("Kabir", "Interesting.")],
                              "2026-11-10T05:00:00+00:00")
    assert ins["decisions"] == []
    out = _ask(c, "What was Zorblax asked to send by Friday?")
    assert "zorblax" not in out["answer"].lower() or out["evidence"], out["answer"]
    assert out["intent"] in ("meeting_question", "clarify", "unknown")


@seeded
def test_api_meeting_ask_and_memory_never_cross_businesses(app):
    from test_sunday_api import ANANYA
    ww = login(app, ANANYA)
    tag = "qz" + k()[:6].lower()
    _make_meeting(ww, "wovenwhale", f"QA iso {tag}",
                  [("Ananya", f"We'll introduce the {tag} gift card before Christmas."), ("Kabir", "Good, agreed.")],
                  "2026-11-12T05:00:00+00:00")
    kc = login(app, RAVI)
    for q in (f"What did we decide about the {tag} gift card?", "What was decided in the last meeting?",
              "Which action items are overdue?"):
        r = kc.post("/api/sunday/b/kirana/ask", json={"question": q})
        assert r.status_code == 200 and tag not in r.json()["answer"], r.json()["answer"]
    assert kc.post("/api/sunday/b/wovenwhale/ask", json={"question": "What was decided?"}).status_code in (403, 404)
    mem = kc.get("/api/sunday/b/kirana/memory", params={"q": tag})
    assert mem.status_code == 200 and not [m for m in mem.json()["items"] if tag in (m.get("text") or "")]


# =========================================================================== Ask: unrelated questions
@pytest.mark.parametrize("q", [
    "How much cash do I have in my bank account?", "How busy is the traffic on MG road?", "How quiet is the library?",
    "Which deals are on Amazon today?", "Who is responsible for global warming?",
])
def test_defect_everyday_words_without_business_context_route_nowhere(q):
    from test_sunday_ai_regression import ReadOnly
    for biz in ("kirana", "wovenwhale"):
        out = ReadOnly(biz).ask(q, None)
        assert out["intent"] in ("unknown", "clarify") and out["figures"] == [] and "₹" not in out["answer"], (biz, q, out)


@pytest.mark.parametrize("q,intent", [
    ("Has the shop been busier or quieter lately?", "sales_change"), ("Why was Saturday so quiet?", "sales_change"),
    ("How much cash came in yesterday?", "sales_change"), ("Which counter deals are waiting on me?", "past_decisions"),
    ("Who is responsible for the vendor follow-up?", "meeting_question"),
])
def test_everyday_words_with_business_context_still_route(q, intent):
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import lang as L
    from secondseat.sunday import reasoning as RZ
    with get_engine().connect() as cx:
        set_business(cx, "kirana")
        r = RZ.route(cx, "kirana", L.normalise(q))
        cx.rollback()
    assert r.intent == intent, (q, r.intent, r.scores)


@pytest.mark.parametrize("q", ["Who won the cricket match yesterday?", "Will it rain today?", "What is 17 times 23?",
                               "kal match kaun jeeta?", "aaj baarish hogi kya?", "How do I file my GST return?",
                               "Who is the prime minister of India?", "woh wala kitne ka hai?", "How much is that one?"])
def test_unrelated_and_unresolved_questions_answer_with_no_figures(q):
    from test_sunday_ai_regression import ReadOnly
    for biz in ("kirana", "wovenwhale"):
        out = ReadOnly(biz).ask(q, None)
        assert out["intent"] in ("unknown", "clarify") and out["figures"] == [] and out["evidence"] == [], (biz, q, out)
        assert "₹" not in out["answer"], out["answer"]


def test_defect_task_of_a_plan_reverted_to_the_status_quo_is_cancelled():
    r = analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate([
        ("Ananya", "We'll introduce a gift card at 2,000 rupees before Christmas."),
        ("Kabir", "I'll print the gift cards by 1 November."),
        ("Ananya", "Actually, scrap the gift card, we keep things as they are.")])], _dt.date(2026, 10, 20))
    assert not any("2,000" in d["text"] for d in r["decisions"])
    task = next(a for a in r["action_items"] if a["utterance_id"] == 2)
    assert task["status"] == "cancelled", task
