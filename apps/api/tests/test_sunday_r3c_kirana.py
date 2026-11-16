"""Round 3c, Kirana: generalisation on independently written phrasing.

``kirana_negotiations_dev5.txt`` (40 synthetic negotiations by a different author, same format as
kirana_negotiations.txt) runs through the real engine with the seeded catalogue. It was split once, before any engine
change, into 27 development cases and 13 check cases (stratified by language, ``random.Random(20261117)``); the
check cases were scored only as aggregates while developing. Measured on the engine BEFORE this round: 29/40.

The regression tests below each failed on the engine before this round (unseen phrasing: Indian-English hundreds,
"paav"/"quarter" kilo, egg trays, Telugu/Hindi spelling variants, "rehne dijiye", the agreed product named again, a
stranger asking for change, local-script catalogue names). Typed transcripts only: nothing here measures speech
recognition.
"""
from __future__ import annotations

from collections import defaultdict

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, LANGS, SKU, evaluate, load

DEV5 = load(FIXTURES.parent / "kirana_negotiations_dev5.txt")
CHECK_IDS = {"en-d5-01", "en-d5-02", "en-d5-03", "hi-d5-02", "hi-d5-04", "hd-d5-03", "hd-d5-06", "tr-d5-02",
             "tr-d5-03", "ts-d5-01", "ts-d5-04", "cs-d5-01", "cs-d5-03"}
C, S, U = "customer", "shopkeeper", "unknown"


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]
    return ts[0]


def test_dev5_set_shape():
    assert len(DEV5) == 40 and len({c.id for c in DEV5}) == 40
    assert CHECK_IDS <= {c.id for c in DEV5} and len(CHECK_IDS) == 13
    assert {c.lang for c in DEV5} == set(LANGS)


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in DEV5])
def test_dev5_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


def test_dev5_accuracy_report():
    """Per-language accuracy for the development and check halves (run with -s)."""
    for name, keep in (("dev5-dev", lambda c: c.id not in CHECK_IDS), ("dev5-check", lambda c: c.id in CHECK_IDS)):
        rows = defaultdict(lambda: [0, 0])
        for c in filter(keep, DEV5):
            rows[c.lang][1] += 1
            rows[c.lang][0] += not evaluate(c)
        ok, n = sum(r[0] for r in rows.values()), sum(r[1] for r in rows.values())
        print(f"\n{name}: " + " ".join(f"{lang}={rows[lang][0]}/{rows[lang][1]}" for lang in LANGS if rows[lang][1])
              + f" all={ok}/{n}")


# --------------------------------------------------------------------------- regression: numbers in words
@pytest.mark.parametrize("said,paise", [("one forty", 14000), ("two eighty", 28000), ("six twenty five", 62500),
                                        ("one fifteen", 11500), ("one-fifty", 15000)])
def test_indian_english_hundreds(said, paise):
    a = run((C, "One litre ghee please"), (S, f"{said} rupees"), (C, "ok"))
    t = one(a, "OIL-GHE")
    assert t.state == "AGREED" and t.agreed_total_paise == paise


def test_english_one_as_pronoun_is_not_a_price():
    a = run((C, "Do you have paneer?"), (S, "Yes, a fresh one came today"), (C, "500 grams"), (S, "one ninety"),
            (C, "ok"))
    t = one(a, "DAI-PAN")
    assert [o.price_paise for o in t.offers] == [19000]
    assert (t.qty_milli, t.agreed_total_paise, t.agreed_price_paise) == (500, 19000, 38000)


def test_romanised_hindi_spelling_variant():
    a = run((C, "ek kilo chana dal"), (S, "pachaanve"), (C, "theek hai"))
    assert one(a, "PUL-CHA").agreed_total_paise == 9500


def test_telugu_script_tens_spelling_variant():
    a = run((C, "రెండు కిలోల టమాటా"), (S, "డెబ్భై"), (C, "సరే"))
    t = one(a, "VEG-TOM")
    assert t.state == "AGREED" and t.agreed_total_paise == 7000 and t.bundle_id is None


# --------------------------------------------------------------------------- regression: units
@pytest.mark.parametrize("said", ["paav kilo adrak", "पाव किलो अदरक", "quarter kilo ginger"])
def test_quarter_kilo(said):
    a = run((C, said), (S, "40"), (C, "ok"))
    t = one(a, "VEG-GIN")
    assert t.qty_milli == 250 and t.agreed_total_paise == 4000


def test_paav_bread_is_still_bread():
    a = run((C, "do pav dena"), (S, "nabbe"), (C, "theek hai"))
    t = one(a, "BAK-BRD")
    assert t.state == "AGREED" and t.qty_milli == 2000 and t.agreed_total_paise == 9000


def test_egg_trays_are_packs():
    a = run((C, "rendu trays eggs kavali"), (S, "ninety six"), (C, "ok"))
    t = one(a, "BAK-EGG")
    assert t.qty_milli == 2000 and t.agreed_total_paise == 9600 and not t.uncertainty


# --------------------------------------------------------------------------- regression: acceptance / withdrawal
def test_alright_accepts():
    a = run((C, "half kilo ginger"), (S, "eighty"), (C, "Alright"))
    assert one(a, "VEG-GIN").state == "AGREED"


def test_rehne_dijiye_withdraws_the_agreed_sale():
    a = run((C, "एक किलो सेब"), (S, "एक सौ अस्सी"), (C, "ठीक है, तौल दो"), (C, "नहीं भैया, रहने दीजिए"))
    t = one(a, "FRU-APP")
    assert t.state == "CANCELLED" and t.cancel_reason == "customer_withdrew" and not t.needs_decision


def test_rehne_do_is_a_verb_not_the_number_two():
    a = run((C, "ek kg sugar aur half kg tea powder"), (S, "sugar forty four, chai patti sixty"), (C, "ok both"),
            (C, "actually tea rehne do, sugar le leta hoon"))
    assert len(a.transactions) == 2
    sug, tea = one(a, "SPC-SUG"), one(a, "BEV-TEA")
    assert (sug.state, sug.agreed_total_paise, sug.agreement) == ("AGREED", 4400, "agreed")
    assert tea.state == "CANCELLED" and not tea.revisions


def test_agreed_product_named_again_without_numbers_is_the_same_sale():
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (C, "onions bag mein rakh do"))
    assert len(a.transactions) == 1 and one(a, "VEG-ONI").state == "AGREED"


def test_kattandi_accepts_both_priced_products():
    a = run((C, "రెండు కిలోల టమాటా, అర కిలో ఉల్లిపాయ"), (S, "టమాటా డెబ్భై, ఉల్లిపాయ ఇరవై ఐదు"), (C, "కట్టండి"))
    assert one(a, "VEG-TOM").agreed_total_paise == 7000 and one(a, "VEG-ONI").agreed_total_paise == 2500


# --------------------------------------------------------------------------- regression: interruptions
def test_stranger_asking_for_change_is_not_a_price():
    a = run((C, "Two packets of curd"), (S, "Eighty"), (U, "Uncle, do you have change for five hundred?", 0.2),
            (C, "ok"))
    t = one(a, "DAI-CUR")
    assert [o.price_paise for o in t.offers] == [8000] and t.agreed_total_paise == 8000


# --------------------------------------------------------------------------- regression: catalogue names (data)
@pytest.mark.parametrize("name,sku", [("ब्रेड", "BAK-BRD"), ("పనీర్", "DAI-PAN"), ("बासमती", "GRN-BAS"),
                                      ("డిటర్జెంట్", "HOU-DET"), ("సర్ఫ్", "HOU-DET"), ("ఆవ నూనె", "OIL-MUS")])
def test_local_script_catalogue_aliases(name, sku):
    a = run((C, f"2 {name}"), (S, "100"))
    assert [t.product_id for t in a.transactions] == [SKU[sku]]


# --------------------------------------------------------------------------- owner decisions on new phrasing
def test_new_rate_revision_without_product_reopens_single_sale():
    a = run((C, "do kilo chini dena"), (S, "athasi rupaye"), (C, "theek hai"), (S, "naya rate aaya hai, ab chhiyanve"))
    t = one(a, "SPC-SUG")
    assert (t.state, t.agreement, t.agreed_price_paise) == ("NEGOTIATING", "revised_unaccepted", None)
    assert t.needs_decision and t.revisions and t.revisions[-1]["to_price_paise"] == 9600


def test_new_price_revision_with_two_products_is_never_applied():
    a = run((C, "1 kg rice and 1 kg atta"), (S, "rice 55, atta 45"), (C, "ok"), (S, "sorry, new price 60"))
    assert {one(a, s).agreed_total_paise for s in ("GRN-RIC", "GRN-ATT")} == {5500, 4500}
    assert all(t.agreement == "agreed" and not t.revisions for t in a.transactions)
    assert len(a.unresolved) == 1


def test_revised_price_accepted_by_customer_only():
    a = run((C, "One kg of moong dal please"), (S, "One thirty"), (C, "Fine"),
            (S, "Sorry, new bag, it's one forty now"), (U, "okay", 0.3))
    t = one(a, "PUL-MOO")
    assert t.agreement == "revised_unaccepted" and t.state != "COMPLETED"
    a = run((C, "One kg of moong dal please"), (S, "One thirty"), (C, "Fine"),
            (S, "Sorry, new bag, it's one forty now"), (C, "okay, one forty"))
    t = one(a, "PUL-MOO")
    assert (t.state, t.agreement, t.agreed_total_paise) == ("AGREED", "agreed", 14000)
    assert [r["to_price_paise"] for r in t.revisions] == [14000]


def test_aur_after_agreement_still_asks_for_more():
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (C, "aur onions"))
    assert [t.state for t in a.transactions] == ["AGREED", "PENDING"]
