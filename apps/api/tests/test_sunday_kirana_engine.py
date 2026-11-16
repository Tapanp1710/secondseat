"""Regression tests for negotiation-engine defects found by the multilingual Kirana fixtures
(secondseat/sunday/fixtures/kirana_negotiations.txt), each with its guard against over-correction."""
from secondseat.sunday.negotiation import CatalogueItem, Utt, analyse

POT, ONI, RIC, ATT, SUG, SOP, DAL = 1, 2, 3, 4, 5, 6, 7
CAT = [
    CatalogueItem(POT, "Potatoes", ["potato", "potatoes", "aloo", "आलू"], "kg", 4000),
    CatalogueItem(ONI, "Onions", ["onion", "onions", "pyaaz"], "kg", 4500),
    CatalogueItem(RIC, "Rice", ["rice", "chawal"], "kg", 5500),
    CatalogueItem(ATT, "Wheat flour (atta)", ["atta", "aata"], "kg", 4500),
    CatalogueItem(SUG, "Sugar", ["sugar", "cheeni", "चीनी"], "kg", 4400),
    CatalogueItem(SOP, "Soap", ["soap"], "piece", 3500),
    CatalogueItem(DAL, "Toor dal", ["dal", "daal"], "kg", 15000),
]
C, S = "customer", "shopkeeper"


def run(*pairs, ended=False):
    return analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(pairs)], CAT, ended=ended)


def txn(a, pid):
    ts = [t for t in a.transactions if t.product_id == pid]
    assert len(ts) == 1, a.transactions
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


# 1. one "ok" after several products were priced in the same turn agreed only the last product
def test_one_acceptance_covers_every_product_priced_in_the_same_turn():
    a = run((C, "1 kg aloo and 2 kg onions"), (S, "aloo 40 kilo, onions 45 kilo"), (C, "ok done"))
    assert terms(txn(a, POT)) == ("AGREED", 1000, 4000, 4000)
    assert terms(txn(a, ONI)) == ("AGREED", 2000, 4500, 9000)
    assert all(t.needs_decision and "one acceptance covered several products priced in the same turn" in t.uncertainty
               for t in a.transactions)


def test_acceptance_does_not_reach_a_product_priced_in_an_earlier_turn():
    a = run((C, "1 kg aloo"), (S, "40 rupees"), (C, "and 1 kg onions"), (S, "45 rupees"), (C, "ok"))
    assert txn(a, ONI).state == "AGREED"
    assert txn(a, POT).state == "NEGOTIATING"  # its price came in another turn: the "ok" is not stretched to it


# 2. "no, two kilo" refused the price on the table instead of correcting the quantity
def test_no_with_a_new_quantity_corrects_the_quantity_and_keeps_the_price():
    a = run((C, "give me one kg rice"), (S, "55 per kg"), (C, "no, two kilo"), (C, "okay"))
    assert terms(txn(a, RIC)) == ("AGREED", 2000, 5500, 11000)


def test_no_with_a_price_is_still_a_counteroffer():
    t = txn(run((C, "one kg rice"), (S, "55 per kg"), (C, "no, 50 per kg")), RIC)
    assert t.state == "NEGOTIATING" and [o.price_paise for o in t.offers] == [5500, 5000]


# 3. a bare price after a quantity change inherited the per-unit basis (Rs 300 for 2 kg read as Rs 300/kg)
def test_bare_price_after_quantity_change_is_read_as_the_total_when_that_fits_the_unit_price():
    a = run((C, "ek kilo daal"), (S, "ek sau pachaas kilo"), (C, "nahi nahi, do kilo chahiye"), (S, "theek hai, teen sau"),
            (C, "ok"))
    assert terms(txn(a, DAL)) == ("AGREED", 2000, 15000, 30000)


def test_bare_price_near_the_unit_price_stays_per_unit():
    a = run((C, "2 kg sugar"), (S, "44 per kg"), (C, "42?"), (S, "ok"))
    assert terms(txn(a, SUG)) == ("AGREED", 2000, 4200, 8400)


def test_one_unit_keeps_the_previous_basis():
    t = txn(run((C, "1 kg sugar"), (S, "44 per kg"), (C, "40"), (S, "ok")), SUG)
    assert terms(t) == ("AGREED", 1000, 4000, 4000) and all(o.basis == "per_unit" for o in t.offers)


# 4. "100 for all three" read the price as Rs 3
def test_all_three_is_a_count_not_a_price():
    a = run((C, "3 soaps please"), (S, "35 each"), (C, "100 for all three?"), (S, "ok"))
    assert terms(txn(a, SOP)) == ("AGREED", 3000, 3333, 10000)


# 5. "aata hu" (I'll come) became a transaction for atta
def test_hindi_verb_aata_hu_is_not_the_product_atta():
    a = run((C, "bhaiya chawal hai?"), (S, "haan hai"), (C, "achha, baad mein aata hu"), ended=True)
    assert [t.product_id for t in a.transactions] == [RIC] and not a.transactions[0].needs_decision
    assert txn(run((C, "do kilo aata"), (S, "nabbe rupaye"), (C, "theek hai")), ATT).state == "AGREED"


# 6. the common spelling "अठासी" (88) was not a number, so the shopkeeper's price was lost
def test_devanagari_alternative_number_spelling():
    a = run((C, "एक किलो चीनी"), (S, "चवालीस रुपये किलो"), (C, "नहीं नहीं, दो किलो"), (S, "अठासी रुपये"), (C, "ठीक है"))
    assert terms(txn(a, SUG)) == ("AGREED", 2000, 4400, 8800)


# 7. after the shopkeeper refused the customer's counter ("nahi"), the customer's "ok" accepted nothing
def test_refused_counter_leaves_the_refusing_partys_offer_standing():
    a = run((C, "ek kilo aloo"), (S, "chalis"), (C, "paintis"), (S, "nahi"), (C, "ok"))
    assert terms(txn(a, POT)) == ("AGREED", 1000, 4000, 4000)
    a = run((C, "ek kilo aloo"), (S, "chalis"), (C, "paintis"), (S, "nahi"), (C, "ok paintis hi de do"))
    assert txn(a, POT).state == "NEGOTIATING"  # restating the refused price is not acceptance of the standing one


def test_a_party_cannot_accept_its_own_offer_after_refusing_the_counter():
    a = run((C, "ek kilo aloo pachis mein"), (S, "chalis"), (C, "nahi"), (C, "ok"))
    assert txn(a, POT).state == "NEGOTIATING"


# 8. "saade teen sau" (350) was read as 300, and "dedh sau" (150) as a quantity of 1.5 plus Rs 100
def test_saade_and_dedh_with_sau():
    assert terms(txn(run((C, "ek kilo daal"), (S, "saade teen sau"), (C, "theek hai")), DAL)) == ("AGREED", 1000, 35000, 35000)
    assert terms(txn(run((C, "ek kilo daal"), (S, "dedh sau"), (C, "theek hai")), DAL)) == ("AGREED", 1000, 15000, 15000)
    assert terms(txn(run((C, "saade teen kilo aloo"), (S, "ek sau chalis"), (C, "theek hai")), POT)) == ("AGREED", 3500, 4000, 14000)
    assert txn(run((C, "dedh kilo aloo"), (S, "saath rupaye"), (C, "ok")), POT).qty_milli == 1500  # fraction + unit unchanged
