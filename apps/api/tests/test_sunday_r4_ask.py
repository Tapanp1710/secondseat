"""Round 4, Ask Sunday routing: the failure classes found on blind set 3 (now development data) and on dev6.

Development data: fixtures/ask_questions_dev6.json (319 questions in six families, written for this workstream in three parts,
each scored before any change aimed at it):
  part a (199: each blind-3 failure class in new wording and other languages, varied English and code-mixed phrasing,
         personal / general-knowledge and ambiguous questions), written before any routing change: 143/199 on 30b8f7c;
  part b (67, "class": "check_b", mostly English / code-mixed), written after part a was fixed: 54/67 (30b8f7c: 50/67);
  part c (53, "class": "check_c", mostly English), written after part b was fixed: 34/53 (30b8f7c: 29/53).
Unseen plain-English phrasing generalises least (most misses were "unknown", i.e. safe). Whole set on 30b8f7c: 222/319, 23
confidently wrong; final: 319/319, 0. Floors below are the final measured values (a drop is a regression).

Failure classes (each test below failed on the 30b8f7c engine):
  * a reference with nothing to refer to ("woh wala kitne ka hai?", "daani sangathi enti?") was answered as a product question
    (a fuzzy skeleton match even made "daani" the product Coriander and "shop" the product Soap);
  * the owner's personal finances / general knowledge ("mera income tax kitna banega?", gold rate, GDP) were routed to sales,
    product or today's attention;
  * recurrence + a problem ("har hafte ... out of stock", "keep getting deferred", "baar baar taal diye") went to
    unavailable demand / reorder / past decisions;
  * a person + a deadline + a task ("Meera ko Friday tak kya karna tha?") went to today's attention or unknown;
  * "logon ko ... nahi mili", Devanagari "दुकान खोलने से पहले ... देख लेना चाहिए", Telugu oblique product names
    ("పాల ప్యాకెట్లు") were not understood.
"""
import json
from collections import Counter
from pathlib import Path

import pytest

from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from test_sunday_api import seeded  # noqa: F401
from test_sunday_ai_regression import ReadOnly, decision_state

pytestmark = [seeded]

DEV6 = json.loads((Path(RZ.__file__).parent / "fixtures" / "ask_questions_dev6.json").read_text(encoding="utf-8"))
NOT_ROUTED = ("clarify", "unknown")
FAMILIES = ("hi-deva", "hi-rom", "te-tel", "te-rom", "mixed", "en")
DEV6_FLOORS = {"en": 134, "hi-deva": 22, "hi-rom": 27, "mixed": 87, "te-rom": 27, "te-tel": 22}  # final measured (all correct)


def _route(q: str, business: str = "kirana"):
    from secondseat.db import get_engine, set_business
    with get_engine().connect() as cx:
        set_business(cx, business)
        r = RZ.route(cx, business, L.normalise(q))
        cx.rollback()
    return r


def _ok(got: str, want: str) -> bool:
    return got == want or (want in NOT_ROUTED and got in NOT_ROUTED)


# ───────────── dev6 ─────────────

def test_dev6_is_representative():
    fam = Counter(q["family"] for q in DEV6)
    assert len(DEV6) >= 120 and all(fam[f] >= 20 for f in FAMILIES), fam
    assert len({q["question"] for q in DEV6}) == len(DEV6)
    classes = Counter(q.get("class") for q in DEV6)
    for c in ("no_antecedent", "personal_general", "deferred_decisions", "recurring_stockout", "person_deadline",
              "people_did_not_get", "before_opening", "product_stock", "vague", "check_b", "check_c"):
        assert classes[c] >= 5, (c, classes)
    intents = Counter(q["intent"] for q in DEV6)
    assert set(intents) >= {"sales_change", "unavailable_demand", "reorder", "negotiators", "past_decisions", "recurring_problems",
                            "attention_today", "product_question", "meeting_question", "clarify"}, intents


def test_dev6_routes_at_or_above_its_floors(capsys):
    from secondseat.db import get_engine, set_business
    acc, tot, wrong = Counter(), Counter(), []
    with get_engine().connect() as cx:
        for q in DEV6:
            set_business(cx, q["business"])
            got = RZ.route(cx, q["business"], L.normalise(q["question"])).intent
            cx.rollback()
            tot[q["family"]] += 1
            acc[q["family"]] += _ok(got, q["intent"])
            if not _ok(got, q["intent"]) and got not in NOT_ROUTED:
                wrong.append((q["id"], got))
    with capsys.disabled():
        print("\nask dev6 routing:", {f: f"{acc[f]}/{tot[f]}" for f in tot}, "confidently-wrong:", len(wrong))
    for f, floor in DEV6_FLOORS.items():
        assert acc[f] >= floor, (f, acc[f], tot[f])
    assert not wrong, wrong


# ───────────── class 1: a reference with nothing to refer to ─────────────

@pytest.mark.parametrize("q", [
    "woh wala kitne ka hai?", "daani sangathi enti?",  # blind-3 failures
    "वो वाला कितने का है?", "दाम उसका क्या है?", "iska rate kya hai?", "How much is that one?", "that one ka price kya hai?",
    "What's the price of it?", "idi stock lo unda?", "ఆ వస్తువు ధర ఎంత?", "దాని ధర ఎంత?", "woh cheez kitne ki hai?",
])
def test_a_reference_without_antecedent_is_clarified_not_answered(q):
    r = _route(q)
    assert r.intent == "clarify" and r.product is None, (q, r.intent, r.reason, r.product)


def test_a_hindi_telugu_price_question_naming_nothing_is_clarified():
    for q in ("kitne ka hai bhai?", "ఎంత ధర?", "सब कुछ बताओ"):  # "सब" had matched the product Soap by skeleton
        r = _route(q)
        assert r.intent in NOT_ROUTED and r.product is None, (q, r.intent, r.product)


def test_fuzzy_product_match_ignores_english_words_and_telugu_pronouns():
    # "shop" had the skeleton of "soap", "daani" (of that) the skeleton of "dhania" (coriander)
    assert _route("shop terichey mundu nenu emi chudali?").product is None
    assert _route("daani sangathi enti?").product is None


def test_a_relative_clause_is_an_antecedent():
    assert _route("jo cheezein customers ne maangi aur nahi mili, unki list do").intent == "unavailable_demand"


def test_a_dummy_it_is_not_a_reference():
    assert _route("Is it a good week for sales?").intent == "sales_change"
    assert _route("How did it go today?").intent == "attention_today"


def test_ambiguous_reference_answer_asks_for_the_name_and_invents_nothing():
    before = decision_state()
    ro = ReadOnly("kirana")
    for q, fam in (("woh wala kitne ka hai?", "hi-rom"), ("How much is that one?", "en"), ("దాని ధర ఎంత?", "te-tel")):
        out = ro.ask(q, None)
        assert out["intent"] == "clarify" and out["figures"] == [] and out["evidence"] == [] and out["subject"] is None, out
        assert out["clarification"]["reason"] == "reference without antecedent", out
        assert out["language"]["reply_family"] == fam and "₹" not in out["answer"], out["answer"]
        assert out["answer"].startswith(RZ._NAME_IT[fam][:20]), out["answer"]
    assert decision_state() == before


# ───────────── class 2: personal finance / general knowledge ─────────────

@pytest.mark.parametrize("q", [
    "mera income tax kitna banega?",  # blind-3 failure (was sales_change)
    "How much income tax will I pay this year?", "naa income tax entha kattali?", "इस साल मुझे कितना टैक्स भरना होगा?",
    "What's the price of gold today?", "ivala bangaram rate entha?", "आज सोने का भाव क्या है?", "petrol ka rate kya hai aaj?",
    "India ka GDP kitna hai?", "mera personal loan EMI kitna hai?", "What's the capital of France?",
    "What's the best mutual fund to invest in?",
])
def test_personal_and_general_questions_never_route_to_a_business_intent(q):
    r = _route(q)
    assert r.intent in NOT_ROUTED, (q, r.intent, r.scores)


def test_personal_question_answer_has_no_business_figures():
    out = ReadOnly("kirana").ask("mera income tax kitna banega?", None)
    assert out["intent"] in NOT_ROUTED and out["figures"] == [] and out["evidence"] == [], out


def test_a_catalogue_product_whose_name_is_a_general_word_still_routes():
    r = _route("sona masoori ka rate kya hai?")  # "sona" (gold) is also the rice's name
    assert r.intent == "product_question" and r.product and r.product["name"].startswith("Rice"), r.intent


# ───────────── class 3: recurrence + a problem ─────────────

@pytest.mark.parametrize("q", [
    "kaun se faisle baar baar taal diye gaye?", "har hafte kaunsa item out of stock ho jata hai?",
    "Which decisions keep getting deferred?",  # blind-3 failures
    "Which decisions do we keep postponing?", "कौन से फ़ैसले बार-बार टाल दिए जाते हैं?", "ఏ నిర్ణయాలు పదే పదే వాయిదా పడుతున్నాయి?",
    "e nirnayalu malli malli vaayida padutunnayi?", "kaunse decisions baar baar postpone ho rahe hain?",
    "हर हफ्ते कौन सी चीज़ ख़त्म हो जाती है?", "prathi vaaram e saruku aipotundi?", "ప్రతి వారం ఏ సరుకు అయిపోతుంది?",
    "Which item runs out every week?", "every week kaunsa product out of stock ho jaata hai?",
    "Which products do we keep running out of?", "Which supplier is always late?", "koi masla hai kya jo har hafte hota hai",
])
def test_recurrence_with_a_problem_is_a_recurring_problem(q):
    r = _route(q)
    assert r.intent == "recurring_problems", (q, r.intent, r.n.text, r.scores)


@pytest.mark.parametrize("q,intent", [
    ("har hafte kitna becha?", "sales_change"),  # "every week" alone is not a problem
    ("Who keeps asking for discounts?", "negotiators"), ("Which decisions did I postpone?", "past_decisions"),
    ("pichhle hafte kya khatam ho gaya tha?", "unavailable_demand"),
])
def test_recurrence_alone_or_a_one_off_problem_is_not_recurring(q, intent):
    assert _route(q).intent == intent, (q, _route(q).scores)


def test_recurring_answer_is_computed_from_records():
    out = ReadOnly("kirana").ask("har hafte kaunsa item out of stock ho jata hai?", None)
    assert out["intent"] == "recurring_problems" and out["clarification"] is None, out


# ───────────── class 4: person + deadline + task ─────────────

@pytest.mark.parametrize("q", [
    "Meera ko Friday tak kya karna tha?",  # blind-3 failure (was attention_today)
    "What was Meera supposed to do by Friday?", "मीरा को शुक्रवार तक क्या भेजना था?", "మీరా శుక్రవారం లోపు ఏమి పంపాలి?",
    "Kabir Friday lopala emi pampali?", "Rohit ne Monday tak kya submit karna tha?", "What was Kabir asked to send by Wednesday?",
    "Who is supposed to call the supplier by Monday?", "Priya ko kis date tak lookbook bhejna hai?",
])
def test_a_person_with_a_deadline_and_a_task_is_a_meeting_question(q):
    r = _route(q, "wovenwhale")
    assert r.intent == "meeting_question", (q, r.intent, r.n.text, r.n.names, r.scores)


@pytest.mark.parametrize("q,intent", [
    ("Friday tak kitna doodh mangwana hai?", "reorder"),  # a deadline without a person is not a meeting action
    ("aaj sabse pehle kya karna chahiye?", "attention_today"), ("Rahul ne kitna discount maanga?", "negotiators"),
])
def test_a_deadline_or_a_name_alone_does_not_make_a_meeting_question(q, intent):
    assert _route(q).intent == intent, (q, _route(q).scores)


def test_person_names_are_detected_but_never_make_a_question_hindi():
    assert L.normalise("What was Meera supposed to do by Friday?").names == ["meera"]
    assert L.normalise("Rohit ne Monday tak kya submit karna tha?").names == ["rohit"]
    assert L.normalise("मीरा को शुक्रवार तक क्या भेजना था?").names == ["मीरा"]
    assert L.normalise("What was Meera supposed to do by Friday?").lang.english
    assert L.normalise("aaj kitna becha?").names == []


def test_meeting_answer_for_a_named_person_invents_no_owner_or_deadline():
    out = ReadOnly("wovenwhale").ask("Meera ko Friday tak kya karna tha?", None)
    assert out["intent"] == "meeting_question", out
    assert "meera" not in out["answer"].lower() or out["evidence"], out["answer"]  # a name only ever comes from a record


# ───────────── class 5: vocabulary (unavailable demand, before opening, Telugu oblique product names) ─────────────

@pytest.mark.parametrize("q,intent,product", [
    ("kal logon ko kaun si cheezein nahi mili?", "unavailable_demand", None),  # blind-3 failure (was clarify)
    ("कल ग्राहकों को कौन सा सामान नहीं मिला?", "unavailable_demand", None),
    ("What did people ask for yesterday that we couldn't give them?", "unavailable_demand", None),
    ("ఈ వారం ఏ సామాను అడిగితే లేదని చెప్పాం?", "unavailable_demand", None),
    ("दुकान खोलने से पहले मुझे क्या देख लेना चाहिए?", "attention_today", None),  # blind-3 failure (was unknown)
    ("dukaan kholne se pehle kya check karun?", "attention_today", None), ("shop terichey mundu nenu emi chudali?", "attention_today", None),
    ("What should I check before opening the shop?", "attention_today", None), ("subah subah pehle kya dekh loon?", "attention_today", None),
    ("పాల ప్యాకెట్లు ఎన్ని మిగిలాయి?", "product_question", "Milk (500 ml)"),  # blind-3 failure (was unknown)
    ("paala packets enni migilayi?", "product_question", "Milk (500 ml)"),
    ("గుడ్ల ట్రేలు ఎన్ని మిగిలాయి?", "product_question", "Eggs (tray of 6)"),
    ("ullipayalu enni kilolu unnayi?", "product_question", "Onions"),
    ("आटे का भाव क्या चल रहा है?", "product_question", "Wheat flour (atta)"),  # oblique आटे; not the function word आते
    ("kal maine kitne discount pass kiye the?", "past_decisions", None), ("koi masla hai kya jo har hafte hota hai", "recurring_problems", None),
])
def test_vocabulary_gaps_are_closed(q, intent, product):
    r = _route(q)
    assert r.intent == intent, (q, r.intent, r.n.text, r.scores)
    if product:
        assert r.product and r.product["name"] == product, r.product


def test_telugu_oblique_product_answer_reads_the_catalogue():
    out = ReadOnly("kirana").ask("పాల ప్యాకెట్లు ఎన్ని మిగిలాయి?", None)
    assert out["intent"] == "product_question" and out["subject"]["name"] == "Milk (500 ml)", out
    assert any(f["label"] == "stock" for f in out["figures"]), out["figures"]


# ───────────── English: plain phrasings that had no cue ─────────────

@pytest.mark.parametrize("q,intent", [
    ("Are we making more money than last month?", "sales_change"), ("What were the total takings today?", "sales_change"),
    ("How's business been this week?", "sales_change"), ("Did customers come in for something we'd sold out of?", "unavailable_demand"),
    ("What do I need to buy from the wholesaler this week?", "reorder"), ("Which products are below their minimum level?", "reorder"),
    ("Who argued over the price this week?", "negotiators"), ("Show me the deals I turned down.", "past_decisions"),
    ("Where should I start this morning?", "attention_today"), ("Tell me about stock and sales", "clarify"),
    ("Are sales always low on Mondays?", "sales_change"),  # "low on" is not "low on stock"
])
def test_plain_english_phrasings_route(q, intent):
    r = _route(q)
    assert r.intent == intent, (q, r.intent, r.scores)
