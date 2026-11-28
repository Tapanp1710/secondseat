"""Round 10 (hackathon demo): the short counter haggle as browser speech recognition writes it, in five forms.

The customer asks for 3 kg of potatoes, the shopkeeper quotes ₹40/kg, the customer corrects the quantity ("3 नहीं / 3 కాదు /
3 kaadu, 4 kilo") and counters ₹38, the shopkeeper accepts. In every form exactly one sale is agreed: 4 kg at ₹38/kg,
₹152, never a ₹3 or ₹4 price and never a second potato sale. Telugu and Hindi speech recognition returns native script
with digits (te-IN / hi-IN); romanised and English forms cover typed input and OS dictation. Synthetic transcripts.
"""
from __future__ import annotations

import pytest

from secondseat.sunday.negotiation import Utt, analyse
from test_sunday_kirana_fixtures import CAT, SKU

C, S = "customer", "shopkeeper"
POT = SKU["VEG-POT"]

FORMS = {
    "te-tel": [(C, "ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?"), (S, "కిలో 40 రూపాయలు."), (C, "3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి."), (S, "సరే, 38.")],
    "te-rom": [(C, "Aloo 3 kilo ivvandi, entha?"), (S, "Kilo 40 rupayalu."), (C, "3 kaadu, 4 kilo. 38 ki ivvandi."), (S, "Sare, 38.")],
    "hi-deva": [(C, "आलू 3 किलो देना, कितने का है?"), (S, "आलू 40 रुपये किलो।"), (C, "3 नहीं, 4 किलो। 38 में दो।"), (S, "ठीक है, 38।")],
    "hi-rom": [(C, "Aloo 3 kilo dena, kitne ka hai?"), (S, "Aloo 40 rupaye kilo."), (C, "3 nahi, 4 kilo. 38 mein do."), (S, "Theek hai, 38.")],
    "en-mix": [(C, "Give me 3 kilo potatoes, how much?"), (S, "40 rupees a kilo."), (C, "Not 3, make it 4 kilo. Do it for 38."), (S, "Okay, 38.")],
    # speech recognition may write numbers as words, and often drops punctuation
    "te-words": [(C, "ఆలుగడ్డలు మూడు కిలోలు ఇవ్వండి, ఎంత?"), (S, "కిలో నలభై రూపాయలు."), (C, "మూడు కాదు, నాలుగు కిలోలు. ముప్పై ఎనిమిది కి ఇవ్వండి."),
                 (S, "సరే, ముప్పై ఎనిమిది.")],
    "hi-words": [(C, "आलू तीन किलो देना, कितने का है?"), (S, "आलू चालीस रुपये किलो।"), (C, "तीन नहीं, चार किलो। अड़तीस में दो।"), (S, "ठीक है, अड़तीस।")],
    "te-nopunct": [(C, "ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి ఎంత"), (S, "కిలో 40 రూపాయలు"), (C, "3 కాదు 4 కిలోలు 38 కి ఇవ్వండి"), (S, "సరే 38")],
    "hi-nopunct": [(C, "आलू 3 किलो देना कितने का है"), (S, "आलू 40 रुपये किलो"), (C, "3 नहीं 4 किलो 38 में दो"), (S, "ठीक है 38")],
}


@pytest.mark.parametrize("form", sorted(FORMS))
def test_quantity_correction_and_counteroffer_give_one_agreed_sale(form):
    a = analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(FORMS[form])], CAT, ended=True)
    pots = [t for t in a.transactions if t.product_id == POT]
    assert len(pots) == 1, [(t.product_name, t.state, t.qty_milli) for t in a.transactions]
    t = pots[0]
    assert (t.state, t.qty_milli, t.agreed_price_paise, t.agreed_total_paise) == ("AGREED", 4000, 3800, 15200)
    assert [x for x in a.transactions if x.state == "AGREED"] == [t]  # nothing else became a sale


@pytest.mark.parametrize("form", sorted(FORMS))
def test_without_the_shopkeepers_acceptance_nothing_is_agreed(form):
    lines = FORMS[form][:3]  # the customer's counteroffer is not an acceptance
    a = analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(lines)], CAT, ended=True)
    assert not [t for t in a.transactions if t.state == "AGREED"]


@pytest.mark.parametrize("form", sorted(FORMS))
def test_an_unknown_voice_cannot_accept(form):
    lines = FORMS[form][:3] + [("unknown", FORMS[form][3][1])]
    a = analyse([Utt(i + 1, r, t) for i, (r, t) in enumerate(lines)], CAT, ended=True)
    assert not [t for t in a.transactions if t.state == "AGREED"]
