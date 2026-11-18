"""Round 5, Kirana negotiation: the failure categories behind the six blind4 negotiation failures (blind4 negotiations are
development data from round 5, owner-approved) and the new independent sets dev10 (informal style) and dev11 (formal,
older customers), fixed by category, never by phrase.

First-sight scores (before any round-5 change, base de898ca): dev10 16/30, blind4 19/25. dev11 arrived after the dev10
fixes and scored 12/30 at first sight on that code (9/30 on de898ca).

Categories (each test below failed on de898ca unless marked "control"):
  * price interpretation: a bare price said with a quantity is read per unit when the total reading is implausible
    ("paanch kilo le rahe ho toh 52 laga dunga"); an order total ("kul 96", "total 138", "mottam 96") after item prices is
    a sum, not a price; "ninety for two" is a total for two; the bill total repeated back accepts the items it sums;
  * language normalisation: Hindi "do" (give) after a price postposition ("50 mein do") or a particle ("55 दो ना",
    "लगा दो"); Telugu emphatic numbers ("నలభై నాలుగే") and oblique nouns ("పాల ప్యాకెట్లు"); durations ("twenty years");
    "paav bhar" / "pav kilo" / "pachimirchi pav" (a quarter) versus "pav" (bread);
  * product resolution: a short form of a product already named ("mirch" after "lal mirch"); an incidental mention in a
    reason for declining ("... from milk") is not an order;
  * quantity extraction: a repeated count without a unit is "each" ("రెండు రెండు ఇవ్వండి"); a small bare number that cannot be
    a price is a count ("sabbu nalugu", "theek hai do de do");
  * decision lifecycle: declining one product while choosing another ("nune vaddu, panchadara matram ivvandi", "leave the
    ghee"); a leading sentence answers the product under discussion ("chalo 43. aloo rehne do"); a "both"/"together" total
    after separate quotes is a bundle; declining one bundle member withdraws the bundle price only; a customer may take
    back a product they just withdrew, at the agreed terms only; a customer deferral ("sochta hoon", "repu chustanu")
    leaves a "Not agreed" decision; an agreed product named again with the same quantity is the same sale;
  * transcription confidence: an unidentified voice's different price or quantity never displaces a known party's offer;
    a product-less price with several products open is unresolved, never guessed.
Typed transcripts only: nothing here measures speech recognition.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, LANGS, SKU, evaluate, load

C, S, U = "customer", "shopkeeper", "unknown"
DEV10 = load(FIXTURES.parent / "kirana_negotiations_dev10.txt")
DEV11 = load(FIXTURES.parent / "kirana_negotiations_dev11.txt")
# Expectations that contradict documented behaviour (never edited; reported): a live negotiation (ended=false) asks for a
# decision only once it is agreed, reopened, deferred or its bundle accepted, never merely because another product was
# agreed (owner decision 1 applies at conversation end).
# Round 6: d11-hr-03 now passes (a product-less price that cannot be tied to one of several open products asks for a
# decision on each candidate), so its strict xfail was removed.
KNOWN_CONFLICTS: dict[str, str] = {}


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


# --------------------------------------------------------------------------- the new development sets
def test_dev10_and_dev11_shape():
    for cs in (DEV10, DEV11):
        assert len(cs) == 30 and len({c.id for c in cs}) == 30 and {c.lang for c in cs} == set(LANGS)


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(reason=KNOWN_CONFLICTS[c.id], strict=True)]
                                               if c.id in KNOWN_CONFLICTS else []) for c in DEV10 + DEV11])
def test_dev10_dev11_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


# --------------------------------------------------------------------------- price interpretation
@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "Paanch kilo chawal"), (S, "Chawal 55 kilo"), (C, "Chawal 50 mein do"),
      (S, "Paanch kilo le rahe ho toh 52 laga dunga"), (C, "Done, 52")], "GRN-RIC", ("AGREED", 5000, 5200, 26000)),
    ([(C, "aloo 2 kilo"), (S, "40 a kilo"), (C, "give 2 kilo. 38 na"), (S, "ok ok 38, fine")],
     "VEG-POT", ("AGREED", 2000, 3800, 7600)),
    ([(C, "आटा दस किलो"), (S, "पैंतालीस रुपये किलो"), (C, "दस किलो ले रहा हूँ, 43 लगाओ"), (S, "चलो 43 ले लो")],
     "GRN-ATT", ("AGREED", 10000, 4300, 43000)),
    ([(C, "aidu kilolu biyyam"), (S, "kilo 55"), (C, "aidu kilolu ki 50 ivvandi"), (S, "sare 50")],
     "GRN-RIC", ("AGREED", 5000, 5000, 25000)),
    # control: a total for the quantity stays a total
    ([(C, "2 kilo sugar"), (S, "2 kilo 88"), (C, "ok")], "SPC-SUG", ("AGREED", 2000, 4400, 8800)),
])
def test_conditional_quantity_with_a_bare_price_is_per_unit_when_the_total_is_implausible(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


@pytest.mark.parametrize("quote, sku_a, a_terms, sku_b, b_terms", [
    ("दूध 28 का, दही 40 का, कुल 96", "DAI-MLK", ("AGREED", 2000, 2800, 5600), "DAI-CUR", ("AGREED", 1000, 4000, 4000)),
    ("bread 45 each, eggs 48. total 138", "BAK-BRD", ("AGREED", 2000, 4500, 9000), "BAK-EGG", ("AGREED", 1000, 4800, 4800)),
])
def test_order_total_after_item_prices_is_a_sum_not_a_price(quote, sku_a, a_terms, sku_b, b_terms):
    first = "दो दूध और एक दही" if sku_a == "DAI-MLK" else "two bread and one tray eggs"
    a = run((C, first), (S, quote), (C, "ok"))
    assert terms(one(a, sku_a)) == a_terms and terms(one(a, sku_b)) == b_terms


def test_order_total_after_item_prices_telugu():
    a = run((C, "rendu packetlu paalu, oka packet perugu"), (S, "paalu 28, perugu 40, mottam 96"), (C, "sare"))
    assert terms(one(a, "DAI-MLK")) == ("AGREED", 2000, 2800, 5600)
    assert terms(one(a, "DAI-CUR")) == ("AGREED", 1000, 4000, 4000)


@pytest.mark.parametrize("turns", [
    [(C, "बेटा, एक लीटर रिफाइंड तेल और एक किलो नमक देना।"), (S, "तेल एक सौ चालीस, नमक पच्चीस।"),
     (C, "ठीक है बेटा, दोनों दे दो। एक सौ पैंसठ हुए ना?")],
    [(C, "oka litre nune, oka kilo uppu"), (S, "nune nuta nalabhai, uppu iravai aidu"), (C, "Sare, nuta aravai aidu, teesko.")],
    [(C, "1 litre sunflower oil and 1 kg salt"), (S, "oil 140, salt 25"), (C, "ok, 165 then")],
])
def test_repeating_the_bill_total_accepts_the_items_it_sums(turns):
    a = run(*turns)
    assert terms(one(a, "OIL-SUN")) == ("AGREED", 1000, 14000, 14000)
    assert terms(one(a, "SPC-SAL")) == ("AGREED", 1000, 2500, 2500)
    assert all(t.bundle_total_paise is None for t in a.transactions)


def test_control_a_different_total_is_not_an_acceptance_of_the_items():
    a = run((C, "1 litre sunflower oil and 1 kg salt"), (S, "oil 140, salt 25"), (C, "ok, 150 for both"))
    assert all(t.state != "AGREED" for t in a.transactions)


@pytest.mark.parametrize("quote", ["Forty-five each, ninety for two.", "45 each, 90 for 2"])
def test_price_for_a_count_is_a_total_for_that_many(quote):
    t = one(run((C, "Two packets of bread."), (S, quote), (C, "ok")), "BAK-BRD")
    assert terms(t) == ("AGREED", 2000, 4500, 9000)


# --------------------------------------------------------------------------- language normalisation
@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "केले दो किलो"), (S, "60 किलो"), (C, "55 दो ना"), (S, "चलो 55")], "FRU-BAN", ("AGREED", 2000, 5500, 11000)),
    ([(C, "भैया, दो किलो चीनी देना"), (S, "चवालीस रुपये किलो"), (C, "अरे, बयालीस लगा दो, हम तो बरसों से यहीं से लेते हैं"),
      (S, "ठीक है माताजी"),
      (C, "ठीक है, बयालीस में दे दो")],
     "SPC-SUG", ("AGREED", 2000, 4200, 8400)),
    ([(C, "Paanch kilo chawal"), (S, "Chawal 55 kilo"), (C, "Chawal 50 mein do, regular customer hoon"), (S, "theek hai")],
     "GRN-RIC", ("AGREED", 5000, 5000, 25000)),
    ([(C, "Beta, paanch kilo aata dena"), (S, "Paintalis rupaye kilo"), (C, "Chawalis laga do"), (S, "Theek hai, chawalis")],
     "GRN-ATT", ("AGREED", 5000, 4400, 22000)),
])
def test_hindi_do_after_a_price_or_a_verb_is_give_not_two(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


@pytest.mark.parametrize("last", ["అయ్యో, సరే నలభై నాలుగే ఇవ్వు", "ayyo, sare nalabhai naaluge ivvu"])
def test_telugu_emphatic_number_is_the_number(last):
    a = run((C, "రెండు కిలోల ఉల్లిపాయలు"), (S, "నలభై ఐదు"), (C, "నలభై రెండుకి ఇస్తావా?"), (S, "నలభై నాలుగు"), (C, last))
    assert terms(one(a, "VEG-ONI")) == ("AGREED", 2000, 4400, 8800)


@pytest.mark.parametrize("first", ["మూడు పాల ప్యాకెట్లు", "moodu paala packetlu"])
def test_telugu_oblique_noun_names_the_product(first):
    a = run((C, first), (S, "ఇరవై ఎనిమిది"), (C, "సరే"))
    assert terms(one(a, "DAI-MLK")) == ("AGREED", 3000, 2800, 8400)


@pytest.mark.parametrize("counter, want", [
    ("One forty-five. I have been coming for twenty years.", 14500),
    ("एक सौ पैंतालीस, हम तो बीस साल से आते हैं", 14500),
    ("nuta nalabhai aidu, iravai samvatsaralu nunchi vastunna", 14500),
])
def test_a_number_of_years_is_neither_price_nor_quantity(counter, want):
    a = run((C, "Two kilos of toor dal"), (S, "150 a kilo"), (C, counter), (S, "ok"))
    assert terms(one(a, "PUL-TOO")) == ("AGREED", 2000, want, 2 * want)


@pytest.mark.parametrize("first, sku, qty", [
    ("Pav kilo paneer", "DAI-PAN", 250), ("पाव भर अदरक", "VEG-GIN", 250), ("paav bhar adrak", "VEG-GIN", 250),
])
def test_paav_before_a_unit_or_bhar_is_a_quarter_kilo(first, sku, qty):
    a = run((C, first), (S, "90"), (C, "ok"))
    assert one(a, sku).qty_milli == qty and not [t for t in a.transactions if t.product_id == SKU["BAK-BRD"]]


def test_pav_right_after_a_product_is_a_quarter_and_alone_is_still_bread():
    a = run((C, "do packet dhaniya aur pav kilo pachimirchi"), (S, "Dhaniya das ka packet, pachimirchi pav bees rupaye"),
            (C, "sare"))
    assert terms(one(a, "VEG-CHI")) == ("AGREED", 250, 8000, 2000)
    assert not [t for t in a.transactions if t.product_id == SKU["BAK-BRD"]]
    # control: "do pav" is two breads, also while another product is being discussed ("pav 2")
    assert one(run((C, "do pav dena"), (S, "50"), (C, "ok")), "BAK-BRD").qty_milli == 2000
    a = run((C, "1 kg sugar"), (S, "44"), (C, "ok, aur pav 2"))
    assert one(a, "BAK-BRD").qty_milli == 2000 and one(a, "SPC-SUG").state == "AGREED"


def test_never_mind_before_a_counter_does_not_cancel():
    a = run((C, "Five kilo Sona Masoori"), (S, "Fifty-five a kilo."),
            (C, "Fifty-five! In my days it was... never mind. Make it fifty-two."), (S, "For you, fifty-two, okay."))
    assert terms(one(a, "GRN-RIC")) == ("AGREED", 5000, 5200, 26000)
    # control: "never mind" alone still withdraws
    assert one(run((C, "1 kg sugar"), (S, "44"), (C, "never mind")), "SPC-SUG").state == "CANCELLED"


# --------------------------------------------------------------------------- product resolution
@pytest.mark.parametrize("first, quote, sku, want", [
    ("Haldi ka ek packet aur lal mirch ka ek packet", "Haldi 35, mirch 45", "SPC-CHL", 4500),
    ("एक किलो टमाटर और आधा किलो हरी मिर्च", "टमाटर 35, मिर्च आधा किलो 40", "VEG-CHI", 8000),
    ("1 kg arhar dal and 1 kg sugar", "arhar 150, sugar 44", "PUL-TOO", 15000),
])
def test_short_form_of_a_product_already_named(first, quote, sku, want):
    a = run((C, first), (S, quote), (C, "ok, both"))
    assert one(a, sku).state == "AGREED" and one(a, sku).agreed_price_paise == want


def test_control_short_form_is_never_guessed_between_two_products_or_without_context():
    a = run((C, "ek packet hari mirch aur ek packet lal mirch"), (S, "mirch 40"))
    assert all(not t.offers for t in a.transactions)
    assert not run((C, "mirch 40")).transactions


def test_hindi_haldi_stays_35_when_mirch_is_revised_after_agreement():
    a = run((C, "Haldi ka ek packet aur lal mirch ka ek packet"), (S, "Haldi 35, mirch 45"), (C, "Theek hai dono"),
            (S, "Arre ruko, lal mirch 50 ka ho gaya hai"))
    assert terms(one(a, "SPC-TUR")) == ("AGREED", 1000, 3500, 3500)
    chl = one(a, "SPC-CHL")
    assert chl.state == "NEGOTIATING" and chl.agreement == "revised_unaccepted" and chl.needs_decision


@pytest.mark.parametrize("said", [
    "One ninety for half a kilo paneer! Leave it, my daughter-in-law will make it at home from milk.",
    "Paneer rehne do, bahu ghar pe doodh se banayegi",
])
def test_product_named_only_as_the_reason_for_declining_is_not_ordered(said):
    a = run((C, "Paneer, half kilo"), (S, "one ninety for half"), (C, said))
    assert [t.product_id for t in a.transactions] == [SKU["DAI-PAN"]] and one(a, "DAI-PAN").state == "CANCELLED"


# --------------------------------------------------------------------------- quantity extraction
@pytest.mark.parametrize("said", ["రెండు రెండు ఇవ్వండి", "rendu rendu ivvandi", "do do de do"])
def test_repeated_count_without_a_unit_is_that_many_of_each(said):
    a = run((C, "pasupu, karam packetlu entha"), (S, "pasupu 35, karam 45"), (C, said))
    assert terms(one(a, "SPC-TUR")) == ("AGREED", 2000, 3500, 7000)
    assert terms(one(a, "SPC-CHL")) == ("AGREED", 2000, 4500, 9000)


@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "sabbu nalugu"), (S, "okkati 35"), (C, "nalugu ki 130 cheyyandi"), (S, "sare 130")],
     "HOU-SOP", ("AGREED", 4000, 3250, 13000)),
    ([(C, "soap, four please"), (S, "35 each"), (C, "ok")], "HOU-SOP", ("AGREED", 4000, 3500, 14000)),
    ([(C, "ande do tray"), (S, "48 ka tray"), (C, "theek hai do de do")], "BAK-EGG", ("AGREED", 2000, 4800, 9600)),
])
def test_small_bare_number_that_cannot_be_a_price_is_a_count(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


def test_control_a_plausible_small_price_stays_a_price():
    t = one(run((C, "2 packet dhaniya"), (S, "10 ka packet"), (C, "8")), "VEG-COR")
    assert t.offers[-1].price_paise == 800 and t.qty_milli == 2000


# --------------------------------------------------------------------------- decision lifecycle
@pytest.mark.parametrize("first, quote, said, keep, drop", [
    ("One kilo toor dal and half a litre of ghee", "Dal is 150, ghee 310 for the half litre",
     "Dal is fine. Ghee is too costly, leave the ghee", "PUL-TOO", "OIL-GHE"),
    ("1 kg sugar and 1 litre sunflower oil", "sugar 44, oil 140", "drop the oil, just the sugar", "SPC-SUG", "OIL-SUN"),
    ("Oka litre nune, oka kilo panchadara", "Nune 140, panchadara 44", "Aithe nune vaddu, panchadara matram ivvandi",
     "SPC-SUG", "OIL-SUN"),
    ("ఒక లీటర్ నూనె, ఒక కిలో పంచదార", "నూనె 140, పంచదార 44", "నూనె వద్దు, పంచదార మాత్రం ఇవ్వండి", "SPC-SUG", "OIL-SUN"),
    ("ek kilo cheeni aur ek litre tel", "cheeni 44, tel 140", "tel rehne do, sirf cheeni", "SPC-SUG", "OIL-SUN"),
])
def test_declining_one_product_while_choosing_another_takes_the_chosen_one_at_its_price(first, quote, said, keep, drop):
    a = run((C, first), (S, quote), (C, said))
    assert one(a, keep).state == "AGREED" and one(a, keep).agreement == "agreed"
    assert one(a, drop).state == "CANCELLED" and one(a, drop).agreed_price_paise is None


def test_control_choosing_without_declining_anything_is_not_an_acceptance():
    a = run((C, "1 kg sugar and 1 litre sunflower oil"), (S, "sugar 44, oil 140"), (C, "just the sugar?"))
    assert one(a, "SPC-SUG").state != "AGREED"


@pytest.mark.parametrize("turns, keep, drop", [
    ([(C, "2 kilo sugar and 1 kilo salt"), (S, "sugar 44, salt 25"), (C, "make sugar 42?"),
      (S, "fine 42 for you. salt 25 only")], ("SPC-SUG", 4200), None),
    ([(C, "pyaaz aur aloo ka bhav?"), (S, "pyaaz 45, aloo 40"), (C, "pyaaz 2 kilo lunga, 42 karo"), (S, "42 nahi, 43"),
      (C, "chalo 43. aloo rehne do")], ("VEG-ONI", 4300), "VEG-POT"),
    ([(C, "oka kilo ullipaya, oka kilo tamata"), (S, "ullipaya 45, tamata 35"), (C, "ullipaya 42 ki ivvandi"), (S, "43"),
      (C, "sare 43. tamata vaddu")], ("VEG-ONI", 4300), "VEG-TOM"),
])
def test_leading_sentence_answers_the_product_under_discussion(turns, keep, drop):
    a = run(*turns)
    t = one(a, keep[0])
    assert t.state == "AGREED" and t.agreed_price_paise == keep[1]
    if drop:
        assert one(a, drop).state == "CANCELLED"


@pytest.mark.parametrize("counter, answer", [
    ("दोनों का 190 कर दो", "ठीक है, दोनों 190"),
    ("rendu kalipi 190 ivvandi", "sare 190 rendu ki"),
    ("both for 190?", "ok, 190 for both"),
])
def test_both_total_after_separate_quotes_is_a_bundle(counter, answer):
    a = run((C, "1 kg toor dal and 1 kg sugar"), (S, "dal 150, sugar 44"), (C, counter), (S, answer))
    too, sug = one(a, "PUL-TOO"), one(a, "SPC-SUG")
    for t in (too, sug):
        assert t.state == "NEGOTIATING" and t.bundle_total_paise == 19000 and t.agreed_price_paise is None
        assert t.needs_decision and t.agreement == "agreed"
    assert too.bundle_id == sug.bundle_id


@pytest.mark.parametrize("drop", ["Chai patti rehne do, ghar mein hai abhi.", "leave the tea", "టీ పొడి వద్దు"])
def test_declining_one_bundle_member_withdraws_the_bundle_price_only(drop):
    a = run((C, "Ek kilo cheeni aur ek packet chai patti, dono kitne?"), (S, "Dono milake 160"), (C, drop),
            (S, "Toh cheeni chawalis rupaye."), (C, "Theek hai, cheeni chawalis mein, ivvu."))
    assert terms(one(a, "SPC-SUG")) == ("AGREED", 1000, 4400, 4400)
    tea = one(a, "BEV-TEA")
    assert tea.state == "CANCELLED" and tea.bundle_total_paise is None


@pytest.mark.parametrize("turns", [
    [(C, "basmati 2 kilo aur dhaniya do packet"), (S, "basmati 120, dhaniya 10"), (C, "basmati 115 karo"), (S, "ok 115"),
     (C, "basmati vaddu actually, sirf dhaniya"), (C, "no wait, basmati kuda ivvandi, 115 ok")],
    [(C, "2 kg onions"), (S, "45"), (C, "ok"), (C, "no, leave it"), (C, "actually give the onions, 45 ok")],
])
def test_customer_takes_back_a_withdrawn_product_at_the_agreed_terms(turns):
    a = run(*turns)
    sku = "GRN-BAS" if "basmati" in turns[0][1] else "VEG-ONI"
    t = one(a, sku)
    assert t.state == "AGREED" and t.agreement == "agreed" and t.needs_decision and t.evidence[-1] == len(turns)


@pytest.mark.parametrize("last, role, conf", [
    ("actually give the onions, 40 ok", C, 1.0),    # a different price: not the agreed terms
    ("actually give the onions, 45 ok", U, 0.3),    # an unidentified voice
    ("ok, give the onions", S, 1.0),                 # the shopkeeper cannot take it back for the customer
])
def test_control_a_withdrawn_product_is_not_revived_without_the_customer_repeating_the_terms(last, role, conf):
    a = run((C, "2 kg onions"), (S, "45"), (C, "ok"), (C, "no, leave it"), (role, last, conf))
    assert all(t.state != "AGREED" for t in a.transactions if t.product_id == SKU["VEG-ONI"])


@pytest.mark.parametrize("said", ["sochta hoon... aur kuch dekhta hoon pehle", "Let me think about it.",
                                  "Sare, repu chustanu.", "సరే, ఆలోచిస్తాను", "सोचते हैं, बाद में आते हैं"])
def test_customer_deferral_leaves_a_not_agreed_decision(said):
    t = one(run((C, "adrak paav kilo"), (S, "160 kilo hai"), (C, "150 karo na"), (S, "155 last"), (C, said)), "VEG-GIN")
    assert (t.state, t.agreement, t.needs_decision, t.agreed_price_paise) == ("NEGOTIATING", "not_agreed", True, None)


def test_control_live_negotiation_without_deferral_asks_nothing_yet():
    t = one(run((C, "adrak paav kilo"), (S, "160 kilo hai"), (C, "150 karo na"), (S, "155 last")), "VEG-GIN")
    assert not t.needs_decision


@pytest.mark.parametrize("said", ["Done, two bread.", "haan, do bread"])
def test_agreed_product_named_again_with_the_same_quantity_is_the_same_sale(said):
    a = run((C, "Two packets of bread."), (S, "Forty-five each"), (C, "ok"), (S, said))
    assert len(a.transactions) == 1 and terms(a.transactions[0]) == ("AGREED", 2000, 4500, 9000)


@pytest.mark.parametrize("sorry", ["माफ़ कीजिए बाबूजी, यह नया माल है, एक सौ तीस ही लगेगा",
                                   "క్షమించండి, కొత్త సరుకు, నూట ముప్పై అవుతుంది",
                                   "Oh sorry uncle, this is the new lot, I can only do one thirty for this one."])
def test_apology_with_a_new_price_reopens_the_agreed_sale(sorry):
    a = run((C, "एक किलो मूंग दाल"), (S, "एक सौ पच्चीस"), (C, "ठीक है"), (S, sorry))
    t = one(a, "PUL-MOO")
    assert (t.state, t.agreement, t.needs_decision) == ("NEGOTIATING", "revised_unaccepted", True)
    assert t.revisions and t.revisions[-1]["to_price_paise"] == 13000


def test_one_product_answered_is_not_bundled_with_the_next_products_price():
    a = run((C, "1 kg toor dal and 1 kg moong dal"), (S, "toor dal 150, moong dal 130"),
            (C, "toor dal ok, moong dal 120?"))
    assert one(a, "PUL-TOO").state == "AGREED" and one(a, "PUL-MOO").state == "NEGOTIATING"
    assert one(a, "PUL-MOO").bundle_total_paise is None


# --------------------------------------------------------------------------- unidentified voices and ambiguity
@pytest.mark.parametrize("noise, conf", [("30 में दो", 0.3), ("India 3 wickets down ra", 0.5), ("50 అయితే ఇస్తా", 0.35)])
def test_unidentified_voice_never_displaces_a_known_offer(noise, conf):
    a = run((C, "एक किलो टमाटर और आधा किलो हरी मिर्च"), (S, "टमाटर 35, मिर्च आधा किलो 40"), (U, noise, conf),
            (C, "ठीक है, दोनों दे दो"))
    assert terms(one(a, "VEG-TOM")) == ("AGREED", 1000, 3500, 3500)
    assert terms(one(a, "VEG-CHI")) == ("AGREED", 500, 8000, 4000)
    assert [r for r in a.unresolved if r["utterance_id"] == 3]  # recorded for a human, never applied


def test_unidentified_voice_repeating_the_standing_price_still_accepts_capped():
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance (was: AGREED at 56, capped).
    # The name is kept for traceability; the unknown voice's "yes" no longer accepts.
    t = one(run((C, "केले दो किलो"), (S, "60 किलो"), (C, "55 दो ना"), (S, "56 से कम नहीं"), (U, "हाँ 56 ठीक है, दे दो", 0.4)),
            "FRU-BAN")
    assert terms(t) == ("NEGOTIATING", 2000, None, None) and t.confidence <= 0.5 and t.needs_decision


@pytest.mark.parametrize("turns", [
    [(C, "Ek kilo tamatar aur ek kilo pyaaz."), (S, "Tamatar paintees, pyaaz paintalis."), (C, "kuch kam karo"),
     (S, "Achha chalo, chalis kar diya.")],
    [(C, "Oka kilo aratipandlu, oka kilo tamata."), (S, "Aratipandlu aravai, tamata muppai aidu."),
     (C, "Konchem thagginchu nayana."), (S, "Sare, ippudu yabhai.")],
    [(C, "1 kg tomatoes and 1 kg onions"), (S, "tomatoes 35, onions 45"), (C, "a little less?"), (S, "ok, 40")],
])
def test_productless_price_with_several_open_products_is_unresolved(turns):
    a = run(*turns)
    assert all(len(t.offers) == 1 for t in a.transactions)
    assert any("several products" in r["reason"] for r in a.unresolved)


def test_control_productless_price_matching_one_standing_offer_is_that_product():
    a = run((C, "1 kg tomatoes and 1 kg onions"), (S, "tomatoes 35, onions 45"), (C, "45 ok"))
    assert one(a, "VEG-ONI").state == "AGREED" and one(a, "VEG-TOM").state == "NEGOTIATING"


# --------------------------------------------------------------------------- through the API (decision lifecycle)
from test_sunday_api import _enough_stock  # noqa: E402,F401  (autouse: tests never depend on earlier runs' stock)
from test_sunday_api import RAVI, login, open_decisions, pid, revenue, seeded  # noqa: E402
from test_sunday_r4_qa import _confirm, _new, _orders, _say  # noqa: E402


@seeded
def test_api_withdraw_retake_withdraw_never_leaves_an_agreed_card(app):
    c = login(app, RAVI)
    cid = _new(c)
    r0 = revenue()
    for role, line in [(C, "2 kg onions"), (S, "45"), (C, "ok")]:
        _say(c, cid, role, line)
    oni = pid(c, "Onions")
    [d1] = [d for d in open_decisions(c, cid) if d["proposal"]["product_id"] == oni["id"]]
    _say(c, cid, C, "no, leave it")
    [w1] = [d for d in open_decisions(c, cid) if d["proposal"]["product_id"] == oni["id"]]
    assert (w1["id"], w1["agreement"]) == (d1["id"], "not_agreed")
    _say(c, cid, C, "actually give the onions, 45 ok")  # the customer takes it back at the agreed terms
    [r1] = [d for d in open_decisions(c, cid) if d["proposal"]["product_id"] == oni["id"]]
    assert (r1["id"], r1["agreement"]) == (d1["id"], "agreed") and r1["version"] > w1["version"]
    _say(c, cid, C, "no no, leave the onions")  # and withdraws again: the card must not stay "agreed"
    [w2] = [d for d in open_decisions(c, cid) if d["proposal"]["product_id"] == oni["id"]]
    assert (w2["id"], w2["agreement"], w2["status"]) == (d1["id"], "not_agreed", "needs_clarification")
    assert w2["version"] > r1["version"]
    assert _confirm(c, r1).status_code == 409  # the approval of the retaken terms is stale
    r = _confirm(c, w2)
    assert r.status_code == 422 and r.json()["error"]["code"] == "terms_required"
    assert revenue() == r0 and _orders(cid) == 0


@seeded
def test_api_retaken_product_is_one_sale_recorded_once(app):
    c = login(app, RAVI)
    cid = _new(c)
    r0 = revenue()
    for role, line in [(C, "2 kg onions"), (S, "45"), (C, "ok"), (C, "no, leave it"), (C, "actually give the onions, 45 ok")]:
        _say(c, cid, role, line)
    oni = pid(c, "Onions")
    [d] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == oni["id"]]
    assert d["agreement"] == "agreed"
    conv = c.get(f"/api/sunday/b/kirana/conversations/{cid}").json()
    assert [t["state"] for t in conv["transactions"] if t["product_id"] == oni["id"]] == ["AGREED"]
    key = "r5-retake-" + str(d["id"])
    first = _confirm(c, d, key=key, expected_unit_price_paise=4500, expected_qty_milli=2000, expected_total_paise=9000)
    assert first.status_code == 200, first.text
    again = _confirm(c, d, key=key, expected_unit_price_paise=4500, expected_qty_milli=2000, expected_total_paise=9000)
    assert again.status_code == 200  # idempotent retry
    assert _orders(cid) == 1 and revenue() == r0 + 9000
