"""Round 3, workstream L: Hindi / Telugu question understanding in Ask Sunday.

Architecture under test (sunday/lang.py, routing in sunday/reasoning.py):
  script detection -> language identification of Latin text from token-level lexicon evidence (English / romanised Hindi /
  romanised Telugu) -> per-language normalisation (only when the question is not confidently English) -> intent scoring with a
  margin -> a clarification (never a guess, never a write) when the intents tie, two topics are joined, only a broad topic is
  named, or the language evidence is only fuzzy and the intent weak.

Development set: fixtures/ask_questions_dev.json (written for this workstream; includes the 13 previously-blind failures that
were disclosed as development data, and check set B which was scored once before any tuning on it). The held-out
*_blind.* fixtures are not read here."""
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

import pytest

from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from test_sunday_api import seeded  # noqa: F401
from test_sunday_ai_regression import ReadOnly, decision_state, kirana_setup, wovenwhale_setup  # noqa: F401
from test_sunday_h2_multilingual import ENGLISH as ENGLISH_H2
from test_sunday_reasoning import QUESTIONS, Stub, _direct

pytestmark = [seeded]

DEV = json.loads((Path(RZ.__file__).parent / "fixtures" / "ask_questions_dev.json").read_text(encoding="utf-8"))
INDIC_FAMILIES = ("hi-deva", "hi-rom", "te-tel", "te-rom")
BUSINESS_INTENTS = {"sales_change", "unavailable_demand", "reorder", "negotiators", "past_decisions", "recurring_problems",
                    "attention_today", "product_question", "meeting_question"}
# English questions keep exactly the routing they had before this workstream (owner requirement). These two English dev
# questions were already mis-routed by that engine and are deliberately left unchanged (see the report).
# The two English gaps the workstream left ("Which discounts did I approve last week?" -> negotiators, "Which products are
# selling best this month?" -> unknown) were fixed at integration with two English cues; they now route to their intents.
ENGLISH_KNOWN_GAPS: dict[str, str] = {}


def test_the_two_english_gaps_are_fixed():
    assert _old_english_intent("which discounts did i approve last week?", False) == "past_decisions"
    assert _old_english_intent("which products are selling best this month?", False) == "sales_change"
    assert _old_english_intent("which products earn the most?", False) == "sales_change"
    assert _old_english_intent("who asked for a discount this week?", False) == "negotiators"  # was unavailable_demand
    assert _old_english_intent("which items did customers ask for that we did not have?", False) == "unavailable_demand"
    assert _old_english_intent("what was asked for but out of stock?", False) == "unavailable_demand"

DISCLOSED = [  # the 13 formerly-blind failures (now development data)
    ("hd-11", "इस हफ्ते किसने सबसे ज़्यादा डिस्काउंट माँगा?", "negotiators"),
    ("hd-14", "पिछली बार आलू के दाम पर मैंने क्या फ़ैसला लिया था?", "past_decisions"),
    ("hd-19", "अभी सबसे ज़रूरी काम क्या है?", "attention_today"),
    ("hr-13", "pichhle hafte maine kaunse discount approve kiye the?", "past_decisions"),
    ("hr-19", "aaj ka sabse important kaam kya hai?", "attention_today"),
    ("tt-06", "స్టాక్ లేక మనం ఏ ఆర్డర్లు మిస్ అయ్యాం?", "unavailable_demand"),
    ("tt-09", "ఏ బట్టల స్టాక్ అయిపోవడానికి దగ్గరగా ఉంది?", "reorder"),
    ("tt-11", "ఈ వారం ఎవరెవరు డిస్కౌంట్ అడిగారు?", "negotiators"),
    ("tt-13", "నేను ఇంకా ఒప్పుకోని బేరాలు ఏవి?", "past_decisions"),
    ("tt-14", "గత వారం నేను ఏ డిస్కౌంట్లు ఒప్పుకున్నాను?", "past_decisions"),
    ("tt-22", "బియ్యం ఎన్ని కిలోలు మిగిలాయి?", "product_question"),
    ("tr-06", "stock lekapovadam valla miss ayina orders unnaya?", "unavailable_demand"),
    ("tr-13", "gatha vaaram nenu e deals ki okay cheppanu?", "past_decisions"),
]


def _classify_all(qs):
    from secondseat.db import get_engine, set_business
    out = []
    with get_engine().connect() as cx:
        for q in qs:
            set_business(cx, q["business"])
            out.append(RZ.classify(cx, q["business"], q["question"])[0])
            cx.rollback()
    return out


def _old_english_intent(q: str, product: bool) -> str:
    """The pre-round-3 router for English: one point per distinct cue hit (+1 for a named product), ties by _PRIORITY."""
    scores = {k: sum(1 for rx in v if rx.search(q)) for k, v in RZ._CUE_RX.items()}
    scores["product_question"] += product
    top = max(scores.values())
    return "unknown" if top == 0 else next(k for k in RZ._PRIORITY if scores[k] == top)


# ───────────── the development set ─────────────

def test_dev_set_is_representative():
    fam = Counter(q["family"] for q in DEV)
    assert len(DEV) >= 200 and all(fam[f] >= 40 for f in INDIC_FAMILIES) and fam["mixed"] >= 20 and fam["en"] >= 20, fam
    intents = Counter(q["intent"] for q in DEV)
    assert set(intents) >= BUSINESS_INTENTS | {"clarify", "unknown"}, intents
    assert len({q["question"] for q in DEV}) == len(DEV)
    disclosed = {q["question"] for q in DEV if q.get("source", "").startswith("disclosed")}
    assert disclosed == {q for _, q, _ in DISCLOSED}


def test_dev_set_accuracy_and_wrong_confident_rate(capsys):
    got = _classify_all(DEV)
    rows = Counter()
    wrong_confident = []
    for q, g in zip(DEV, got):
        want = ENGLISH_KNOWN_GAPS.get(q["question"], q["intent"])
        rows[(q["family"], g == want)] += 1
        if g != want and g not in ("clarify", "unknown"):
            wrong_confident.append((q["id"], q["question"], q["intent"], g))
    fams = dict.fromkeys(q["family"] for q in DEV)
    acc = {f: (rows[(f, True)], rows[(f, True)] + rows[(f, False)]) for f in fams}
    with capsys.disabled():
        print("\nask dev-set routing:", {f: f"{a}/{n}" for f, (a, n) in acc.items()}, "wrong-confident:", len(wrong_confident))
    for f in (*INDIC_FAMILIES, "mixed"):
        a, n = acc[f]
        assert a / n >= 0.95, (f, acc[f])
    assert acc["en"][0] == acc["en"][1], acc["en"]  # English: exactly the old routing (gaps above included as such)
    assert len(wrong_confident) <= 0.02 * len(DEV), wrong_confident


@pytest.mark.parametrize("qid,q,intent", DISCLOSED, ids=[d[0] for d in DISCLOSED])
def test_disclosed_blind_failures_now_route_correctly(qid, q, intent):
    # each of these routed to a wrong intent (or unknown) on the c90a90e engine
    assert _classify_all([{"business": "kirana", "question": q}]) == [intent], (qid, L.normalise(q).text)


# ───────────── language identification ─────────────

ENGLISH_ALL = sorted({q for q, _ in ENGLISH_H2} | {q for q, _ in QUESTIONS if L.normalise(q).lang.english}
                     | {q["question"] for q in DEV if q["family"] == "en"}
                     | {"Is the ghee selling well?", "Did the gate sale do well?", "How many mangoes did we sell?",
                        "Is the main problem stock or discounts?", "do you have the stock", "Did we miss any orders today?",
                        "Show me the scene at the counter",
                        "Which deals did the team close?", "What did I do the day before yesterday?"})


@pytest.mark.parametrize("q", ENGLISH_ALL)
def test_english_is_identified_and_left_untouched(q):
    n = L.normalise(q)
    assert n.lang.english and n.lang.lang == "en" and not n.indic, (q, n.lang)
    assert n.text == " ".join(q.lower().split()) and n.kal is None and n.parso is None


# Round 5: deliberate English changes, each with its new intent. Decisions across meetings over a period are the owner's past
# decisions (the round-5 question spec: "past_decisions: decisions made or rejected (counter decisions, meeting decisions) in a
# period"; "meeting_question: what a meeting decided"); the past_decisions answer lists the meeting decisions of that window.
ROUND5_ENGLISH_CHANGES = {"what did we decide in meetings last month": "past_decisions"}


def test_english_routing_is_the_old_routing():
    """The RULES layer routes English exactly like the pre-round-3 cue router. Round 5: this is checked on the rules layer
    (intent.rules_route, which is also the whole router when the encoder is off). With the encoder on, the learned layer may
    deliberately route an English question differently; that layer is held to the labelled development sets instead
    (test_sunday_r5_ask.py, test_sunday_h2_multilingual.py, test_sunday_reasoning.py, ...)."""
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        for biz in ("kirana", "wovenwhale"):
            set_business(cx, biz)
            cat = RZ.catalogue(cx, biz)
            for q in ENGLISH_ALL:
                n = L.normalise(q)
                product = RZ._match_product(cx, biz, n.original)
                want = ROUND5_ENGLISH_CHANGES.get(q) or _old_english_intent(n.text, bool(product))
                assert RZ.rules_route(n, cat, biz).intent == want, (biz, q)
            cx.rollback()


@pytest.mark.parametrize("q,lang,script", [
    ("aaj kitna becha?", "hi", "latin"), ("kaunse faisle abhi baaki hain?", "hi", "latin"),
    ("ee roju ammakalu entha?", "te", "latin"), ("nenu emi konali?", "te", "latin"),
    ("आज कितना बेचा?", "hi", "devanagari"), ("ఈ రోజు ఎంత అమ్మాను?", "te", "telugu"),
    ("Pending decisions kitne hain bhai?", "hi", "latin"), ("Stock low unna products cheppandi", "te", "latin"),
    ("आज का sales कितना है?", "hi", "devanagari"), ("ఈ వారం discount ఎవరు అడిగారు?", "te", "telugu"),
    ("is hafte ki bikri", "hi", "latin"),  # "is" is English too, but "hafte" / "bikri" are not
])
def test_hindi_telugu_and_code_mixed_are_identified(q, lang, script):
    lid = L.identify(q)
    assert not lid.english and lid.lang == lang and lid.script == script, lid


def test_homographs_alone_never_make_a_question_hindi():
    for q in ("is the main issue the price", "do the items sell", "me and the team", "the bees are back"):
        lid = L.identify(q)
        assert lid.english, (q, lid)
    # the same words inside clearly Hindi text are read as Hindi
    assert not L.identify("main kya karun, is hafte ka hisaab do").english


# ───────────── clarification: read-only, in the asker's language ─────────────

CLARIFY_DEV = [q for q in DEV if q["intent"] == "clarify"]


def test_clarification_preserves_the_question_offers_options_and_changes_nothing(kirana_setup):
    before = decision_state()
    ro = ReadOnly("kirana")  # READ ONLY transaction: any write would raise
    for item in CLARIFY_DEV:
        stub = Stub("Here is a confident answer that ignores the ambiguity entirely and invents nothing.")
        out = ro.ask(item["question"], stub)
        assert out["intent"] == "clarify", (item["question"], out["intent"])
        assert out["question"] == " ".join(item["question"].split())
        assert not stub.prompts and out["method"] == "deterministic"  # the LLM is never asked to guess
        assert out["figures"] == [] and out["evidence"] == [] and out["memories"] == []
        opts = out["clarification"]["options"]
        assert 2 <= len(opts) <= 3 and len({o["intent"] for o in opts}) == len(opts), opts
        fam = out["language"]["reply_family"]
        assert fam == {"hi-deva": "hi-deva", "hi-rom": "hi-rom", "te-tel": "te-tel", "te-rom": "te-rom"}[item["family"]], (item, fam)
        assert RZ._CLARIFY_HEADER[fam] in out["answer"] and all(o["question"] in out["answer"] for o in opts)
        assert "Kaira did not guess" in out["uncertainty"] and "Sunday" not in out["uncertainty"]
    assert decision_state() == before


def test_every_clarification_option_routes_to_its_intent_in_its_language():
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        for biz in ("kirana", "wovenwhale"):
            set_business(cx, biz)
            for intent, by_fam in RZ._CLARIFY_OPTIONS.items():
                for fam, (_, example) in by_fam.items():
                    n = L.normalise(example)
                    assert RZ.route(cx, biz, n).intent == intent, (biz, fam, example, n.text)
                    assert RZ._reply_family(n) == fam, (fam, example, n.lang)
            cx.rollback()


def test_ties_between_unrelated_intents_clarify_instead_of_guessing():
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        set_business(cx, "kirana")
        for q in ("stock aur bikri ka kya haal hai?", "ऑर्डर के बारे में बताओ", "ఆర్డర్ల సంగతి ఏంటి?", "saruku sangathi enti?",
                  "discount aur stock batao"):
            r = RZ.route(cx, "kirana", L.normalise(q))
            assert r.intent == "clarify" and len(r.options) >= 2 and r.confidence == 0.0, (q, r.intent, r.scores)
        clear = RZ.route(cx, "kirana", L.normalise("इस हफ्ते किसने सबसे ज़्यादा डिस्काउंट माँगा?"))
        assert clear.intent == "negotiators" and clear.margin >= 2 and clear.confidence > 0.5, clear.scores
        cx.rollback()


def test_false_product_match_on_a_telugu_function_word_is_gone():
    # "అదే" (ade, "the same") has the skeleton of "ande" (eggs): it must not make the question about eggs
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        set_business(cx, "kirana")
        r = RZ.route(cx, "kirana", L.normalise("ప్రతి వారం అదే సమస్య ఎందుకు వస్తోంది?"))
        assert r.intent == "recurring_problems" and r.product is None, (r.intent, r.product)
        cx.rollback()


# ───────────── dates, numbers, business terms ─────────────

@pytest.mark.parametrize("q,word", [
    ("aaj kitna becha", "today"), ("ee roju ammakalu", "today"), ("ninna ammakalu", "yesterday"),
    ("monna entha ammakam jarigindi", "day before yesterday"), ("parso kitni bikri hui thi", "day before yesterday"),
    ("parso kya mangwana hai", "day after tomorrow"), ("pichhle hafte ke faisle", "last week"), ("is mahine ki kamai", "this month"),
    ("gatha vaaram ammakalu", "last week"), ("ee nela aadayam", "this month"), ("ee vaaram ammakalu", "this week"),
    ("agle hafte ke liye kya mangwana hai", "next week"), ("pichhli baar kya faisla liya", "last time"),
])
def test_time_words_are_glossed(q, word):
    assert word in L.normalise(q).text, L.normalise(q).text


def test_kal_and_parso_follow_tense():
    assert L.normalise("kal kitna becha").kal == "yesterday" and L.normalise("kal kya mangana hai").kal == "tomorrow"
    p = L.normalise("parso kitni bikri hui thi")
    assert p.parso == "day before yesterday" and not p.parso_ambiguous
    assert L.normalise("parso ka hisaab").parso_ambiguous


@pytest.mark.parametrize("q,days", [("pichhle aath din", "8 days"), ("bees din ki bikri", "20 days"), ("iravai rojulu", "20 days"),
                                    ("do hafte", "2 weeks"), ("రెండు వారాల్లో", "2 weeks"), ("tees din", "30 days"),
                                    ("nau din", "9 days"), ("ఎనిమిది రోజులు", "8 days")])
def test_number_words_before_units(q, days):
    assert days in L.normalise(q).text, L.normalise(q).text


@pytest.mark.parametrize("q,gloss", [
    ("chhoot kaun maangta hai", "discount"), ("takkuva ki evaru adigaru", "discount"), ("udhaar kitna hai", "credit"),
    ("appu entha", "credit"), ("maal kitna hai", "products"), ("saruku entha undi", "products"), ("aadar kab aayega", "order"),
    ("kharcha kitna hua", "expenses"), ("kharchu entha", "expenses"), ("ఆర్డర్లు ఎన్ని", "order"),
])
def test_business_terms(q, gloss):
    assert gloss in L.normalise(q).text, L.normalise(q).text


def test_monna_and_parso_answer_with_the_day_before_yesterday(kirana_setup):
    from secondseat.db import get_engine
    with get_engine().connect() as cx:
        today = RZ._today(cx)
    d = today - timedelta(days=2)
    for q in ("మొన్న ఎంత అమ్మకం జరిగింది?", "parso kitni bikri hui thi?"):
        out = _direct("kirana", q, None)
        assert out["intent"] == "sales_change" and f"Day before yesterday ({d:%Y-%m-%d} IST)" in out["answer"], out["answer"]
        assert "Yesterday (" not in out["answer"]
    assert "read it as the day before yesterday" in _direct("kirana", "parso kitni bikri hui thi?", None)["uncertainty"]


def test_credit_and_expense_questions_say_kaira_has_no_such_records():
    for q in ("उधार कितना बाकी है?", "appu entha raavali?", "is mahine kharcha kitna hua?"):
        out = _direct("kirana", q, None)
        assert out["intent"] == "unknown" and "Kaira keeps no records of" in out["answer"] and not out["figures"], out


def test_unavailable_demand_cues_are_all_active():
    """Regression: a '#' comment placed mid-line in the cue list had silently disabled four unavailable_demand cues."""
    rx = [r.pattern for r in RZ._CUE_RX["unavailable_demand"]]
    for cue in (r"couldn'?t (?:sell|serve)", r"lost (?:sale|demand)", r"demand", r"nahi tha"):
        assert any(cue in p for p in rx), cue
    assert _old_english_intent("which products did we lose sales on because we couldn't serve them?", False) == "unavailable_demand"
    assert _old_english_intent("what demand did we miss this week?", False) == "unavailable_demand"
