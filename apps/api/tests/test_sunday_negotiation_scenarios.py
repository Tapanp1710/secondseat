"""Scenario suite for the deterministic negotiation extractor (14 scenarios + adversarial inputs).

Each scenario is run with several phrasings (English + Hinglish).  Agreement is never COMPLETED.
"""
import time

import pytest

from secondseat.sunday.negotiation import CatalogueItem, Utt, analyse

CAT = [
    CatalogueItem(1, "potato", ["potato", "potatoes", "aloo", "alu"], "kg", 4000),
    CatalogueItem(2, "rice", ["chawal", "rice"], "kg", 7000),
    CatalogueItem(3, "onion", ["pyaaz", "pyaz", "onions"], "kg", 3000),
    CatalogueItem(4, "milk", ["doodh"], "l", 6000),
    CatalogueItem(5, "biscuit", ["biscuits"], "pack", 1000),
]
C, S, U = "customer", "shopkeeper", "unknown"


def conv(*pairs, conf=None):
    return [Utt(i + 1, r, t, (conf or {}).get(i + 1, 1.0)) for i, (r, t) in enumerate(pairs)]


def run(pairs, ended=False, conf=None):
    return analyse(conv(*pairs, conf=conf), CAT, ended=ended)


def one(a):
    assert len(a.transactions) == 1, a.transactions
    return a.transactions[0]


def by_product(a, pid):
    r = [t for t in a.transactions if t.product_id == pid]
    assert len(r) == 1, r
    return r[0]


def seq(t):
    return [(o.by, o.price_paise, o.utterance_id) for o in t.offers]


def has(t, word):
    return any(word in x for x in t.uncertainty)


# --------------------------------------------------------------------------- #
# 1. customer 50 -> shopkeeper 60 -> customer 55 -> shopkeeper accepts => AGREED 55
# --------------------------------------------------------------------------- #
S1 = [
    [(C, "I need one kg of potatoes for 50 rupees"), (S, "It is 60"), (C, "55?"), (S, "Okay, 55")],
    [(C, "1 kg potatoes Rs 50"), (S, "no sir 60 rupees"), (C, "Rs 55 final"), (S, "ok deal")],
    [(C, "ek kilo aloo 50 rupaye mein dedo"), (S, "60 lagega"), (C, "55 kar do"), (S, "theek hai")],
    [(C, "potatoes 1 kg ₹50"), (S, "₹60"), (C, "₹55"), (S, "done")],
]


@pytest.mark.parametrize("pairs", S1)
def test_s1_counter_then_accept(pairs):
    a = run(pairs)
    t = one(a)
    assert t.state == "AGREED"
    assert t.product_id == 1 and t.qty_milli == 1000
    assert t.agreed_price_paise == 5500 and t.agreed_total_paise == 5500
    assert [(o.by, o.price_paise) for o in t.offers] == [("customer", 5000), ("shopkeeper", 6000), ("customer", 5500)]
    assert [o.utterance_id for o in t.offers] == [1, 2, 3]
    assert t.evidence == [1, 2, 3, 4] or set(t.evidence) == {1, 2, 3, 4}
    assert t.needs_decision and t.state != "COMPLETED"
    assert t.confidence >= 0.8 and t.uncertainty == []


# --------------------------------------------------------------------------- #
# 2. shopkeeper agrees, then corrects
# --------------------------------------------------------------------------- #
S2_BASE = [(C, "1 kg potatoes for 50"), (S, "60"), (C, "55")]


@pytest.mark.parametrize("tail", [
    [(S, "ok 55... sorry, 58 is the lowest")],
    [(S, "ok 55"), (S, "sorry, 58 is the lowest")],
    [(S, "theek hai 55... galti ho gayi, 58 lagega")],
])
def test_s2_correction_reopens(tail):
    a = run(S2_BASE + tail)
    t = one(a)
    assert t.state == "NEGOTIATING", t
    assert t.agreed_price_paise is None and t.agreed_total_paise is None
    # Reopened after an agreement made in an EARLIER turn (tail1): it keeps asking for a decision so the decision already
    # proposed at 55 is refreshed to the unagreed 58 (marked as not agreed) instead of staying confirmable at 55.
    # A correction inside the accepting turn (tail0, tail2) never agreed, so it asks for nothing.
    assert t.needs_decision == (len(tail) == 2)
    assert has(t, "correct")
    assert t.offers[-1].price_paise == 5800 and t.offers[-1].by == "shopkeeper"
    assert t.confidence <= 0.5


@pytest.mark.parametrize("tail", [
    [(S, "ok 55... sorry, 58 is the lowest"), (C, "okay fine")],
    [(S, "ok 55"), (S, "sorry, 58 is the lowest"), (C, "theek hai")],
])
def test_s2_agreed_only_after_customer_accepts_new_price(tail):
    t = one(run(S2_BASE + tail))
    assert t.state == "AGREED"
    assert t.agreed_price_paise == 5800 and t.agreed_total_paise == 5800
    assert has(t, "correct")
    assert t.offers[-1].utterance_id == len(S2_BASE) + len(tail) - 1


def test_s2_correction_then_walkaway_is_not_55():
    a = run(S2_BASE + [(S, "ok 55... sorry, 58 is the lowest"), (C, "no, bye")], ended=True)
    t = one(a)
    assert t.state == "CANCELLED" and t.agreed_price_paise is None


# --------------------------------------------------------------------------- #
# 3. quantity changes mid-negotiation
# --------------------------------------------------------------------------- #
def test_s3_qty_change_per_unit_price_uses_final_qty():
    t = one(run([(C, "1 kg potatoes"), (S, "55 per kg"), (C, "make it 2 kg, ok")]))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_price_paise == 5500 and t.agreed_total_paise == 11000
    assert all(o.basis == "per_unit" for o in t.offers)
    assert t.confidence < 0.9


def test_s3_qty_change_hinglish():
    t = one(run([(C, "ek kilo aloo"), (S, "55 rupaye kilo"), (C, "do kilo kar do, theek hai")]))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_price_paise == 5500 and t.agreed_total_paise == 11000


def test_s3_new_total_for_new_quantity():
    t = one(run([(C, "1 kg potatoes for 50"), (S, "60"), (C, "2 kg for 100"), (S, "ok")]))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_total_paise == 10000 and t.agreed_price_paise == 5000
    assert [o.price_paise for o in t.offers] == [5000, 6000, 10000]


def test_s3_total_not_reconfirmed_for_new_qty_is_flagged():
    t = one(run([(C, "1 kg potatoes for 50"), (S, "60"), (C, "ok make it 2 kg")]))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_price_paise == 6000 and t.agreed_total_paise == 12000
    assert has(t, "not re-confirmed")
    assert t.confidence <= 0.6


def test_s3_qty_changed_without_acceptance_stays_negotiating():
    t = one(run([(C, "aloo 1 kg 50 mein"), (S, "60 lagega"), (C, "2 kg kar do")], ended=True))
    assert t.state == "NEGOTIATING" and t.qty_milli == 2000
    assert t.needs_decision and has(t, "final price was not agreed")
    assert has(t, "not comparable")


# --------------------------------------------------------------------------- #
# 4. two products with one total price
# --------------------------------------------------------------------------- #
S4 = [
    [(C, "1 kg potatoes and 2 kg onions for 150"), (S, "ok")],
    [(C, "1 kg aloo aur 2 kg pyaaz 150 mein"), (S, "theek hai")],
    [(S, "take 1 kg potatoes and 2 kg onions for Rs 150"), (C, "okay")],
]


@pytest.mark.parametrize("pairs", S4)
def test_s4_bundle_is_honest(pairs):
    a = run(pairs)
    p, o = by_product(a, 1), by_product(a, 3)
    assert (p.qty_milli, o.qty_milli) == (1000, 2000)
    for t in (p, o):
        assert t.state == "NEGOTIATING"  # never AGREED: no per-product price was stated
        assert t.agreed_price_paise is None and t.agreed_total_paise is None
        assert t.bundle_total_paise == 15000
        assert has(t, "bundle price, split not stated")
        assert t.needs_decision  # bundle accepted -> a human decides the split
        assert t.confidence <= 0.5
        assert 1 in t.evidence and 2 in t.evidence
        assert t.offers == []  # no invented per-product offer
    assert p.bundle_id == o.bundle_id and p.bundle_id


def test_s4_bundle_not_accepted_needs_no_decision_until_end():
    a = run([(C, "1 kg potatoes and 2 kg onions for 150"), (S, "170")])
    for t in a.transactions:
        assert t.state == "NEGOTIATING" and not t.needs_decision and t.bundle_total_paise == 17000
    a = run([(C, "1 kg potatoes and 2 kg onions for 150"), (S, "170")], ended=True)
    assert all(t.needs_decision and has(t, "final price was not agreed") for t in a.transactions)


def test_s4_separate_prices_are_not_a_bundle():
    a = run([(C, "1 kg potatoes 50 and 2 kg onions 80")])
    assert all(t.bundle_id is None for t in a.transactions)
    assert [o.price_paise for o in by_product(a, 1).offers] == [5000]
    assert [o.price_paise for o in by_product(a, 3).offers] == [8000]


def test_s4_bundle_customer_leaves():
    a = run([(C, "1 kg potatoes and 2 kg onions for 150"), (S, "170"), (C, "nahi chahiye")])
    assert all(t.state == "CANCELLED" for t in a.transactions)


# --------------------------------------------------------------------------- #
# 5. customer rejects final offer and leaves
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("last,reason", [
    ("no that is too much, bye", "customer_left"),
    ("nahi chahiye", "customer_declined"),
    ("leave it, I will go elsewhere", "customer_declined"),
    ("bahut zyada hai, chalta hu", "customer_left"),
])
def test_s5_reject_and_leave(last, reason):
    a = run([(C, "1 kg potatoes for 50"), (S, "60 is my last price"), (C, last)])
    t = one(a)
    assert t.state == "CANCELLED" and t.cancel_reason in (reason, "customer_left", "customer_declined")
    assert t.agreed_price_paise is None and t.agreed_total_paise is None
    assert not t.needs_decision
    assert t.evidence[-1] == 3


# --------------------------------------------------------------------------- #
# 6. not available
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("line", [
    "not available today", "aloo stock nahi hai", "potatoes are out of stock", "aloo khatam ho gaya", "nahi hai",
])
def test_s6_out_of_stock(line):
    t = one(run([(C, "1 kg potatoes"), (S, line)]))
    assert t.state == "CANCELLED" and t.cancel_reason == "out_of_stock"
    assert has(t, "not available") and not t.needs_decision and t.agreed_price_paise is None


def test_s6_one_product_out_of_stock_other_continues():
    a = run([(C, "1 kg potatoes and 1 kg rice"), (S, "potatoes available 40, rice nahi hai")])
    assert by_product(a, 2).state == "CANCELLED"
    assert by_product(a, 1).state == "NEGOTIATING"


def test_s6_customer_saying_nahi_hai_is_not_stock():
    t = one(run([(C, "1 kg potatoes"), (S, "60"), (C, "mere paas paise nahi hai")]))
    assert t.state == "NEGOTIATING"


def test_s6_priced_nahi_hai_is_not_stock():
    t = one(run([(C, "1 kg potatoes for 50"), (S, "60 se kam nahi hai")]))
    assert t.state == "NEGOTIATING" and t.cancel_reason is None


# --------------------------------------------------------------------------- #
# 7. discount request, no number
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("ask", [
    "thoda kam karo", "discount do", "kuch kam kar do", "can you do a little less?", "give me a discount please",
    "Can you do a little less?",
])
def test_s7_discount_without_number(ask):
    t = one(run([(C, "2 kg rice"), (S, "55 per kilo"), (C, ask)]))
    assert t.state == "NEGOTIATING"
    assert [(o.by, o.price_paise) for o in t.offers] == [("shopkeeper", 5500)]
    assert t.agreed_price_paise is None
    assert has(t, "discount")
    assert t.qty_milli == 2000


def test_s7_whisper_regression_do_is_a_verb():
    a = run([(C, "Two kilos of rice, please."), (S, "55 per kilo."), (C, "Can you do a little less?"),
             (U, "Let me see.")], ended=True)
    t = one(a)
    assert t.product_id == 2 and t.qty_milli == 2000 and t.state == "NEGOTIATING"
    assert [(o.by, o.price_paise, o.basis) for o in t.offers] == [("shopkeeper", 5500, "per_unit")]
    assert t.needs_decision and has(t, "final price was not agreed")
    assert t.agreed_price_paise is None


@pytest.mark.parametrize("line", ["do you have onions", "I do not want that", "what do you have", "so can you do 50"])
def test_s7_english_do_collisions(line):
    a = run([(C, line)])
    for t in a.transactions:
        assert not any(o.price_paise == 200 for o in t.offers)


def test_s7_can_you_do_50_is_a_price():
    t = one(run([(C, "1 kg potatoes"), (S, "60"), (C, "can you do 50?")]))
    assert [o.price_paise for o in t.offers] == [6000, 5000]


def test_s7_hindi_do_still_a_number():
    t = one(run([(C, "do kilo chawal"), (S, "pachaas rupaye kilo")]))
    assert t.qty_milli == 2000 and t.offers[0].price_paise == 5000 and t.offers[0].basis == "per_unit"
    t = one(run([(C, "chawal do kilo"), (S, "hundred rupees")]))
    assert t.qty_milli == 2000


# --------------------------------------------------------------------------- #
# 8. shopkeeper bundle offer ("take 2 kg for 100")
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("pairs", [
    [(S, "take 2 kg potatoes for 100"), (C, "ok")],
    [(S, "2 kg aloo 100 mein le lo"), (C, "theek hai")],
    [(S, "do kilo aloo sau rupaye mein"), (C, "chalo")],
    [(S, "2 kg potatoes Rs 100 only"), (C, "deal")],
])
def test_s8_shopkeeper_quantity_deal(pairs):
    t = one(run(pairs))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_total_paise == 10000 and t.agreed_price_paise == 5000
    assert seq(t) == [("shopkeeper", 10000, 1)]
    assert set(t.evidence) == {1, 2}


# --------------------------------------------------------------------------- #
# 9. interleaved conversations
# --------------------------------------------------------------------------- #
def test_s9_overlapping_customers_no_cross_contamination():
    a = run([
        (C, "1 kg potatoes for 50"),
        (S, "potatoes 60"),
        (C, "2 kg onions kitne ka"),
        (S, "onions 40 per kg"),
        (C, "potatoes 55"),
        (S, "ok potatoes 55"),
        (C, "onions 35 per kg"),
        (S, "onions ok 35 per kg"),
    ])
    p, o = by_product(a, 1), by_product(a, 3)
    assert p.state == "AGREED" and p.agreed_total_paise == 5500 and p.qty_milli == 1000
    assert [x.price_paise for x in p.offers] == [5000, 6000, 5500]
    assert [x.utterance_id for x in p.offers] == [1, 2, 5]
    assert o.state == "AGREED" and o.agreed_price_paise == 3500 and o.agreed_total_paise == 7000
    assert o.qty_milli == 2000
    assert [x.price_paise for x in o.offers] == [4000, 3500] and all(x.basis == "per_unit" for x in o.offers)
    assert set(p.evidence).isdisjoint({3, 4, 7, 8}) and set(o.evidence).isdisjoint({1, 2, 5, 6})
    assert {t.key for t in a.transactions} == {"1:1", "3:1"}


def test_s9_hinglish_interleave_keys_stable_over_prefixes():
    pairs = [
        (C, "ek kilo aloo 50 mein"), (S, "aloo 60"), (C, "do kilo chawal kitne ka"), (S, "chawal 70 kilo"),
        (C, "aloo 55"), (S, "aloo theek hai 55"),
    ]
    full = run(pairs)
    p, r = by_product(full, 1), by_product(full, 2)
    assert p.state == "AGREED" and p.agreed_total_paise == 5500
    assert r.state == "NEGOTIATING" and r.qty_milli == 2000 and [x.price_paise for x in r.offers] == [7000]
    for n in range(1, len(pairs) + 1):
        a = run(pairs[:n])
        for t in a.transactions:
            assert t.key in {"1:1", "2:1"}
    assert [t.key for t in run(pairs[:4]).transactions] == ["1:1", "2:1"]


# --------------------------------------------------------------------------- #
# 10. product unclear
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("pairs", [
    [(C, "give me that one"), (S, "60"), (C, "ok")],
    [(C, "woh wala 2 kg"), (S, "100"), (C, "ok")],
    [(C, "2 kg sugar for 100"), (S, "ok")],
    [(C, "do kilo cheeni 100 mein"), (S, "theek hai")],
])
def test_s10_no_product_invented(pairs):
    a = run(pairs)
    assert a.transactions == []
    assert a.unresolved, "unclear mention must be reported"
    assert all(u["utterance_id"] >= 1 and u["reason"] for u in a.unresolved)


def test_s10_unresolved_carries_what_was_heard():
    a = run([(C, "woh wala 2 kg")])
    assert a.unresolved[0]["utterance_id"] == 1 and a.unresolved[0]["qty_milli"] == 2000


def test_s10_unknown_product_does_not_pollute_open_txn():
    a = run([(C, "1 kg potatoes for 50"), (S, "60"), (C, "and 2 kg sugar")])
    t = one(a)
    assert t.qty_milli == 1000 and seq(t) == [("customer", 5000, 1), ("shopkeeper", 6000, 2)]
    assert [u["utterance_id"] for u in a.unresolved] == [3]


def test_s10_demonstrative_with_single_open_txn_is_flagged_assumption():
    t = one(run([(C, "1 kg potatoes"), (S, "60"), (C, "woh wala theek hai")]))
    assert t.state == "AGREED" and has(t, "product not named")


def test_s10_demonstrative_with_two_open_txns_is_unresolved():
    a = run([(C, "1 kg potatoes and 1 kg rice"), (S, "ok"), (C, "woh wala 2 kg")])
    assert a.unresolved and all(t.qty_milli == 1000 for t in a.transactions)


# --------------------------------------------------------------------------- #
# 11. price unclear
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("line", [
    "fifty... or sixty, whatever", "pachaas ya saath, jo bhi", "50-60 jo bhi", "fifty or sixty",
])
def test_s11_unclear_price(line):
    a = run([(C, "1 kg potatoes"), (S, line), (C, "ok")], ended=True)
    t = one(a)
    assert t.offers == [] and t.state == "NEGOTIATING"
    assert has(t, "unclear") and t.confidence <= 0.5
    assert t.agreed_price_paise is None and t.needs_decision


def test_s11_unclear_quantity():
    t = one(run([(C, "do ya teen kilo aloo")]))
    assert t.qty_milli is None and has(t, "quantity unclear")


# --------------------------------------------------------------------------- #
# 12. shopkeeper not confidently identified
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("pairs,conf", [
    ([(C, "1 kg potatoes"), (S, "60"), (C, "ok")], {2: 0.4}),
    ([(C, "1 kg potatoes"), (S, "60"), (C, "ok")], {3: 0.3}),
    ([(C, "1 kg potatoes"), (U, "60"), (C, "ok")], None),
    # ([(C, "1 kg potatoes for 50"), (S, "60"), (C, "55"), (U, "ok")], None): moved to
    # test_s12_unidentified_voice_never_accepts below (Round-6 owner policy override: an unidentified speaker can never establish customer acceptance).
    ([(C, "1 kg potatoes for 50"), (S, "60"), (C, "55"), (S, "ok")], {4: 0.5}),
])
def test_s12_uncertain_speaker_caps_confidence(pairs, conf):
    a = run(pairs, conf=conf)
    t = one(a)
    assert t.state == "AGREED"
    assert t.confidence <= 0.5
    assert has(t, "uncertain")


def test_s12_unidentified_voice_never_accepts():
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance (was: AGREED, capped).
    a = run([(C, "1 kg potatoes for 50"), (S, "60"), (C, "55"), (U, "ok")])
    t = one(a)
    assert t.state == "NEGOTIATING" and t.needs_decision and t.confidence <= 0.5 and has(t, "unidentified")
    assert [u["utterance_id"] for u in a.unresolved] == [4]


def test_s12_confident_speaker_no_flag():
    t = one(run([(C, "1 kg potatoes"), (S, "60"), (C, "ok")]))
    assert t.confidence >= 0.8 and not has(t, "uncertain")


# --------------------------------------------------------------------------- #
# 13. customer leaves without completing
# --------------------------------------------------------------------------- #
def test_s13_ended_without_agreement_needs_decision():
    pairs = [(C, "1 kg potatoes for 50"), (S, "60"), (C, "hmm")]
    live = one(run(pairs))
    assert live.state == "NEGOTIATING" and not live.needs_decision
    t = one(run(pairs, ended=True))
    assert t.state == "NEGOTIATING" and t.needs_decision
    assert has(t, "final price was not agreed")
    assert t.agreed_price_paise is None and t.confidence <= 0.5


@pytest.mark.parametrize("bye,reason", [
    ("ok bye", None), ("chalta hu", "customer_left"), ("I will go elsewhere", "customer_left"),
    ("bye", "customer_left"), ("kahin aur dekhta hu", "customer_left"),
])
def test_s13_explicit_leave_is_cancelled(bye, reason):
    a = run([(C, "1 kg potatoes for 50"), (S, "60"), (C, bye)], ended=True)
    t = one(a)
    if reason is None:  # "ok bye" accepts the standing 60 -> an acceptance, not a walk-away
        assert t.state == "AGREED" and t.agreed_price_paise == 6000
    else:
        assert t.state == "CANCELLED" and t.cancel_reason == reason and not t.needs_decision


def test_s13_shopkeeper_bye_does_not_cancel():
    t = one(run([(C, "1 kg potatoes for 50"), (S, "60"), (S, "bye")]))
    assert t.state == "NEGOTIATING"


def test_s13_leave_cancels_every_open_txn_but_not_agreed():
    a = run([(C, "1 kg potatoes for 50"), (S, "ok"), (C, "1 kg rice"), (S, "70"), (C, "bye")])
    assert by_product(a, 1).state == "AGREED" and by_product(a, 2).state == "CANCELLED"


# --------------------------------------------------------------------------- #
# 14. earlier transaction corrected later
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fix", [
    "sorry earlier potatoes were 2 kg not 1",
    "earlier potatoes were 2 kg not 1",
    "pehle aloo 2 kilo the, 1 nahi",
    "actually the previous potatoes were 2 kg",
])
def test_s14_quantity_corrected_later(fix):
    pairs = [(C, "1 kg potatoes for 50"), (S, "ok"), (C, "2 kg rice 140"), (S, "ok"), (C, fix)]
    a = run(pairs)
    p, r = by_product(a, 1), by_product(a, 2)
    assert p.key == "1:1" and r.key == "2:1" and len(a.transactions) == 2
    assert p.qty_milli == 2000 and p.state == "AGREED"
    assert has(p, "corrected later")
    assert p.agreed_price_paise == 5000 and p.agreed_total_paise == 10000  # unit price kept, total rescaled
    assert has(p, "not re-confirmed")
    assert p.confidence < 0.9 and 5 in p.evidence
    assert r.qty_milli == 2000 and r.agreed_total_paise == 14000 and r.uncertainty == []


def test_s14_keys_stable_across_prefixes():
    pairs = [(C, "1 kg potatoes for 50"), (S, "ok"), (C, "sorry earlier potatoes were 2 kg not 1")]
    before = {t.key for t in run(pairs[:2]).transactions}
    after = {t.key for t in run(pairs).transactions}
    assert before == after == {"1:1"}


def test_s14_per_unit_correction_rescales_total():
    t = one(run([(C, "1 kg potatoes"), (S, "55 per kg"), (C, "ok"), (C, "earlier potatoes were 3 kg not 1")]))
    assert t.qty_milli == 3000 and t.agreed_price_paise == 5500 and t.agreed_total_paise == 16500
    assert has(t, "corrected later")


def test_s14_price_correction_of_agreed_reopens():
    t = one(run([(C, "1 kg potatoes"), (S, "55 per kg"), (C, "ok"), (S, "sorry 58 per kg")]))
    assert t.state == "NEGOTIATING" and has(t, "correct")
    t = one(run([(C, "1 kg potatoes"), (S, "55 per kg"), (C, "ok"), (S, "sorry 58 per kg"), (C, "ok")]))
    assert t.state == "AGREED" and t.agreed_price_paise == 5800


# --------------------------------------------------------------------------- #
# adversarial
# --------------------------------------------------------------------------- #
def test_adv_repeated_numbers():
    t = one(run([(C, "1 kg potatoes 50 50 50"), (S, "60 60 sixty rupees")]))
    assert [o.price_paise for o in t.offers] == [5000, 6000]
    t = one(run([(C, "1 kg potatoes for 50"), (C, "50"), (C, "50")]))
    assert [o.price_paise for o in t.offers] == [5000]


@pytest.mark.parametrize("text,paise", [
    ("1 kg potatoes for sixty rupees", 6000), ("ek kilo aloo pachaas rupaye", 5000),
    ("1 kg potatoes saath rupaye mein", 6000), ("1 kg potatoes one hundred twenty rupees", 12000),
    ("1 kg potatoes Rs. 55", 5500), ("1 kg potatoes ₹55", 5500), ("1 kg potatoes rs55", 5500),
    ("1 kg potatoes 55 rupees", 5500), ("1 kg potatoes 55/-", 5500), ("1 kg potatoes 1,200 rupees", 120000),
    ("1 kg potatoes INR 55", 5500), ("1 kg potatoes 55 rupaye mein", 5500), ("1 kg potatoes 55.50 rs", 5550),
])
def test_adv_price_formats(text, paise):
    t = one(run([(C, text)]))
    assert t.offers and t.offers[0].price_paise == paise and t.qty_milli == 1000


def test_adv_quantities_are_not_prices():
    for text, q in [("2 kg potatoes", 2000), ("do kilo aloo", 2000), ("5 packs biscuits", 5000),
                    ("potatoes 500 gm", 500), ("dhai kilo aloo", 2500), ("half kg potatoes", 500)]:
        t = one(run([(C, text)]))
        assert t.offers == [], text
        assert t.qty_milli == q, text


def test_adv_garbage_text_never_crashes():
    junk = ["", "   ", "!!!???", "नमस्ते", "😀😀 potatoes 😀", "9" * 300,
            "potatoes " * 60, "1/0 kg potatoes", "0 kg potatoes for 0", "-5 kg potatoes", "potatoes 1e9 rupees",
            "kg kg kg kg", "rs rs rs 50", "a an the", "\x00\x01 potatoes"]
    for j in junk:
        a = run([(C, j), (S, j), (C, j)], ended=True)
        assert a.conversation_state in {"IDLE", "CONVERSATION_ENDED"}
        for t in a.transactions:
            assert t.state != "COMPLETED"
    assert analyse([], CAT).conversation_state == "IDLE"
    assert analyse([Utt(1, C, None)], CAT).transactions == []  # type: ignore[arg-type]


def test_adv_long_statements_are_fast():
    base = ("I want one kg of potatoes and two kg of onions and some rice for fifty rupees or sixty please "
            "do kilo aloo 55 mein theek hai ok no thanks ")
    texts = [(base * 4)[:300], "50 " * 100, "potatoes " * 33 + "ok", ("1 kg aloo 50 and " * 20)[:300]]
    worst = 0.0
    for text in texts:
        us = conv((C, text), (S, text))
        best = float("inf")
        for _ in range(3):  # fastest of 3 per text: load from other processes must not fail a performance guard
            t0 = time.perf_counter()
            analyse(us, CAT)
            best = min(best, (time.perf_counter() - t0) / 2)
        worst = max(worst, best)
    assert worst < 0.02, f"{worst * 1000:.1f} ms per statement"


def test_adv_evidence_and_ids_preserved():
    us = [Utt(101, C, "1 kg potatoes for 50"), Utt(205, S, "60"), Utt(310, C, "55"), Utt(777, S, "ok done")]
    t = one(analyse(us, CAT))
    assert [o.utterance_id for o in t.offers] == [101, 205, 310]
    assert t.evidence[-1] == 777 and set(t.evidence) == {101, 205, 310, 777}
    assert t.state == "AGREED" and t.state != "COMPLETED"


def test_adv_never_completed_in_any_scenario():
    for pairs in S1 + S4:
        for t in run(pairs).transactions:
            assert t.state in ("PENDING", "NEGOTIATING", "AGREED", "REJECTED", "CANCELLED")


def test_adv_deterministic_and_pure():
    pairs = S1[0] + [(S, "sorry 58")]
    a, b = run(pairs), run(pairs)
    assert a == b


def test_adv_backward_compatible_defaults():
    t = one(run([(C, "1 kg potatoes for 50"), (S, "ok")]))
    assert t.cancel_reason is None and t.bundle_total_paise is None and t.bundle_id is None
    assert run([]).unresolved == []


# --------------------------------------------------------------------------- #
# Regression (review 2026-11-16): refusing a discount is not out of stock;
# time words ("paanch minute") are not prices
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("refusal", [
    "discount nahi hai bhai", "usse kam nahi milega", "isse kam nahi hai", "nahi milega", "nahi hai", "khatam",
    "rate kam nahi hoga", "last price hai, kam nahi milega", "discount not available",
])
def test_reg_refusing_a_discount_is_not_out_of_stock(refusal):
    t = one(run([(C, "aloo ek kilo"), (S, "40 rupaye kilo"), (C, "thoda kam karo"), (S, refusal)]))
    assert t.state == "NEGOTIATING" and t.cancel_reason is None and t.agreed_price_paise is None
    assert seq(t) == [(S, 4000, 2)]


def test_reg_price_stands_and_customer_can_still_accept():
    t = one(run([(C, "aloo ek kilo"), (S, "40 rupaye kilo"), (C, "thoda kam karo"), (S, "usse kam nahi milega"),
                 (C, "theek hai")]))
    assert (t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise) == ("AGREED", 1000, 4000, 4000)


def test_reg_discount_refusal_before_any_offer_is_not_stock():
    t = one(run([(C, "1 kg potatoes"), (C, "thoda kam karo"), (S, "discount nahi hai bhai")]))
    assert t.state != "CANCELLED" and t.cancel_reason is None


@pytest.mark.parametrize("line", [
    "aloo stock nahi hai", "stock nahi hai", "aloo khatam ho gaya", "maal nahi hai", "nahi hai abhi stock",
    "sorry, out of stock", "sold out", "not available", "we don't have it",
])
def test_reg_explicit_stock_phrase_after_offers_is_out_of_stock(line):
    t = one(run([(C, "1 kg potatoes"), (S, "40 rupaye kilo"), (C, "thoda kam karo"), (S, line)]))
    assert t.state == "CANCELLED" and t.cancel_reason == "out_of_stock"


def test_reg_generic_nahi_hai_before_any_offer_is_still_out_of_stock():
    for line in ("nahi hai", "nahi milega", "khatam"):
        t = one(run([(C, "1 kg potatoes"), (S, line)]))
        assert t.state == "CANCELLED" and t.cancel_reason == "out_of_stock", line


@pytest.mark.parametrize("wait,ok", [("paanch minute ruko", "ok"), ("do minute", "theek hai"),
                                     ("5 minute ruko", "ok"), ("das minute mein aata hu", "ok")])
def test_reg_minutes_are_not_a_price(wait, ok):
    t = one(run([(C, "aloo ek kilo"), (S, "kilo 50"), (C, wait), (S, ok)]))
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and seq(t) == [(S, 5000, 2)]


def test_reg_final_do_is_give():
    t = one(run([(C, "aloo ek kilo do")]))
    assert t.offers == [] and t.qty_milli == 1000
    t = one(run([(C, "aloo do kilo"), (S, "50 rupaye kilo"), (C, "theek hai")]))
    assert (t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise) == ("AGREED", 2000, 5000, 10000)
