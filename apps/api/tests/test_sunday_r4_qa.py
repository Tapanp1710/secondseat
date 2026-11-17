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
    assert (d["status"], d["agreement"]) == ("needs_clarification", "revised_unaccepted")
    assert _confirm(c, d).status_code == 409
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
