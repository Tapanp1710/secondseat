"""Regression tests for the three Kirana negotiation patterns that were strict xfail fixtures (en-16, hi-17, en-17):

A. a bundle price said in a LATER turn ("two packets of milk and one bread" ... "hundred") is one price for every product
   named together, never the last product's price;
B. a distributive quantity ("aadha aadha kilo aloo aur pyaaz", "ek ek kilo", "do do packet", "1 kg each", Telugu
   "ara kilo choppuna") applies to every product of the turn without its own quantity;
C. the agreed product named again with a new price ("wait, tomato 40 now") revises the same sale: it reopens the
   agreement (no second sale, no silent price change) and the pending decision is refreshed, never left confirmable at the
   superseded terms.

Engine tests use the seeded Kirana catalogue (scripts/seed_sunday.py, local aliases included); the DB tests drive the real
conversations -> decisions path. All transcripts are synthetic.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_api import _enough_stock  # noqa: F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import RAVI, k, login, open_decisions, pid, revenue, seeded, stock
from test_sunday_kirana_fixtures import CAT, SKU

C, S = "customer", "shopkeeper"
POT, ONI, TOM, MLK, BRD = SKU["VEG-POT"], SKU["VEG-ONI"], SKU["VEG-TOM"], SKU["DAI-MLK"], SKU["BAK-BRD"]
BASE = "/api/sunday/b/kirana/conversations"


def run(*pairs, ended=False):
    return analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(pairs)], CAT, ended=ended)


def txn(a, p):
    ts = [t for t in a.transactions if t.product_id == p]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli) for t in a.transactions]
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


def agreed(a):
    return [t for t in a.transactions if t.state == "AGREED"]


# ───────────── A. bundle price in a later turn ─────────────

def assert_bundle(a, members, total, accepted=True):
    ts = [txn(a, p) for p in members]
    assert len(a.transactions) == len(members)
    assert len({t.bundle_id for t in ts}) == 1 and ts[0].bundle_id
    for t in ts:
        assert t.state == "NEGOTIATING" and t.bundle_total_paise == total
        assert t.agreed_price_paise is None and t.agreed_total_paise is None  # no per-product price is invented
        assert "bundle price, split not stated" in t.uncertainty
        assert t.needs_decision is accepted


@pytest.mark.parametrize("pairs", [
    [(C, "two packets of milk and one bread"), (C, "how much?"), (S, "hundred rupees"), (C, "ok")],             # en
    [(C, "do packet doodh aur ek packet bread"), (S, "sau rupaye"), (C, "theek hai")],                         # hi-rom
    [(C, "दो पैकेट दूध और एक पैकेट bread"), (S, "सौ रुपये"), (C, "ठीक है")],                                   # hi
    [(C, "rendu packetlu paalu, oka packet bread"), (S, "vanda"), (C, "sare")],                                # te-rom
    [(C, "2 packet doodh and one bread"), (S, "hundred rupaye"), (C, "ok")],                                   # mix
], ids=["en", "hi-rom", "hi", "te-rom", "mix"])
def test_a_later_price_after_several_products_is_one_bundle_price(pairs):
    a = run(*pairs)
    assert_bundle(a, [MLK, BRD], 10000)
    assert terms(txn(a, MLK))[1] == 2000 and terms(txn(a, BRD))[1] == 1000


def test_a_bundle_counteroffer_in_later_turns_is_negotiated_as_one_price():
    a = run((C, "two packets of milk and one bread"), (S, "hundred"), (C, "no, ninety"), (S, "ok"))
    assert_bundle(a, [MLK, BRD], 9000)


def test_a_bundle_price_alone_is_not_an_agreement():
    a = run((C, "two packets of milk and one bread"), (S, "hundred"))
    assert_bundle(a, [MLK, BRD], 10000, accepted=False)
    a = run((C, "two packets of milk and one bread"), (S, "hundred"), (S, "ok"))  # the shopkeeper cannot accept his own price
    assert_bundle(a, [MLK, BRD], 10000, accepted=False)


def test_a_negative_hundred_after_a_single_product_stays_that_products_price():
    a = run((C, "1 kg tomato"), (S, "hundred"), (C, "ok"))
    assert terms(txn(a, TOM)) == ("AGREED", 1000, 10000, 10000) and txn(a, TOM).bundle_id is None


def test_a_negative_named_prices_after_several_products_stay_per_product():
    a = run((C, "two packets of milk and one bread"), (S, "milk 28 each, bread 45"), (C, "ok"))
    assert terms(txn(a, MLK)) == ("AGREED", 2000, 2800, 5600)
    assert terms(txn(a, BRD)) == ("AGREED", 1000, 4500, 4500)
    assert all(t.bundle_id is None for t in a.transactions)


def test_a_negative_no_bundle_once_one_of_the_products_has_its_own_price():
    a = run((C, "1 kg aloo and 1 kg onions"), (S, "aloo 40"), (S, "45"))
    assert all(t.bundle_id is None and t.bundle_total_paise is None for t in a.transactions)


def test_a_negative_per_unit_price_after_several_products_is_not_a_bundle_total():
    a = run((C, "two packets of milk and one bread"), (S, "28 a packet"))
    assert all(t.bundle_id is None and t.bundle_total_paise is None for t in a.transactions)


# ───────────── B. distributive quantity ("each") ─────────────

@pytest.mark.parametrize("line,qty", [
    ("ek ek kilo aloo aur pyaaz", 1000),                     # hi-rom
    ("aadha-aadha kilo aloo aur pyaaz", 500),                # hi-rom, hyphenated
    ("आधा आधा किलो आलू और प्याज", 500),                      # hi (Devanagari)
    ("1 kg each of potatoes and onions", 1000),              # en
    ("potatoes and onions, half kg each", 500),              # en, quantity after the products
    ("bangaladumpa, ullipaya ara kilo choppuna", 500),       # te-rom: "choppuna" = each / at the rate of
    ("బంగాళాదుంప ఉల్లిపాయ అర కిలో చొప్పున ఇవ్వండి", 500),       # te
    ("aloo aur onions, do do kilo please", 2000),            # mix
], ids=["ek-ek", "aadha-aadha", "hi-script", "en-each", "en-each-after", "te-rom", "te", "mix"])
def test_b_one_distributive_quantity_applies_to_each_product(line, qty):
    a = run((C, line))
    assert len(a.transactions) == 2
    for p in (POT, ONI):
        t = txn(a, p)
        assert t.qty_milli == qty and t.state == "NEGOTIATING" and not t.offers
        assert "one quantity was said for several products (each)" in t.uncertainty


def test_b_do_do_packet_and_the_later_price_is_a_bundle_for_both():
    a = run((C, "do do packet doodh aur bread"), (S, "sau"), (C, "ok"))
    assert txn(a, MLK).qty_milli == 2000 and txn(a, BRD).qty_milli == 2000
    assert_bundle(a, [MLK, BRD], 10000)


def test_b_distributive_quantities_keep_prices_as_negotiated():
    a = run((C, "ek ek kilo aloo aur pyaaz"), (S, "aloo 40, pyaaz 45"), (C, "theek hai"))
    assert terms(txn(a, POT)) == ("AGREED", 1000, 4000, 4000)
    assert terms(txn(a, ONI)) == ("AGREED", 1000, 4500, 4500)


def test_b_negative_different_quantities_are_not_distributive():
    a = run((C, "aadha kilo aloo aur ek kilo pyaaz"))
    assert txn(a, POT).qty_milli == 500 and txn(a, ONI).qty_milli == 1000
    a = run((C, "aadha kilo aloo aur pyaaz"))  # said once, no "each": the onions' quantity is unknown, never copied
    assert txn(a, POT).qty_milli == 500 and txn(a, ONI).qty_milli is None


def test_b_negative_a_product_with_its_own_quantity_keeps_it():
    a = run((C, "ek ek kilo aloo aur pyaaz, do kilo tamatar"))
    assert (txn(a, POT).qty_milli, txn(a, ONI).qty_milli, txn(a, TOM).qty_milli) == (1000, 1000, 2000)


def test_b_negative_single_product_repeated_number_is_just_the_quantity():
    t = txn(run((C, "ek ek kilo aloo"), (S, "40"), (C, "ok")), POT)
    assert terms(t) == ("AGREED", 1000, 4000, 4000)
    assert not any("each" in x for x in t.uncertainty)


def test_b_negative_each_after_a_price_is_a_per_unit_price_not_a_quantity():
    a = run((C, "aloo aur pyaaz"), (S, "40 rupees each"))
    assert txn(a, POT).qty_milli is None and txn(a, ONI).qty_milli is None


# ───────────── C. revision after agreement ─────────────

def test_c_revision_reopens_the_same_sale_until_accepted_again():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, tomato 40 now, new stock"))
    t = txn(a, TOM)  # exactly one tomato transaction
    assert t.key.endswith(":1") and t.state == "NEGOTIATING"
    assert t.agreed_price_paise is None and t.agreed_total_paise is None
    assert t.needs_decision  # so the decision proposed at 35 is refreshed, never left confirmable at 35
    assert [o.price_paise for o in t.offers] == [3500, 4000]
    assert "price changed after agreement; the new price is not agreed yet" in t.uncertainty
    assert agreed(a) == []


@pytest.mark.parametrize("pairs", [
    [(C, "ek kilo tamatar"), (S, "35"), (C, "theek hai"), (S, "ruko, tamatar 40 ab, naya maal"), (C, "theek hai")],  # hi-rom
    [(C, "एक किलो टमाटर"), (S, "35"), (C, "ठीक है"), (S, "टमाटर 40"), (C, "ठीक है")],                               # hi
    [(C, "ek kilo tamata"), (S, "muppai aidu"), (C, "sare"), (S, "tamata nalabhai ippudu"), (C, "sare")],              # te-rom
    [(C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, tomato 40 rupaye now"), (C, "chalo ok")],                     # mix
], ids=["hi-rom", "hi", "te-rom", "mix"])
def test_c_revision_accepted_again_is_one_sale_at_the_new_price(pairs):
    a = run(*pairs)
    assert len(a.transactions) == 1
    assert terms(txn(a, TOM)) == ("AGREED", 1000, 4000, 4000)
    assert "price corrected after agreement (was Rs 35)" in txn(a, TOM).uncertainty


def test_c_revision_refused_and_old_price_reaccepted():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, tomato 40 now"), (C, "no, 35 only"), (S, "ok 35"))
    assert len(a.transactions) == 1 and terms(txn(a, TOM)) == ("AGREED", 1000, 3500, 3500)


def test_c_revision_bare_price_is_read_per_unit_or_total_like_any_bare_price():
    a = run((C, "2 kg aloo"), (S, "80"), (C, "ok"), (S, "wait, aloo 45 now"), (C, "ok"))
    t = txn(a, POT)
    assert t.offers[-1].basis == "per_unit" and terms(t) == ("AGREED", 2000, 4500, 9000)


def test_c_revision_cannot_be_accepted_by_the_party_that_made_it():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, tomato 40 now"), (S, "ok"))
    assert txn(a, TOM).state == "NEGOTIATING" and agreed(a) == []


def test_c_negative_a_later_price_for_a_different_product_does_not_revise_the_agreed_one():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "onion 40 now"))
    assert terms(txn(a, TOM)) == ("AGREED", 1000, 3500, 3500)
    assert txn(a, ONI).state == "NEGOTIATING" and not txn(a, ONI).needs_decision


def test_c_negative_now_without_a_price_changes_nothing():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "wait, tomato now"))
    first = next(t for t in a.transactions if t.key == f"{TOM}:1")
    assert terms(first) == ("AGREED", 1000, 3500, 3500) and first.offers[-1].price_paise == 3500
    assert agreed(a) == [first] and [t for t in a.transactions if t.needs_decision] == [first]


def test_c_negative_same_price_restated_is_not_a_revision():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (S, "tomato 35 only"))
    assert len(a.transactions) == 1 and terms(txn(a, TOM)) == ("AGREED", 1000, 3500, 3500)
    assert not any("corrected" in x for x in txn(a, TOM).uncertainty)


def test_c_negative_a_new_quantity_with_a_price_is_another_purchase_never_a_silent_change():
    a = run((C, "1 kg tomato"), (S, "35"), (C, "ok"), (C, "aur ek kilo tomato"), (S, "40"))
    ts = sorted(a.transactions, key=lambda t: t.key)
    assert [terms(t) for t in ts] == [("AGREED", 1000, 3500, 3500), ("NEGOTIATING", 1000, None, None)]


# ───────────── through the conversations -> decisions path (DB) ─────────────

def _say(c, cid, role, text_):
    r = c.post(f"{BASE}/{cid}/utterances", json={"text": text_, "speaker_role": role, "client_key": k(), "speaker_confidence": 1.0})
    assert r.status_code == 200, r.text
    return r.json()


def _new(c):
    return c.post(BASE, json={"kind": "counter", "consent": True}).json()["id"]


def _txns(c, cid):
    return c.get(f"{BASE}/{cid}").json()["transactions"]


@seeded
def test_db_revision_refreshes_the_pending_decision_and_old_terms_cannot_be_confirmed(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg tomato"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [d0] = open_decisions(c, cid)
    assert d0["proposal"]["unit_price_paise"] == 3500 and d0["proposal"]["total_paise"] == 3500

    _say(c, cid, S, "wait, tomato 40 now, new stock")
    [d1] = open_decisions(c, cid)
    assert d1["id"] == d0["id"] and d1["version"] == d0["version"] + 1  # the same decision, new terms, new version
    # owner decision 2 (round 3): the reopened decision waits for the customer's acceptance of the new price
    assert (d1["status"], d1["agreement"]) == ("needs_clarification", "revised_unaccepted")
    assert d1["proposal"]["unit_price_paise"] == 4000 and d1["proposal"]["total_paise"] == 4000
    assert any("not agreed" in x for x in d1["uncertainty"])
    ts = _txns(c, cid)
    assert [(t["state"], t["agreed_price_paise"]) for t in ts] == [("NEGOTIATING", None)]  # no second sale
    old = c.post(f"/api/sunday/b/kirana/decisions/{d0['id']}/confirm",
                 json={"idempotency_key": k(), "expected_version": d0["version"]})
    assert old.status_code == 409 and old.json()["error"]["code"] == "version_mismatch"  # old terms can never be confirmed
    stale_terms = c.post(f"/api/sunday/b/kirana/decisions/{d0['id']}/confirm",
                         json={"idempotency_key": k(), "expected_version": d1["version"], "expected_unit_price_paise": 3500})
    assert stale_terms.status_code == 409
    assert stock(tom["id"]) == s0 and revenue() == r0

    _say(c, cid, C, "ok fine")
    [d2] = open_decisions(c, cid)
    assert d2["id"] == d0["id"] and d2["proposal"]["unit_price_paise"] == 4000
    assert (d2["status"], d2["agreement"], d2["version"]) == ("pending", "agreed", d1["version"] + 1)
    assert not any("not agreed" in x for x in d2["uncertainty"])
    assert [(t["state"], t["agreed_total_paise"]) for t in _txns(c, cid)] == [("AGREED", 4000)]
    assert stock(tom["id"]) == s0 and revenue() == r0  # agreement is not a sale
    out = c.post(f"/api/sunday/b/kirana/decisions/{d2['id']}/confirm",
                 json={"idempotency_key": k(), "expected_version": d2["version"]}).json()
    assert out["order"]["total_paise"] == 4000 and revenue() == r0 + 4000


@seeded
def test_db_correction_word_after_agreement_also_refreshes_the_decision(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(C, "1 kg potatoes for 50"), (S, "60"), (C, "55"), (S, "ok 55")]:
        _say(c, cid, role, line)
    [d0] = open_decisions(c, cid)
    assert d0["proposal"]["unit_price_paise"] == 5500
    _say(c, cid, S, "sorry, 58 is the lowest")
    [d1] = open_decisions(c, cid)
    assert d1["id"] == d0["id"] and d1["version"] > d0["version"] and d1["proposal"]["unit_price_paise"] == 5800


@seeded
def test_db_bundle_in_a_later_turn_proposes_shares_summing_to_the_price(app):
    c = login(app, RAVI)
    mlk, brd = pid(c, "Milk (500 ml)"), pid(c, "Bread")
    s0, r0 = (stock(mlk["id"]), stock(brd["id"])), revenue()
    cid = _new(c)
    for role, line in [(C, "two packets of milk and one bread"), (S, "hundred")]:
        _say(c, cid, role, line)
    assert open_decisions(c, cid) == []  # a price on the table is not an agreement
    _say(c, cid, C, "ok")
    ds = open_decisions(c, cid)
    assert sorted(d["proposal"]["product_id"] for d in ds) == sorted([mlk["id"], brd["id"]])
    assert sum(d["proposal"]["total_paise"] for d in ds) == 10000
    assert all(any("bundle price" in x for x in d["uncertainty"]) for d in ds)
    assert all(t["state"] == "NEGOTIATING" and t["agreed_price_paise"] is None for t in _txns(c, cid))
    assert (stock(mlk["id"]), stock(brd["id"])) == s0 and revenue() == r0


@seeded
def test_db_distributive_quantity_creates_one_line_per_product(app):
    c = login(app, RAVI)
    cid = _new(c)
    for role, line in [(C, "aadha aadha kilo aloo aur pyaaz"), (S, "aloo 20, pyaaz 25"), (C, "ok")]:
        _say(c, cid, role, line)
    got = sorted((t["product_id"], t["state"], t["qty_milli"], t["agreed_total_paise"]) for t in _txns(c, cid))
    pot, oni = pid(c, "Potatoes")["id"], pid(c, "Onions")["id"]
    assert got == sorted([(pot, "AGREED", 500, 2000), (oni, "AGREED", 500, 2500)])
    assert sorted(d["proposal"]["qty_milli"] for d in open_decisions(c, cid)) == [500, 500]
