"""Round-5 independent QA regressions (conditional decisions, Ask, Kirana). Each test here reproduces a defect found in review
or pins a safeguard probed adversarially through the HTTP API."""
from __future__ import annotations

import datetime as dt

import psycopg
import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

T = dt.date(2026, 11, 17)


def run(*pairs):
    return analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)], T)


C = "If the samples look good, we're going with Jaipur."


@pytest.mark.parametrize("pairs", [
    [("A", C), ("B", "The samples will look good, I'm sure."), ("A", "Then we're going with Jaipur.")],       # forecast
    [("A", C), ("B", "Did the samples look good?"), ("A", "Then we're going with Jaipur.")],                  # question
    [("A", C), ("B", "I think the samples look good."), ("A", "Then we're going with Jaipur.")],              # hedge
    [("A", "If Ravi's samples look good, we're going with Jaipur."), ("B", "Meera's samples look good."),
     ("A", "Then we're going with Jaipur.")],                                                                  # someone else's
    [("A", "agar samples achhe aaye toh Jaipur se order karenge"), ("B", "samples kal aayenge"),
     ("A", "haan toh Jaipur se order karenge")],                                                               # hi forecast
    [("A", "samples bagunte Jaipur tho veldam"), ("B", "samples repu vastayi"), ("A", "appudu Jaipur tho veldam")],  # te
    [("A", "If orders cross 2000, we'll hire a temp helper."), ("B", "Orders by 25th November look good."),
     ("A", "Then we'll hire a temp helper.")],                                                                 # vague threshold
    [("A", "If orders cross 2000, we'll hire a temp helper."), ("B", "Orders are exactly 2000."),
     ("A", "Then yes, we'll hire a temp helper.")],                                                            # not past it
])
def test_qa_then_restatement_without_the_condition_met_is_not_an_accepted_decision(pairs):
    """Defect (QA r5): the conditional was needs_clarification, but the "then ..." restatement was ALSO listed as an accepted,
    current decision, i.e. satisfaction inferred from a forecast / question / hedge / someone else's condition / a vague
    "orders look good" for a numeric threshold."""
    r = run(*pairs)
    assert r["decisions"] == [], r["decisions"]
    k, = r["conditional_decisions"]
    assert k["status"] == "needs_clarification" and 3 in k["evidence"]


@pytest.mark.parametrize("pairs", [
    [("A", C), ("B", "The samples look good."), ("A", "Then we're going with Jaipur.")],
    [("A", "agar samples achhe aaye toh Jaipur se order karenge"), ("B", "samples achhe aa gaye"), ("A", "toh Jaipur se order karenge")],
    [("A", "samples bagunte Jaipur tho veldam"), ("B", "samples bagunnayi"), ("A", "appudu Jaipur tho veldam")],
    [("A", "If orders cross 2000, we'll hire a temp helper."), ("B", "Orders are 2150 already."), ("A", "Then yes, we'll hire a temp helper.")],
    [("A", "If orders cross 2000, we'll hire a temp helper."), ("B", "Orders crossed the mark."), ("A", "Then yes, we'll hire a temp helper.")],
])
def test_qa_explicit_confirmation_still_accepts(pairs):
    r = run(*pairs)
    k, = r["conditional_decisions"]
    assert k["status"] == "accepted" and [d["utterance_id"] for d in r["decisions"]] == [3]


# ───────────── DB / API probes ─────────────

from test_sunday_api import ANANYA, FOUNDER, OWNER_URL, RAVI, k, login, seeded  # noqa: E402
from test_sunday_meetings_intel import CREATED, make  # noqa: E402,F401
from test_sunday_meetings_intel import _cleanup  # noqa: E402,F401

B = "wovenwhale"
COND = "If the axolotl samples look good, we're going with the quokka printer for the axolotl prints."
EARLY = [("Ananya", COND), ("Ananya", "Kabir, send the axolotl purchase order to the quokka printer by tomorrow.")]


def analyse(c, cid, biz=B):
    r = c.post(f"/api/sunday/b/{biz}/conversations/{cid}/analyse")
    assert r.status_code == 200, r.text
    return r.json()


def insights(c, cid, biz=B):
    return c.get(f"/api/sunday/b/{biz}/conversations/{cid}/insights").json()


def _at(cid, started):
    with psycopg.connect(OWNER_URL) as o:
        o.execute(f"update sd.conversations set started_at = {started} where id = %s", (cid,))


def _early(c):
    a = make(c, B, "Axolotl print sync", EARLY, "2025-03-04T05:00:00+00:00")
    _at(a, "now() - interval '5 days'")
    analyse(c, a)
    return a


def _status(c, a):
    ia = insights(c, a)
    return [x["status"] for x in ia["conditional_decisions"]], \
        [x["status"] for x in ia["action_items"] if "purchase order" in x["text"]]


@seeded
def test_qa_redacting_the_confirming_meeting_does_not_leave_the_conditional_accepted(app):
    """Defect (QA r5): a later meeting confirmed the conditional; redacting that meeting (consent withdrawn) left the earlier
    conditional 'accepted' and its blocked task 'open' on evidence that no longer exists, even after re-analysis."""
    c = login(app, ANANYA)
    a = _early(c)
    b = make(c, B, "Axolotl samples back", [("Meera", "The axolotl samples came in great."),
                                             ("Ananya", "Then we're going with the quokka printer for the axolotl prints.")],
             "2025-03-11T05:00:00+00:00")
    _at(b, "now()")
    analyse(c, b)
    assert _status(c, a) == (["accepted"], ["open"])
    r = c.post(f"/api/sunday/b/{B}/conversations/{b}/redact", json={"reason": "consent withdrawn", "idempotency_key": k(), "confirm": True})
    assert r.status_code == 200, r.text
    assert _status(c, a) == (["conditional"], ["blocked"])
    k_, = insights(c, a)["conditional_decisions"]
    assert k_["resolved_by"] is None and k_["condition_evidence"] is None
    analyse(c, a)
    assert _status(c, a) == (["conditional"], ["blocked"])
    assert not any(i["source"]["conversation_id"] == a for i in c.get(f"/api/sunday/b/{B}/actions/open").json()["items"])


@seeded
def test_qa_unrelated_later_meeting_sharing_two_topic_words_does_not_confirm(app):
    """Defect (QA r5): "The axolotl stickers for the quokka stall came in great." + "Then we're going with the quokka stall for
    Diwali." in a later meeting confirmed "If the axolotl samples look good, we're going with the quokka printer ..." (the two
    lines together shared 'axolotl' and 'quokka' with it): different subject, different consequence."""
    c = login(app, ANANYA)
    a = _early(c)
    b = make(c, B, "Stall plans", [("Meera", "The axolotl stickers for the quokka stall came in great."),
                                   ("Ananya", "Then we're going with the quokka stall for Diwali.")], "2025-03-11T05:00:00+00:00")
    _at(b, "now()")
    assert analyse(c, b)["condition_resolutions"] == []
    assert _status(c, a) == (["conditional"], ["blocked"])
    # the real confirmation still works afterwards
    g = make(c, B, "Axolotl samples back", [("Meera", "The axolotl samples came in great."),
                                             ("Ananya", "Then we're going with the quokka printer for the axolotl prints.")],
             "2025-03-12T05:00:00+00:00")
    _at(g, "now() + interval '1 minute'")
    analyse(c, g)
    assert _status(c, a) == (["accepted"], ["open"])


@seeded
def test_qa_another_business_meeting_never_settles_a_conditional(app):
    c = login(app, ANANYA)
    a = _early(c)
    r = login(app, RAVI)
    m = make(r, "kirana", "Kirana axolotl", [("Ravi", "The axolotl samples came in great."),
                                               ("Ravi", "Then we're going with the quokka printer for the axolotl prints.")],
             "2025-03-11T05:00:00+00:00")
    _at(m, "now()")
    assert analyse(r, m, "kirana").get("condition_resolutions") in ([], None)
    assert _status(c, a) == (["conditional"], ["blocked"])


# ───────────── Ask: another party's business is never answered with this business's figures ─────────────

OTHER_PARTY_QS = ["How much did my neighbour's shop sell yesterday?", "What were Reliance Fresh sales last week?",
                  "How much rice did DMart sell yesterday?", "padosi ki dukaan ki bikri kitni hai?", "pakka kottu sales enti?",
                  "How are my competitor's sales doing?", "What did my brother sell at his shop yesterday?",
                  "sugar ka international price kya hai?", "What did Modi decide in the cabinet meeting?",
                  "Who is Ravi's supplier's wife?"]
GENERAL_QS = ["What is the capital of France?", "Write me a poem about rice.", "kal ka mausam kaisa hai?", "repu weather ela untundi?",
              "What is my bank balance?", "Translate hello to French", "Is it going to rain on Diwali?"]


def _spy(monkeypatch):
    from secondseat.sunday import reasoning as R
    called = []
    for name, f in list(R.HANDLERS.items()):
        if name != "unknown":
            monkeypatch.setitem(R.HANDLERS, name, (lambda f, name: lambda *a, **kw: (called.append(name), f(*a, **kw))[1])(f, name))
    return called


@seeded
@pytest.mark.parametrize("biz,who", [("kirana", RAVI), ("wovenwhale", ANANYA)])
def test_qa_other_party_questions_call_no_business_tool_through_the_route(app, monkeypatch, biz, who):
    """Defect (QA r5): these were routed to sales / product / meeting tools and answered with THIS business's own figures
    (e.g. "How much did my neighbour's shop sell yesterday?" -> "Yesterday: Rs 305 from 2 completed orders")."""
    called = _spy(monkeypatch)
    c = login(app, who)
    for q in OTHER_PARTY_QS:
        called.clear()
        r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
        assert r.status_code == 200, r.text
        a = r.json()
        assert (a["intent"], called, a["figures"], a["evidence"], a["memories"]) == ("unknown", [], [], [], []), (q, a["answer"])
        assert not any(ch.isdigit() for ch in a["answer"]), (q, a["answer"])


@seeded
def test_qa_general_questions_call_no_business_tool_through_the_route(app, monkeypatch):
    called = _spy(monkeypatch)
    c = login(app, FOUNDER)
    for q in GENERAL_QS:
        called.clear()
        a = c.post("/api/sunday/b/kirana/ask", json={"question": q}).json()
        assert (a["intent"], called, a["figures"]) == ("unknown", [], []), (q, a["answer"])


# ───────────── Kirana: a request for a lower price is never an acceptance ─────────────

from secondseat.sunday.negotiation import Utt, analyse as negotiate  # noqa: E402
from test_sunday_kirana_fixtures import CAT  # noqa: E402

CU, SK = "customer", "shopkeeper"


def neg(*turns, ended=False):
    return negotiate([Utt(i + 1, t[0], t[1], 1.0) for i, t in enumerate(turns)], CAT, ended=ended).transactions


@pytest.mark.parametrize("ask", ["konchem tagginchi ivvandi", "tagginchi ivvu", "takkuva ki ivvandi", "discount ivvandi",
                                 "konchem taggistara? ivvandi", "thoda kam karke de do", "kam karke dedo bhaiya",
                                 "kam karo na, de do"])
def test_qa_discount_request_with_a_give_verb_is_not_an_acceptance(ask):
    """Defect (QA r5): "konchem tagginchi ivvandi" ("reduce it a little and give") became an AGREED sale at the quoted 55 once
    "ivvandi" was made an acceptance word (new in r5); the Hindi "thoda kam karke de do" had the same flaw before (6eb066b)."""
    t, = neg((CU, "aidu kilolu biyyam"), (SK, "kilo 55"), (CU, ask))
    assert t.state != "AGREED" and t.agreed_price_paise is None and t.agreement != "agreed"


@pytest.mark.parametrize("turns, price", [
    ([(CU, "aidu kilolu biyyam"), (SK, "kilo 55"), (CU, "sare ivvandi")], 5500),
    ([(CU, "aidu kilolu biyyam"), (SK, "kilo 55"), (CU, "konchem tagginchi ivvandi"), (SK, "ledu, 55 final"), (CU, "sare")], 5500),
    ([(CU, "aloo ek kilo"), (SK, "40 rupaye kilo"), (CU, "thoda kam karo"), (SK, "usse kam nahi milega"), (CU, "theek hai")], 4000),
])
def test_qa_control_acceptance_after_a_discount_request_still_counts(turns, price):
    t, = neg(*turns)
    assert (t.state, t.agreed_price_paise) == ("AGREED", price)


@seeded
def test_qa_completed_sale_is_never_reopened_by_later_speech(app):
    from test_sunday_api import revenue, open_decisions, pid, stock
    from test_sunday_r4_qa import _confirm, _new, _orders, _say
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(CU, "2 kg onions"), (SK, "45"), (CU, "ok")]:
        _say(c, cid, role, line)
    oni = pid(c, "Onions")
    s0, r0 = stock(oni["id"]), revenue()
    assert _orders(cid) == 0
    [d] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == oni["id"]]
    assert _confirm(c, d, expected_unit_price_paise=4500, expected_qty_milli=2000, expected_total_paise=9000).status_code == 200
    assert _orders(cid) == 1 and revenue() == r0 + 9000 and stock(oni["id"]) == s0 - 2000
    for role, line in [(CU, "no, leave it"), (CU, "actually give the onions, 45 ok"), (SK, "sorry, 50 for onions"),
                       (CU, "konchem tagginchi ivvandi")]:
        _say(c, cid, role, line)
    assert _orders(cid) == 1 and revenue() == r0 + 9000 and stock(oni["id"]) == s0 - 2000
    assert not [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == oni["id"] and x["agreement"] == "agreed"]
    assert _confirm(c, d, expected_unit_price_paise=4500, expected_qty_milli=2000, expected_total_paise=9000).status_code in (200, 409)
    assert _orders(cid) == 1 and revenue() == r0 + 9000


def test_qa_model_layer_never_drops_the_rules_clarification_options():
    """Defect (QA r5, from the r3-contract e2e): with the encoder on, "bikri aur stock" (two topics joined: the rules offer
    three readings) became an option-less "no product named" clarification because the model voted product_question."""
    from secondseat.sunday import intent as I, lang as NL
    r = I.classify(NL.normalise("bikri aur stock"), [], "kirana")
    assert r.intent == "clarify" and len(r.options) == 3, (r.reason, r.options)
