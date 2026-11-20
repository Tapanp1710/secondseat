"""Round 6, Kirana negotiation intelligence (Kaira): the round-6 owner policies and the failure categories behind the dev12
negotiation failures, fixed by category, never by phrase. Typed transcripts only: nothing here measures speech recognition.

Development numbers (fixtures/kirana_negotiations_dev12.txt, an independent development set, 40 cases):
  first sight on c9ced38: 27/40 (both SUNDAY_EMBED modes). After this round: 40/40 (development number, tuned on).

Failure categories of the 13 dev12 failures at first sight (stage -> cases):
  * acceptance attribution: an unidentified voice's "yes" made a sale AGREED (n05, n16, n29, n39); a restated offer kept
    its first turn's id, so a generic "ok" missed a product the shopkeeper's latest turn re-priced (n10);
  * language normalisation: Telugu "nooti" (hundred, combining form, n33); Hindi "ektalis" (41) and "nahi 41" read as a
    negated number (n38); Indian-English "three-oh-five" (n05); doubled aspirates "athhattar" (n22); "paav bees" (a
    quarter for 20, n21); "do gaddi" (bunches, n21); "[phone] ..." asides and noise markers (n12);
  * product resolution: "das kilo lete ho toh", "two kilo sab milake" read as an unknown product (n38, n39);
  * quantity: "solah-solah" (sixteen each, a price) read as a distributive count of 16 (n15);
  * price / basis: an old price said after the new one ("155 now, the 145 was old bag", n04); an item price followed by
    the bill sum with no "total" word ("bread forty-five, perugu forty, eighty-five", n40); "N kar do" always a count;
  * lifecycle: "let me check the other shop, I'll come back" was a walk-away instead of a deferral (n04); an accepted bundle
    price withdrawn by dropping a member left the other member with no pending decision (n22); a product-less price that
    could not be tied to one of several open products left them without a decision (n29).
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, LANGS, POLICY_OVERRIDES, SKU, evaluate, load

C, S, U = "customer", "shopkeeper", "unknown"
DEV12 = load(FIXTURES.parent / "kirana_negotiations_dev12.txt")


def run(*turns, ended=False):
    us = [Utt(i + 1, t[0], t[1], t[2] if len(t) > 2 else 1.0) for i, t in enumerate(turns)]
    return analyse(us, CAT, ended=ended)


def one(a, sku):
    ts = [t for t in a.transactions if t.product_id == SKU[sku]]
    assert len(ts) == 1, [(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]
    return ts[0]


def terms(t):
    return t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise


# --------------------------------------------------------------------------- the dev12 development set
def test_dev12_shape():
    assert len(DEV12) == 40 and len({c.id for c in DEV12}) == 40 and {c.lang for c in DEV12} == set(LANGS)


@pytest.mark.parametrize("case", DEV12, ids=lambda c: c.id)
def test_dev12_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


def test_policy_overrides_are_few_and_only_for_the_unidentified_voice_policy():
    assert len(POLICY_OVERRIDES) <= 12
    for lines, unresolved in POLICY_OVERRIDES.values():
        assert unresolved >= 1 and all(" NEGOTIATING " in f" {x} " and "decision=yes" in x for x in lines)


# --------------------------------------------------------------------------- an unidentified voice never accepts
@pytest.mark.parametrize("turns, sku", [
    ([(C, "1 kg sugar"), (S, "44"), (U, "ok", 0.3)], "SPC-SUG"),                                   # en
    ([(C, "दो किलो टमाटर"), (S, "पैंतीस किलो"), (U, "ठीक है, दे दो", 0.4)], "VEG-TOM"),                    # hi
    ([(C, "do kilo tamatar"), (S, "35 kilo"), (U, "haan theek hai", 0.5)], "VEG-TOM"),               # hi-rom
    ([(C, "ఒక కిలో ఉప్పు"), (S, "ఇరవై ఐదు"), (U, "సరే సరే", 0.5)], "SPC-SAL"),                            # te
    ([(C, "oka kilo uppu"), (S, "iravai aidu"), (U, "sare anna", 0.6)], "SPC-SAL"),                  # te-rom
    ([(C, "salt one kilo ivvandi"), (S, "twenty five"), (U, "ok done, pack karo", 0.2)], "SPC-SAL"),  # mix
    ([(C, "1 kg sugar"), (S, "44"), (U, "44 ok", 0.3)], "SPC-SUG"),                                 # restating the price
    ([(C, "1 kg sugar"), (S, "44"), (U, "sugar ok", 0.3)], "SPC-SUG"),                              # naming the product
])
def test_unidentified_voice_yes_is_never_an_acceptance(turns, sku):
    a = run(*turns)
    t = one(a, sku)
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.agreement == "not_agreed"
    assert t.needs_decision  # a pending "Not agreed" decision, even while the conversation is live
    assert [r for r in a.unresolved if r["utterance_id"] == 3]


def test_unidentified_voice_cannot_accept_a_bundle_or_several_products():
    a = run((C, "1 bread aur 2 milk"), (S, "dono milake 100"), (U, "ok", 0.4))
    assert all(t.state == "NEGOTIATING" and t.agreement == "not_agreed" and t.needs_decision for t in a.transactions)
    a = run((C, "1 kg sugar and 1 kg salt"), (S, "sugar 44, salt 25"), (U, "ok ok", 0.4))
    assert all(t.state == "NEGOTIATING" and t.needs_decision for t in a.transactions) and len(a.unresolved) == 1


def test_customer_acceptance_after_an_unidentified_yes_still_counts():
    a = run((C, "1 kg sugar"), (S, "44"), (U, "ok", 0.3), (C, "haan theek hai"))
    assert terms(one(a, "SPC-SUG")) == ("AGREED", 1000, 4400, 4400)


# --------------------------------------------------------------------------- generic ok answers only the turn before it
@pytest.mark.parametrize("turns", [
    [(C, "1 kg rice and 1 kg toor dal"), (S, "rice 55, dal 150"), (C, "dal 140?"), (S, "nahi"), (C, "ok")],
    [(C, "oka kilo biyyam, oka kilo pappu"), (S, "biyyam 55, pappu 150"), (C, "pappu 140?"), (S, "ledu"), (C, "sare")],
    [(C, "एक किलो चावल और एक किलो दाल"), (S, "चावल 55, दाल 150"), (C, "दाल 140?"), (S, "नहीं"), (C, "ठीक है")],
])
def test_generic_ok_accepts_only_the_products_of_the_turn_it_answers(turns):
    a = run(*turns, ended=True)
    assert terms(one(a, "PUL-TOO")) == ("AGREED", 1000, 15000, 15000)
    ric = one(a, "GRN-RIC")
    assert ric.state == "NEGOTIATING" and ric.agreed_price_paise is None and ric.needs_decision


def test_generic_ok_accepts_every_product_the_answered_turn_re_priced():
    a = run((C, "1 kg chana dal and 250 grams paneer"), (S, "chana 95, paneer 380 kilo"), (C, "paneer half kilo"),
            (S, "half kilo 190. chana 95."), (C, "ok"))
    assert terms(one(a, "DAI-PAN")) == ("AGREED", 500, 38000, 19000)
    assert terms(one(a, "PUL-CHA")) == ("AGREED", 1000, 9500, 9500)


def test_a_discount_request_or_counteroffer_is_never_an_acceptance():
    for said in ("ok, thoda kam karo", "theek hai, 40 kar do", "sare, konchem tagginchandi", "fine, 40?"):
        t = one(run((C, "1 kg onions"), (S, "45"), (C, said)), "VEG-ONI")
        assert t.state == "NEGOTIATING" and t.agreed_price_paise is None, said


# --------------------------------------------------------------------------- revised prices need the customer
def test_revised_price_accepted_by_a_low_confidence_customer_is_not_agreed():
    a = run((C, "1 kg tomatoes"), (S, "35"), (C, "ok"), (S, "wait, 40 now"), (C, "ok", 0.4))
    t = one(a, "VEG-TOM")
    assert t.state == "NEGOTIATING" and t.agreement == "revised_unaccepted" and t.needs_decision
    assert [r["to_price_paise"] for r in t.revisions] == [4000]


def test_revised_price_accepted_by_the_customer_is_agreed_with_history():
    a = run((C, "1 kg tomatoes"), (S, "35"), (C, "ok"), (S, "wait, 40 now"), (C, "achha theek hai 40"))
    t = one(a, "VEG-TOM")
    assert terms(t) == ("AGREED", 1000, 4000, 4000) and t.agreement == "agreed"
    assert t.revisions[-1]["from_price_paise"] == 3500 and t.revisions[-1]["accepted_utterance_id"] == 5


@pytest.mark.parametrize("said", ["Arre wait, sorry, new stock rate, one fifty-five now, the one forty-five was old bag.",
                                  "ruko, naya rate 155 hai, 145 purana tha"])
def test_old_price_mentioned_after_the_new_one_is_not_the_revision(said):
    a = run((C, "toor dal one kilo"), (S, "150"), (C, "145?"), (S, "ok 145"), (C, "ok"), (S, said), ended=True)
    t = one(a, "PUL-TOO")
    assert t.state == "NEGOTIATING" and t.revisions[-1]["to_price_paise"] == 15500 and t.needs_decision


def test_come_back_later_after_a_revision_is_a_deferral_not_a_walk_away():
    a = run((C, "toor dal one kilo"), (S, "150"), (C, "ok"), (S, "wait, 155 now"),
            (C, "let me check the other shop, I'll come back"), ended=True)
    t = one(a, "PUL-TOO")
    assert t.state == "NEGOTIATING" and t.needs_decision


# --------------------------------------------------------------------------- bundles and ambiguity
def test_dropping_a_member_of_an_accepted_bundle_needs_a_decision_for_the_rest():
    a = run((C, "haldi ek packet, lal mirch ek packet"), (S, "dono milake 80"), (C, "theek hai"),
            (C, "lal mirch rehne do"), (S, "haldi 35"))
    tur, chl = one(a, "SPC-TUR"), one(a, "SPC-CHL")
    assert chl.state == "CANCELLED" and not chl.needs_decision
    assert tur.state == "NEGOTIATING" and tur.needs_decision and tur.agreed_price_paise is None


def test_productless_new_price_with_two_open_products_asks_about_both():
    a = run((C, "1 kg toor dal, 1 kg chana dal"), (S, "toor 150, chana 95"), (C, "toor 140?"), (S, "145"),
            (S, "ippudu 90, sare na?"))
    too, cha = one(a, "PUL-TOO"), one(a, "PUL-CHA")
    assert [o.price_paise for o in too.offers][-1] == 14500 and [o.price_paise for o in cha.offers] == [9500]
    assert too.needs_decision and cha.needs_decision
    assert [r for r in a.unresolved if r["utterance_id"] == 5]


def test_price_for_one_product_never_leaks_to_another():
    a = run((C, "pesara pappu oka kilo, senaga pappu oka kilo"), (S, "pesara nooti muppai"),
            (C, "senaga kooda nooti muppai aa?"), (S, "ledu ledu, senaga tombhai aidu"), (C, "senaga sare"), ended=True)
    assert terms(one(a, "PUL-CHA")) == ("AGREED", 1000, 9500, 9500)
    moo = one(a, "PUL-MOO")
    assert moo.state == "NEGOTIATING" and [o.price_paise for o in moo.offers] == [13000]


# --------------------------------------------------------------------------- language normalisation and prices
@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "kandi pappu oka kilo"), (S, "nooti yabhai"), (C, "sare")], "PUL-TOO", ("AGREED", 1000, 15000, 15000)),
    ([(C, "chakkera das kilo"), (S, "das kilo lete ho toh bayalis"), (C, "nalabhai"), (S, "nahi ektalis, final"),
      (C, "ok ektalis done")], "SPC-SUG", ("AGREED", 10000, 4100, 41000)),
    ([(C, "ghee half litre"), (S, "three-ten"), (C, "three hundred?"), (S, "three-oh-five, final"), (C, "ok")],
     "OIL-GHE", ("AGREED", 500, 61000, 30500)),
    ([(C, "haldi ek packet"), (S, "athhattar"), (C, "theek hai")], "SPC-TUR", ("AGREED", 1000, 7800, 7800)),
    ([(C, "hari mirch paav kilo"), (S, "mirchi assi kilo, paav bees"), (C, "pandrah kar do"), (S, "atharah"),
      (C, "theek hai")], "VEG-CHI", ("AGREED", 250, 7200, 1800)),
    ([(C, "dhaniya do gaddi"), (S, "das ka ek, bees"), (C, "theek")], "VEG-COR", ("AGREED", 2000, 1000, 2000)),
    ([(C, "लहसुन सौ ग्राम"), (S, "लहसुन बाईस का है"), (C, "ठीक है")], "VEG-GAR", ("AGREED", 100, 22000, 2200)),
    ([(C, "seb two kilo"), (S, "one-eighty kilo"), (C, "two kilo sab milake three-forty?"), (S, "ok three-forty"),
      (C, "done")], "FRU-APP", ("AGREED", 2000, 17000, 34000)),
])
def test_numbers_units_and_price_words(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


def test_sixteen_each_is_a_price_not_a_count():
    a = run((C, "अदरक सौ ग्राम और लहसुन सौ ग्राम।"), (S, "अदरक सोलह रुपये, सौ ग्राम।"), (C, "चलो सोलह-सोलह दे दो दोनों।"))
    assert one(a, "VEG-GAR").qty_milli == 100 and one(a, "VEG-GIN").qty_milli == 100


@pytest.mark.parametrize("quote", ["Bread forty-five, perugu forty, eighty-five.", "bread 45, dahi 40, 85 hue"])
def test_bill_sum_after_item_prices_without_a_total_word(quote):
    a = run((C, "bread oka packet, curd one packet"), (S, quote), (C, "sare"))
    assert terms(one(a, "BAK-BRD")) == ("AGREED", 1000, 4500, 4500)
    assert terms(one(a, "DAI-CUR")) == ("AGREED", 1000, 4000, 4000)


# --------------------------------------------------------------------------- noise, asides, incomplete speech
@pytest.mark.parametrize("aside", ["[फ़ोन पे] हाँ हाँ आ रही हूँ... भैया बाद में आती हूँ।", "[phone] haan haan, ok ok... bhaiya baad mein aati hoon",
                                   "[phone] Hello? ha sare cheppu..."])
def test_yes_said_into_the_phone_is_not_an_acceptance(aside):
    a = run((C, "sarson ka tel ek litre"), (S, "170"), (C, "thoda kam karo"), (S, "165, isse kam nahi"), (C, aside),
            ended=True)
    t = one(a, "OIL-MUS")
    assert t.state == "NEGOTIATING" and t.agreed_price_paise is None and t.needs_decision


@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "two bread [coins]"), (S, "forty-five each, ninety [inaudible]"), (C, "ok, ninety")], "BAK-BRD",
     ("AGREED", 2000, 4500, 9000)),
    ([(C, "दही के दो पैकेट [शोर]"), (S, "चालीस का एक, अस्सी।"), (C, "ठीक।")], "DAI-CUR", ("AGREED", 2000, 4000, 8000)),
    ([(C, "perugu rendu packets"), (S, "[noise] nalabhai chopuna, enabhai"), (C, "sare anna")], "DAI-CUR",
     ("AGREED", 2000, 4000, 8000)),
])
def test_noise_markers_are_not_speech(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


@pytest.mark.parametrize("turns", [
    [(C, "Ghee, half litre?"), (S, "Three-ten for half."), (C, "Hmm, three hundred?"), (S, "Three-oh-five, final."),
     (C, "[inaudible] ...")],
    [(C, "ఉల్లిపాయ రెండు కిలోలు"), (S, "తొంభై"), (C, "[శబ్దం] ...")],
    [(C, "aloo do kilo"), (S, "assi"), (C, "theek... nah—")],
])
def test_missing_or_incomplete_speech_never_becomes_an_agreement(turns):
    a = run(*turns, ended=True)
    assert all(t.state != "AGREED" for t in a.transactions)


# --------------------------------------------------------------------------- safeguards through the HTTP API
from test_sunday_api import RAVI, login, open_decisions, pid, revenue, seeded, stock  # noqa: E402
from test_sunday_r4_qa import BASE, _confirm, _new, _orders, _say  # noqa: E402


@seeded
def test_api_unidentified_yes_gives_a_not_agreed_decision_confirmed_only_with_exact_terms_once(app):
    c = login(app, RAVI)
    sug = pid(c, "Sugar")
    s0, r0 = stock(sug["id"]), revenue()
    cid = _new(c)
    for role, line, conf in [(C, "2 kg sugar", 1.0), (S, "44 kilo", 1.0), (U, "haan theek hai, de do", 0.3)]:
        out = _say(c, cid, role, line, conf)
        # Kaira is an invisible observer: an utterance gets analysis back, never anything to say to the customer
        assert not {"reply", "speech", "say", "tts", "audio"} & set(out)
    [d] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == sug["id"]]
    assert (d["status"], d["agreement"]) == ("pending", "not_agreed")
    conv = c.get(f"{BASE}/{cid}").json()
    assert [t["state"] for t in conv["transactions"] if t["product_id"] == sug["id"]] == ["NEGOTIATING"]
    assert stock(sug["id"]) == s0 and revenue() == r0 and _orders(cid) == 0
    assert _confirm(c, d).status_code == 422  # not agreed: the exact terms are required
    assert _confirm(c, d, expected_product_id=sug["id"], expected_qty_milli=2000, expected_unit_price_paise=4400,
                    expected_total_paise=9000).status_code == 409  # not what the card says (total 8800)
    assert stock(sug["id"]) == s0 and revenue() == r0 and _orders(cid) == 0
    key = "r6-unident-" + str(d["id"])
    terms_ = dict(expected_product_id=sug["id"], expected_qty_milli=2000, expected_unit_price_paise=4400,
                  expected_total_paise=8800)
    r1 = _confirm(c, d, key=key, **terms_)
    r2 = _confirm(c, d, key=key, **terms_)
    assert r1.status_code == 200 and r2.status_code == 200 and r2.json()["replayed"]
    assert _orders(cid) == 1 and revenue() == r0 + 8800 and stock(sug["id"]) == s0 - 2000
    # the completed sale is never reopened or overwritten by later speech
    for role, line in [(S, "wait, 48 now"), (C, "ok 48")]:
        _say(c, cid, role, line)
    assert _orders(cid) == 1 and revenue() == r0 + 8800 and stock(sug["id"]) == s0 - 2000
    assert not [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == sug["id"]]


@seeded
def test_api_revised_price_needs_the_customer_and_old_approval_never_applies(app):
    c = login(app, RAVI)
    tom = pid(c, "Tomatoes")
    s0, r0 = stock(tom["id"]), revenue()
    cid = _new(c)
    for role, line in [(C, "1 kg tomatoes"), (S, "35"), (C, "ok")]:
        _say(c, cid, role, line)
    [old] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == tom["id"]]
    assert old["agreement"] == "agreed"
    _say(c, cid, S, "wait, 40 now")
    _say(c, cid, S, "haan 40 final, ok")  # the shopkeeper's own "ok" is not the customer's acceptance
    [rev] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == tom["id"]]
    assert rev["id"] == old["id"] and (rev["status"], rev["agreement"]) == ("needs_clarification", "revised_unaccepted")
    assert _confirm(c, old, expected_unit_price_paise=3500).status_code == 409  # old version, old price
    assert _confirm(c, rev, expected_product_id=tom["id"], expected_qty_milli=1000, expected_unit_price_paise=4000,
                    expected_total_paise=4000).status_code == 409  # revision not accepted by the customer yet
    assert stock(tom["id"]) == s0 and revenue() == r0 and _orders(cid) == 0
    _say(c, cid, C, "achha theek hai, 40")
    [ok] = [x for x in open_decisions(c, cid) if x["proposal"]["product_id"] == tom["id"]]
    assert ok["id"] == old["id"] and ok["agreement"] == "agreed" and ok["version"] > rev["version"]
    hist = [e["action"] for e in c.get(f"/api/sunday/b/kirana/decisions/{ok['id']}").json()["history"]]
    assert "price_revised" in hist and "revision_accepted" in hist
    assert _confirm(c, ok).status_code == 200
    assert _orders(cid) == 1 and revenue() == r0 + 4000 and stock(tom["id"]) == s0 - 1000


# --------------------------------------------------------------------------- dev13 (held out until the candidate froze)
# First sight on the frozen candidate d6a593f: 30/40 (both SUNDAY_EMBED modes; c9ced38 baseline 25/40); AGREED precision
# 26/29 (c9ced38: 25/33). Used for development only after that score was recorded.
DEV13 = load(FIXTURES.parent / "kirana_negotiations_dev13.txt")
# A mention-only product is PENDING in the older development fixtures (kirana_negotiations.txt, dev5, test_sunday_r3c);
# the round-6 author's state set has no PENDING. Kept as before, reported, never edited.
# Round 8: dev13n20 is no longer a conflict: guideline R8.1 rule 11 agrees with PENDING and the protocol-listed
# override (test_sunday_kirana_fixtures.R8_OVERRIDES) applies it, so its strict xfail was removed.
DEV13_CONFLICTS = {"dev13n33": "a per-unit price haggled with no quantity said keeps qty None (test_sunday_negotiation."
                               "test_quantity_vs_price_disambiguation, test_sunday_h2_kirana); dev13 expects 1 unit"}


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(reason=DEV13_CONFLICTS[c.id], strict=True)]
                                               if c.id in DEV13_CONFLICTS else []) for c in DEV13])
def test_dev13_fixture(case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


@pytest.mark.parametrize("turns", [
    [(C, "प्याज़ कितने का है?"), (S, "पैंतालीस किलो।"), (C, "चालीस में दो किलो दे दो।"), (S, "नहीं, बयालीस लगा दूँगा।"),
     (C, "और टमाटर?"), (S, "टमाटर पैंतीस।"), (C, "ठीक है, एक किलो टमाटर।")],
    [(C, "pyaaz do kilo, tamatar ek kilo"), (S, "pyaaz 45"), (C, "40?"), (S, "42"), (C, "tamatar kitna?"), (S, "35"),
     (C, "theek hai, ek kilo tamatar")],
    [(C, "2 kg onions and 1 kg tomatoes"), (S, "onions 45 a kilo"), (C, "40?"), (S, "42"), (C, "tomato?"), (S, "35"),
     (C, "ok, one kilo tomato")],
])
def test_leading_ok_does_not_accept_a_product_priced_in_an_earlier_turn(turns):
    a = run(*turns, ended=True)
    oni = one(a, "VEG-ONI")
    assert oni.state == "NEGOTIATING" and oni.agreed_price_paise is None and oni.needs_decision
    assert terms(one(a, "VEG-TOM")) == ("AGREED", 1000, 3500, 3500)


@pytest.mark.parametrize("turns, sku, want", [
    ([(C, "potatoes how much?"), (S, "Forty a kilo"), (C, "Give for 38, I'm taking two kilo."), (S, "Okay, 38. Two kilo."),
      (C, "Done")], "VEG-POT", ("AGREED", 2000, 3800, 7600)),                         # "for 38" with 2 kg: per kilo
    ([(C, "Sona masoori, five kilo, what rate?"), (S, "For five kilo I'll give 52 per kilo."), (C, "Fine, 52 it is. Give five.")],
     "GRN-RIC", ("AGREED", 5000, 5200, 26000)),                                        # "give five" is the count
    ([(C, "भैया, एक किलो चीनी देना।"), (S, "चौवालीस रुपये।"), (C, "ठीक है, दे दो।")], "SPC-SUG", ("AGREED", 1000, 4400, 4400)),
    ([(C, "Dhaniya do packet"), (S, "Bees rupaye."), (C, "Lo, pakdo.")], "VEG-COR", ("AGREED", 2000, 1000, 2000)),
    ([(C, "perugu oka packet"), (S, "nalabhai"), (C, "idigo anna")], "DAI-CUR", ("AGREED", 1000, 4000, 4000)),
])
def test_dev13_price_count_and_handing_over_categories(turns, sku, want):
    assert terms(one(run(*turns), sku)) == want


@pytest.mark.parametrize("said", ["Bhaiya, 500 ka change hai? Sugar wala uncle bola aapke paas milega.",
                                  "doodh wale bhaiya ne bola tha aap ke paas chhutta hai"])
def test_a_product_naming_a_person_or_shop_is_not_an_order(said):
    a = run((C, said), (S, "Haan hai, de do."), (C, "Aur match ka score?"), (S, "Abhi chal raha hai, 180 pe 3."), ended=True)
    assert a.transactions == []


def test_unidentified_yes_after_everything_is_agreed_is_still_recorded():
    a = run((C, "kothimeera ek packet aur pachimirchi pav kilo"), (S, "Dhaniya 10, mirchi 80 kilo, pav ka 20."),
            (C, "Okay."), (S, "Wait, ab 25."), (U, "theek hai.", 0.6), ended=True)
    assert {r["utterance_id"] for r in a.unresolved} == {4, 5}
    assert all(t.state == "AGREED" for t in a.transactions)
