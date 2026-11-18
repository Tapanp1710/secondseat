"""Multilingual negotiation scenarios for the deterministic extractor: English, Hindi (romanised and Devanagari), Telugu
(romanised and Telugu script) and Telugu-English / Telugu-Hindi code-switching.

The catalogue mirrors scripts/seed_sunday.py (same names, units, list prices and aliases). Telugu product names come
from negotiation._EXTRA_ALIASES; Devanagari product names are NOT built into the extractor, so the Devanagari scenarios
use CAT_HI, which adds the Devanagari aliases recommended for the seed (see docs/sunday/NEGOTIATION_EVAL.md).
Every expectation is exact: product, state, quantity (milli-units), agreed per-unit and total price (paise).
Agreement is never completion: no scenario may produce COMPLETED.
"""
import pytest

from secondseat.sunday.negotiation import CatalogueItem, Utt, _merge_numbers, _normalise, analyse

POT, ONI, TOM, RIC, SUG, MLK, SOP, OIL = 1, 2, 3, 4, 5, 6, 7, 8
CAT = [
    CatalogueItem(POT, "Potatoes", ["potato", "potatoes", "aloo", "alu", "aaloo"], "kg", 4000),
    CatalogueItem(ONI, "Onions", ["onion", "onions", "pyaaz", "pyaz", "kanda"], "kg", 4500),
    CatalogueItem(TOM, "Tomatoes", ["tomato", "tomatoes", "tamatar"], "kg", 3500),
    CatalogueItem(RIC, "Rice (Sona Masoori)", ["rice", "chawal", "sona masoori"], "kg", 5500),
    CatalogueItem(SUG, "Sugar", ["sugar", "cheeni", "chini", "shakkar"], "kg", 4400),
    CatalogueItem(MLK, "Milk (500 ml)", ["milk", "doodh", "dudh"], "pack", 2800),
    CatalogueItem(SOP, "Soap", ["soap", "sabun"], "piece", 3500),
    CatalogueItem(OIL, "Sunflower oil", ["sunflower oil", "oil", "tel", "refined"], "l", 14000),
]
_HI_ALIASES = {POT: ["आलू"], ONI: ["प्याज"], TOM: ["टमाटर"], RIC: ["चावल"], SUG: ["चीनी"], MLK: ["दूध"], SOP: ["साबुन"],
               OIL: ["तेल"]}
CAT_HI = [CatalogueItem(c.product_id, c.name, c.aliases + _HI_ALIASES[c.product_id], c.unit, c.price_paise) for c in CAT]
C, S, U = "customer", "shopkeeper", "unknown"


def run(*pairs, cat=CAT, ended=False, conf=None):
    us = [Utt(i + 1, r, t, (conf or {}).get(i + 1, 1.0)) for i, (r, t) in enumerate(pairs)]
    a = analyse(us, cat, ended=ended)
    assert all(t.state != "COMPLETED" for t in a.transactions)  # agreement is never completion
    return a


def one(a, pid=None):
    ts = [t for t in a.transactions if pid is None or t.product_id == pid]
    assert len(ts) == 1, a.transactions
    return ts[0]


def agreed(a, pid, qty, unit_paise, total_paise):
    t = one(a, pid)
    assert (t.state, t.product_id, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise) == \
        ("AGREED", pid, qty, unit_paise, total_paise), t
    assert t.needs_decision  # a human still has to confirm it
    return t


# ───────────────────────── the core Kirana example, in every language ─────────────────────────

def test_core_telugu_english_code_switch():
    a = run((C, "1 kg potatoes ivvandi"), (S, "aravai rupayalu"), (C, "yabhai?"), (S, "yabhai aidu"), (C, "sare"),
            (S, "ok, deal"))
    t = agreed(a, POT, 1000, 5500, 5500)
    assert [o.price_paise for o in t.offers] == [6000, 5000, 5500]
    assert [o.by for o in t.offers] == [S, C, S]           # the customer's counteroffer is used, not only the shopkeeper's
    assert 3 in t.evidence and 5 in t.evidence            # evidence includes customer turns
    assert t.confidence >= 0.85


def test_core_telugu_script():
    a = run((C, "ఒక కిలో బంగాళాదుంపలు ఇవ్వండి"), (S, "అరవై రూపాయలు"), (C, "యాభై?"), (S, "యాభై ఐదు"), (C, "సరే"),
            (S, "ఓకే డీల్"))
    t = agreed(a, POT, 1000, 5500, 5500)
    assert [o.price_paise for o in t.offers] == [6000, 5000, 5500]


def test_core_telugu_script_fused_compound_and_native_digits():
    a = run((C, "౧ కిలో బంగాళాదుంపలు"), (S, "అరవై"), (C, "యాభై"), (S, "యాభైఐదు"), (C, "సరే"))
    agreed(a, POT, 1000, 5500, 5500)


def test_core_romanised_telugu_fused_compound():
    a = run((C, "oka kilo bangaladumpalu kavali"), (S, "kilo aravai"), (C, "yabhai ki ivvandi"), (S, "yabhaiaidu"),
            (C, "sare andi"))
    agreed(a, POT, 1000, 5500, 5500)


def test_core_hindi_romanised():
    a = run((C, "ek kilo aloo dena"), (S, "saath rupaye"), (C, "pachaas"), (S, "pachpan"), (C, "theek hai"))
    agreed(a, POT, 1000, 5500, 5500)


def test_core_hindi_devanagari():
    a = run((C, "एक किलो आलू दीजिए"), (S, "साठ रुपये"), (C, "पचास"), (S, "पचपन"), (C, "ठीक है"), cat=CAT_HI)
    t = agreed(a, POT, 1000, 5500, 5500)
    assert [o.price_paise for o in t.offers] == [6000, 5000, 5500]


def test_core_hindi_devanagari_native_digits():
    a = run((C, "१ किलो आलू"), (S, "६० रुपये"), (C, "५०"), (S, "५५"), (C, "चलेगा"), cat=CAT_HI)
    agreed(a, POT, 1000, 5500, 5500)


def test_core_english_words():
    a = run((C, "one kilo potatoes please"), (S, "sixty rupees"), (C, "fifty"), (S, "fifty five"), (C, "okay"),
            (S, "deal"))
    agreed(a, POT, 1000, 5500, 5500)


def test_core_telugu_hindi_mix():
    a = run((C, "ek kilo aloo ivvandi"), (S, "aravai"), (C, "pachaas"), (S, "yabhai aidu"), (C, "theek hai"))
    agreed(a, POT, 1000, 5500, 5500)


def test_telugu_script_with_ascii_digits():
    a = run((C, "1 కిలో టమాటా"), (S, "40 రూపాయలు"), (C, "30"), (S, "35"), (C, "సరే"))
    agreed(a, TOM, 1000, 3500, 3500)


# ───────────────────────── acceptance words ─────────────────────────

@pytest.mark.parametrize("word", ["sare", "sari", "saru", "okay andi", "theek hai", "chalega", "done", "deal",
                                  "సరే", "అలాగే", "ठीक है", "चलेगा", "teesukunta"])
def test_acceptance_words_agree_on_the_standing_offer(word):
    a = run((C, "1 kg potatoes"), (S, "yabhai aidu"), (C, word), cat=CAT_HI)
    agreed(a, POT, 1000, 5500, 5500)


def test_shopkeeper_accepts_customers_offer_in_telugu():
    a = run((C, "1 kg potatoes yabhai ki istara?"), (S, "sare, istanu"))
    t = agreed(a, POT, 1000, 5000, 5000)
    assert t.offers[0].by == C


def test_shopkeeper_cannot_accept_their_own_offer():
    a = run((C, "1 kg potatoes"), (S, "yabhai aidu"), (S, "sare"))
    t = one(a)
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None


def test_telugu_restated_same_price_is_acceptance():
    a = run((C, "two kg tomatoes kavali"), (S, "kilo ki muppai aidu"), (C, "muppai ki ivvandi"), (S, "ok muppai"))
    agreed(a, TOM, 2000, 3000, 6000)


def test_uncertain_speaker_on_the_accepting_turn_caps_confidence():
    a = run((C, "1 kg potatoes ivvandi"), (S, "aravai rupayalu"), (C, "yabhai"), (S, "yabhai aidu"), (U, "sare"),
            conf={5: 0.4})
    t = one(a)
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance (was: AGREED at 55,
    # capped, "speaker of the decisive turn is uncertain"). Unagreed with a pending decision; the cap still holds.
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision
    assert t.confidence <= 0.5 and "an unidentified speaker said yes; the customer's acceptance was not established" in t.uncertainty
    assert [r["utterance_id"] for r in a.unresolved] == [5]


# ───────────────────────── quantities, units and larger numbers ─────────────────────────

def test_telugu_two_kilos_onions_per_kilo_price():
    a = run((C, "rendu kilolu ullipayalu"), (S, "kilo nalabhai aidu"), (C, "nalabhai ki ivvandi"),
            (S, "ledu, nalabhai rendu"), (C, "okay andi"))
    t = agreed(a, ONI, 2000, 4200, 8400)
    assert [o.price_paise for o in t.offers] == [4500, 4000, 4200]


def test_telugu_half_kilo():
    a = run((C, "ara kilo tamatalu"), (S, "iravai rupayalu"), (C, "sare"))
    agreed(a, TOM, 500, 4000, 2000)


def test_telugu_quarter_kilo_in_script():
    a = run((C, "పావు కిలో టమాటాలు"), (S, "పది రూపాయలు"), (C, "సరే"))
    agreed(a, TOM, 250, 4000, 1000)


def test_telugu_hundreds():
    a = run((C, "aidu kilolu biyyam"), (S, "rendu vandala yabhai"), (C, "rendu vandalu"), (S, "rendu vandala iravai"),
            (C, "sare"))
    t = agreed(a, RIC, 5000, 4400, 22000)
    assert [o.price_paise for o in t.offers] == [25000, 20000, 22000]


def test_telugu_nuta_combining_hundred():
    a = run((C, "moodu kilolu panchadara"), (S, "nuta yabhai"), (C, "sare"))
    agreed(a, SUG, 3000, 5000, 15000)


def test_telugu_hundred_plus_tens_per_litre_oil():
    a = run((C, "oka litre nune"), (S, "nooru nalabhai"), (C, "nooru muppai"), (S, "nooru muppai aidu"),
            (C, "teesukunta"))
    agreed(a, OIL, 1000, 13500, 13500)


def test_telugu_packets_of_milk():
    a = run((C, "rendu packetlu paalu"), (S, "yabhai aidu"), (C, "sare"))
    agreed(a, MLK, 2000, 2750, 5500)


def test_dozen_soap_in_telugu_is_twelve_pieces():
    a = run((C, "oka dozen sabbulu"), (S, "400 rupayalu"), (C, "sare"))
    agreed(a, SOP, 12000, 3333, 40000)


def test_dozen_soap_in_hindi():
    a = run((C, "ek darjan sabun"), (S, "chaar sau rupaye"), (C, "theek hai"))
    agreed(a, SOP, 12000, 3333, 40000)


def test_hindi_two_kilo_onions_total_price():
    a = run((C, "do kilo pyaaz"), (S, "nabbe rupaye"), (C, "assi"), (S, "pachasi"), (C, "done"))
    agreed(a, ONI, 2000, 4250, 8500)


def test_devanagari_two_kilo_onions():
    a = run((C, "दो किलो प्याज़"), (S, "नब्बे रुपये"), (C, "ठीक है"), cat=CAT_HI)
    agreed(a, ONI, 2000, 4500, 9000)


def test_devanagari_hundreds():
    a = run((C, "पांच किलो चावल"), (S, "दो सौ पचास रुपये"), (C, "चलेगा"), cat=CAT_HI)
    agreed(a, RIC, 5000, 5000, 25000)


def test_english_do_as_verb_is_not_two():
    a = run((C, "2 kg onions"), (S, "90"), (C, "can you do 80?"), (S, "85"), (C, "fine"))
    agreed(a, ONI, 2000, 4250, 8500)


def test_english_do_a_little_less_creates_no_offer():
    a = run((C, "1 kg potatoes"), (S, "60"), (C, "can you do a little less?"))
    t = one(a)
    assert [o.price_paise for o in t.offers] == [6000] and t.qty_milli == 1000


def test_oka_without_a_unit_is_not_the_number_one():
    a = run((C, "1 kg potatoes"), (S, "oka nimisham"), (S, "aravai"))
    t = one(a)
    assert [o.price_paise for o in t.offers] == [6000]


def test_two_products_in_telugu_one_after_the_other():
    a = run((C, "oka kilo bangaladumpalu"), (S, "yabhai"), (C, "sare"), (C, "rendu kilolu ullipayalu"),
            (S, "kilo nalabhai"), (C, "sare"))
    agreed(a, POT, 1000, 5000, 5000)
    agreed(a, ONI, 2000, 4000, 8000)


# ───────────────────────── rejection, walk-away, not available ─────────────────────────

def test_telugu_ledu_before_any_price_is_out_of_stock():
    a = run((C, "rendu kilolu tamata ivvandi"), (S, "ledu andi"))
    t = one(a)
    assert (t.state, t.cancel_reason, t.needs_decision) == ("CANCELLED", "out_of_stock", False)


def test_telugu_script_stock_ledu_is_out_of_stock():
    a = run((C, "రెండు కిలోల బియ్యం కావాలి"), (S, "స్టాక్ లేదు"))
    t = one(a)
    assert (t.product_id, t.state, t.cancel_reason) == (RIC, "CANCELLED", "out_of_stock")


def test_telugu_ayipoyindi_is_out_of_stock():
    a = run((C, "1 kg tomatoes"), (S, "tamatalu ayipoyindi"))
    assert (one(a).state, one(a).cancel_reason) == ("CANCELLED", "out_of_stock")


def test_hindi_devanagari_stock_nahi_hai_is_out_of_stock():
    a = run((C, "एक किलो चीनी"), (S, "स्टॉक नहीं है"), cat=CAT_HI)
    t = one(a)
    assert (t.product_id, t.state, t.cancel_reason) == (SUG, "CANCELLED", "out_of_stock")


def test_telugu_ledu_after_offers_is_a_rejection_not_a_stock_out():
    a = run((C, "1 kg potatoes"), (S, "aravai"), (C, "yabhai"), (S, "ledu"))
    t = one(a)
    assert t.state == "NEGOTIATING" and t.cancel_reason is None
    assert [o.price_paise for o in t.offers] == [6000, 5000]


def test_customer_ledu_is_never_a_stock_out():
    a = run((C, "1 kg potatoes"), (C, "ledu"))
    assert one(a).state != "CANCELLED"


def test_telugu_vaddu_is_customer_declined():
    a = run((C, "1 kg potatoes"), (S, "aravai"), (C, "vaddu"))
    t = one(a)
    assert (t.state, t.cancel_reason) == ("CANCELLED", "customer_declined")


def test_hindi_devanagari_nahi_chahiye_is_customer_declined():
    a = run((C, "एक किलो आलू"), (S, "साठ रुपये"), (C, "नहीं चाहिए"), cat=CAT_HI)
    assert (one(a).state, one(a).cancel_reason) == ("CANCELLED", "customer_declined")


def test_telugu_walk_away_is_customer_left():
    a = run((C, "1 kg potatoes"), (S, "aravai"), (C, "chala ekkuva, vere kottu ki veltanu"))
    t = one(a)
    assert (t.state, t.cancel_reason) == ("CANCELLED", "customer_left")


def test_telugu_ekkuva_rejects_and_keeps_negotiating():
    a = run((C, "1 kg potatoes"), (S, "aravai"), (C, "chala ekkuva"))
    t = one(a)
    assert t.state == "NEGOTIATING" and [o.price_paise for o in t.offers] == [6000]


# ───────────────────────── ambiguity → pending decision with a reason ─────────────────────────

def test_telugu_two_alternative_prices_is_unclear_and_ok_agrees_nothing():
    a = run((C, "1 kg potatoes"), (S, "yabhai leda aravai"), (C, "sare"), ended=True)
    t = one(a)
    assert t.state == "NEGOTIATING" and t.offers == [] and t.agreed_price_paise is None
    assert any("price unclear" in u for u in t.uncertainty)
    assert t.needs_decision and t.confidence <= 0.5


def test_telugu_two_alternative_quantities_is_unclear():
    a = run((C, "rendu leda moodu kilolu bangaladumpalu"))
    t = one(a)
    assert t.qty_milli is None and any("quantity unclear" in u for u in t.uncertainty)


def test_telugu_discount_request_without_number_creates_no_offer():
    a = run((C, "1 kg potatoes"), (S, "aravai"), (C, "konchem takkuva cheyandi"))
    t = one(a)
    assert [o.price_paise for o in t.offers] == [6000]
    assert "customer asked for a discount; no new price was stated" in t.uncertainty


def test_unfinished_telugu_negotiation_at_end_needs_a_decision():
    a = run((C, "1 kg potatoes ivvandi"), (S, "aravai rupayalu"), (C, "yabhai?"), ended=True)
    t = one(a)
    assert t.state == "NEGOTIATING" and t.needs_decision and "final price was not agreed" in t.uncertainty


def test_unknown_telugu_product_creates_nothing():
    a = run((C, "rendu kilolu mamidikayalu"), (S, "nooru rupayalu"))
    assert a.transactions == [] and a.unresolved


def test_devanagari_product_without_catalogue_alias_creates_nothing():
    a = run((C, "एक किलो आलू"), (S, "साठ रुपये"))  # base CAT has no Devanagari alias: nothing is guessed
    assert a.transactions == []


# ───────────────────────── number words (exhaustive) ─────────────────────────

def _num(text):
    vals = [t.val for t in _merge_numbers(_normalise(text)) if t.val is not None]
    assert len(vals) == 1, (text, vals)
    return int(vals[0])


_TE_ONES_R = ["okati", "rendu", "moodu", "naalugu", "aidu", "aaru", "edu", "enimidi", "tommidi"]
_TE_TEENS_R = ["padi", "padakondu", "pannendu", "padamoodu", "padnalugu", "padihenu", "padaharu", "padihedu",
               "paddenimidi", "pandommidi"]
_TE_TENS_R = ["iravai", "muppai", "nalabhai", "yabhai", "aravai", "debbai", "enabhai", "tombhai"]
_TE_ONES_S = ["ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది"]
_TE_TEENS_S = ["పది", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు", "పద్దెనిమిది",
               "పందొమ్మిది"]
_TE_TENS_S = ["ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్బై", "ఎనభై", "తొంభై"]


def _te_words(ones, teens, tens, hundred):
    out = {i + 1: w for i, w in enumerate(ones)}
    out.update({10 + i: w for i, w in enumerate(teens)})
    for k, t in enumerate(tens):
        out[20 + 10 * k] = t
        for i, o in enumerate(ones):
            out[20 + 10 * k + i + 1] = f"{t} {o}"
    out[100] = hundred
    return out


def test_telugu_numbers_1_to_100_romanised_and_script():
    for table in (_te_words(_TE_ONES_R, _TE_TEENS_R, _TE_TENS_R, "vanda"),
                  _te_words(_TE_ONES_S, _TE_TEENS_S, _TE_TENS_S, "వంద")):
        assert sorted(table) == list(range(1, 101))
        for n, w in table.items():
            assert _num(w) == n, (w, n)


def test_hindi_numbers_1_to_100_romanised_and_devanagari():
    from secondseat.sunday.negotiation import _DEVANAGARI_NUMS, _HI
    for n, w in enumerate(_DEVANAGARI_NUMS, start=1):
        assert _num(w) == n, (w, n)
    assert _num("सौ") == 100
    rev = {}
    for w, v in _HI.items():
        rev.setdefault(v, w)
    for n in range(1, 100):
        if rev[n] in ("do", "char", "das"):  # ambiguous with English; checked in context below
            continue
        assert _num(rev[n]) == n
    assert _num("do kilo") == 2 and _num("char kilo") == 4 and _num("das rupaye") == 10


@pytest.mark.parametrize("text,value", [("yabhaiaidu", 55), ("rendu vandalu", 200), ("rendu vandala yabhai", 250),
                                        ("nuta yabhai", 150), ("nooru", 100), ("ainooru", 500), ("oka kilo", 1),
                                        ("రెండు వందల యాభై", 250), ("నూట యాభై", 150), ("दो सौ पचास", 250),
                                        ("डेढ़ किलो", 1.5)])
def test_compound_number_forms(text, value):
    vals = [t.val for t in _merge_numbers(_normalise(text)) if t.val is not None]
    assert len(vals) == 1 and vals[0] == value, (text, vals)


@pytest.mark.parametrize("text", ["oka nimisham", "can you do it", "what do you want", "sare andi", "ivvandi",
                                  "chala ekkuva", "vere kottu", "thank you"])
def test_no_false_number_reads(text):
    assert [t.val for t in _merge_numbers(_normalise(text)) if t.val is not None] == []


# ───────────────── time words are not prices / quantities (regression: review 2026-11-16) ─────────────────

def _no_agreement(a, pid, offers):
    t = one(a, pid)
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.agreed_total_paise is None, t
    assert [(o.by, o.price_paise) for o in t.offers] == offers, t.offers
    return t


@pytest.mark.parametrize("wait", ["rendu nimishalu aagandi", "aidu nimishallo vastanu", "రెండు నిమిషాలు ఆగండి",
                                  "padi nimishalu", "oka ganta tarvata", "rendu rojulu tarvata vastanu"])
def test_telugu_time_words_are_not_a_price(wait):
    a = run((C, "biyyam oka kilo"), (S, "kilo aravai"), (C, wait), (S, "sare"))
    t = _no_agreement(a, RIC, [(S, 6000)])
    assert t.qty_milli == 1000


@pytest.mark.parametrize("wait", ["paanch minute ruko", "do minute", "das minute mein aata hu", "do ghante baad",
                                  "do din baad", "5 baje aaunga", "5 o'clock", "2 min"])
def test_hindi_time_words_are_not_a_price(wait):
    a = run((C, "aloo ek kilo"), (S, "kilo pachaas"), (C, wait), (S, "ok" if "o'clock" in wait else "theek hai"))
    _no_agreement(a, POT, [(S, 5000)])


@pytest.mark.parametrize("wait", ["पांच मिनट रुको", "दो मिनट", "दो घंटे बाद", "दो दिन बाद"])
def test_devanagari_time_words_are_not_a_price(wait):
    a = run((C, "आलू एक किलो"), (S, "किलो पचास"), (C, wait), (S, "ठीक है"), cat=CAT_HI)
    _no_agreement(a, POT, [(S, 5000)])


@pytest.mark.parametrize("text", ["paanch minute", "do minute", "rendu nimishalu", "aidu nimishallo", "5 minutes",
                                  "दो मिनट", "రెండు నిమిషాలు", "రెండు గంటలు", "do din", "das baje", "aadha ghanta"])
def test_time_phrases_have_no_number(text):
    assert [t.val for t in _merge_numbers(_normalise(text)) if t.val is not None] == []


def test_final_hindi_do_is_give_not_two():
    a = run((C, "aloo ek kilo do"))
    t = one(a, POT)
    assert t.offers == [] and t.qty_milli == 1000 and t.state == "NEGOTIATING"
    a = run((C, "aloo ek kilo do na"), (S, "pachaas"), (C, "theek hai"))
    agreed(a, POT, 1000, 5000, 5000)
    a = run((C, "आलू एक किलो दो"), cat=CAT_HI)
    assert one(a, POT).offers == []
    a = run((C, "aloo ek kilo"), (S, "pachaas do"))  # "give (it for) 50": not Rs 2
    assert [o.price_paise for o in one(a, POT).offers] == [5000]


def test_time_word_fix_keeps_true_positives():
    agreed(run((C, "do kilo aloo"), (S, "pachaas rupaye kilo"), (C, "theek hai")), POT, 2000, 5000, 10000)
    agreed(run((C, "aloo ek kilo"), (S, "paanch sau"), (C, "ok")), POT, 1000, 50000, 50000)
    a = run((C, "aloo ek kilo"), (S, "kilo pachaas"), (C, "do minute ruko"), (C, "55 rupaye"), (S, "theek hai"))
    t = agreed(a, POT, 1000, 5500, 5500)
    assert [(o.by, o.price_paise) for o in t.offers] == [(S, 5000), (C, 5500)]
    a = run((C, "biyyam oka kilo"), (S, "kilo aravai"), (C, "aidu nimishallo vastanu"), (C, "yabhai aidu"), (S, "sare"))
    t = agreed(a, RIC, 1000, 5500, 5500)
    assert [(o.by, o.price_paise) for o in t.offers] == [(S, 6000), (C, 5500)]
    agreed(run((C, "rendu kilolu biyyam"), (S, "kilo aravai"), (C, "sare")), RIC, 2000, 6000, 12000)
    assert _num("do kilo") == 2 and _num("paanch sau") == 500
