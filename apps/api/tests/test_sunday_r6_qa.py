"""Round-6 independent QA (Kaira): regression tests for the defects found reviewing 13f5e9c..84645df. Each failed before its
fix on r6/qa. Typed transcripts and synthetic questions written for these tests (no sealed evaluation data).

  1. Kirana: after a price revision, the customer restating the OLD (withdrawn) price ("150 ok" after "155 now") was taken as
     acceptance of the old offer -> AGREED at the withdrawn price (owner decision 2: a revised price invalidates the old one).
  2. Kirana: an offer put forward only by an unidentified voice and then accepted by the shopkeeper was AGREED (round-6
     policy: an unidentified speaker can never establish the customer's side of an agreement).
  3. Kirana: "ok, last price?" (a question for a lower price) was an acceptance (a discount request is never an acceptance).
  4. Ask: delete / approve / record / assign / move requests in Devanagari, Telugu script and English were routed to a
     business intent and answered from records instead of being refused as unsupported.
  5. Meetings: vague deadlines in Devanagari / Telugu script ("अगले हफ़्ते तक", "వచ్చే వారం", "जल्दी", "త్వరగా") were not kept
     as due_text, and "ee nela chivara lopala" was cut to "ee nela".
  6. Model store: a manifest whose "encoder" is not an object raised AttributeError out of store.load / store.status
     (unlogged; model_status() crashed) instead of "unavailable, rules only".
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import shutil

import pytest

from secondseat.sunday import intent as IC
from secondseat.sunday import lang as L
from secondseat.sunday.meeting_extract import _when, analyse_meeting
from secondseat.sunday.models import store
from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, SKU
from test_sunday_r6_ask import KIR, WW, sql_spy  # noqa: F401  (fixture)
from test_sunday_api import ANANYA, RAVI, login, seeded  # noqa: F401

C, S, U = "customer", "shopkeeper", "unknown"


def run(*turns, ended=True):
    return analyse([Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)], CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1
    return ts[0]


# ───────────── 1. a withdrawn (pre-revision) price can never be accepted ─────────────

@pytest.mark.parametrize("said", ["150 ok", "ok 150", "theek hai, 150", "sare, nuta yabhai"])
def test_restating_the_old_price_after_a_revision_is_not_an_acceptance(said):
    t = one(run((C, "1 kg toor dal"), (S, "150"), (C, "ok"), (S, "sorry 155 now"), (C, said)), "PUL-TOO")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision
    assert t.agreement == "revised_unaccepted"


def test_after_a_revision_the_new_price_or_an_accepted_counter_still_agree():
    t = one(run((C, "1 kg toor dal"), (S, "150"), (C, "ok"), (S, "sorry 155 now"), (C, "ok")), "PUL-TOO")
    assert (t.state, t.agreed_price_paise) == ("AGREED", 15500)
    # the customer's old-price counter accepted by the shopkeeper is a new agreement at that price
    t = one(run((C, "1 kg toor dal"), (S, "150"), (C, "ok"), (S, "sorry 155 now"), (C, "150 ok"), (S, "chalo 150 ok")),
            "PUL-TOO")
    assert (t.state, t.agreed_price_paise) == ("AGREED", 15000)


# ───────────── 2. an unidentified voice's offer never stands in for the customer ─────────────

@pytest.mark.parametrize("turns", [
    [(C, "1 kg sugar"), (U, "42 do", 0.95), (S, "haan theek hai")],
    [(C, "1 kg sugar"), (S, "44"), (U, "42 me do", 0.9), (S, "ok 42")],
    [(C, "ek kilo cheeni"), (S, "44"), (U, "42 kar do", 0.99), (S, "theek hai")],
])
def test_shopkeeper_accepting_an_unidentified_voices_offer_is_not_an_agreement(turns):
    t = one(run(*turns), "SPC-SUG")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision


def test_the_identified_customer_accepting_an_unidentified_quote_still_agrees():
    t = one(run((C, "1 kg sugar"), (U, "44", 0.95), (C, "ok")), "SPC-SUG")
    assert (t.state, t.agreed_price_paise) == ("AGREED", 4400)


# ───────────── 3. asking for the last / best price is a discount request ─────────────

@pytest.mark.parametrize("said", ["ok, last price?", "theek hai, aakhri kitna?", "sare, last entha?", "ok, best price?",
                                  "fine, final price?"])
def test_asking_for_the_last_price_is_never_an_acceptance(said):
    t = one(run((C, "1 kg onions"), (S, "45"), (C, said)), "VEG-ONI")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None, said


def test_a_shopkeepers_last_price_statement_is_still_an_offer_the_customer_can_accept():
    t = one(run((C, "1 kg onions"), (S, "45"), (C, "40"), (S, "42 last price"), (C, "ok")), "VEG-ONI")
    assert (t.state, t.agreed_price_paise) == ("AGREED", 4200)


# ───────────── 4. Ask: action requests in every language are refused (unsupported), never answered from data ─────────────

ACTIONS = [
    ("kirana", "कल की बिक्री डिलीट करो"), ("kirana", "पीओ को मंज़ूर कर दो"), ("kirana", "पुराना सौदा हटाओ"),
    ("kirana", "నిన్నటి అమ్మకం తొలగించు"), ("kirana", "PO ని ఆమోదించు"), ("kirana", "ఆ డీల్ రద్దు చేయండి"),
    ("kirana", "nin'na sale tolaginchu"), ("kirana", "record a sale of 2 kg onions"),
    ("wovenwhale", "assign the fabric task to Meera"), ("wovenwhale", "move the deadline to next friday"),
]


@pytest.mark.parametrize("biz,q", ACTIONS)
def test_action_requests_in_every_script_are_unsupported(biz, q):
    n = L.normalise(q)
    pre = IC.prescope(n)
    assert pre is not None and pre.scope == "unsupported", q
    v = IC.classify(n, KIR if biz == "kirana" else WW, biz)
    assert v.scope == "unsupported" and v.intent == "unknown", (q, v.intent, v.scope)


@pytest.mark.parametrize("biz,q,intent", [
    ("kirana", "record of sales last week", "sales_change"), ("kirana", "कौन सा सौदा रद्द हुआ", "past_decisions"),
    ("wovenwhale", "who should I assign the fabric task to", "meeting_question"),
    ("wovenwhale", "which tasks were moved", "meeting_question"),
])
def test_read_questions_with_the_same_words_stay_business(biz, q, intent):
    v = IC.classify(L.normalise(q), KIR if biz == "kirana" else WW, biz)
    assert v.scope == "business" and v.intent == intent, (q, v.intent, v.scope)


@seeded
@pytest.mark.parametrize("q", ["कल की बिक्री डिलीट करो", "నిన్నటి అమ్మకం తొలగించు"])
def test_script_delete_request_reads_no_records_through_http(app, sql_spy, q):  # noqa: F811
    c = login(app, RAVI)
    sql_spy.stmts.clear()
    out = c.post("/api/sunday/b/kirana/ask", json={"question": q}).json()
    assert out["scope"] == "unsupported" and "Nothing was changed" in out["answer"], out
    assert sql_spy.record_reads() == [] and out["figures"] == [] and out["evidence"] == []


# ───────────── 5. vague deadlines in Devanagari / Telugu script keep due_text ─────────────

T = dt.date(2026, 11, 17)


@pytest.mark.parametrize("text,expr", [
    ("Meera, अगले हफ़्ते तक samples bhej dena.", "अगले हफ़्ते तक"),
    ("Ravi, వచ్చే వారం samples pampinchu.", "వచ్చే వారం"),
    ("Main samples जल्दी bhej dungi.", "जल्दी"),
    ("Nenu samples త్వరగా pampistanu.", "త్వరగా"),
])
def test_script_vague_deadline_is_kept_verbatim_and_never_a_date(text, expr):
    a, = analyse_meeting([{"id": 1, "speaker": "Ananya" if "," in text else "Meera", "text": text}], T)["action_items"]
    assert a["due"] is None and a["due_text"] == expr


@pytest.mark.parametrize("text,expr", [
    ("రవి ఈ నెల చివర లోపల చేస్తాడు.", "ఈ నెల చివర లోపల"), ("Ravi ee nela chivara lopala chestadu.", "ee nela chivara lopala"),
    ("रवि अगले हफ्ते तक भेज देगा।", "अगले हफ्ते तक"), ("दिवाली से पहले रवि भेज देगा।", "दिवाली से पहले"),
    ("రవి వచ్చే నెలలోపు ఇస్తాడు", "వచ్చే నెలలోపు"),
])
def test_script_vague_expressions(text, expr):
    assert _when(text, T) == (None, expr)


def test_script_words_that_only_contain_a_vague_word_are_not_deadlines():
    assert _when("इसमें जल्दबाज़ी नहीं", T) == (None, None)


# ───────────── 6. a malformed manifest is "unavailable", logged, never an exception ─────────────

def test_manifest_with_a_non_object_encoder_is_unavailable(tmp_path, caplog):
    arrays = {"w": __import__("numpy").zeros((2, 2), "float32")}
    store.write("qa_kind", "qa-enc", arrays, {"script_version": "v1", "encoder": {"repo": "r", "revision": "x", "file": "f"}},
                root=tmp_path)
    npz, man = store.paths("qa_kind", "qa-enc", tmp_path)
    m = json.loads(man.read_text(encoding="utf-8"))
    m["encoder"] = "r@x"
    man.write_text(json.dumps(m), encoding="utf-8")
    store._logged.discard(str(npz))
    with caplog.at_level(logging.WARNING):
        with pytest.raises(store.ArtifactError):
            store.load("qa_kind", "qa-enc", script_version="v1", encoder={"repo": "r", "revision": "x", "file": "f"},
                       root=tmp_path)
    assert any("unavailable" in r.getMessage() for r in caplog.records)
    shutil.rmtree(tmp_path, ignore_errors=True)


@seeded
def test_api_old_price_restated_after_a_revision_never_agrees_or_completes(app):
    from test_sunday_api import open_decisions, pid, revenue, stock
    from test_sunday_r4_qa import _confirm, _new, _orders, _say
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg tomatoes"), (S, "35"), (C, "ok"), (S, "wait, 40 now"), (C, "35 ok")]:
        _say(c, cid, role, line)
    [d] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == tom["id"]]
    assert (d["status"], d["agreement"]) == ("needs_clarification", "revised_unaccepted"), d
    for price in (3500, 4000):  # neither the withdrawn price nor the unaccepted new one completes a sale
        assert _confirm(c, d, expected_product_id=tom["id"], expected_qty_milli=1000, expected_unit_price_paise=price,
                        expected_total_paise=price).status_code in (409, 422)
    assert stock(tom["id"]) == s0 and revenue() == r0 and _orders(cid) == 0
