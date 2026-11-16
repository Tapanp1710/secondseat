"""Round 3c, Ask Sunday Hindi / Telugu / code-mixed routing on unseen phrasing.

Development data: fixtures/ask_questions_dev5.json (240 questions by a different author; "clarify" = ambiguous or out of scope,
answered correctly by a clarification or by "unknown"). It was measured once before any change (201/240, 11 confidently
wrong), then split by sorted id per family: two thirds used for development, one third kept as a check set and scored only
at the end. The paraphrase cases below were written for this workstream (spelling variants, SMS spellings, polite / indirect
forms, code-mixing, out-of-scope questions); none come from a held-out set."""
import json
from collections import Counter
from pathlib import Path

import pytest

from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from test_sunday_api import seeded  # noqa: F401
from test_sunday_ai_regression import ReadOnly, decision_state, kirana_setup  # noqa: F401

pytestmark = [seeded]

DEV5 = json.loads((Path(RZ.__file__).parent / "fixtures" / "ask_questions_dev5.json").read_text(encoding="utf-8"))
NOT_ROUTED = ("clarify", "unknown")


def _route(q: str, business: str = "kirana"):
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        set_business(cx, business)
        r = RZ.route(cx, business, L.normalise(q))
        cx.rollback()
    return r


def _ok(got: str, want: str) -> bool:
    return got == want or (want in NOT_ROUTED and got in NOT_ROUTED)


# ───────────── dev5: accuracy and confidently-wrong routing ─────────────

def test_dev5_is_representative():
    fam = Counter(q["family"] for q in DEV5)
    assert len(DEV5) == 240 and all(fam[f] >= 30 for f in ("hi-deva", "hi-rom", "te-tel", "te-rom", "mixed", "en")), fam
    assert len({q["question"] for q in DEV5}) == len(DEV5)


def test_dev5_accuracy_and_confidently_wrong(capsys):
    from secondseat.db import get_engine, set_business
    acc, tot, wrong = Counter(), Counter(), []
    with get_engine().connect() as cx:
        for q in DEV5:
            set_business(cx, q["business"])
            got = RZ.route(cx, q["business"], L.normalise(q["question"])).intent
            cx.rollback()
            tot[q["family"]] += 1
            acc[q["family"]] += _ok(got, q["intent"])
            if not _ok(got, q["intent"]) and got not in NOT_ROUTED:
                wrong.append((q["id"], got))
    with capsys.disabled():
        print("\nask dev5 routing:", {f: f"{acc[f]}/{tot[f]}" for f in tot}, "confidently-wrong:", len(wrong))
    assert sum(acc.values()) / len(DEV5) >= 0.95, acc
    assert all(acc[f] / tot[f] >= 0.9 for f in tot), acc
    assert len(wrong) <= 2, wrong  # was 11 before this workstream


# ───────────── defects found on dev5 (each failed before the fix) ─────────────

@pytest.mark.parametrize("q,intent", [
    # "ఏది" (which) had the skeleton of "ఏడాది" (year): "...పని ఏది?" was read as "tasks year" -> meeting_question
    ("ఈ రోజు అత్యవసరమైన పని ఏది?", "attention_today"),
    # approving a discount is a decision, not bargaining (all were confidently routed to negotiators)
    ("jo discounts maine okay kiye wo dikhao", "past_decisions"), ("nenu ok chesina thaggimpulu enni?", "past_decisions"),
    ("నేను ఓకే చేసిన తగ్గింపులు ఎన్ని?", "past_decisions"), ("Remind me which discounts I signed off on this week.", "past_decisions"),
    ("maine kis discount ko haan bola tha", "past_decisions"),
    # Telugu anusvara written "m" before a consonant: తెప్పించాల్సిన = teppinch- (order more)
    ("మళ్ళీ తెప్పించాల్సిన సామాను జాబితా చెప్పు", "reorder"),
    # a two-word catalogue name written as one compound word (కందిపప్పు = kandi pappu)
    ("కందిపప్పు ఎన్ని కిలోలు మిగిలింది?", "product_question"),
    # "गल्ले में कितना आया" (how much came into the till) is sales, not today's attention
    ("भाई, आज गल्ले में कितना आया, कुछ अंदाज़ा?", "sales_change"),
    # "ख़त्म होने की कगार" = about to run out (reorder), not out of stock
    ("कौन सा माल ख़त्म होने की कगार पर है?", "reorder"),
    # "maal nikla" (goods went out) is sales, not a price question
    ("november mein total kitne ka maal nikla?", "sales_change"),
    # "kam" after an English "sale" is a decline, not running low
    ("dukan ki sale kam kyu ho gayi", "sales_change"),
    # "khatam hone se ... chhooti" = sales missed because of a stock-out, not "about to run out" / discount
    ("stock khatam hone se kitni sale chhooti", "unavailable_demand"),
    ("rate kam karwane wale log kaun hain", "negotiators"),
    ("कौन से सौदे अभी तक लटके हैं?", "past_decisions"), ("తరచుగా వచ్చే ఫిర్యాదులు ఏవి?", "recurring_problems"),
])
def test_dev5_defects_route_correctly(q, intent):
    r = _route(q)
    assert r.intent == intent, (q, r.intent, r.n.text, r.scores)


def test_compound_product_name_is_matched():
    r = _route("కందిపప్పు ఎన్ని కిలోలు మిగిలింది?")
    assert r.product and r.product["name"] == "Toor dal", r.product


@pytest.mark.parametrize("q", [
    "aaj mausam kaisa hai", "आज मौसम कैसा रहेगा?", "ఈ రోజు వాతావరణం ఎలా ఉంది?", "kal match kisne jeeta", "repu varsham vastunda",
    "स्कूल की फीस कितनी है?", "bijli ka bill kab bharna hai", "weather ela undi ivala", "what's the weather today?",
    "నిన్న క్రికెట్ మ్యాచ్ ఎవరు గెలిచారు?",
])
def test_out_of_scope_questions_are_never_routed_to_a_business_intent(q):
    # several of these named a time word ("aaj", "ఈ రోజు") and were routed to attention_today
    assert _route(q).intent in NOT_ROUTED, (q, _route(q).scores)


def test_a_business_question_that_mentions_rain_still_routes():
    assert _route("baarish ki wajah se is hafte bikri kam kyun hui?").intent == "sales_change"


def test_out_of_scope_ask_is_read_only_and_answers_nothing(kirana_setup):
    before = decision_state()
    ro = ReadOnly("kirana")  # READ ONLY transaction: any write would raise
    for q in ("aaj mausam kaisa hai?", "ఈ రోజు వాతావరణం ఎలా ఉంది?"):
        out = ro.ask(q, None)
        assert out["intent"] == "unknown" and out["figures"] == [] and out["evidence"] == [], out
    assert decision_state() == before


# ───────────── spelling: inflections, SMS spellings, kal / kl ─────────────

@pytest.mark.parametrize("q,gloss", [
    ("kaunsi cheezon ke liye mana karna pada", "products"), ("कौन सी मंज़ूरियाँ लटकी हैं", "approved"), ("mngwana kya hai", "order more"),
    ("tarachuga ekkada thappu jarugutondi", "problems"), ("ippudu ventane chudalsindi enti", "urgent"),
    ("kl kitna becha", "yesterday"), ("galle me kitna aaya", "income"),
])
def test_spelling_and_inflection_variants_are_glossed(q, gloss):
    assert gloss in L.normalise(q).text, L.normalise(q).text


def test_new_vocabulary_has_no_english_homographs():
    # a romanised entry that is an English word would make an English question look Hindi / Telugu
    for q in ("any complaints this week?", "how do i refill the stock?", "who likes to bargain?", "is the pass ready?"):
        assert L.normalise(q).lang.english, q


# ───────────── paraphrases written for this workstream ─────────────

PARAPHRASES = [
    ("ktna becha aaj", "sales_change"), ("aj ki bikree kitni rhi", "sales_change"), ("kl kitne ki sale hui", "sales_change"),
    ("is hafte dhandha kaisa chala", "sales_change"), ("pichle hafte se kamai ghati kya", "sales_change"),
    ("kya aap bata sakte hain ki is mahine kitni kamaai hui", "sales_change"), ("aajkal dhandha manda kyon hai", "sales_change"),
    ("ee week sales ela unnayi", "sales_change"), ("dayachesi cheppandi ninna entha vachindi", "sales_change"),
    ("आज कितनी बिक्री हुई?", "sales_change"), ("ఈ రోజు ఎంత అమ్మాము?", "sales_change"),
    ("kya kya cheez nahi thi jo grahak maang rahe the", "unavailable_demand"), ("kitne customer khali haath laute", "unavailable_demand"),
    ("kis cheez ke liye logon ko wapas bhejna pada", "unavailable_demand"), ("kis maal ki demand thi par stock nahi tha", "unavailable_demand"),
    ("customers adigina kani mana daggara leni saruku", "unavailable_demand"), ("stock ledu ani vellipoyina customers", "unavailable_demand"),
    ("kaunsa maal khatm hone wala h", "reorder"), ("kya mangwana padega agle hafte", "reorder"), ("kis saman ka stock bharna chahiye", "reorder"),
    ("konsa maal kam padne wala hai", "reorder"), ("emi teppinchali repu", "reorder"), ("ఏ సరుకులు అయిపోతున్నాయి?", "reorder"),
    ("कौन सा सामान ख़त्म होने वाला है?", "reorder"),
    ("kaun sabse zyada mol-bhav karta hai", "negotiators"), ("kon customer har baar discount maangta h", "negotiators"),
    ("kaun se grahak hamesha kam daam mangte hain", "negotiators"), ("evaru ekkuva beram chestaru", "negotiators"),
    ("सबसे ज़्यादा मोलभाव कौन करता है?", "negotiators"),
    ("kaunse saude abhi tak manzoor nahi hue", "past_decisions"), ("mere kitne decision pending hain", "past_decisions"),
    ("kaunsi deals maine reject ki", "past_decisions"), ("nenu oppukunna discounts enti", "past_decisions"),
    ("ఈ వారం నేను ఏ నిర్ణయాలు తీసుకున్నాను?", "past_decisions"),
    ("baar baar kya gadbad ho rahi hai", "recurring_problems"), ("ek hi galti baar baar kyu ho rahi hai", "recurring_problems"),
    ("pade pade vastunna samasyalu", "recurring_problems"), ("बार बार कौन सी शिकायत आती है?", "recurring_problems"),
    ("aaj sabse pehle kya karun", "attention_today"), ("abhi turant kis cheez pe dhyan du", "attention_today"),
    ("ivala nenu deni meeda drushti pettali", "attention_today"), ("आज फ़ौरन क्या देखना है?", "attention_today"),
    ("ghee ka daam kya hai", "product_question"), ("cheeni kitni bachi hai", "product_question"), ("neyyi dhara entha", "product_question"),
    ("బియ్యం ధర ఎంత?", "product_question"), ("घी का स्टॉक कितना है?", "product_question"),
    ("pichli meeting me kya tay hua tha", "meeting_question"), ("kiska task overdue hai", "meeting_question"),
    ("gatha meeting lo emi nirnayincharu", "meeting_question"), ("గడువు దాటిన పనులు ఏవి?", "meeting_question"),
    ("kuch bhi", "unknown"), ("ipl mein kaun jeetega", "unknown"), ("ek joke sunao", "unknown"), ("cinema ki veldama", "unknown"),
]


@pytest.mark.parametrize("q,intent", PARAPHRASES)
def test_paraphrases_route(q, intent):
    r = _route(q)
    assert _ok(r.intent, intent), (q, r.intent, r.n.text, r.scores)
