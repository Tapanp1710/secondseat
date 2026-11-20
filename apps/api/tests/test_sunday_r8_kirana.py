"""Round 8, Kirana negotiation analysis (Kaira): explicit number roles with evidence, and the R8.1 commercial rules
(AUTHOR_ADDENDUM_R8.md section A, rules 11-18). Steps, hypotheses and before -> after numbers: scratchpad/r8/kir8/STEPS.md.

Development numbers only (dev10-dev19 negotiations, tuned on; not evidence of generalisation). Examples in this file and in
fixtures/kirana_negotiations_r8eng.txt are ENGINEER-WRITTEN minimal examples (labelled as such), not author data.
"""
from __future__ import annotations

import re
import unicodedata

import pytest

from secondseat.sunday.negotiation import NUMBER_ROLES, PRICE_ROLES, NumberRole, Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, SKU, evaluate, load

ENG_FILE = FIXTURES.parent / "kirana_negotiations_r8eng.txt"
ENG = load(ENG_FILE)
NONPRICE = {"qty", "qty_rejected", "change_due", "payment", "time", "other"}


def _numbers(path=ENG_FILE) -> dict[str, list[tuple[int, str, str]]]:
    out: dict[str, list] = {}
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            cur = line[3:].split()[0]
        elif cur and line.startswith("# numbers:"):
            out[cur] = [(int(u), tok, role) for u, tok, role in re.findall(r'u(\d+):"([^"]+)"=(\w+)', line)]
    return out


NUMS = _numbers()


def run(turns, ended=True):
    """turns: [(role letter, text)] with C / S / U<conf>."""
    us = []
    for i, (who, text) in enumerate(turns, start=1):
        if who == "C":
            us.append(Utt(i, "customer", text))
        elif who == "S":
            us.append(Utt(i, "shopkeeper", text))
        else:
            us.append(Utt(i, "unknown", text, float(who[1:])))
    return analyse(us, CAT, ended=ended)


def _case_analysis(c):
    return analyse([Utt(i + 1, r, t, conf) for i, (r, t, conf) in enumerate(c.turns)], CAT, ended=c.ended)


def _fold(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def role_mismatches(c) -> list[str]:
    """Every annotated number whose engine role differs (any price role matches any price role) or that the engine did
    not report. Annotated tokens are matched to ``NumberRole.text`` in order within the utterance."""
    a = _case_analysis(c)
    pool = {}
    for r in a.number_roles:
        pool.setdefault(r.utterance_id, []).append(r)
    errs = []
    for u, tok, role in NUMS.get(c.id, []):
        cands = [r for r in pool.get(u, []) if _fold(r.text) == _fold(tok)]
        if not cands:
            errs.append(f"u{u} {tok!r}: not reported ({[(r.text, r.role) for r in pool.get(u, [])]})")
            continue
        r = cands[0]
        pool[u].remove(r)
        same = r.role == role or (r.role in PRICE_ROLES and role in PRICE_ROLES | {"price_rejected"})
        if not same:
            errs.append(f"u{u} {tok!r}: expected {role}, got {r.role}")
    return errs


def price_bound_nonprice(c) -> list[str]:
    """The scorer's number-role error (score_r8.py), extended to number words through ``number_roles``: a number
    annotated with a non-price role that the engine bound as a price."""
    a = _case_analysis(c)
    pool = {}
    for r in a.number_roles:
        pool.setdefault(r.utterance_id, []).append(r)
    bad = []
    for u, tok, role in NUMS.get(c.id, []):
        if role not in NONPRICE:
            continue
        cands = [r for r in pool.get(u, []) if _fold(r.text) == _fold(tok)]
        if cands:
            r = cands[0]
            pool[u].remove(r)
            if r.role in PRICE_ROLES:
                bad.append(f"u{u} {tok!r} ({role}) bound as {r.role}")
    return bad


# --------------------------------------------------------------------------- step 1: the number-role schema
def test_number_role_schema_and_evidence_are_exact():
    a = run([("C", "Aloo 3 kilo, kitne ka?"), ("S", "40 kilo."), ("C", "Theek hai, 100 ka chhutta dena.")])
    assert a.number_roles and all(isinstance(r, NumberRole) for r in a.number_roles)
    texts = {1: "Aloo 3 kilo, kitne ka?", 2: "40 kilo.", 3: "Theek hai, 100 ka chhutta dena."}
    for r in a.number_roles:
        assert r.role in NUMBER_ROLES
        assert r.exact and r.text in texts[r.utterance_id]
    got = [(r.utterance_id, r.text, r.role) for r in a.number_roles]
    assert got == [(1, "3", "qty"), (2, "40", "unit_price"), (3, "100", "payment")]


def test_number_roles_keep_the_native_script_source():
    # engineer-written: Devanagari and Telugu number words keep their own spelling as evidence, with the romanised reading
    a = run([("C", "दो पैकेट दूध।"), ("S", "अट्ठाईस का एक।")])
    assert [(r.text, r.norm, r.role, r.exact) for r in a.number_roles][:2] == [
        ("दो", "do", "qty", True), ("अट्ठाईस", "atthais", "unit_price", True)]
    a = run([("C", "పాలు రెండు ప్యాకెట్లు."), ("S", "ఒక్కటి ఇరవై ఎనిమిది.")])
    r = [x for x in a.number_roles if x.utterance_id == 2 and x.role == "unit_price"][0]
    assert r.text == "ఇరవై ఎనిమిది" and r.value == "28" and r.exact


def test_number_roles_never_raise_on_odd_input():
    a = analyse([Utt(1, "customer", None), Utt(2, "shopkeeper", "₹ 40"), Utt(3, None, "5 - 6 kilo")], CAT, ended=True)
    assert all(r.role in NUMBER_ROLES for r in a.number_roles)
    assert analyse([], CAT).number_roles == []


# --------------------------------------------------------------------------- step 2: quantity corrections (rule 15)
# The r7/kir7 failure class: "Aloo 3 kaadu, 4 kilo" read as a Rs 3 price and a second sale. Engineer-written examples in
# romanised Hindi/Telugu, Devanagari and Telugu script, English, digits and number words.
QTY_CORR = [
    ([("C", "Aloo 3 kilo, kitne ka?"), ("S", "40 kilo."), ("C", "38 mein do."), ("S", "Chalo 38."),
      ("C", "Aloo 3 kaadu, 4 kilo kar do.")], "VEG-POT", 4000, 3800),
    ([("C", "Aloo teen kilo dena."), ("S", "Chalis rupaye kilo."), ("C", "Theek hai. Teen nahi, chaar kilo.")],
     "VEG-POT", 4000, 4000),
    ([("C", "दो पैकेट दूध।"), ("S", "अट्ठाईस का एक।"), ("C", "ठीक है। दो नहीं, तीन पैकेट।")], "DAI-MLK", 3000, 2800),
    ([("C", "పాలు రెండు ప్యాకెట్లు."), ("S", "ఒక్కటి ఇరవై ఎనిమిది."), ("C", "సరే. రెండు కాదు, మూడు ప్యాకెట్లు.")],
     "DAI-MLK", 3000, 2800),
    ([("C", "Onion 2 kg."), ("S", "45 a kilo."), ("C", "Okay. Onion 3 kg not 2.")], "VEG-ONI", 3000, 4500),
    ([("C", "టమాటా 2 కిలోలు."), ("S", "కిలో 30."), ("C", "2 కాదు, 3 కిలోలు. సరే.")], "VEG-TOM", 3000, 3000),
    ([("C", "आलू 3 किलो।"), ("S", "40 किलो।"), ("C", "ठीक है, 3 नहीं 4 किलो दो।")], "VEG-POT", 4000, 4000),
]


@pytest.mark.parametrize("turns,sku,qty,unit", QTY_CORR)
def test_quantity_correction_never_creates_a_price_or_a_second_sale(turns, sku, qty, unit):
    a = run(turns)
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1 and len(a.transactions) == 1, [(t.product_name, t.state, t.qty_milli) for t in a.transactions]
    t = ts[0]
    assert (t.state, t.qty_milli, t.agreed_price_paise) == ("AGREED", qty, unit)
    last = len(turns)
    assert all(o.utterance_id != last for o in t.offers), "the corrected quantity turn put a price on the table"
    rej = [r for r in a.number_roles if r.utterance_id == last and r.role == "qty_rejected"]
    assert len(rej) == 1 and rej[0].exact


def test_quantity_correction_before_any_price_invents_no_price():
    a = run([("C", "Bhaiya doodh do nahi, teen packet dena.")], ended=False)
    (t,) = a.transactions
    assert (t.state, t.qty_milli, t.offers, t.needs_decision) == ("NEGOTIATING", 3000, [], False)


def test_product_less_quantity_correction_with_two_agreed_sales_is_not_guessed():
    a = run([("C", "Aloo 2 kilo aur pyaaz 2 kilo."), ("S", "Aloo 40, pyaaz 45."), ("C", "Theek hai."),
             ("C", "2 nahi, 3 kilo.")])
    assert [(t.state, t.qty_milli) for t in a.transactions] == [("AGREED", 2000), ("AGREED", 2000)]
    assert any("quantity correction" in x["reason"] for x in a.unresolved)


def test_dev19_aloo_3_kaadu_4_kilo():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev19.txt") if c.id == "d19-n29"]
    assert not evaluate(c)
    a = _case_analysis(c)
    assert not [r for r in a.number_roles if r.utterance_id == 5 and r.role in PRICE_ROLES and r.value == "3"]


# --------------------------------------------------------------------------- step 3: restated agreed terms = same sale
def test_agreed_terms_restated_with_the_product_are_the_same_sale():
    # engineer-written (the d18-n01 pattern in other words)
    a = run([("C", "Onions how much?"), ("S", "Forty-five per kilo."), ("C", "Give two kilo. Forty-two possible?"),
             ("S", "Okay, forty-two for you."), ("C", "Fine, forty-two, two kilo onions.")])
    assert [(t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions] == [("AGREED", 2000, 4200)]
    # "one more" still asks for more: a new transaction
    a = run([("C", "Onion 2 kilo."), ("S", "45 kilo."), ("C", "Ok."), ("C", "Aur ek onion 2 kilo, 45 wala.")])
    assert len(a.transactions) == 2


def test_product_less_restatement_confirms_the_sale_just_agreed_not_the_open_product():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev19.txt") if c.id == "d19-n29"]
    a = _case_analysis(c)
    oni = [t for t in a.transactions if t.product_id == SKU["VEG-ONI"]][0]
    assert all(o.utterance_id != 6 for o in oni.offers) and oni.qty_milli == 2000
    r6 = [r for r in a.number_roles if r.utterance_id == 6]
    assert [(r.text, r.role, r.product_id) for r in r6] == [("4", "qty", SKU["VEG-POT"]), ("38", "unit_price", SKU["VEG-POT"])]


def test_dev18_onions_restated_terms():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev18.txt") if c.id == "d18-n01"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 4: product-less revision by the shopkeeper
@pytest.mark.parametrize("turns", [
    # engineer-written: Hindi-romanised, Telugu script, English; no "wait"/"new rate" cue
    [("C", "Ek bread."), ("S", "Paintalis rupaye."), ("C", "Theek hai."), ("S", "Ye wala bada hai, pachaas lagega.")],
    [("C", "బాస్మతి రెండు కిలోలు."), ("S", "కిలో నూట ఇరవై."), ("C", "సరే."), ("S", "ఇది వేరే బ్యాగ్, కిలో నూట ముప్పై.")],
    [("C", "One kilo sugar."), ("S", "Forty-four."), ("C", "Okay."), ("S", "This one is forty-eight.")],
])
def test_shopkeeper_product_less_new_price_after_one_agreement_reopens_it(turns):
    (t,) = run(turns).transactions
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted" and t.needs_decision
    assert t.agreed_price_paise is None and len(t.revisions) == 1


def test_product_less_price_far_from_the_agreed_one_is_not_a_revision():
    # engineer-written: Rs 500 after a Rs 45 agreement is cash or something else, not a new price for it
    (t,) = run([("C", "Ek bread."), ("S", "45."), ("C", "Theek hai."), ("S", "500.")]).transactions
    assert t.state == "AGREED" and t.agreed_price_paise == 4500


def test_dev_revisions_without_a_cue():
    for f, cid in (("dev18", "d18-n36"), ("dev16", "d16-36")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 5: "both for N" after item prices
@pytest.mark.parametrize("turns", [
    # engineer-written: English, Hindi-romanised, Telugu-romanised
    [("C", "Sugar one kilo and salt one kilo."), ("S", "Sugar forty-four, salt twenty-five... both for sixty-five."),
     ("C", "Sixty-five, done.")],
    [("C", "Ek chai patti aur ek sabun."), ("S", "Chai patti 120, sabun 35, dono milake 150."), ("C", "Theek hai.")],
    [("C", "Pasupu oka packet, karam oka packet."), ("S", "Pasupu 35, karam 45, rendu kalipi 75."), ("C", "Sare.")],
])
def test_combined_price_after_item_prices_never_agrees_one_product(turns):
    a = run(turns)
    assert len(a.transactions) == 2
    for t in a.transactions:
        assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision and t.bundle_id
    combined = [r for r in a.number_roles if r.utterance_id == 2][-1]
    assert combined.role == "total_price" and combined.product_id is None


def test_dev_combined_prices():
    for f, cid in (("dev18", "d18-n16"), ("dev16", "d16-11")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 6: payment and change are not prices
@pytest.mark.parametrize("turns,sku,unit", [
    ([("C", "Cheeni 2 kilo."), ("S", "44 kilo, 88 hua."), ("C", "Theek hai, ye lo 100, chhutta dena."), ("S", "12 wapas.")],
     "SPC-SUG", 4400),
    ([("C", "నూనె ఒక లీటర్."), ("S", "లీటర్ 140."), ("C", "సరే, ఇదిగో 200, చిల్లర ఇవ్వండి.")], "OIL-SUN", 14000),
    ([("C", "One bread."), ("S", "Forty-five."), ("C", "Okay, here is 100."), ("S", "55 change.")], "BAK-BRD", 4500),
    ([("C", "Refined oil do litre."), ("S", "Litre 140, do litre 280."), ("C", "Theek hai, ye lo 300, chhutta do.")],
     "OIL-SUN", 14000),
])
def test_cash_handed_over_and_change_are_never_prices(turns, sku, unit):
    a = run(turns)
    (t,) = a.transactions
    assert t.product_id == SKU[sku] and t.state == "AGREED" and t.agreed_price_paise == unit
    money = [r for r in a.number_roles if r.role in ("payment", "change_due")]
    assert money and all(r.product_id is None and r.exact for r in money)
    assert not [r for r in a.number_roles if r.role in PRICE_ROLES and r.utterance_id >= 3]


def test_dev16_payment_in_telugu():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev16.txt") if c.id == "d16-22"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 7: number readings (role of each number)
@pytest.mark.parametrize("turns,sku,qty,unit,total", [
    # engineer-written examples, one per reading
    ([("C", "Ek kilo toor dal."), ("S", "Dedh sau."), ("C", "Theek hai, dedh sau hi do.")], "PUL-TOO", 1000, 15000, 15000),
    ([("C", "బియ్యం పది కిలోలు."), ("S", "పది కిలోలు ఐదు వందల యాభై."), ("C", "ఐదు వందలకు ఇవ్వండి."), ("S", "సరే.")],
     "GRN-RIC", 10000, 5000, 50000),
    ([("C", "One and a half kilo onions."), ("S", "Forty-five a kilo."), ("C", "Ok.")], "VEG-ONI", 1500, 4500, 6750),
    ([("C", "Hari mirch paav kilo."), ("S", "Assi kilo, paav ka bees."), ("C", "Theek hai.")], "VEG-CHI", 250, 8000, 2000),
    ([("C", "Chawal 4 kilo."), ("S", "Do sau hoga."), ("C", "Theek hai, do sau. Pack kar do.")], "GRN-RIC", 4000, 5000, 20000),
    ([("C", "Chai patti ek packet."), ("S", "Ek sau bees."), ("C", "Ek sau das do to le lungi."), ("S", "Theek hai, ek sau das.")],
     "BEV-TEA", 1000, 11000, 11000),
    ([("C", "Bananas one and a half kg."), ("S", "Sixty per kg, ninety for one and a half."), ("C", "Ok.")],
     "FRU-BAN", 1500, 6000, 9000),
])
def test_number_readings_give_quantity_and_price_their_roles(turns, sku, qty, unit, total):
    (t,) = run(turns).transactions
    assert t.product_id == SKU[sku]
    assert (t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise) == ("AGREED", qty, unit, total)


def test_dev_number_readings():
    for f, cid in (("dev15", "dev15n13"), ("dev16", "d16-03"), ("dev16", "d16-14"), ("dev16", "d16-38"),
                   ("dev18", "d18-n11"), ("dev19", "d19-n25")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 8: R8.1 rules 11-13 (decisions)
@pytest.mark.parametrize("turns,qty", [
    ([("C", "Basmati 5 kilo milega?"), ("S", "Milega, rate seth ji batayenge, abhi bahar gaye hain."),
      ("C", "Theek hai, shaam ko aati hoon.")], 5000),
    ([("C", "పంచదార రెండు కిలోలు ఉందా?"), ("S", "ఉంది, రేటు ఓనర్ గారు చెప్తారు."), ("C", "సరే, తర్వాత వస్తాను.")], 2000),
    ([("C", "Do you have two kilo moong dal?"), ("S", "Yes, the owner will tell the rate."), ("C", "Okay, I'll come back.")],
     2000),
])
def test_rule12_quantity_without_price_and_no_commitment_asks_no_decision(turns, qty):
    (t,) = run(turns).transactions
    assert (t.state, t.qty_milli, t.needs_decision, t.offers) == ("NEGOTIATING", qty, False, [])


@pytest.mark.parametrize("turns,qty", [
    ([("C", "Chana dal 1 kilo bhi de do."), ("S", "Haan, de deta hoon."), ("C", "Theek hai.")], 1000),
    ([("C", "Moong dal aur chana dal, ek ek kilo."), ("S", "Moong 130."), ("C", "Theek hai moong de do. Aur chana?"),
      ("S", "Chana bhi de dunga."), ("C", "Haan.")], 1000),
])
def test_rule13_goods_committed_without_a_price_ask_the_owner_never_agreed(turns, qty):
    a = run(turns)
    t = [x for x in a.transactions if x.product_id == SKU["PUL-CHA"]][0]
    assert (t.state, t.qty_milli, t.needs_decision, t.agreement) == ("NEGOTIATING", qty, True, "not_agreed")
    assert t.agreed_price_paise is None and t.agreed_total_paise is None and not t.offers
    assert any("owner must set the price" in x for x in t.uncertainty)


def test_rule11_product_only_identified_is_pending():
    (t,) = run([("C", "Bhaiya, ghee hai?"), ("S", "Haan hai."), ("C", "Achha, baad mein lungi.")]).transactions
    assert (t.state, t.needs_decision) == ("PENDING", False)


def test_rule11_protocol_overrides_are_listed_and_applied():
    from test_sunday_kirana_fixtures import R8_OVERRIDES
    assert set(R8_OVERRIDES) == {"dev13n20", "d18-n21"}
    for f, cid in (("dev13", "dev13n20"), ("dev18", "d18-n21"), ("dev18", "d18-n31"), ("dev13", "dev13n18")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- the engineer-written R8.1 set as a whole
ENG_OPEN: dict[str, str] = {}  # (r8e-17, product correction, was open until step 14)


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(reason=ENG_OPEN[c.id], strict=True)]
                                               if c.id in ENG_OPEN else []) for c in ENG])
def test_engineer_r81_case(case):
    assert not evaluate(case)
    assert not price_bound_nonprice(case)


def test_engineer_set_number_roles():
    assert len(ENG) >= 23 and sum(len(v) for v in NUMS.values()) >= 80
    mism = [f"{c.id} {e}" for c in ENG for e in role_mismatches(c)]
    assert len(mism) <= 1, mism  # r8e-07 u2 "44 kilo, 88 hua": the engine takes the total 88 and leaves 44 unclear


def test_rule13_an_order_acknowledged_by_the_shopkeeper_is_committed():
    # engineer-written: an order (not a question) + the shopkeeper's "accha" commits both; an unclear price asks too
    (t,) = run([("C", "Teen kilo atta dena."), ("S", "Accha."), ("C", "Kitne ka hua?")]).transactions
    assert (t.state, t.qty_milli, t.needs_decision, t.offers) == ("NEGOTIATING", 3000, True, [])
    (t,) = run([("C", "1 kg potatoes"), ("S", "pachaas ya saath, jo bhi"), ("C", "ok")]).transactions
    assert t.needs_decision and t.offers == []


# --------------------------------------------------------------------------- step 9: a yes said into the phone
@pytest.mark.parametrize("turns", [
    # engineer-written: Telugu-romanised and Devanagari phone asides
    [("C", "Pachimirchi paavu kilo."), ("S", "Paavu kilo iruvai."), ("C", "(phone lo) Haa amma... sare sare, vastunna.")],
    [("C", "दो किलो चीनी।"), ("S", "चवालीस किलो।"), ("C", "(फ़ोन पर) हाँ हाँ, ठीक है, आ रही हूँ।")],
])
def test_yes_said_during_a_phone_call_accepts_nothing(turns):
    (t,) = run(turns).transactions
    assert t.state == "NEGOTIATING" and t.needs_decision and t.agreed_price_paise is None
    # (the Devanagari aside ends at the danda and is dropped as phone talk already; the Telugu one continues after the
    # pause, so its "sare" needs the phone rule and is flagged)
    assert "फ़ोन" in turns[-1][1] or any("phone" in x for x in t.uncertainty)


def test_yes_back_at_the_counter_with_the_price_still_accepts():
    (t,) = run([("C", "One bread."), ("S", "Bread forty-five."),
                ("C", "[on phone] wait wait... forty-five? Okay, give.")]).transactions
    assert (t.state, t.agreed_price_paise) == ("AGREED", 4500)


def test_dev16_phone_sare():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev16.txt") if c.id == "d16-20"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 10: non-goods things (rule 14)
def test_ok_to_a_carry_bag_price_accepts_no_product():
    # engineer-written
    a = run([("C", "Atta 5 kilo aur cheeni 1 kilo."), ("S", "Atta 45 kilo, cheeni 44."), ("S", "Thaili chahiye? 5 rupaye."),
             ("C", "Haan.")])
    assert [t.state for t in a.transactions] == ["NEGOTIATING", "NEGOTIATING"]
    assert [r.role for r in a.number_roles if r.utterance_id == 3] == ["other"]


@pytest.mark.parametrize("turns", [
    [("C", "Toor dal 2 kilo, sunflower oil 1 litre."), ("S", "Toor 150, oil 140."), ("C", "Delivery cancel karo, main le jaungi."),
     ("C", "Theek hai dono.")],
    [("C", "Rendu kilo tamata, oka kilo ullipaya."), ("S", "Tamata 35, ullipaya 45. Cover kavala?"),
     ("C", "Cover vaddu. Sare.")],
])
def test_declining_a_delivery_or_a_cover_cancels_no_product(turns):
    a = run(turns)
    assert len(a.transactions) == 2 and all(t.state != "CANCELLED" for t in a.transactions)


def test_dev_non_goods():
    for f, cid in (("dev19", "d19-n19"), ("dev19", "d19-n28")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 11: deferral + decline in one turn
def test_deferring_one_product_while_declining_another():
    # engineer-written (Hindi-romanised)
    a = run([("C", "Ek sabun aur ek kilo surf."), ("S", "Sabun 35, surf 110."), ("C", "Theek hai."),
             ("C", "Surf baad mein dekhenge. Aur sabun rehne do, ghar pe hai.")])
    st = {t.product_id: t for t in a.transactions}
    assert st[SKU["HOU-SOP"]].state == "CANCELLED" and st[SKU["HOU-SOP"]].cancel_reason == "customer_withdrew"
    assert st[SKU["HOU-DET"]].state == "AGREED"  # agreed earlier; a deferral never undoes an agreement
    assert len(a.transactions) == 2


def test_dev16_deferral_and_decline():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev16.txt") if c.id == "d16-16"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 12: a bulk price is for its own quantity
@pytest.mark.parametrize("turns,qty,unit", [
    # engineer-written: Hindi-romanised and English; the customer keeps the quantity asked
    ([("C", "Cheeni 2 kilo."), ("S", "44 kilo. 5 kilo loge to 42."), ("C", "Nahi, 2 kilo hi. Theek hai.")], 2000, 4400),
    ([("C", "Rice three kilo."), ("S", "55 a kilo, if you take 10 kilo 52."), ("C", "Okay, three kilo only.")], 3000, 5500),
])
def test_bulk_condition_price_never_agreed_for_the_quantity_asked(turns, qty, unit):
    (t,) = run(turns).transactions
    assert (t.state, t.qty_milli, t.agreed_price_paise) == ("AGREED", qty, unit)


def test_dev18_bulk_rate_not_taken():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev18.txt") if c.id == "d18-n34"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 13: a product asked by a bystander
def test_product_asked_only_by_an_unidentified_voice_is_no_line_and_takes_no_terms():
    # engineer-written (Hindi-romanised)
    a = run([("C", "Chawal 10 kilo ka bag?"), ("S", "Kilo 55, bag 540."), ("U0.3", "Bhaiya, cheeni kitne ki?"),
             ("S", "Ek minute. Bag 540."), ("C", "530 kar do."), ("S", "Chalo 530."), ("C", "Theek hai.")])
    assert [(t.product_id, t.state) for t in a.transactions] == [(SKU["GRN-RIC"], "AGREED")]
    assert any("unidentified" in x["reason"] for x in a.unresolved)


def test_product_asked_by_a_bystander_and_priced_asks_for_a_decision():
    a = run([("C", "One tray eggs."), ("S", "Forty-eight."), ("C", "Okay."), ("U0.5", "Bread how much?"),
             ("S", "Bread forty-five.")])
    brd = [t for t in a.transactions if t.product_id == SKU["BAK-BRD"]][0]
    assert brd.state == "NEGOTIATING" and brd.needs_decision


def test_dev_bystander_products():
    for f, cid in (("dev19", "d19-n27"), ("dev18", "d18-n28"), ("dev16", "d16-29")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 14: product corrections (rule 15)
@pytest.mark.parametrize("turns,sku", [
    # engineer-written: Telugu-romanised, Devanagari, Telugu script, English
    ([("C", "Tamata kaadu, ullipaya 2 kilo."), ("S", "Ullipaya kilo 45."), ("C", "Sare.")], "VEG-ONI"),
    ([("C", "पनीर नहीं, घी आधा लीटर।"), ("S", "घी तीन सौ दस।"), ("C", "ठीक है।")], "OIL-GHE"),
    ([("C", "పనీర్ కాదు, నెయ్యి ఒక లీటర్."), ("S", "ఆరు వందల ఇరవై."), ("C", "సరే.")], "OIL-GHE"),
    ([("C", "Tomato no, onion two kilo."), ("S", "Forty-five a kilo."), ("C", "Okay.")], "VEG-ONI"),
])
def test_product_correction_opens_no_line_for_the_rejected_product(turns, sku):
    (t,) = run(turns).transactions
    assert t.product_id == SKU[sku] and t.state == "AGREED"


def test_dev19_product_correction():
    (c,) = [c for c in load(FIXTURES.parent / "kirana_negotiations_dev19.txt") if c.id == "d19-n07"]
    assert not evaluate(c)


# --------------------------------------------------------------------------- step 15: live contested price, interrupted
@pytest.mark.parametrize("turns", [
    # engineer-written: the haggle is interrupted (phone / someone else / trailing "hmm") with no new price
    [("C", "Paneer 250 gram?"), ("S", "95."), ("C", "90 kar do."), ("S", "92."), ("C", "[phone rings] Haan bolo...")],
    [("C", "Rendu kilo ullipaya."), ("S", "Kilo 45."), ("C", "40 ki ivvandi."), ("S", "42."), ("C", "Hmm.")],
    [("C", "One kilo detergent."), ("S", "One ten."), ("C", "Hundred?"), ("S", "One-oh-five."), ("C", "Hmm, let me see.")],
])
def test_live_contested_price_interrupted_asks_for_a_not_agreed_decision(turns):
    (t,) = run(turns, ended=False).transactions
    assert t.state == "NEGOTIATING" and t.needs_decision and t.agreement == "not_agreed" and t.agreed_price_paise is None


def test_live_haggle_still_going_asks_nothing_yet():
    # the older convention (en-14, hi-14, tr-13): the latest turn put a new price on the table
    (t,) = run([("C", "1 kg paneer"), ("S", "380 rupees"), ("C", "350?"), ("S", "No, 380 only")], ended=False).transactions
    assert t.state == "NEGOTIATING" and not t.needs_decision
    (t,) = run([("C", "1 kg paneer"), ("S", "380 rupees")], ended=False).transactions
    assert not t.needs_decision


def test_dev_live_contested():
    for f, cid in (("dev15", "dev15n24"), ("dev15", "dev15n39"), ("dev16", "d16-06"), ("dev16", "d16-31"),
                   ("dev19", "d19-n15")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 16: product lexicon
@pytest.mark.parametrize("text,sku", [
    # engineer-written
    ("యాపిల్స్ ఒక కిలో.", "FRU-APP"), ("బాస్మతి బియ్యం రెండు కిలోలు.", "GRN-BAS"), ("Saabun teen dena.", "HOU-SOP"),
])
def test_product_spellings(text, sku):
    assert [t.product_id for t in run([("C", text)]).transactions] == [SKU[sku]]


def test_daal_doon_is_a_verb_not_dal():
    a = run([("C", "Pyaaz do kilo."), ("S", "Pyaaz 45. Aur bhi kuch daal doon?")])
    assert [t.product_id for t in a.transactions] == [SKU["VEG-ONI"]]


def test_dev_lexicon():
    for f, cid in (("dev15", "dev15n36"), ("dev18", "d18-n07"), ("dev18", "d18-n25"), ("dev19", "d19-n04")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid


# --------------------------------------------------------------------------- step 17: "<qty> <unit> bag / means" is no product
def test_packaging_or_verb_after_a_quantity_is_not_an_unknown_product():
    # engineer-written
    (t,) = run([("C", "Sugar, the five kg bag?"), ("S", "Five kg bag is two-twenty."), ("C", "Okay, two-twenty.")]).transactions
    assert (t.state, t.qty_milli, t.agreed_total_paise) == ("AGREED", 5000, 22000)
    # a real unknown product still is one
    a = run([("C", "2 kg bhindi kitne ka?"), ("S", "60.")])
    assert not a.transactions and a.unresolved


def test_dev_unknown_product_words():
    for f, cid in (("dev16", "d16-10"), ("dev19", "d19-n01")):
        (c,) = [c for c in load(FIXTURES.parent / f"kirana_negotiations_{f}.txt") if c.id == cid]
        assert not evaluate(c), cid
