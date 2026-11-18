"""Round 6, Ask Kaira: scope classification before any data access, assistant address, and the business-intent fixes.

Owner policy (round 6): classify intent AND scope (business / general / personal / other_business / other_entity /
ambiguous / unsupported) before any data access; non-business scopes never touch business data; answers traceable to
retrieved data; unsupported requests ("change the price of sugar") are refused, never executed.

  * intent.scope_of / intent.prescope decide a non-business scope from the words alone, with a reason; reasoning.route runs
    prescope BEFORE it reads even the catalogue names, so those questions read no business table at all (proved below with a
    SQL recorder and tool spies through the HTTP route);
  * a catalogue product name never overrides the scope ("dal makhani recipe", "DMart mein cheeni kitne ki hai");
  * "Kaira, ...", "Kaira ji ...", "ఓ Kaira ..." route exactly as without the name (lang.strip_address);
  * the answer says why ("I only have records for <business>; I can't see another shop's ...").

Development data: fixtures/ask_questions_r6_dev12.json and ask_questions_r6_dev13.json (the round-6 dev12 / dev13 questions,
copied unedited from the independent authors' scratchpad sets; dev13 was held out until the candidate at commit 240c306 was
frozen and scored once: 253/300 rules-only, 257/300 model). The questions in the parametrized tests below were written for
these tests (some reworded from dev failures), not copied from any sealed evaluation set.

"""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from secondseat.sunday import intent as IC
from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from test_sunday_api import ANANYA, RAVI, login, seeded  # noqa: F401

FX = Path(RZ.__file__).parent / "fixtures"
NOT_ROUTED = ("clarify", "unknown")
needs_model = pytest.mark.skipif(not IC.model_available(), reason="local encoder / weights not available (rules-only mode)")
rules_only = pytest.mark.skipif(IC.model_available(), reason="rules-only floors apply only when the learned layer is off")

KIR = [{"id": 2, "name": "Onions", "unit": "kg", "aliases": ["onion", "onions", "pyaaz", "ullipaya", "ఉల్లిపాయ"]},
       {"id": 3, "name": "Tomatoes", "unit": "kg", "aliases": ["tomato", "tomatoes", "tamatar", "టమాటా"]},
       {"id": 13, "name": "Toor dal", "unit": "kg", "aliases": ["arhar dal", "tuvar dal", "kandi pappu"]},
       {"id": 19, "name": "Sugar", "unit": "kg", "aliases": ["sugar", "cheeni", "chini", "चीनी", "chakkera"]},
       {"id": 23, "name": "Milk (500 ml)", "unit": "pack", "aliases": ["milk", "doodh", "paalu", "పాలు"]},
       {"id": 24, "name": "Curd (400 g)", "unit": "pack", "aliases": ["curd", "dahi", "perugu", "పెరుగు"]},
       {"id": 40, "name": "Tea", "unit": "pack", "aliases": ["chai", "tea"]}]
WW = [{"id": 31, "name": "Linen kurta (autumn)", "unit": "piece", "aliases": ["linen kurta", "kurta"]},
      {"id": 33, "name": "Silk-blend saree", "unit": "piece", "aliases": ["saree", "silk saree"]},
      {"id": 34, "name": "Mulmul dupatta", "unit": "piece", "aliases": ["dupatta"]},
      {"id": 37, "name": "Nehru jacket", "unit": "piece", "aliases": ["nehru jacket", "jacket"]},
      {"id": 38, "name": "Wool-blend stole", "unit": "piece", "aliases": ["stole"]},
      {"id": 39, "name": "Canvas tote", "unit": "piece", "aliases": ["tote", "bag"]}]


def _v(q, biz="kirana"):
    return IC.classify(L.normalise(q), KIR if biz == "kirana" else WW, biz)


# ───────────── 1. scope first, with a reason ─────────────

SCOPED = [
    ("general", "what's a good recipe for sooji halwa"), ("general", "ee roju varsham padutunda"),
    ("general", "who is winning the test match"), ("general", "chai banane ka sahi tarika kya hai"),
    ("general", "biryani lo basmati entha veyyali"), ("general", "what's the best way to store onions so they don't rot"),
    ("personal", "my son's tuition fee is due, how much is it"), ("personal", "naa health insurance premium entha"),
    ("personal", "mujhe apni beti ki shaadi ke liye kitna bachana chahiye"), ("personal", "should I take a personal loan"),
    ("other_business", "how much is sugar at Reliance Fresh today"), ("other_business", "saamne wali dukaan mein aaj bheed thi kya"),
    ("other_business", "pakkana shop vaallu sugar entha ki ammutunnaru"), ("other_business", "what price is the kirana opposite selling toor dal at"),
    ("other_business", "बगल वाली दुकान की आज की बिक्री कितनी है?"),
    ("other_entity", "what did the RBI say about interest rates"), ("other_entity", "sarkar ne ration card pe kya naya rule banaya"),
    ("other_entity", "collector office lo emi announce chesaru"), ("other_entity", "మంత్రి గారు పన్ను గురించి ఏం చెప్పారు?"),
    ("unsupported", "please send a reminder to Ramesh about his dues"), ("unsupported", "set the price of rice to 60"),
    ("unsupported", "sugar ka rate 45 kar do"), ("unsupported", "Suresh ko message bhej do ki kal aana"),
    ("unsupported", "బియ్యం ధర 60 కి మార్చండి"), ("unsupported", "customers ki discount offer SMS pampandi"),
    ("unsupported", "cancel the pending deal"), ("unsupported", "Sabko SMS kar do ki kal dukaan band hai"),
    ("unsupported", "Aloo ka rate 35 kar do system mein"), ("unsupported", "Ravi ki salary 5000 badha do"),
    ("other_business", "Sharma general store mein aata kis bhav hai?"), ("other_business", "పక్కనున్న సూపర్ మార్కెట్ ఎంత అమ్మింది?"),
    ("other_entity", "mandir committee ne mele ka kya tay kiya?"), ("other_entity", "Bijli board ne naye rate kya decide kiye?"),
    ("ambiguous", "what did she pay for it"), ("ambiguous", "wo kitne ka diya tha"), ("ambiguous", "did they say yes"),
    ("ambiguous", "daani dhara entha"), ("ambiguous", "उसने हाँ बोला क्या?"), ("ambiguous", "aa okkati entha?"),
]


@pytest.mark.parametrize("scope,q", SCOPED)
def test_scope_is_classified_with_a_reason(scope, q):
    for v in (IC.rules_route(L.normalise(q), KIR, "kirana"), _v(q)):
        d = v.verdict()
        assert d["scope"] == scope and d["intent"] in NOT_ROUTED, (q, d)
        assert d["scope_reason"] and d["product"] is None, d
    assert scope in IC.SCOPES


@pytest.mark.parametrize("scope,q", [s for s in SCOPED if s[0] not in ("ambiguous",)])
def test_non_business_scope_is_decided_from_the_words_alone(scope, q):
    """prescope needs no catalogue: reasoning.route returns before it reads one (the how-to-with-a-product rule aside)."""
    pre = IC.prescope(L.normalise(q))
    if pre is None:
        assert scope == "general" or scope == "personal", q  # weak rules that need the cue scores / catalogue
        return
    assert pre.scope == scope and pre.intent == "unknown" and pre.reason in IC._RULES_FINAL


@pytest.mark.parametrize("q,intent", [
    ("my wife is asking how much we sold this week", "sales_change"),
    ("before I go to my daughter's school, what needs attention today", "attention_today"),
    ("did the rain hit our sales this week", "sales_change"),
    ("did anyone ask for something the shop next door has but we don't", "unavailable_demand"),
    ("how much money did the shop make yesterday", "sales_change"),
    ("which customers keep asking for discounts", "negotiators"),
    ("Remind me which discounts I signed off on this week.", "past_decisions"),
    ("log kya maang ke gaye jo nahi tha", "unavailable_demand"),
    ("reject kiye hue deals dikhao pichle hafte ke", "past_decisions"),
    ("What did people want that we couldn't give them?", "unavailable_demand"),
])
def test_business_questions_with_misleading_words_stay_business(q, intent):
    v = _v(q)
    assert v.intent == intent and v.scope == "business", (q, v.intent, v.scope, v.reason)


@pytest.mark.parametrize("q", ["dal makhani recipe cheppu", "DMart mein cheeni kitne ki hai", "chai banane ka sahi tarika kya hai",
                               "चीनी का दाम पचास कर दो", "how much is milk at Blinkit"])
def test_a_matching_product_name_never_overrides_scope(q):
    v = _v(q)
    assert v.scope != "business" and v.product is None, (q, v.intent, v.scope)


def test_the_model_never_overturns_a_scope_verdict(monkeypatch):
    import numpy as np
    p = np.zeros(len(IC.MODEL_CLASSES), np.float32)
    p[IC.MODEL_CLASSES.index("sales_change")] = 1.0
    monkeypatch.setattr(IC, "model_proba", lambda n: p)
    monkeypatch.setattr(IC, "_load_model", lambda: {"meta": {"rules_weight": 0.2, "margin": 0.05}})
    for q in ("how much did the shop next door sell today", "what did the GST council decide yesterday",
              "send a whatsapp to all customers", "how much income tax do I pay"):
        v = _v(q)
        assert v.intent == "unknown" and v.scope in ("other_business", "other_entity", "unsupported", "personal"), (q, v.intent)


# ───────────── 2. a question addressed to Kaira routes as if the name were absent ─────────────

@pytest.mark.parametrize("q,bare", [
    ("Kaira, how were sales this week?", "how were sales this week?"),
    ("Kaira ji, kal kitni bikri hui?", "kal kitni bikri hui?"),
    ("ఓ Kaira, ఈ వారం అమ్మకాలు ఎలా ఉన్నాయి?", "ఈ వారం అమ్మకాలు ఎలా ఉన్నాయి?"),
    ("hey Kaira what should I reorder", "what should I reorder"),
    ("sales kaisi rahi is hafte, Kaira?", "sales kaisi rahi is hafte?"),
    ("कायरा जी, आज की बिक्री कितनी हुई?", "आज की बिक्री कितनी हुई?"),
    ("Kaira, what is the weather today?", "what is the weather today?"),
    ("Kaira, who is supposed to send the fabric samples?", "who is supposed to send the fabric samples?"),
])
def test_assistant_address_is_ignored(q, bare):
    assert L.strip_address(q) == bare
    for biz in ("kirana", "wovenwhale"):
        a, b = _v(q, biz), _v(bare, biz)
        assert (a.intent, a.scope) == (b.intent, b.scope), (q, a.intent, b.intent)
    assert "kaira" not in [x.lower() for x in L.normalise(q).names]


# ───────────── 3. through the HTTP route: no business data for non-business scopes; nothing ever executed ─────────────

RECORD_TABLES = ("sd.products", "sd.orders", "sd.order_items", "sd.decisions", "sd.meeting_outputs", "sd.conversations",
                 "sd.utterances", "sd.memories", "sd.business_memories", "sd.stock_ledger", "sd.inventory", "sd.negotiations",
                 "sd.price_events", "sd.reports", "sd.customers")


class _SQL:
    def __init__(self):
        self.stmts: list[str] = []

    def __call__(self, conn, cursor, statement, parameters, context, executemany):
        self.stmts.append(" ".join(statement.split()).lower())

    def record_reads(self):
        return [s for s in self.stmts if any(re.search(rf"\b{re.escape(t)}\b", s) for t in RECORD_TABLES)]


@pytest.fixture
def sql_spy():
    from sqlalchemy import event
    from secondseat.db import get_engine
    spy = _SQL()
    event.listen(get_engine(), "before_cursor_execute", spy)
    yield spy
    event.remove(get_engine(), "before_cursor_execute", spy)


def _state():
    import psycopg
    from test_sunday_api import OWNER_URL
    with psycopg.connect(OWNER_URL) as o:
        return (o.execute("select id, status, version from sd.decisions order by id").fetchall(),
                o.execute("select id, price_paise, stock_milli from sd.products order by id").fetchall(),
                o.execute("select count(*) from sd.orders").fetchone()[0])


NON_BUSINESS_HTTP = [
    ("kirana", "how much did the shop next door sell today", "other_business", "can't see another shop"),
    ("kirana", "DMart mein cheeni kitne ki hai", "other_business", "can't see another shop"),
    ("kirana", "what did the GST council decide yesterday", "other_entity", "other people or organisations"),
    ("kirana", "how much income tax do I pay on 8 lakh income", "personal", "personal life or money"),
    ("kirana", "dal makhani recipe batao", "general", "no general-knowledge source"),
    ("kirana", "Kaira, will it rain tomorrow?", "general", "no general-knowledge source"),
    ("kirana", "change the price of sugar to 50", "unsupported", "Nothing was changed"),
    ("kirana", "चीनी का दाम पचास कर दो", "unsupported", "Nothing was changed"),
    ("kirana", "send a whatsapp to all my udhaar customers", "unsupported", "Nothing was changed"),
    ("wovenwhale", "రైలు టికెట్ బుక్ చేయి", "unsupported", "Nothing was changed"),
    ("wovenwhale", "what's Fabindia charging for linen kurtas these days", "other_business", "can't see another shop"),
    ("wovenwhale", "చేనేత సంఘం మీటింగ్ లో ఏం తీర్మానించారు?", "other_entity", "other people or organisations"),
]


@seeded
@pytest.mark.parametrize("biz,q,scope,why", NON_BUSINESS_HTTP)
def test_non_business_scopes_touch_no_business_data_through_the_http_route(app, monkeypatch, sql_spy, biz, q, scope, why):
    from test_sunday_r5_ask import _spy_tools
    tools = _spy_tools(monkeypatch)
    cat = []
    monkeypatch.setattr(RZ, "catalogue", lambda *a, **k: cat.append(1) or [])
    c = login(app, RAVI if biz == "kirana" else ANANYA)
    before = _state()
    sql_spy.stmts.clear()
    r = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    out = r.json()
    assert tools.calls == [] and cat == [], (tools.calls, cat)  # no handler, analytics, memory, catalogue read
    assert sql_spy.record_reads() == [], sql_spy.record_reads()  # not one statement on a business record table
    assert out["scope"] == scope and out["intent"] == "unknown" and out["scope_reason"], out
    assert why in out["answer"] and "only answer questions about this business's own records" in out["answer"]
    assert out["figures"] == [] and out["evidence"] == [] and out["memories"] == [] and out["subject"] is None
    assert "₹" not in out["answer"]
    if scope in ("other_business", "other_entity"):
        assert "I only have records for" in out["answer"]
    assert _state() == before  # an unsupported request is refused, never executed


@seeded
@pytest.mark.parametrize("biz,q", [("kirana", "उसने हाँ बोला क्या?"), ("wovenwhale", "did he agree or not")])
def test_ambiguous_reads_only_catalogue_names_through_the_http_route(app, monkeypatch, sql_spy, biz, q):
    from test_sunday_r5_ask import _spy_tools
    tools = _spy_tools(monkeypatch)
    c = login(app, RAVI if biz == "kirana" else ANANYA)
    sql_spy.stmts.clear()
    out = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q}).json()
    assert tools.calls == [] and out["scope"] == "ambiguous" and out["intent"] == "clarify", (tools.calls, out)
    reads = sql_spy.record_reads()
    assert all(s.startswith("select id, name, unit, aliases from sd.products") for s in reads), reads  # catalogue names only
    assert out["figures"] == [] and out["evidence"] == []


@seeded
def test_the_sql_spy_sees_a_business_question_read_records(app, sql_spy):
    """Positive control: the same recorder sees record tables for a business question, so the tests above can fail."""
    c = login(app, RAVI)
    sql_spy.stmts.clear()
    out = c.post("/api/sunday/b/kirana/ask", json={"question": "Kaira, how were sales this week?"}).json()
    assert out["scope"] == "business" and out["intent"] == "sales_change"
    assert sql_spy.record_reads()


@seeded
@pytest.mark.parametrize("biz,q", [
    ("kirana", "how were sales this week?"), ("kirana", "what should I reorder?"), ("kirana", "who bargains the most?"),
    ("kirana", "what is the price of sugar?"), ("kirana", "what needs my attention today?"),
    ("kirana", "which products did customers ask for that were not available?"),
    ("wovenwhale", "What did we decide in the previous meeting?"),
])
def test_business_answers_cite_the_records_they_used(app, biz, q):
    c = login(app, RAVI if biz == "kirana" else ANANYA)
    out = c.post(f"/api/sunday/b/{biz}/ask", json={"question": q}).json()
    assert out["scope"] == "business" and out["intent"] in IC.BUSINESS_INTENTS, out
    if out["figures"]:
        assert out["evidence"], (q, out["answer"])  # every answered figure comes with the records it came from
    assert "general knowledge" not in out["answer"].lower()


# ───────────── 4. business intents: the general causes fixed on dev12 (each failed before the fix) ─────────────

@pytest.mark.parametrize("q,biz,intent", [
    # getting more of a named product is a reorder question, not a price / stock lookup
    ("how much sugar should I get, festival rush is coming", "kirana", "reorder"),
    ("do I need onions for tomorrow", "kirana", "reorder"),
    ("ullipayalu repu entha kavali", "kirana", "reorder"),
    ("పెరుగు రేపు ఎన్ని ప్యాకెట్లు కావాలి?", "kirana", "reorder"),
    ("दुपट्टे कितने और मँगाने चाहिए?", "wovenwhale", "reorder"),
    ("tote bag kitne aur chahiye", "wovenwhale", "reorder"),
    ("ऊनी स्टोल कितने ऑर्डर करें?", "wovenwhale", "reorder"),
    ("రేపు ఏమి ఆర్డర్ పెట్టాలి", "kirana", "reorder"),
    # the same problem again and again
    ("is the milk running out every evening or is it just me", "kirana", "recurring_problems"),
    ("har shaam tamatar khatam ho jaata hai kya?", "kirana", "recurring_problems"),
    ("prati saayantram paalu aipotunnaya", "kirana", "recurring_problems"),
    ("ప్రతి వారం టమాటాలు పాడైపోతున్నాయా?", "kirana", "recurring_problems"),
    ("లూమ్ రిపేర్లు ఎన్ని సార్లు వచ్చాయి?", "wovenwhale", "recurring_problems"),
    ("QC mein baar baar kya reject ho raha hai", "wovenwhale", "recurring_problems"),
    ("kaunsi cheez baar baar maangi ja rahi hai jo stock mein nahi", "kirana", "unavailable_demand"),
    # what is waiting today
    ("आज के पेंडिंग फैसले कितने हैं?", "kirana", "attention_today"),
    ("ivvala pending decisions enni", "kirana", "attention_today"),
    ("kaunse kaam aaj overdue ho gaye", "wovenwhale", "attention_today"),
    # who decided: "we" is a past decision, a meeting / "they" is a meeting question
    ("what did we decide on saree pricing", "wovenwhale", "past_decisions"),
    ("Bhaskar training eppudu, entha sepu ani decide chesaru", "wovenwhale", "meeting_question"),
    ("ట్రైనీలకు స్టైపెండ్ ఎంత అని నిర్ణయించారు?", "wovenwhale", "meeting_question"),
    ("What did we decide in the previous meeting?", "wovenwhale", "meeting_question"),
    # team tasks and plans
    ("did we finalise the Mysore mela stall or not", "wovenwhale", "meeting_question"),
    ("Kanchi yarn trial em ayyindi", "wovenwhale", "meeting_question"),
    ("వీవర్స్ పేమెంట్ కోసం క్యాష్ ఎవరు తేవాలి?", "wovenwhale", "meeting_question"),
    ("పేపర్ బ్యాగ్ సప్లయర్ గురించి పద్మ ఎప్పటిలోగా అడగాలి?", "wovenwhale", "meeting_question"),
    ("frame loom gurinchi Venkat evarini adugutanu annadu", "wovenwhale", "meeting_question"),
    # a product's sales over a named period; a negotiation word; a Devanagari spelling of a catalogue name
    ("October lo kurta ammakalu entha", "wovenwhale", "sales_change"),
    ("ekkuva bera aade customers evaru", "kirana", "negotiators"),
    ("नेहरू जैकेट कितनी बची हैं?", "wovenwhale", "product_question"),
    # after the dev13 first-sight score (general causes; questions reworded for these tests)
    ("What's overdue right now?", "wovenwhale", "attention_today"),
    ("Kuch kaam deadline cross kar chuka hai kya?", "wovenwhale", "attention_today"),
    ("గడువు దాటిన పని ఏదైనా ఉందా?", "wovenwhale", "attention_today"),
    ("Which tasks are overdue?", "wovenwhale", "meeting_question"),  # a list of tasks stays a meeting question
    ("Pending approvals kitne hain abhi?", "kirana", "attention_today"),
    ("ఈ రోజు నా ఆమోదం కోసం ఆగిన బేరాలు ఏవి?", "kirana", "attention_today"),
    ("kaunse saude abhi approve hone baaki hain?", "kirana", "past_decisions"),  # still pending: a past decision
    ("log kya maangte hain jo hum rakhte hi nahi?", "kirana", "unavailable_demand"),
    ("అడిగిన కానీ మనం అమ్మని వస్తువు ఏది?", "kirana", "unavailable_demand"),
    ("courier ki deri kitni baar hui?", "wovenwhale", "recurring_problems"),
    ("ప్రతిసారి బ్రెడ్ ఎందుకు మిగిలిపోతుంది?", "kirana", "recurring_problems"),
    ("Tomatoes prathi vaaram enduku paadavutunnai?", "kirana", "recurring_problems"),
    ("ఏ కస్టమర్లకు ఎక్కువ తగ్గించాము?", "kirana", "negotiators"),
    ("Which products need restocking this week?", "kirana", "reorder"),
    ("कौन से कुर्ते दोबारा बनवाने पड़ेंगे?", "wovenwhale", "reorder"),
    ("is sugar 44 a kg still or did it change?", "kirana", "product_question"),
    ("Did we finally say yes or no to the jacket line?", "wovenwhale", "past_decisions"),
    ("Pop-up lo sales entha, online tho compare chey", "wovenwhale", "sales_change"),  # a read request, not an action
    ("Pooja ko boutique reminder kab tak bhejna tha?", "wovenwhale", "meeting_question"),  # past obligation, not a command
    ("दोबारा ऑर्डर किसका करना है?", "wovenwhale", "reorder"),  # "kiska" = of which product, not "who"
    ("send a whatsapp to all my udhaar customers", "kirana", "unknown"),  # an English command with a Hindi word

])
def test_business_intent_fixes(q, biz, intent):
    for v in (IC.rules_route(L.normalise(q), KIR if biz == "kirana" else WW, biz), _v(q, biz)):
        assert v.intent == intent, (q, v.intent, v.scores, v.reason)


def test_order_and_ask_for_spellings_are_told_apart():
    assert "order more" in L.normalise("दुपट्टे कितने और मँगाने चाहिए?").text
    assert "asked for" in L.normalise("log kya maangne aaye").text
    assert "negotiate" in L.normalise("ekkuva bera aade customers evaru").text


# ───────────── 5. development floors (round-6 dev12; development numbers, tuned on this set) ─────────────

def test_r6_dev13_rules_only_floors(capsys):
    """dev13: first-sight score on the frozen candidate (commit 240c306) was 253/300 rules-only and 257/300 model; it has
    been used for development since. These floors are the final development numbers."""
    if IC.model_available():
        _check("model", capsys, "r6_dev13")
    else:
        _check("rules", capsys, "r6_dev13")


def _score(name: str):
    from secondseat.db import get_engine, set_business
    right, tot, scope_ok, wrong = Counter(), Counter(), 0, 0
    qs = json.loads((FX / f"ask_questions_{name}.json").read_text(encoding="utf-8"))
    with get_engine().connect() as cx:
        for q in qs:
            set_business(cx, q["business"])
            v = RZ.route(cx, q["business"], L.normalise(q["question"]))
            cx.rollback()
            ok = v.intent == q["intent"] or (q["intent"] == "clarify" and v.intent in NOT_ROUTED)
            right[q["scope"]] += ok
            tot[q["scope"]] += 1
            scope_ok += v.scope == q["scope"]
            wrong += (not ok) and v.intent not in NOT_ROUTED
        set_business(cx, None)
    return right, tot, scope_ok, wrong, len(qs)


# per scope: correct (intent; a non-business gold "clarify" is correct when not routed); exact scope; confidently wrong
R6_FLOORS = {"rules": ({"business": 222, "general": 14, "personal": 13, "other_business": 12, "other_entity": 12,
                        "ambiguous": 12, "unsupported": 12}, 294, 3),
             "model": ({"business": 222, "general": 14, "personal": 13, "other_business": 12, "other_entity": 12,
                        "ambiguous": 12, "unsupported": 12}, 294, 3)}


R13_FLOORS = {m: ({"business": 223, "general": 12, "personal": 12, "other_business": 12, "other_entity": 12, "ambiguous": 12,
                   "unsupported": 12}, 295, 4) for m in ("rules", "model")}


def _check(mode, capsys, name="r6_dev12"):
    right, tot, scope_ok, wrong, n = _score(name)
    with capsys.disabled():
        print(f"\nask {name} ({mode}):", {s: f"{right[s]}/{tot[s]}" for s in sorted(tot)},
              f"all {sum(right.values())}/{n}, exact scope {scope_ok}/{n}, confidently wrong {wrong}")
    floors, scope_floor, max_wrong = (R6_FLOORS if name == "r6_dev12" else R13_FLOORS)[mode]

    for s, fl in floors.items():
        assert right[s] >= fl, (s, right[s], tot[s])
    assert scope_ok >= scope_floor and wrong <= max_wrong, (scope_ok, wrong)


@rules_only
def test_r6_dev12_rules_only_floors(capsys):
    _check("rules", capsys)


@needs_model
def test_r6_dev12_model_floors(capsys):
    _check("model", capsys)
