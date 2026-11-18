"""Round 6.1, Kirana negotiation intelligence (Kaira): failure categories of the dev14 development set (40 cases, 22 of them
Telugu script or Indian English) and the round-6 QA leftovers, fixed by category with variants in en / hi / hi-rom / te /
te-rom / mix. Typed transcripts only: nothing here measures speech recognition.

Development numbers (fixtures/kirana_negotiations_dev14.txt; tuned on, so not evidence of generalisation):
  first sight on b442e44: 27/40. After this round: 38/40 (two documented convention conflicts, below).

Failure categories of the 13 dev14 failures at first sight (stage -> cases):
  * transcript asides: "[किसी और से बात करते हुए] ...हाँ हाँ" (n17) and "[phone ringing] ek minute... haan mummy?" (n06): a
    "yes" said to someone else accepted the price (n06: a REVISED price);
  * clause boundaries: "Salt one kilo, okay. Soap... nah, skip" gave the "okay" to soap (n36); a product named first and then
    "skip" on its own ("Ginger I have at home actually, skip") was not declined (n22, n36);
  * quantity vs price in order lists: "సబ్బు రెండు", "sabun 4", "పాలు రెండు" read as a price of Rs 2 / 4 that made the
    whole order one "bundle" (n19, n20, n39); "పెరుగు ఒకటి" (curd, one) and "ఒక బ్రెడ్" (a bread) gave no quantity (n39,
    n23); Telugu "ఒక్కటి 35" / "28 ఒక్కటి" (35 for one) unread (n19, n39); the shopkeeper's "Eggs 48 tray" read as an
    order of 48 trays (n26);
  * bulk per-unit pricing: "5 किलो, 40 में?" after "42 a kilo for 5 kg" read as Rs 40 for 5 kg (n24);
  * lifecycle: a customer's "रहने दो, महंगे हैं" followed by the shopkeeper's lower "अच्छा 55 ले लो" stayed cancelled
    (n30); "Okay, forty-two for you. How much?" ... "Two kilo." lost the quantity (n01); a reply that was "[inaudible]"
    right after a counteroffer left the product as a plain live quote (n10).
Round-6 QA leftovers decided here:
  * "haan, pehle wala hi" after a revision is NOT an acceptance of the new price (owner rule: revised terms require explicit
    customer acceptance; "the earlier one" names the superseded terms): needs clarification, agreement revised_unaccepted;
  * a product-less price that does not fit the one open product ("150" after "rice 55 a kilo", 1 kg: off by more than 2x
    per unit and as the total) is no longer applied to it: recorded as unresolved, the product asks for a decision;
  * a known role heard with low confidence still accepts, capped at 0.5 (kept as built; documented by a test below).
Validation set dev15 (scored once on b442e44 and once on the frozen candidate 5270ef1, then inspected; never scored again):
  base 26/40 (Wilson 95% 0.50-0.78), AGREED precision 29/36; candidate 28/40 (0.55-0.82), AGREED precision 30/38. The
  candidate's precision was LOWER (one new wrong agreement: two products in separate sentences formed a bundle and the
  bundle counter's "de do" accepted the old single price). The categories found on inspection are fixed in the last
  section of this file with their own phrasings; the post-fix dev15 number was not measured (dev15 is no longer blind).
Convention conflicts (dev14 expectations not adopted; never edited):
  * dev14n23: a live (ended=false) quote with no agreement expects decision=yes; the older fixtures (en-04, en-14, hi-14,
    tr-13, ts-12, hi-d5-04) expect decision=no for a live quote. Kept as before.
  * dev14n26: a product with no quantity said in a bundle expects qty=1 unit; dev13n33 / test_sunday_negotiation keep qty
    None while NEGOTIATING. Kept as before.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, LANGS, SKU, evaluate, load

C, S, U = "customer", "shopkeeper", "unknown"
DEV14 = load(FIXTURES.parent / "kirana_negotiations_dev14.txt")
DEV14_CONFLICTS = {
    "dev14n23": "a live quote with no agreement asks for no decision (older fixtures en-04, en-14, hi-14, tr-13, ts-12, "
                "hi-d5-04); dev14 expects decision=yes",
    "dev14n26": "a product with no quantity said keeps qty None while NEGOTIATING (dev13n33 conflict, "
                "test_sunday_negotiation); dev14 expects 1 unit",
}


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


# --------------------------------------------------------------------------- the dev14 development set
def test_dev14_shape():
    assert len(DEV14) == 40 and len({c.id for c in DEV14}) == 40 and {c.lang for c in DEV14} == set(LANGS)


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(reason=DEV14_CONFLICTS[c.id], strict=True)]
                                               if c.id in DEV14_CONFLICTS else []) for c in DEV14])
def test_dev14_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


# --------------------------------------------------------------------------- asides: a "yes" said to someone else
@pytest.mark.parametrize("aside", [
    "[किसी और से बात करते हुए] ...हाँ हाँ, आ रही हूँ।",                 # hi
    "[talking to someone else] ...yes yes, coming.",                    # en
    "[kisi aur se baat karte hue] haan haan, aa rahi hoon.",            # hi-rom
    "[వేరే వాళ్ళతో మాట్లాడుతూ] ...సరే సరే, వస్తున్నా.",                  # te
    "[aside, to her son] sare sare, vastunna.",                         # te-rom
    "[to someone else] ok ok, aa raha hoon.",                           # mix
])
def test_yes_said_to_someone_else_is_not_an_acceptance(aside):
    a = run((C, "moong dal ek kilo"), (S, "130"), (C, "120?"), (S, "125 last"), (C, aside), ended=True)
    t = one(a, "PUL-MOO")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision


@pytest.mark.parametrize("ring", [
    "[phone ringing] ek minute... haan mummy?",
    "[phone ringing] one minute... yes ma, I'm at the shop.",
    "[ఫోన్ మోగుతోంది] ఒక్క నిమిషం... సరే అమ్మా.",
    "[phone ringing] oka nimisham... sare amma.",
])
def test_yes_said_into_a_ringing_phone_never_accepts_a_revised_price(ring):
    a = run((C, "Paneer aadha kilo."), (S, "380 kilo hai, aadha 190."), (C, "360 lagao kilo."), (S, "Theek hai 360."),
            (C, "Done."), (S, "Sorry madam, rate list dekha, 370 se kam nahi."), (C, ring))
    t = one(a, "DAI-PAN")
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted" and t.needs_decision


def test_words_after_a_ring_marker_without_a_pause_are_still_speech():
    a = run((C, "1 kg sugar"), (S, "44 rupees"), (C, "[phone ringing] ok, 44 done"))
    assert terms(one(a, "SPC-SUG")) == ("AGREED", 1000, 4400, 4400)


# --------------------------------------------------------------------------- clause boundaries and "skip"
@pytest.mark.parametrize("turns", [
    [(C, "One soap and one kilo salt."), (S, "Soap 35, salt 25 a kilo."), (C, "Salt one kilo, okay. Soap... nah, skip, I'll order online.")],
    [(C, "ek sabun aur ek kilo namak"), (S, "sabun 35, namak 25 rupaye kilo"), (C, "namak ek kilo, theek hai. sabun... skip, online le lungi.")],
    [(C, "okka sabbu, oka kilo uppu"), (S, "sabbu 35, uppu kilo 25"), (C, "uppu oka kilo, sare. sabbu... skip, online lo teesukunta.")],
])
def test_ok_closing_one_products_sentence_does_not_accept_the_next(turns):
    a = run(*turns, ended=True)
    assert terms(one(a, "SPC-SAL")) == ("AGREED", 1000, 2500, 2500)
    soap = one(a, "HOU-SOP")
    assert soap.state == "CANCELLED" and soap.agreed_price_paise is None


@pytest.mark.parametrize("last", ["Okay garlic 210. Ginger I have at home actually, skip.",
                                  "theek hai lahsun 210. adrak ghar pe hai, skip.",
                                  "sare vellulli 210. allam intlo undi, skip."])
def test_product_then_skip_declines_that_product(last):
    a = run((C, "Garlic quarter kilo, ginger quarter kilo."), (S, "Garlic 220 per kilo, ginger 160."), (C, "give garlic at 200."),
            (S, "Garlic 210."), (C, last), ended=True)
    assert terms(one(a, "VEG-GAR")) == ("AGREED", 250, 21000, 5250)
    assert one(a, "VEG-GIN").state == "CANCELLED"


def test_skip_without_a_product_of_its_own_declines_nothing():
    a = run((C, "1 kg sugar"), (S, "44 rupees"), (C, "ok, skip the bag"), ended=True)
    assert terms(one(a, "SPC-SUG")) == ("AGREED", 1000, 4400, 4400)


# --------------------------------------------------------------------------- counts in order lists
@pytest.mark.parametrize("order, sku, qty", [
    ("నెయ్యి అర లీటర్, టీ పొడి ఒక ప్యాకెట్, సబ్బు రెండు.", "HOU-SOP", 2000),     # te
    ("Surf 1 kilo aur sabun 4.", "HOU-SOP", 4000),                                  # hi-rom
    ("दही एक, दूध दो पैकेट, साबुन तीन", "HOU-SOP", 3000),                        # hi
    ("ghee half litre, tea powder one packet, soap 2", "HOU-SOP", 2000),            # en
    ("neyyi ara litre, tea podi oka packet, sabbu rendu", "HOU-SOP", 2000),         # te-rom
    ("ghee aadha litre, chai patti ek packet, sabun 2 please", "HOU-SOP", 2000),    # mix
])
def test_small_number_after_a_product_in_an_order_list_is_a_count_not_a_bundle(order, sku, qty):
    a = run((C, order))
    t = one(a, sku)
    assert t.qty_milli == qty and not t.offers and t.bundle_total_paise is None
    assert all(x.bundle_total_paise is None for x in a.transactions)


@pytest.mark.parametrize("turns", [
    [(C, "పెరుగు ఒకటి, పాలు రెండు."), (S, "పెరుగు 40, పాలు 28 ఒక్కటి.")],
    [(C, "perugu okati, paalu rendu"), (S, "perugu 40, paalu 28 okkati")],
    [(C, "curd one, milk two"), (S, "curd 40, milk 28 each")],
    [(C, "dahi ek, doodh do packet"), (S, "dahi 40, doodh 28 ka ek")],
])
def test_one_after_a_product_is_a_count_and_okkati_gives_a_price_for_one(turns):
    a = run(*turns)
    cur, mlk = one(a, "DAI-CUR"), one(a, "DAI-MLK")
    assert cur.qty_milli == 1000 and mlk.qty_milli == 2000
    assert [(o.price_paise, o.basis) for o in mlk.offers] == [(2800, "per_unit")]


@pytest.mark.parametrize("first", ["అన్నా ఒక బ్రెడ్ ఇవ్వండి", "anna oka bread ivvandi", "okka bread anna"])
def test_telugu_oka_before_a_product_is_one_of_it(first):
    assert one(run((C, first), (S, "45")), "BAK-BRD").qty_milli == 1000


def test_telugu_oka_elsewhere_is_still_an_article():
    a = run((C, "oka nimisham anna, bread"), (S, "45"))
    assert one(a, "BAK-BRD").qty_milli is None


@pytest.mark.parametrize("quote", ["Eggs 48 tray, bread 45.", "anda 48 tray, bread 45", "గుడ్లు 48 ట్రే, బ్రెడ్ 45"])
def test_shopkeepers_number_with_a_pack_unit_is_the_pack_price(quote):
    a = run((C, "eggs two trays and one bread"), (S, quote))
    egg = one(a, "BAK-EGG")
    assert egg.qty_milli == 2000 and [(o.price_paise, o.basis) for o in egg.offers] == [(4800, "per_unit")]
    assert one(a, "BAK-BRD").bundle_total_paise is None


def test_customers_large_pack_order_stays_a_quantity():
    a = run((C, "eggs 30 trays"), (S, "48 a tray"))
    assert one(a, "BAK-EGG").qty_milli == 30000


# --------------------------------------------------------------------------- bulk per-unit pricing
@pytest.mark.parametrize("turns", [
    [(C, "प्याज़ कितने का है?"), (S, "45 किलो। 5 किलो लोगे तो 42 लगा दूँगा।"), (C, "5 किलो, 40 में?"), (S, "नहीं, 42 ही।"),
     (C, "ठीक है, 42 वाला, 5 किलो।")],
    [(C, "pyaaz kitne ka?"), (S, "45 kilo. 5 kilo loge to 42."), (C, "5 kilo, 40 mein?"), (S, "nahi, 42 hi."), (C, "theek hai, 42, 5 kilo.")],
    [(C, "onions how much?"), (S, "45 a kilo. For 5 kilo I'll do 42."), (C, "5 kilo for 40?"), (S, "No, 42 only."), (C, "Okay, 42, 5 kilo.")],
])
def test_bulk_counter_with_mein_is_per_unit(turns):
    assert terms(one(run(*turns), "VEG-ONI")) == ("AGREED", 5000, 4200, 21000)


def test_mein_with_a_plausible_total_stays_the_total():
    a = run((C, "2 kilo pyaaz"), (S, "45 kilo"), (C, "85 mein do"), (S, "theek hai"))
    assert terms(one(a, "VEG-ONI")) == ("AGREED", 2000, 4250, 8500)


# --------------------------------------------------------------------------- declined over price, then a lower offer
@pytest.mark.parametrize("turns", [
    [(C, "केले एक किलो दे दो।"), (S, "60 किलो।"), (C, "रहने दो, महंगे हैं।"), (S, "अच्छा 55 ले लो।"), (C, "चलो ठीक है, 55, एक किलो।")],
    [(C, "kele ek kilo"), (S, "60 kilo"), (C, "rehne do, mehnga hai"), (S, "accha 55 le lo"), (C, "chalo theek hai 55")],
    [(C, "one kilo bananas"), (S, "60 a kilo"), (C, "leave it, too costly"), (S, "okay take it for 55"), (C, "fine, 55")],
    [(C, "arati pandlu oka kilo"), (S, "60 kilo"), (C, "vaddu, chala ekkuva"), (S, "sare 55 teesko"), (C, "sare 55")],
    [(C, "అరటి పండ్లు ఒక కిలో"), (S, "60 కిలో"), (C, "వద్దు, చాలా ఎక్కువ"), (S, "సరే బనానా 55"), (C, "సరే 55")],
])
def test_shopkeepers_lower_offer_after_a_decline_reopens_the_same_sale(turns):
    a = run(*turns, ended=True)
    assert len(a.transactions) == 1
    assert terms(one(a, "FRU-BAN")) == ("AGREED", 1000, 5500, 5500)


@pytest.mark.parametrize("last", [[], [(C, "nahi, phir bhi nahi")], [(U, "ok", 0.5)]])
def test_lower_offer_after_a_decline_is_never_agreed_without_the_customer(last):
    a = run((C, "kele ek kilo"), (S, "60 kilo"), (C, "rehne do, mehnga hai"), (S, "accha 55 le lo"), *last, ended=True)
    t = one(a, "FRU-BAN")
    assert t.agreed_price_paise is None and t.state in ("NEGOTIATING", "CANCELLED")


@pytest.mark.parametrize("turns", [
    [(C, "kele ek kilo"), (S, "60 kilo"), (C, "bye, kahin aur se le lungi"), (S, "accha 55 le lo")],   # a walk-away
    [(C, "kele ek kilo"), (S, "60 kilo"), (C, "rehne do, mehnga hai"), (S, "accha 65 le lo")],          # not lower
    [(C, "kele ek kilo"), (S, "60 kilo"), (C, "rehne do, mehnga hai"), (C, "aur kuch nahi"), (S, "55 le lo")],  # not next
])
def test_decline_is_not_revived_by_anything_else(turns):
    a = run(*turns, ended=True)
    assert one(a, "FRU-BAN").state == "CANCELLED"


# --------------------------------------------------------------------------- quantity after a per-unit agreement
@pytest.mark.parametrize("turns", [
    [(C, "Bhaiya, onions how much today?"), (S, "Forty-five per kilo."), (C, "Give at forty-two."),
     (S, "Okay, forty-two for you. How much?"), (C, "Two kilo. And potatoes?")],
    [(C, "pyaaz kitne ka?"), (S, "45 kilo"), (C, "42 lagao"), (S, "theek hai 42. kitna?"), (C, "do kilo")],
    [(C, "ఉల్లిపాయలు ఎంత?"), (S, "కిలో 45"), (C, "42 కి ఇవ్వండి"), (S, "సరే 42. ఎన్ని?"), (C, "రెండు కిలోలు")],
])
def test_quantity_said_after_a_per_unit_agreement_completes_it(turns):
    assert terms(one(run(*turns, ended=True), "VEG-ONI")) == ("AGREED", 2000, 4200, 8400)


def test_quantity_after_agreement_is_not_given_to_one_of_two_agreed_sales():
    a = run((C, "onion and tomato"), (S, "onion 45 a kilo, tomato 40 a kilo"), (C, "ok"), (C, "two kilo"), ended=True)
    assert one(a, "VEG-ONI").qty_milli == 1000 and one(a, "VEG-TOM").qty_milli == 1000  # assumed 1 unit, flagged as before


# --------------------------------------------------------------------------- an unheard reply
@pytest.mark.parametrize("gap", ["[inaudible] ...", "[अस्पष्ट]", "[వినిపించలేదు] ...", "[सुनाई नहीं दिया]"])
def test_unheard_reply_to_an_offer_asks_for_a_decision_and_never_accepts(gap):
    a = run((C, "toor dal one kilo"), (S, "150"), (C, "little less no?"), (S, "for you 145"), (C, "make it 140"), (S, gap))
    t = one(a, "PUL-TOO")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision


def test_garbled_price_line_without_an_offer_is_unchanged():
    a = run((C, "1 kg potatoes"), (S, "[inaudible] rupees"), (C, "ok"))
    t = one(a, "VEG-POT")
    assert t.state == "NEGOTIATING" and not t.needs_decision


# --------------------------------------------------------------------------- QA leftover: "the earlier one" after a revision
@pytest.mark.parametrize("answer", ["haan, pehle wala hi", "हाँ, पहले वाला ही", "yes, the earlier one", "ok, old price",
                                    "సరే, ముందుది", "sare, paata rate", "theek hai, purana rate"])
def test_earlier_one_after_a_revision_is_not_explicit_acceptance(answer):
    a = run((C, "ek kilo chawal"), (S, "55 kilo"), (C, "theek hai"), (S, "sorry, 58 ho gaya"), (C, answer), ended=True)
    t = one(a, "GRN-RIC")
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted" and t.agreed_price_paise is None
    assert t.needs_decision and [r["to_price_paise"] for r in t.revisions] == [5800]


@pytest.mark.parametrize("answer", ["haan 58 theek hai", "ok, 58 done", "సరే 58"])
def test_explicit_acceptance_of_the_revised_price_still_agrees(answer):
    a = run((C, "ek kilo chawal"), (S, "55 kilo"), (C, "theek hai"), (S, "sorry, 58 ho gaya"), (C, answer), ended=True)
    assert terms(one(a, "GRN-RIC")) == ("AGREED", 1000, 5800, 5800)


# --------------------------------------------------------------------------- QA leftover: product-less implausible price
@pytest.mark.parametrize("turns", [
    [(C, "ek kilo chawal"), (S, "55 kilo"), (C, "150")],
    [(C, "1 kg rice"), (S, "55 per kilo"), (S, "150")],
    [(C, "ఒక కిలో బియ్యం"), (S, "కిలో 55"), (C, "150")],
    [(C, "1 kg rice"), (S, "55 per kilo"), (C, "ok"), (S, "wait, 150 now")],
])
def test_productless_price_that_does_not_fit_the_open_product_is_not_applied(turns):
    a = run(*turns, ended=True)
    t = one(a, "GRN-RIC")
    assert all(o.price_paise != 15000 for o in t.offers) and t.needs_decision
    assert any("does not fit" in u["reason"] for u in a.unresolved)


@pytest.mark.parametrize("turns, want", [
    ([(C, "3 kg rice"), (S, "55 per kilo"), (C, "150"), (S, "ok")], ("AGREED", 3000, 5000, 15000)),   # a total for 3 kg
    ([(C, "1 kg rice"), (S, "55 per kilo"), (C, "50"), (S, "ok")], ("AGREED", 1000, 5000, 5000)),     # a counteroffer
    ([(C, "1 kg rice"), (S, "55 per kilo"), (C, "ok"), (S, "wait, 58 now"), (C, "ok 58")], ("AGREED", 1000, 5800, 5800)),
])
def test_productless_price_that_fits_is_still_applied(turns, want):
    assert terms(one(run(*turns), "GRN-RIC")) == want


# --------------------------------------------------------------------------- invariants re-checked for the new rules
def test_low_confidence_known_role_still_accepts_capped():
    a = run((C, "1 kg sugar"), (S, "44 rupees"), (C, "ok", 0.4))
    t = one(a, "SPC-SUG")
    assert terms(t) == ("AGREED", 1000, 4400, 4400) and t.confidence <= 0.5


@pytest.mark.parametrize("ask", ["thoda kam karo", "little less no?", "konchem tagginchandi", "40 mein do"])
def test_discount_request_or_counter_after_revival_is_not_acceptance(ask):
    a = run((C, "kele ek kilo"), (S, "60 kilo"), (C, "rehne do, mehnga hai"), (S, "accha 55 le lo"), (C, ask), ended=True)
    assert one(a, "FRU-BAN").agreed_price_paise is None


def test_new_rules_are_idempotent_under_reanalysis():
    turns = [(C, "Surf 1 kilo aur sabun 4."), (S, "Surf 110, sabun 35 ka ek."), (C, "Chaar sabun 130 mein de do."),
             (S, "Theek hai, chaar 130."), (C, "Chalo, surf rehne do aaj.")]
    a1, a2 = run(*turns, ended=True), run(*turns, ended=True)
    assert [(t.key, terms(t)) for t in a1.transactions] == [(t.key, terms(t)) for t in a2.transactions]
    assert terms(one(a1, "HOU-SOP")) == ("AGREED", 4000, 3250, 13000) and one(a1, "HOU-DET").state == "CANCELLED"
    assert all(t.state != "COMPLETED" for t in a1.transactions)


# =========================================================================== after the dev15 first-sight score
# Categories found by inspecting dev15 AFTER its single first-sight score on the frozen candidate 5270ef1 (dev15 was not
# scored again). Each is a general rule with its own phrasings here (none copied from dev15). Most remove false agreements.
@pytest.mark.parametrize("turns", [
    [(C, "ek kilo kele"), (S, "Kela 60 kilo. Apple bhi hai, 180."), (C, "Apple nahi chahiye. Kele 55 mein dedo."), (S, "58."),
     (C, "Chalo 58, done.")],
    [(C, "one kilo bananas"), (S, "Bananas 60 a kilo. Apples also there, 180."), (C, "Don't want apples. Bananas, give for 55."),
     (S, "58."), (C, "Okay 58, done.")],
    [(C, "oka kilo arati pandlu"), (S, "arati pandlu 60 kilo. apple kuda undi, 180."), (C, "apple vaddu. arati pandlu 55 ki ivvandi."),
     (S, "58."), (C, "sare 58.")],
])
def test_products_in_separate_sentences_never_share_a_price(turns):
    a = run(*turns, ended=True)
    assert terms(one(a, "FRU-BAN")) == ("AGREED", 1000, 5800, 5800)
    assert all(t.bundle_total_paise is None for t in a.transactions)


@pytest.mark.parametrize("counter", ["aloo aur pyaaz 150 mein de do", "potatoes and onions, give both for 150",
                                     "aloo, pyaaz rendu 150 ki ivvandi"])
def test_a_bundle_counter_with_a_give_verb_accepts_no_single_price(counter):
    a = run((C, "ek kilo aloo, ek kilo pyaaz"), (S, "aloo 40, pyaaz 45"), (C, counter), ended=True)
    for sku in ("VEG-POT", "VEG-ONI"):
        assert one(a, sku).state == "NEGOTIATING" and one(a, sku).agreed_price_paise is None


@pytest.mark.parametrize("decline", ["Apple nakko.", "apple nakko bhaiya", "nakko apple"])
def test_nakko_declines(decline):
    a = run((C, "ek kilo apple"), (S, "180 kilo"), (C, decline), ended=True)
    assert one(a, "FRU-APP").state == "CANCELLED"


@pytest.mark.parametrize("order", ["half kg paneer and a dozen... no, one tray of eggs",
                                   "aadha kilo paneer aur ek darjan... nahi, ek tray anda"])
def test_a_self_correction_after_and_belongs_to_the_next_product(order):
    a = run((C, order))
    assert one(a, "DAI-PAN").qty_milli == 500 and one(a, "BAK-EGG").qty_milli == 1000


@pytest.mark.parametrize("reply", ["हाँ जी, आपको क्या चाहिए? [दूसरे ग्राहक से]", "haan ji, aapko kya chahiye? [to another customer]",
                                   "yes sir, what do you need? [to the next customer]", "సరే అండి, మీకేం కావాలి? [ఇంకో కస్టమర్ తో]"])
def test_a_reply_marked_as_said_to_another_customer_is_not_an_acceptance(reply):
    a = run((C, "paneer aadha kilo"), (S, "190"), (C, "170 de do"), (S, "180"), (C, "175 mein do to lungi"), (S, reply))
    t = one(a, "DAI-PAN")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None


def test_words_before_an_other_customer_marker_in_an_earlier_sentence_still_count():
    a = run((C, "1 kg sugar"), (S, "44 rupees"), (C, "ok done. bhaiya ek minute [to someone else]"))
    assert terms(one(a, "SPC-SUG")) == ("AGREED", 1000, 4400, 4400)


@pytest.mark.parametrize("aside", ["(फ़ोन पर) हाँ, आ रही हूँ...", "(on phone) yes yes, coming...", "(ఫోన్ లో) సరే, వస్తున్నా..."])
def test_parenthesised_annotations_are_not_speech(aside):
    a = run((C, "moong dal do kilo"), (S, "130 kilo, do kilo 260"), (U, "250 kar do", 0.5), (S, "chalo 250, theek hai"),
            (C, aside), ended=True)
    t = one(a, "PUL-MOO")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision


@pytest.mark.parametrize("revision", ["ఒక్క నిమిషం, రేటు మారింది, అర కిలో నూట ఇరవై.", "okka nimisham, rate maarindi, ara kilo 120",
                                      "ayyo, kotha stock, ara kilo 120", "wait, new stock, half kilo 120"])
def test_telugu_and_english_revision_cues_reopen_an_agreed_price(revision):
    a = run((C, "vellulli ara kilo"), (S, "ara kilo 110"), (C, "sare"), (S, revision), (C, "enti babu idi..."))
    t = one(a, "VEG-GAR")
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted" and t.needs_decision


@pytest.mark.parametrize("last", ["సరే, యాభై రెండు. ఐదు కిలోలు కట్టు.", "sare, yabhai rendu. aidu kilolu kattu.",
                                  "theek hai, 52. paanch kilo pack kar do."])
def test_quantity_followed_by_a_pack_it_verb_is_not_an_unknown_product(last):
    a = run((C, "sona masoori biyyam aidu kilolu"), (S, "55"), (C, "50 ivvu"), (S, "sare, meeku 52."), (C, last))
    assert terms(one(a, "GRN-RIC")) == ("AGREED", 5000, 5200, 26000)
