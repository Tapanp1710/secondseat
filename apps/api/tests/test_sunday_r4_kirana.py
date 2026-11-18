"""Round 4, Kirana negotiation: general causes behind the blind3 failures, checked on new development data.

``kirana_negotiations_dev6.txt`` (55 synthetic typed negotiations, en / hi-rom / hi / te-rom / te / mix). Part 1 (27
cases) was written before any engine change of this round; part 2 (28 cases) after the first change, and its baseline
was scored on commit 30b8f7c. Baseline 26/55, blind3 22/25.

Defect classes (each regression test below failed on the engine before this round):
  * one per-unit price for several products ("both 45 a kilo", "dono 40 kilo", "rendu kuda kilo 40", "రెండూ కిలో 30",
    "35 each") was given to the last product only;
  * a bundle total in a turn that also priced another product separately ("milk aur bread together 100, eggs 48") was read
    as a price for bread alone, and the bare "ok" then agreed bread at 100;
  * a known party's refusal with a new price after an agreement ("no no, 130 only", "ledu ledu, 140 ey") was dropped as
    an unresolved mention, so an agreement (here by an uncertain speaker) stood at the refused price;
  * an acceptance said before the products of a turn ("ok, and 1 kg salt", "sare, kani potatoes vaddu", "okay, but no
    potatoes") was ignored.
Typed transcripts only: nothing here measures speech recognition.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, LANGS, SKU, evaluate, load

DEV6 = load(FIXTURES.parent / "kirana_negotiations_dev6.txt")
C, S, U = "customer", "shopkeeper", "unknown"


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]
    return ts[0]


def test_dev6_set_shape():
    assert len(DEV6) >= 20 and len({c.id for c in DEV6}) == len(DEV6)
    assert {c.lang for c in DEV6} == set(LANGS)


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in DEV6])
def test_dev6_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


# --------------------------------------------------------------------------- shared per-unit price
@pytest.mark.parametrize("said", ["Both 45 a kilo", "dono 45 rupaye kilo", "rendu kuda kilo 45", "రెండూ కిలో 45",
                                  "दोनों 45 रुपये किलो"])
def test_one_per_unit_price_for_both_products(said):
    a = run((C, "1 kg onions and 2 kg potatoes"), (S, said), (C, "Okay"))
    oni, pot = one(a, "VEG-ONI"), one(a, "VEG-POT")
    assert (oni.state, oni.agreed_price_paise, oni.agreed_total_paise) == ("AGREED", 4500, 4500)
    assert (pot.state, pot.agreed_price_paise, pot.agreed_total_paise) == ("AGREED", 4500, 9000)
    assert all(t.state != "COMPLETED" for t in a.transactions)


def test_both_with_three_products_is_not_guessed():
    a = run((C, "1 kg onions, 1 kg potatoes and 1 kg tomatoes"), (S, "both 40 a kilo"), (C, "ok"))
    assert all(t.state == "NEGOTIATING" and t.agreed_price_paise is None and not t.offers for t in a.transactions)
    assert len(a.unresolved) == 1


def test_a_total_for_both_stays_a_bundle_and_each_alone_stays_per_product():
    a = run((C, "1 kg potatoes and 1 kg onions"), (S, "80 for both"), (C, "ok"))
    assert all(t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.bundle_total_paise == 8000
               and t.needs_decision for t in a.transactions)
    # "each" after a separate earlier haggle spreads only over products named together, never onto the older one
    a = run((C, "1 kg onions"), (S, "45"), (C, "and 2 packets bread"), (S, "45 each"), (C, "ok"))
    assert one(a, "VEG-ONI").state == "NEGOTIATING" and one(a, "BAK-BRD").agreed_total_paise == 9000


def test_rendu_before_a_unit_is_still_a_quantity():
    a = run((C, "rendu kilolu tamata, oka kilo ullipaya"), (S, "rendu kuda kilo muppai"), (C, "sare"))
    assert one(a, "VEG-TOM").qty_milli == 2000 and one(a, "VEG-TOM").agreed_total_paise == 6000
    assert one(a, "VEG-ONI").agreed_total_paise == 3000


# --------------------------------------------------------------------------- bundle + separate price, one acceptance
@pytest.mark.parametrize("said", ["milk aur bread together 100, eggs 48", "eggs 48, milk aur bread together 100"])
def test_bundle_and_separate_price_in_one_turn_then_one_acceptance(said):
    a = run((C, "2 packet milk, 1 bread aur 1 tray eggs"), (S, said), (C, "ok done"))
    egg, mlk, brd = one(a, "BAK-EGG"), one(a, "DAI-MLK"), one(a, "BAK-BRD")
    assert (egg.state, egg.agreed_total_paise) == ("AGREED", 4800)
    for t in (mlk, brd):  # bundle accepted: a decision is asked, but no per-product price is invented
        assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.agreed_total_paise is None
        assert t.needs_decision and t.bundle_total_paise == 10000 and t.agreement == "agreed"
    assert mlk.bundle_id == brd.bundle_id and egg.bundle_id is None


# --------------------------------------------------------------------------- retraction after agreement
@pytest.mark.parametrize("retract", ["ledu ledu, 140 ey", "no no, 140 only", "nahi bhai, 140 hi lagega"])
def test_retraction_after_uncertain_acceptance_reopens(retract):
    a = run((C, "1 litre sunflower oil, entha?"), (S, "140 rupees"), (C, "130 ki ivvandi"), (U, "sare", 0.4),
            (S, retract), ended=True)
    t = one(a, "OIL-SUN")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.agreed_total_paise is None
    # Round-6 owner policy override: an unidentified speaker can never establish customer acceptance: the unknown voice's "sare"
    # never made 130 agreed, so the refusal is an ordinary counter, not a revision of an agreement (was:
    # agreement "revised_unaccepted" with a 130 -> 140 revision). Still unagreed with a pending decision.
    assert t.needs_decision and t.agreement == "not_agreed" and t.revisions == []
    assert [o.price_paise for o in t.offers][-1] == 14000
    assert len(a.transactions) == 1


def test_retraction_then_explicit_reacceptance_agrees_at_the_new_price_only():
    a = run((C, "1 litre mustard oil"), (S, "170"), (C, "ok"), (S, "no, 175, I made a mistake"), (C, "alright 175"))
    t = one(a, "OIL-MUS")
    assert (t.state, t.agreed_total_paise, t.agreement) == ("AGREED", 17500, "agreed")
    assert len(t.revisions) == 1 and t.revisions[0]["accepted_utterance_id"] == 5


def test_unknown_voice_saying_no_with_a_number_does_not_reopen_a_sale():
    a = run((C, "1 kg onions"), (S, "45"), (C, "ok"), (U, "no, 20 rupees", 0.3))
    assert one(a, "VEG-ONI").state == "AGREED" and one(a, "VEG-ONI").agreed_total_paise == 4500


def test_retraction_with_two_agreed_products_is_unresolved():
    a = run((C, "1 kg tomatoes and 1 kg onions"), (S, "tomatoes 35, onions 45"), (C, "ok"), (S, "no, 50"))
    assert one(a, "VEG-TOM").agreed_total_paise == 3500 and one(a, "VEG-ONI").agreed_total_paise == 4500
    assert len(a.unresolved) == 1


# --------------------------------------------------------------------------- leading acceptance
@pytest.mark.parametrize("said", ["okay, but no potatoes", "sare, kani potatoes vaddu",
                                  "theek hai, lekin aloo nahi chahiye"])
def test_leading_acceptance_with_a_declined_product(said):
    a = run((C, "1 kg onions and 1 kg potatoes"), (S, "onions 45, potatoes 40"), (C, said))
    assert one(a, "VEG-ONI").state == "AGREED" and one(a, "VEG-ONI").agreed_total_paise == 4500
    assert one(a, "VEG-POT").state == "CANCELLED" and one(a, "VEG-POT").agreed_price_paise is None


def test_leading_acceptance_before_asking_for_more():
    a = run((C, "1 kg sugar"), (S, "44"), (C, "ok, and 1 kg salt"))
    assert one(a, "SPC-SUG").state == "AGREED" and one(a, "SPC-SAL").state == "NEGOTIATING"
    # a question that names another product is not an acceptance of the first
    a = run((C, "1 kg sugar"), (S, "44"), (C, "how much for 1 kg salt?"))
    assert one(a, "SPC-SUG").state == "NEGOTIATING"
