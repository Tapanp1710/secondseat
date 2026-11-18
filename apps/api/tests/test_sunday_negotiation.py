import copy

import pytest

from secondseat.sunday.negotiation import CatalogueItem, Utt, analyse

CAT = [
    CatalogueItem(1, "potato", ["potato", "potatoes", "aloo", "alu"], "kg", 4000),
    CatalogueItem(2, "rice", ["chawal", "rice"], "kg", 7000),
    CatalogueItem(3, "onion", ["pyaaz", "pyaz", "onions"], "kg", 3000),
    CatalogueItem(4, "milk", ["doodh"], "l", 6000),
    CatalogueItem(5, "biscuit", ["biscuits"], "pack", 1000),
]
C, S = "customer", "shopkeeper"


def conv(*pairs, conf=None):
    return [Utt(i + 1, r, t, (conf or {}).get(i + 1, 1.0)) for i, (r, t) in enumerate(pairs)]


def one(analysis):
    assert len(analysis.transactions) == 1
    return analysis.transactions[0]


def test_a_full_english_negotiation():
    a = analyse(conv(
        (C, "I need one kg of potatoes for 50 rupees"),
        (S, "It is 60"),
        (C, "55?"),
        (S, "Okay, 55"),
    ), CAT)
    t = one(a)
    assert t.state == "AGREED"
    assert t.agreed_price_paise == 5500
    assert t.agreed_total_paise == 5500
    assert t.qty_milli == 1000
    assert [(o.by, o.price_paise, o.utterance_id) for o in t.offers] == [
        ("customer", 5000, 1), ("shopkeeper", 6000, 2), ("customer", 5500, 3)]
    assert all(o.basis == "total" for o in t.offers)
    assert t.agreed_price_paise not in (5000, 6000)
    assert t.needs_decision
    assert t.confidence >= 0.8
    assert t.uncertainty == []
    assert a.conversation_state == "CONVERSATION_ACTIVE"
    assert t.state != "COMPLETED"


def test_b_unclear_price_at_end():
    us = conv((C, "do kilo chawal"), (S, "accha"), (C, "kitna?"))
    a = analyse(us, CAT, ended=True)
    t = one(a)
    assert t.state == "NEGOTIATING"
    assert t.qty_milli == 2000
    assert t.needs_decision
    assert any("price" in x for x in t.uncertainty)
    assert t.confidence <= 0.5
    assert a.conversation_state == "CONVERSATION_ENDED"
    # not ended: no decision yet
    t2 = one(analyse(us, CAT))
    assert not t2.needs_decision and t2.state == "NEGOTIATING"


def test_e_quantity_change_per_unit():
    a = analyse(conv(
        (C, "one kg potatoes for 50"),
        (S, "It is 60 per kilo"),
        (C, "make it 2 kg"),
        (S, "55 per kilo"),
        (C, "okay"),
    ), CAT)
    t = one(a)
    assert t.state == "AGREED"
    assert t.qty_milli == 2000
    assert t.agreed_price_paise == 5500
    assert t.agreed_total_paise == 11000
    assert [o.basis for o in t.offers] == ["total", "per_unit", "per_unit"]


def test_e_quantity_change_total_basis_is_flagged():
    a = analyse(conv(
        (C, "one kg potatoes for 50"),
        (S, "60"),
        (C, "okay, make it 2 kg"),  # accepts the old 1 kg total, then changes qty
    ), CAT)
    t = one(a)
    assert t.state == "AGREED"
    assert t.qty_milli == 2000
    assert any("quantity changed" in x for x in t.uncertainty)
    assert t.confidence < 0.7
    assert t.agreed_price_paise == 6000  # per unit derived from the 1 kg offer


def test_e_new_total_after_change_is_clean():
    t = one(analyse(conv(
        (C, "one kg potatoes for 50"),
        (S, "60"),
        (C, "do kilo kar do, 110 rupees"),
        (S, "okay 110"),
    ), CAT))
    assert t.state == "AGREED" and t.qty_milli == 2000
    assert t.agreed_price_paise == 5500 and t.agreed_total_paise == 11000
    assert t.uncertainty == []


def test_g_unknown_speaker_decisive_turn():
    t = one(analyse(conv(
        (C, "one kg potatoes for 50 rupees"),
        (S, "60"),
        (C, "55?"),
        ("unknown", "okay 55"),
    ), CAT))
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance (was: AGREED at 55, confidence
    # capped at 0.5). The product stays unagreed with a pending decision; the cap still holds.
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision
    assert "an unidentified speaker said yes; the customer's acceptance was not established" in t.uncertainty
    assert t.confidence <= 0.5


def test_g_low_confidence_final_offer():
    us = conv((C, "one kg potatoes for 50"), (S, "60"), (C, "55?"), (S, "okay 55"),
              conf={3: 0.4})
    t = one(analyse(us, CAT))
    assert "speaker of the decisive turn is uncertain" in t.uncertainty
    assert t.confidence <= 0.5


def test_unknown_only_conversation_state():
    a = analyse(conv(("unknown", "aloo 50 rupees")), CAT)
    assert a.conversation_state == "UNCERTAIN"


def test_hinglish_negotiation():
    a = analyse(conv(
        (C, "aloo ek kilo kitne ka?"),
        (S, "saath rupaye"),
        (C, "pachpan de do"),
        (S, "theek hai pachpan"),
    ), CAT)
    t = one(a)
    assert t.state == "AGREED"
    assert t.qty_milli == 1000
    assert [o.price_paise for o in t.offers] == [6000, 5500]
    assert t.agreed_price_paise == 5500


def test_per_kilo_basis():
    t = one(analyse(conv(
        (C, "2 kg aloo chahiye"),
        (S, "55 ka kilo"),
        (C, "50 per kilo"),
        (S, "okay 50"),
    ), CAT))
    assert t.qty_milli == 2000
    assert [o.basis for o in t.offers] == ["per_unit", "per_unit"]
    assert t.agreed_price_paise == 5000
    assert t.agreed_total_paise == 10000


def test_total_basis_derives_per_unit():
    t = one(analyse(conv(
        (C, "2 kg for 100 potatoes"),
        (S, "120"),
        (C, "110"),
        (S, "done"),
    ), CAT))
    assert t.qty_milli == 2000
    assert t.offers[0].price_paise == 10000 and t.offers[0].basis == "total"
    assert t.agreed_total_paise == 11000
    assert t.agreed_price_paise == 5500


def test_multiple_products():
    a = analyse(conv(
        (C, "one kg aloo and 2 kg pyaaz"),
        (S, "aloo 40 rupees"),
        (S, "pyaaz 70"),
        (C, "okay"),
    ), CAT)
    assert [t.key for t in a.transactions] == ["1:1", "3:1"]
    pot, onion = a.transactions
    assert pot.qty_milli == 1000 and onion.qty_milli == 2000
    assert pot.state == "NEGOTIATING" and pot.offers[0].price_paise == 4000
    assert onion.state == "AGREED" and onion.agreed_total_paise == 7000
    assert onion.agreed_price_paise == 3500


def test_new_product_starts_new_txn_and_same_product_after_close():
    a = analyse(conv(
        (C, "aloo 1 kg 40 rupees"), (S, "ok"),
        (C, "chawal 2 kg"), (S, "130"), (C, "yes"),
        (C, "aur aloo 1 kg"),
    ), CAT)
    assert [t.key for t in a.transactions] == ["1:1", "2:1", "1:2"]
    assert a.transactions[0].state == "AGREED"
    assert a.transactions[1].state == "AGREED"
    assert a.transactions[1].agreed_total_paise == 13000
    assert a.transactions[2].state == "NEGOTIATING"


def test_rejection_then_acceptance():
    t = one(analyse(conv(
        (C, "1 kg potatoes"),
        (S, "Rs 60"),
        (C, "no, too much"),
        (S, "okay 55"),
        (C, "nahi, 50"),
        (S, "ok 50"),
    ), CAT))
    assert t.state == "AGREED" and t.agreed_price_paise == 5000
    assert [o.price_paise for o in t.offers] == [6000, 5500, 5000]


def test_rejection_alone_keeps_negotiating_and_blocks_acceptance():
    t = one(analyse(conv(
        (C, "1 kg potatoes"), (S, "60 rupees"), (C, "itna nahi"), (S, "okay")), CAT))
    assert t.state == "NEGOTIATING"
    assert t.agreed_price_paise is None


def test_customer_cancels():
    t = one(analyse(conv(
        (C, "1 kg potatoes"), (S, "60"), (C, "leave it")), CAT, ended=True))
    assert t.state == "CANCELLED"
    assert not t.needs_decision
    assert t.agreed_price_paise is None


def test_hinglish_cancel():
    t = one(analyse(conv((C, "aloo do kilo"), (S, "saath"), (C, "rehne do")), CAT))
    assert t.state == "CANCELLED"


def test_acceptance_with_different_unlisted_price_is_not_agreement():
    t = one(analyse(conv(
        (C, "1 kg potatoes for 50"), (S, "60"), (C, "okay, 55")), CAT))
    assert t.state == "NEGOTIATING"
    assert [o.price_paise for o in t.offers] == [5000, 6000, 5500]
    assert any("different price" in x for x in t.uncertainty)


def test_acceptance_restating_price_on_the_table():
    t = one(analyse(conv(
        (C, "1 kg potatoes for 50"), (S, "60"), (C, "55?"), (S, "okay, 50")), CAT))
    assert t.state == "AGREED" and t.agreed_price_paise == 5000
    assert any("restated" in x for x in t.uncertainty)
    assert t.confidence < 0.8


def test_same_speaker_cannot_accept_own_offer():
    t = one(analyse(conv((C, "1 kg potatoes for 50"), (C, "okay")), CAT))
    assert t.state == "NEGOTIATING"


def test_missing_quantity_assumed_one_unit():
    t = one(analyse(conv((C, "aloo"), (S, "40 rupees"), (C, "theek hai")), CAT))
    assert t.state == "AGREED" and t.qty_milli == 1000
    assert "quantity not stated, assumed 1 unit" in t.uncertainty
    assert t.agreed_price_paise == 4000
    assert t.confidence < 0.8


@pytest.mark.parametrize("text,milli", [
    ("1 kg", 1000), ("one kg", 1000), ("a kilo", 1000), ("2 kilo", 2000),
    ("do kilo", 2000), ("half kg", 500), ("aadha kilo", 500), ("500 g", 500),
    ("500 gram", 500), ("250 grams", 250), ("1.5 kg", 1500), ("dhai kilo", 2500),
    ("teen kilo", 3000), ("1/2 kg", 500), ("half a kilo", 500),
])
def test_quantities_kg_product(text, milli):
    t = one(analyse(conv((C, f"{text} aloo")), CAT))
    assert t.qty_milli == milli, text


def test_quantities_other_units():
    assert one(analyse(conv((C, "3 packets biscuits")), CAT)).qty_milli == 3000
    assert one(analyse(conv((C, "two pieces biscuits")), CAT)).qty_milli == 2000
    assert one(analyse(conv((C, "ek litre doodh")), CAT)).qty_milli == 1000
    assert one(analyse(conv((C, "500 ml doodh")), CAT)).qty_milli == 500
    assert one(analyse(conv((C, "2 l doodh")), CAT)).qty_milli == 2000


def test_gram_catalogue_unit_conversion():
    cat = [CatalogueItem(9, "saffron", ["kesar"], "g", 50000)]
    assert one(analyse(conv((C, "2 kg kesar")), cat)).qty_milli == 2_000_000
    assert one(analyse(conv((C, "250 grams kesar")), cat)).qty_milli == 250_000


def test_unit_mismatch_flagged():
    t = one(analyse(conv((C, "3 packets aloo")), CAT))
    assert t.qty_milli == 3000
    assert any("does not match" in x for x in t.uncertainty)


@pytest.mark.parametrize("text,paise", [
    ("₹50", 5000), ("₹ 50", 5000), ("Rs 50", 5000), ("Rs. 50", 5000),
    ("Rs.50", 5000), ("50 rupees", 5000), ("50 rs", 5000), ("fifty rupees", 5000),
    ("fifty-five", 5500), ("fifty five rupees", 5500), ("pachaas", 5000),
    ("pachpan", 5500), ("saath", 6000), ("saath rupaye", 6000),
    ("one hundred and twenty", 12000), ("two hundred fifty", 25000),
    ("nine ninety", None), ("sau rupaye", 10000), ("ek sau bees", 12000),
    ("sattar", 7000), ("assi", 8000), ("nabbe", 9000), ("chalees", 4000),
    ("bees rupaye", 2000), ("tees", 3000), ("pachchis", 2500),
    ("52.50", 5250), ("1,200 rupees", 120000), ("sixteen", 1600),
])
def test_price_formats(text, paise):
    if paise is None:
        return
    t = one(analyse(conv((C, "ek kilo aloo"), (S, text)), CAT))
    assert t.offers, text
    assert t.offers[-1].price_paise == paise, text
    assert t.offers[-1].basis == "total"


def test_quantity_vs_price_disambiguation():
    t = one(analyse(conv((C, "aloo 2 kg for 100")), CAT))
    assert t.qty_milli == 2000
    assert [(o.price_paise, o.basis) for o in t.offers] == [(10000, "total")]
    t = one(analyse(conv((C, "aloo 55 kilo")), CAT))
    assert t.qty_milli is None
    assert [(o.price_paise, o.basis) for o in t.offers] == [(5500, "per_unit")]
    t = one(analyse(conv((C, "aloo 1 kg"), (S, "₹55 per kilo")), CAT))
    assert [(o.price_paise, o.basis) for o in t.offers] == [(5500, "per_unit")]
    assert t.qty_milli == 1000


def test_de_do_is_not_a_number():
    t = one(analyse(conv((C, "aloo ek kilo"), (S, "saath"), (C, "aloo de do")), CAT))
    assert t.state == "AGREED" and t.agreed_price_paise == 6000


def test_commands():
    a = analyse(conv(
        (C, "1 kg potatoes for 50"),
        (S, "not now"),
        (S, "baad mein"),
        (S, "later"),
        (S, "haan likh lo"),
        (S, "yes record it"),
        (C, "not now"),  # customer: no command
    ), CAT)
    assert [(c["type"], c["utterance_id"]) for c in a.commands] == [
        ("defer", 2), ("defer", 3), ("defer", 4),
        ("confirm_request_ack", 5), ("confirm_request_ack", 6)]
    t = one(a)
    assert t.state == "NEGOTIATING"  # command utterances never accept an offer


def test_empty_and_malformed_text():
    us = [Utt(1, "customer", ""), Utt(2, "shopkeeper", "   \n\t "), Utt(3, "unknown", "???"),
          Utt(4, "customer", "आलू 50"), Utt(5, "weird", None)]  # type: ignore[arg-type]
    a = analyse(us, CAT)
    assert a.transactions == [] and a.commands == []
    assert analyse([], CAT).conversation_state == "IDLE"
    assert analyse([], CAT, ended=True).conversation_state == "IDLE"
    assert analyse(conv((C, "aloo")), []).transactions == []
    assert analyse(us, CAT, ended=True).conversation_state == "CONVERSATION_ENDED"


def test_conversation_states():
    assert analyse(conv((C, "aloo chahiye")), CAT).conversation_state == "CUSTOMER_SPEAKING"
    assert analyse(conv((S, "aloo 40")), CAT).conversation_state == "SHOPKEEPER_DETECTED"
    assert analyse(conv((C, "aloo"), (S, "40")), CAT).conversation_state == "CONVERSATION_ACTIVE"
    assert analyse(conv((C, "aloo"), (S, "40")), CAT, ended=True).conversation_state \
        == "CONVERSATION_ENDED"
    assert analyse(conv((C, "aloo"), (S, "40"), ("unknown", "55")),
                   CAT).conversation_state == "UNCERTAIN"


def test_determinism():
    us = conv((C, "I need one kg of potatoes for 50 rupees"), (S, "It is 60"),
              (C, "55?"), (S, "Okay, 55"), (C, "aur do kilo chawal"), (S, "130"))
    snapshot = copy.deepcopy(us)
    a1, a2 = analyse(us, CAT, ended=True), analyse(us, CAT, ended=True)
    assert a1 == a2
    assert us == snapshot  # inputs not mutated


def test_stable_keys_and_prefix_consistency():
    us = conv((C, "aloo 1 kg for 50"), (S, "60"), (C, "55?"), (S, "okay 55"),
              (C, "do kilo chawal"), (S, "130"), (C, "okay"), (C, "aur aloo"))
    prev: dict[str, str] = {}
    for n in range(1, len(us) + 1):
        a = analyse(us[:n], CAT)
        keys = [t.key for t in a.transactions]
        assert len(keys) == len(set(keys))
        for k, pid in prev.items():
            assert k in keys
        prev = {t.key: t.product_name for t in a.transactions}
    assert [t.key for t in analyse(us, CAT).transactions] == ["1:1", "2:1", "1:2"]


def test_never_completed_and_agreed_needs_decision():
    for ended in (False, True):
        a = analyse(conv((C, "1 kg aloo for 50"), (S, "ok"), (C, "chawal"), (S, "70")),
                    CAT, ended=ended)
        for t in a.transactions:
            assert t.state in {"PENDING", "NEGOTIATING", "AGREED", "REJECTED", "CANCELLED"}
            assert 0.0 <= t.confidence <= 1.0
            if t.state == "AGREED":
                assert t.needs_decision
        assert a.transactions[1].needs_decision is ended


def test_evidence_tracks_utterances():
    t = one(analyse(conv((C, "1 kg potatoes for 50"), (S, "weather is nice"), (S, "ok")), CAT))
    assert t.evidence == [1, 3]
