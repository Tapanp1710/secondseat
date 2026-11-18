"""Round 3, Kirana: the owner's final decision policies and negotiation correctness.

Owner decision 1: a price quoted but never agreed when the conversation ends becomes a pending decision labelled
"Not agreed" (machine-readable ``agreement = "not_agreed"``), keeps the quoted price and its evidence, changes nothing,
and can only be confirmed with the explicit terms.
Owner decision 2: a price revised after an agreement reopens the SAME decision as ``needs_clarification``
(``agreement = "revised_unaccepted"``, version + 1: every earlier approval, version or key is refused), keeps the
price-change history with evidence, and becomes an agreed pending decision again only when the customer accepts the new
price. A revision heard after the sale was confirmed changes nothing and is recorded as a clarification.
Product-less revisions ("Wait, 40 now", "ruko, ab 40", "aagandi, ippudu 40") apply only when exactly one product is
under discussion; otherwise they are unresolved and no price is applied anywhere.

Engine tests use the seeded Kirana catalogue; the API tests drive the real HTTP routes on the test database with stock
and revenue snapshots. All transcripts are synthetic.
"""
from __future__ import annotations

import threading

import psycopg
import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_kirana_fixtures import CAT, SKU

C, S, U = "customer", "shopkeeper", "unknown"
POT, ONI, TOM, RIC, APP = SKU["VEG-POT"], SKU["VEG-ONI"], SKU["VEG-TOM"], SKU["GRN-RIC"], SKU["FRU-APP"]
BASE = "/api/sunday/b/kirana"


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def txn(a, p):
    ts = [t for t in a.transactions if t.product_id == p]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli) for t in a.transactions]
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


# ───────────── engine: product-less revision ("Wait, 40 now") ─────────────

ONE_PRODUCT = {
    "en": [(C, "1 kg tomatoes please"), (S, "35"), (C, "ok"), (S, "Wait, 40 now.")],
    "hi-rom": [(C, "ek kilo tamatar"), (S, "35"), (C, "theek hai"), (S, "ruko, ab 40")],
    "hi": [(C, "एक किलो टमाटर"), (S, "35"), (C, "ठीक है"), (S, "रुको, अब 40")],
    "te-rom": [(C, "oka kilo tamata ivvandi"), (S, "muppai aidu"), (C, "sare"), (S, "aagandi, ippudu nalabhai")],
    "te": [(C, "ఒక కిలో టమాటా"), (S, "ముప్పై ఐదు"), (C, "సరే"), (S, "ఆగండి, ఇప్పుడు నలభై")],
    "mix": [(C, "1 kg tomato dena"), (S, "35 rupees"), (C, "ok bhaiya"), (S, "wait bhaiya, ab 40")],
}


@pytest.mark.parametrize("lang", list(ONE_PRODUCT))
def test_productless_revision_applies_to_the_only_agreed_product(lang):
    a = run(*ONE_PRODUCT[lang])
    t = txn(a, TOM)
    assert len(a.transactions) == 1 and a.unresolved == []
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision
    assert t.agreement == "revised_unaccepted"
    assert [(r["from_price_paise"], r["to_price_paise"], r["utterance_id"]) for r in t.revisions] == [(3500, 4000, 4)]
    assert t.revisions[0]["from_utterance_id"] == 2  # the offer that had been agreed


@pytest.mark.parametrize("lang,accept", [("en", "ok fine"), ("hi-rom", "chalo theek hai"), ("hi", "ठीक है"),
                                         ("te-rom", "sare"), ("te", "సరే"), ("mix", "chalo ok")])
def test_productless_revision_accepted_by_the_customer_is_agreed_again(lang, accept):
    a = run(*ONE_PRODUCT[lang], (C, accept))
    t = txn(a, TOM)
    assert terms(t) == ("AGREED", 1000, 4000, 4000) and t.agreement == "agreed"
    assert t.revisions[-1]["accepted_utterance_id"] == 5


TWO_AGREED = {
    "en": [(C, "1 kg tomatoes and 2 kg onions"), (S, "Tomatoes 35 a kilo, onions 45 a kilo"), (C, "Okay, fine"),
           (S, "Wait, 40 now.")],
    "hi-rom": [(C, "ek kilo tamatar aur do kilo pyaaz"), (S, "tamatar 35, pyaaz 45 kilo"), (C, "theek hai"), (S, "ruko, ab 40")],
    "te-rom": [(C, "oka kilo tamata, rendu kilolu ullipaya"), (S, "tamata muppai aidu, ullipaya nalabhai aidu kilo"),
               (C, "sare"), (S, "aagandi, ippudu nalabhai")],
}


@pytest.mark.parametrize("lang", list(TWO_AGREED))
def test_productless_revision_with_two_agreed_products_is_never_guessed(lang):
    a = run(*TWO_AGREED[lang])
    tom, oni = txn(a, TOM), txn(a, ONI)
    assert (tom.state, tom.agreed_price_paise, oni.state, oni.agreed_price_paise) == ("AGREED", 3500, "AGREED", 4500)
    assert tom.revisions == [] and oni.revisions == []
    assert all(o.price_paise != 4000 for t in a.transactions for o in t.offers)  # no price applied to any product
    [u] = a.unresolved
    assert u["utterance_id"] == 4 and u["price_paise"] == 4000 and "several products" in u["reason"]


def test_productless_correction_word_no_longer_picks_the_last_product_among_several():
    # regression: "sorry, 40" used to reopen whichever agreed product was touched last
    a = run((C, "1 kg tomatoes and 2 kg onions"), (S, "Tomatoes 35 a kilo, onions 45 a kilo"), (C, "Okay"), (S, "sorry, 40"))
    assert [terms(t)[0] for t in a.transactions] == ["AGREED", "AGREED"] and len(a.unresolved) == 1


def test_productless_revision_with_an_agreed_and_an_open_product_is_unresolved():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (C, "aur pyaaz?"), (S, "wait, 40 now"))
    assert terms(txn(a, TOM)) == ("AGREED", 1000, 3500, 3500) and txn(a, ONI).offers == []
    assert len(a.unresolved) == 1


def test_productless_revision_with_nothing_under_discussion_is_unresolved():
    a = run((C, "Good morning"), (S, "Wait, 40 now."))
    assert a.transactions == [] and len(a.unresolved) == 1 and "no product" in a.unresolved[0]["reason"]


def test_revision_on_a_single_open_negotiation_is_an_ordinary_counteroffer():
    a = run((C, "1 kg onions"), (S, "45"), (C, "40?"), (S, "ruko, ab 42"), (C, "ok"))
    assert terms(txn(a, ONI)) == ("AGREED", 1000, 4200, 4200) and txn(a, ONI).revisions == []


def test_revised_price_accepted_only_by_an_unknown_voice_is_not_agreed():
    a = run((C, "1 kg tomatoes"), (S, "35"), (C, "ok"), (S, "Wait, 40 now."), (U, "ok", 0.3))
    t = txn(a, TOM)
    assert t.agreement == "revised_unaccepted" and t.confidence <= 0.5
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance: the note
    # changed from "the revised price was accepted by an unidentified speaker; confirm it with the customer" (the
    # transaction used to be AGREED) to the unverified-acceptance note; the transaction is not agreed at all now.
    assert t.state == "NEGOTIATING" and t.needs_decision
    assert "an unidentified speaker said yes; the customer's acceptance was not established" in t.uncertainty


def test_revision_history_keeps_every_change_in_order():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, 40 now"), (C, "ok"), (S, "sorry, 42 actually"), (C, "theek hai"))
    t = txn(a, TOM)
    assert [(r["from_price_paise"], r["to_price_paise"], r["utterance_id"], r.get("accepted_utterance_id"))
            for r in t.revisions] == [(3500, 4000, 4, None), (4000, 4200, 6, 7)]
    assert terms(t) == ("AGREED", 1000, 4200, 4200)


# ───────────── engine: agreement field, withdrawals, gaps ─────────────

def test_agreement_field_for_each_outcome():
    assert txn(run((C, "1 kg rice"), (S, "55"), (C, "ok")), RIC).agreement == "agreed"
    t = txn(run((C, "2 kg sugar"), (S, "88"), (C, "80?"), ended=True), SKU["SPC-SUG"])
    assert (t.state, t.agreement, t.needs_decision) == ("NEGOTIATING", "not_agreed", True)
    assert txn(run((C, "1 kg rice"), (S, "55")), RIC).agreement == "not_agreed"


@pytest.mark.parametrize("withdrawal", ["Actually leave it, I don't want it", "nahi bhaiya, rehne do", "vaddu andi",
                                        "नहीं चाहिए", "apple rehne do"])
def test_customer_withdrawal_after_agreement_cancels_the_same_transaction(withdrawal):
    a = run((C, "1 kg apples"), (S, "180"), (C, "ok"), (C, withdrawal))
    t = txn(a, APP)  # exactly one line: never a second, separate cancelled one
    assert (t.state, t.cancel_reason, t.needs_decision, t.agreed_price_paise) == ("CANCELLED", "customer_withdrew", False, None)
    assert 4 in t.evidence


def test_withdrawal_with_two_agreed_products_is_unresolved_and_cancels_nothing():
    a = run((C, "1 kg tomatoes and 2 kg onions"), (S, "Tomatoes 35 a kilo, onions 45 a kilo"), (C, "Okay"), (C, "rehne do"))
    assert [t.state for t in a.transactions] == ["AGREED", "AGREED"] and len(a.unresolved) == 1


def test_shopkeeper_saying_rehne_do_never_withdraws_the_customer():
    a = run((C, "1 kg apples"), (S, "180"), (C, "ok"), (S, "rehne do"))
    assert txn(a, APP).state == "AGREED"


def test_partial_agreement_one_of_two_products():
    a = run((C, "1 kg potatoes and 1 kg onions"), (S, "Potatoes 40, onions 50"), (C, "Potatoes ok, onions too much"), ended=True)
    assert (txn(a, POT).agreement, txn(a, ONI).agreement) == ("agreed", "not_agreed")
    assert terms(txn(a, POT)) == ("AGREED", 1000, 4000, 4000) and txn(a, ONI).agreed_price_paise is None


@pytest.mark.parametrize("gap", ["[inaudible] rupees", "...", "*** ***", "(unclear)"])
def test_transcription_gap_fabricates_no_price(gap):
    a = run((C, "1 kg potatoes"), (S, gap), (C, "ok"))
    t = txn(a, POT)
    assert t.offers == [] and t.state == "NEGOTIATING" and t.agreed_price_paise is None and not t.needs_decision
    assert set(t.evidence) <= {1, 2, 3}


def test_missing_price_utterance_gives_no_agreement():
    a = run((C, "1 kg potatoes"), (C, "ok"), ended=True)
    t = txn(a, POT)
    assert t.offers == [] and t.agreement == "not_agreed" and "no price was stated" in t.uncertainty


@pytest.mark.parametrize("pairs,qty,unit,total", [
    ([(C, "do kilo chawal"), (S, "do sau rupaye"), (C, "ek sau assi"), (S, "ek sau nabbe"), (C, "theek hai")], 2000, 9500, 19000),
    ([(C, "aloo ek kilo do"), (S, "40"), (C, "theek hai")], 1000, 4000, 4000),
])
def test_do_as_two_hundred_and_do_as_give(pairs, qty, unit, total):
    a = run(*pairs)
    t = a.transactions[0]
    assert len(a.transactions) == 1 and terms(t) == ("AGREED", qty, unit, total)


# ───────────── through the HTTP API (DB) ─────────────

def _new(c):
    r = c.post(f"{BASE}/conversations", json={"kind": "counter", "consent": True})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _say(c, cid, role, text_, conf=1.0, key=None):
    r = c.post(f"{BASE}/conversations/{cid}/utterances",
               json={"text": text_, "speaker_role": role, "client_key": key or k(), "speaker_confidence": conf})
    assert r.status_code == 200, r.text
    return r.json()


def _conv(c, cid):
    return c.get(f"{BASE}/conversations/{cid}").json()


def _dec(c, did):
    r = c.get(f"{BASE}/decisions/{did}")
    assert r.status_code == 200, r.text
    return r.json()


def _confirm(c, d, key=None, version=None, **terms_):
    return c.post(f"{BASE}/decisions/{d['id']}/confirm",
                  json={"idempotency_key": key or k(), "expected_version": version or d["version"], **terms_})


def _shown(d):
    p = d["proposal"]
    return {"expected_product_id": p["product_id"], "expected_qty_milli": p["qty_milli"],
            "expected_unit_price_paise": p["unit_price_paise"], "expected_total_paise": p["total_paise"]}


def _orders(did):
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select count(*) from sd.orders where decision_id = %s", (did,)).fetchone()[0]


def _code(r):
    return r.json()["error"]["code"]


@seeded
def test_api_decision1_unagreed_quote_is_not_agreed_and_needs_explicit_terms(app):
    c = login(app, RAVI)
    sug = pid(c, "Sugar")
    s0, r0 = stock(sug["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "2 kg sugar"), (S, "88 rupees"), (C, "80?")]:
        _say(c, cid, role, line)
    assert open_decisions(c, cid) == []  # a quoted price is not an agreement: nothing while the conversation is live
    c.post(f"{BASE}/conversations/{cid}/end")
    [d] = open_decisions(c, cid)
    assert (d["status"], d["agreement"], d["requires_explicit_terms"]) == ("pending", "not_agreed", True)
    assert d["uncertainty"][0].startswith("Not agreed:")
    assert d["proposal"]["qty_milli"] == 2000 and d["proposal"]["total_paise"] == 8000  # the last quoted price is kept (₹80 total)
    texts = [e["text"] for e in d["evidence"]]
    assert "88 rupees" in texts and "80?" in texts and all(e["utterance_id"] for e in d["evidence"])
    assert stock(sug["id"]) == s0 and revenue() == r0

    bare = _confirm(c, d)  # version only: refused, nothing executed
    assert bare.status_code == 422 and _code(bare) == "terms_required"
    assert stock(sug["id"]) == s0 and revenue() == r0 and _orders(d["id"]) == 0
    wrong = _confirm(c, d, **{**_shown(d), "expected_unit_price_paise": 4400})
    assert wrong.status_code == 409 and _code(wrong) == "terms_mismatch" and _orders(d["id"]) == 0

    key = k()
    ok = _confirm(c, d, key=key, **_shown(d))
    assert ok.status_code == 200, ok.text
    assert ok.json()["order"]["total_paise"] == 8000
    assert stock(sug["id"]) == s0 - 2000 and revenue() == r0 + 8000
    again = _confirm(c, d, key=key, **_shown(d))  # idempotent retry
    assert again.status_code == 200 and again.json()["replayed"] and again.json()["order"]["id"] == ok.json()["order"]["id"]
    assert stock(sug["id"]) == s0 - 2000 and revenue() == r0 + 8000 and _orders(d["id"]) == 1
    conf = [h for h in _dec(c, d["id"])["history"] if h["action"] == "confirmed"]
    assert len(conf) == 1 and conf[0]["detail"]["agreement"] == "not_agreed"


@seeded
def test_api_decision2_revision_reopens_the_same_decision_and_invalidates_old_approvals(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg tomato"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [d1] = open_decisions(c, cid)
    assert (d1["status"], d1["agreement"], d1["proposal"]["unit_price_paise"]) == ("pending", "agreed", 3500)
    old_key = k()  # an approval prepared for the old terms (not yet sent)
    deferred_key = k()
    assert c.post(f"{BASE}/decisions/{d1['id']}/defer", json={"idempotency_key": deferred_key}).status_code == 200
    d1 = _dec(c, d1["id"])

    rev = _say(c, cid, S, "Wait, 40 now.")
    [d2] = open_decisions(c, cid)
    assert d2["id"] == d1["id"] and d2["version"] == d1["version"] + 1  # reopened, not duplicated
    assert (d2["status"], d2["agreement"]) == ("needs_clarification", "revised_unaccepted")
    assert d2["uncertainty"][0].startswith("Not agreed:") and "₹35 → ₹40" in d2["uncertainty"][0]
    assert d2["proposal"]["unit_price_paise"] == 4000
    [ph] = d2["price_history"]
    rev_uid = rev["utterance"]["id"]
    assert (ph["action"], ph["from_price_paise"], ph["to_price_paise"], ph["utterance_id"]) == ("price_revised", 3500, 4000, rev_uid)
    assert ph["from_utterance_id"] in [e["utterance_id"] for e in d1["evidence"]]
    assert [(t["state"], t["agreed_price_paise"]) for t in _conv(c, cid)["transactions"]] == [("NEGOTIATING", None)]

    # every old approval is refused and executes nothing
    r = _confirm(c, d1, key=old_key)  # old version
    assert r.status_code == 409 and _code(r) == "version_mismatch"
    r = _confirm(c, d2, key=old_key, **{**_shown(d2), "expected_unit_price_paise": 3500, "expected_total_paise": 3500})
    assert r.status_code == 409 and _code(r) == "terms_mismatch"  # new version but the old terms
    r = _confirm(c, d2, key=old_key)  # new version, no terms: the revised price is not agreed
    assert r.status_code == 409 and _code(r) == "revision_not_accepted"
    # owner decision 2: even the exact NEW terms cannot be approved before the customer accepts the revised price
    r = _confirm(c, d2, key=k(), **_shown(d2))
    assert r.status_code == 409 and _code(r) == "revision_not_accepted"
    r = _confirm(c, d2, key=deferred_key, **_shown(d2))  # a key already spent on another action
    assert r.status_code == 409 and _code(r) == "key_reused"
    assert stock(tom["id"]) == s0 and revenue() == r0 and _orders(d1["id"]) == 0

    acc = _say(c, cid, C, "ok fine")
    [d3] = open_decisions(c, cid)
    assert d3["id"] == d1["id"] and d3["version"] == d2["version"] + 1
    assert (d3["status"], d3["agreement"], d3["requires_explicit_terms"]) == ("pending", "agreed", False)
    assert not any(x.startswith("Not agreed") for x in d3["uncertainty"])
    assert [p["action"] for p in d3["price_history"]] == ["price_revised", "revision_accepted"]
    assert d3["price_history"][1]["accepted_utterance_id"] == acc["utterance"]["id"]
    assert stock(tom["id"]) == s0 and revenue() == r0  # agreement is not completion
    r = _confirm(c, d2, key=old_key, **_shown(d2))  # the needs_clarification version can no longer be confirmed
    assert r.status_code == 409 and _code(r) == "version_mismatch"

    key = k()
    ok = _confirm(c, d3, key=key)
    assert ok.status_code == 200 and ok.json()["order"]["total_paise"] == 4000
    assert stock(tom["id"]) == s0 - 1000 and revenue() == r0 + 4000
    again = _confirm(c, d3, key=key)
    assert again.json()["replayed"] and _orders(d1["id"]) == 1
    assert stock(tom["id"]) == s0 - 1000 and revenue() == r0 + 4000
    assert len(_conv(c, cid)["decisions"]) == 1  # one decision for the whole history


@seeded
def test_api_revision_after_the_sale_was_confirmed_changes_nothing_and_is_a_clarification(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    cid = _new(c)
    for role, line in [(C, "1 kg tomato"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert _confirm(c, d).status_code == 200
    s1, r1 = stock(tom["id"]), revenue()

    key = k()
    out = _say(c, cid, S, "Wait, 40 now.", key=key)
    assert any("after the sale was recorded" in u["reason"] for u in out["unresolved"])
    _say(c, cid, S, "Wait, 40 now.", key=key)  # a retried utterance is a duplicate
    _say(c, cid, C, "achha")                 # later speech re-analyses the conversation again
    conv = _conv(c, cid)
    assert [x["status"] for x in conv["decisions"]] == ["confirmed"] and open_decisions(c, cid) == []
    [t] = conv["transactions"]
    assert (t["state"], t["agreed_price_paise"], t["agreed_total_paise"]) == ("COMPLETED", 3500, 3500)  # sale terms frozen
    dd = _dec(c, d["id"])
    [cl] = dd["clarifications"]  # exactly one, however often the conversation is re-analysed
    assert (cl["heard_price_paise"], cl["recorded_unit_price_paise"], cl["utterance_id"]) == (4000, 3500, out["utterance"]["id"])
    assert dd["proposal"]["unit_price_paise"] == 3500 and dd["version"] == d["version"]
    assert stock(tom["id"]) == s1 and revenue() == r1 and _orders(d["id"]) == 1


@seeded
def test_api_productless_revision_with_two_agreed_products_applies_no_price(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(C, "1 kg tomatoes and 2 kg onions"), (S, "Tomatoes 35 a kilo, onions 45 a kilo"), (C, "Okay, fine")]:
        _say(c, cid, role, line)
    before = sorted((d["id"], d["version"], d["proposal"]["unit_price_paise"], d["status"]) for d in open_decisions(c, cid))
    assert len(before) == 2
    out = _say(c, cid, S, "ruko, ab 40")
    after = sorted((d["id"], d["version"], d["proposal"]["unit_price_paise"], d["status"]) for d in open_decisions(c, cid))
    assert after == before
    assert [u["price_paise"] for u in out["unresolved"]] == [4000]


@seeded
def test_api_productless_revision_in_telugu_reopens_the_only_decision(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in ONE_PRODUCT["te-rom"]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    assert (d["status"], d["agreement"], d["proposal"]["unit_price_paise"]) == ("needs_clarification", "revised_unaccepted", 4000)


@seeded
def test_api_withdrawal_after_agreement_sends_the_decision_back_as_not_agreed(app):
    c = login(app, RAVI)
    app_ = pid(c, "Apples")
    s0, r0 = stock(app_["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "ek kilo seb"), (S, "180"), (C, "theek hai")]:
        _say(c, cid, role, line)
    [d1] = open_decisions(c, cid)
    _say(c, cid, C, "nahi bhaiya, rehne do")
    _say(c, cid, C, "achha")  # re-analysis again: still one withdrawal event
    [d2] = open_decisions(c, cid)
    assert d2["id"] == d1["id"] and d2["version"] == d1["version"] + 1
    assert (d2["status"], d2["agreement"]) == ("needs_clarification", "not_agreed")
    assert d2["uncertainty"][0].startswith("Not agreed: the customer withdrew")
    assert sum(1 for h in d2["history"] if (h["detail"] or {}).get("withdrawn")) == 1
    assert [t["state"] for t in _conv(c, cid)["transactions"]] == ["CANCELLED"]
    r = _confirm(c, d1)
    assert r.status_code == 409 and _code(r) == "version_mismatch"
    r = _confirm(c, d2)
    assert r.status_code == 422 and _code(r) == "terms_required"
    assert stock(app_["id"]) == s0 and revenue() == r0


@seeded
def test_api_two_concurrent_confirms_execute_once(app):
    c1, c2 = login(app, RAVI), login(app, RAVI)
    ric = pid(c1, "Rice (Sona Masoori)")
    cid = _new(c1)
    for role, line in [(C, "1 kg rice"), (S, "55"), (C, "ok")]:
        _say(c1, cid, role, line)
    [d] = open_decisions(c1, cid)
    s0, r0 = stock(ric["id"]), revenue()
    out, barrier = [], threading.Barrier(2)

    def go(cl):
        barrier.wait()
        r = _confirm(cl, d, **_shown(d))
        out.append((r.status_code, r.json()))
    ts = [threading.Thread(target=go, args=(cl,)) for cl in (c1, c2)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    codes = sorted(s for s, _ in out)
    assert codes == [200, 409], out
    assert _code_of(next(b for s, b in out if s == 409)) in ("already_applied", "conflict")
    assert _orders(d["id"]) == 1 and stock(ric["id"]) == s0 - 1000 and revenue() == r0 + 5500


def _code_of(body):
    return body["error"]["code"]


@seeded
def test_api_decision_is_tenant_scoped(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(C, "1 kg rice"), (S, "55"), (C, "ok")]:
        _say(c, cid, role, line)
    [d] = open_decisions(c, cid)
    other = login(app, ANANYA)
    assert other.get(f"{BASE}/decisions/{d['id']}").status_code in (403, 404)
    r = other.post(f"/api/sunday/b/wovenwhale/decisions/{d['id']}/confirm", json={"idempotency_key": k(), "expected_version": d["version"]})
    assert r.status_code == 404
    assert _orders(d["id"]) == 0 and _dec(c, d["id"])["status"] == "pending"


@seeded
def test_api_unknown_speaker_stays_unknown_and_agreement_is_not_completion(app):
    c = login(app, RAVI)
    ric = pid(c, "Rice (Sona Masoori)")
    s0, r0 = stock(ric["id"]), revenue()
    cid = _new(c)
    for role, line, conf in [(C, "1 kg rice", 1.0), (S, "55", 1.0), (U, "ok", 0.3)]:
        _say(c, cid, role, line, conf)
    conv = _conv(c, cid)
    assert conv["utterances"][-1]["speaker_role"] == "unknown"
    [d] = open_decisions(c, cid)
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance: the decision is "Not agreed"
    # (was: agreed, capped, noted "speaker of the decisive turn is uncertain").
    assert d["confidence"] <= 0.5 and any("unidentified speaker" in x for x in d["uncertainty"])
    assert d["agreement"] == "not_agreed"
    assert stock(ric["id"]) == s0 and revenue() == r0
