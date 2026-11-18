"""Round 5, Ask Sunday: intent classification separated from business-data retrieval, and the learned routing layer.

Architecture (secondseat/sunday/intent.py, reasoning.ask):
  1. intent.classify(question, catalogue names) is PURE: no database, no analytics, no business tool, no LLM. It returns a
     verdict {intent, confidence, scope, reason, language, options, product, source}. Round 6 refined the scope from
     business | out_of_scope | ambiguous to business | general | personal | other_business | other_entity | ambiguous |
     unsupported (owner policy); the expectations below that said "out_of_scope" now name the specific scope.
  2. reasoning.ask calls a retrieval handler ONLY for a business-scope verdict. Out of scope -> an explicit "I can only answer
     from this business's records" with no figure; ambiguous -> a clarification. Neither calls a tool, memory or the LLM.
  3. Questions about cooking / health / the owner's own money / general-assistant tasks are out of scope even when they name a
     catalogue product ("Recipe for dal makhani?" is not a Toor dal question).
  4. With the local encoder available and a locally built artifact (round 6: `ask_intent.<encoder>.npz` in the git-ignored
     model store, built by scripts/build_kaira_models.py; no weights in git), a small learned layer votes with the rules
     (intent.combine); without them (SUNDAY_EMBED=off, artifact not built) the rules verdict is returned unchanged.

Development data: fixtures/ask_questions_dev12.json (236 questions written for this round, all six families: out-of-scope,
recipes naming products, personal money, antecedent-less references, recurring problems ...), dev10 (independent author,
informal; the model-selection validation set) and dev11 (independent author, formal). Floors are the final measured values.
"""
import ast
import json
from collections import Counter
from pathlib import Path

import pytest

from secondseat.sunday import encoder as E
from secondseat.sunday import intent as IC
from secondseat.sunday import lang as L
from secondseat.sunday import reasoning as RZ
from test_sunday_api import seeded  # noqa: F401

FX = Path(RZ.__file__).parent / "fixtures"
NOT_ROUTED = ("clarify", "unknown")
needs_model = pytest.mark.skipif(not IC.model_available(), reason="local encoder / weights not available (rules-only mode)")
rules_only = pytest.mark.skipif(IC.model_available(), reason="rules-only floors apply only when the learned layer is off")

# a small catalogue as data: classification needs nothing else
CAT = [{"id": 13, "name": "Toor dal", "unit": "kg", "aliases": ["arhar dal", "tuvar dal", "kandi pappu"]},
       {"id": 27, "name": "Eggs (tray of 6)", "unit": "tray", "aliases": ["eggs", "anda", "egg tray", "gudlu"]},
       {"id": 1, "name": "Potatoes", "unit": "kg", "aliases": ["aloo", "batata", "alugadda"]},
       {"id": 25, "name": "Paneer", "unit": "kg", "aliases": ["panir"]},
       {"id": 19, "name": "Sugar", "unit": "kg", "aliases": ["cheeni", "chini", "chakkera"]}]


def _ok(got: str, want: str) -> bool:
    return got == want or (want in NOT_ROUTED and got in NOT_ROUTED)


# ───────────── 1. classification is a pure step ─────────────

def test_intent_module_imports_no_database_or_business_tool():
    src = Path(IC.__file__).read_text(encoding="utf-8")
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ImportFrom):
            mods.add((node.module or "") + ":" + ",".join(a.name for a in node.names))
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    banned = ("sqlalchemy", "db", "analytics", "conversations", "memory_engine", "llm", "decisions", "insights", "psycopg")
    assert not [m for m in mods if any(b in m.split(":")[0].split(".") or m.split(":")[0] == b for b in banned)
                or m.startswith(":") and any(b in m for b in banned)], mods


@pytest.mark.parametrize("q,intent,scope", [
    ("How were sales this week?", "sales_change", "business"),
    ("Recipe for dal makhani?", "unknown", "general"),
    ("How much is that one?", "clarify", "ambiguous"),
])
def test_classify_runs_on_data_alone_and_returns_a_verdict(q, intent, scope):
    v = IC.classify(L.normalise(q), CAT)
    d = v.verdict()
    assert d["intent"] == intent and d["scope"] == scope, d
    assert set(d) >= {"intent", "confidence", "scope", "reason", "language", "options", "product", "source"}
    assert 0.0 <= d["confidence"] <= 1.0 and d["language"] in ("en", "hi", "te", "indic")
    if scope != "business":
        assert d["product"] is None and d["confidence"] == 0.0


# ───────────── 2. a product name never overrides an out-of-scope verdict ─────────────

@pytest.mark.parametrize("q", [
    "Recipe for dal makhani?", "dal makhani ki recipe batao", "dal makhani ela cheyali?", "दाल मखनी कैसे बनाते हैं?",
    "Is it healthy to eat eggs every day?", "How long should I boil potatoes?", "आलू उबालने में कितना समय लगता है?",
    "aloo paratha kaise banaye?", "What's the nutritional value of paneer?", "How many calories are in a banana?",
])
def test_cooking_and_health_questions_naming_a_product_are_out_of_scope(q):
    for v in (IC.rules_route(L.normalise(q), CAT), IC.classify(L.normalise(q), CAT)):
        assert v.intent == "unknown" and v.scope == "general" and v.product is None, (q, v.intent, v.reason, v.product)


@pytest.mark.parametrize("q", [
    "What's my personal income this year?", "What's my credit card bill?", "How much is my home loan EMI?",
    "mera credit card bill kitna hai?", "naa current bill entha vachindi?", "నా హోమ్ లోన్ EMI ఎంత?", "How much money is in my savings account?",
    "What's the stock market doing today?", "Write me a poem about the monsoon", "Translate thank you into French",
])
def test_personal_money_and_general_requests_are_out_of_scope(q):
    v = IC.rules_route(L.normalise(q), CAT)
    want = "general" if any(w in q for w in ("stock market", "poem", "Translate")) else "personal"
    assert v.intent == "unknown" and v.scope == want, (q, v.intent, v.scope, v.reason)



@pytest.mark.parametrize("q", ["How do I make more sales this week?", "How much sugar should I order?", "How are eggs selling?",
                               "Which customers ask for money off on sugar?"])
def test_business_questions_with_how_to_or_product_words_stay_in_scope(q):
    v = IC.rules_route(L.normalise(q), CAT)
    assert v.scope == "business", (q, v.intent, v.reason)


# ───────────── 3. out-of-scope / ambiguous answers call no business tool ─────────────

class _Spy:
    def __init__(self):
        self.calls: list[str] = []

    def wrap(self, name):
        def f(*a, **k):
            self.calls.append(name)
            raise AssertionError(f"business tool {name} called")
        return f


def _spy_tools(monkeypatch) -> _Spy:
    """Every retrieval path: the intent handlers, every analytics function, meeting outputs, memories, the LLM."""
    spy = _Spy()
    for k in list(RZ.HANDLERS):
        if k != "unknown":
            monkeypatch.setitem(RZ.HANDLERS, k, spy.wrap("handler:" + k))
    for name in dir(RZ.A):
        obj = getattr(RZ.A, name)
        if callable(obj) and not name.startswith("_") and name not in ("data_label", "ev", "qty", "rupees") \
                and getattr(obj, "__module__", "") == RZ.A.__name__:
            monkeypatch.setattr(RZ.A, name, spy.wrap("analytics." + name))
    from secondseat.sunday import conversations
    monkeypatch.setattr(conversations, "open_actions", spy.wrap("open_actions"))
    monkeypatch.setattr(conversations, "memory", spy.wrap("memory"))
    monkeypatch.setattr(RZ, "_memories", spy.wrap("memories"))
    monkeypatch.setattr(RZ, "_open_decisions", spy.wrap("open_decisions"))
    return spy


class _LLM:
    method = "llm:spy"

    def __init__(self):
        self.calls = 0

    def complete(self, system, user):
        self.calls += 1
        return "x"


@pytest.mark.parametrize("q,want", [
    ("Recipe for dal makhani?", "unknown"), ("Is it healthy to eat eggs every day?", "unknown"),
    ("What's my personal income this year?", "unknown"), ("mera credit card bill kitna hai?", "unknown"),
    ("Who won the cricket match last night?", "unknown"), ("How much did he pay?", "clarify"),
    ("उसने पैसे दिए क्या?", "clarify"), ("How much is that one?", "clarify"), ("adi entha bhai?", "clarify"),
])
def test_out_of_scope_and_ambiguous_questions_call_no_business_tool(monkeypatch, q, want):
    from test_sunday_reasoning import _direct
    spy = _spy_tools(monkeypatch)
    llm = _LLM()
    out = _direct("kirana", q, llm)
    assert spy.calls == [] and llm.calls == 0, spy.calls
    assert out["intent"] == want, (q, out["intent"])
    assert out["figures"] == [] and out["evidence"] == [] and out["memories"] == [] and out["subject"] is None
    assert "₹" not in out["answer"] and "Toor dal" not in out["answer"]
    if want == "unknown":
        assert "only answer questions about this business's own records" in out["answer"]
        assert out["clarification"] is None
    else:
        assert out["clarification"] is not None


def test_the_spy_does_see_a_business_question_call_its_tool(monkeypatch):
    """Positive control: the same spy fires for an in-scope question, so the test above can fail."""
    from test_sunday_reasoning import _direct
    spy = _spy_tools(monkeypatch)
    with pytest.raises(AssertionError, match="business tool"):
        _direct("kirana", "How were sales this week compared with last week?", None)
    assert spy.calls and spy.calls[0].startswith("handler:sales_change")


def _p(**kw):
    import numpy as np
    p = np.zeros(len(IC.MODEL_CLASSES), np.float32)
    for k, v in kw.items():
        p[IC.MODEL_CLASSES.index(k)] = v
    return p


def test_the_model_never_overrides_a_rules_business_intent():
    """Rules first: a rules business verdict stands whatever the model proposes (forced probabilities: both modes)."""
    r = IC.rules_route(L.normalise("How were sales this week?"), CAT)
    for p in (_p(none=1.0), _p(reorder=0.99, none=0.01)):
        v = IC.combine(r, p, 0.2, 0.05)
        assert v.intent == "sales_change" and v.source == "rules" and v.scope == "business"


def test_high_precision_rules_abstentions_stand_against_the_model():
    for q in ("Recipe for dal makhani?", "How much is that one?", "What's my credit card bill?"):
        r = IC.rules_route(L.normalise(q), CAT)
        v = IC.combine(r, _p(product_question=1.0), 0.2, 0.05)
        assert v.intent == r.intent in NOT_ROUTED and v.product is None


def test_the_model_resolves_only_an_open_rules_abstention():
    r = IC.rules_route(L.normalise("How did the weekend go?"), CAT)  # no cue at all: the rules say unknown
    if r.intent not in NOT_ROUTED:
        pytest.skip("the rules now route this question themselves")
    assert r.reason not in IC._RULES_FINAL
    v = IC.combine(r, _p(sales_change=0.8, none=0.2), 0.2, 0.05)
    assert v.intent == "sales_change" and v.source == "model" and v.confidence == 0.8
    # not confident enough over the rules' abstention (+0.2 for "none"): the abstention stands, no guess
    for p in (_p(sales_change=0.55, none=0.45), _p(none=0.9, sales_change=0.1)):
        assert IC.combine(r, p, 0.2, 0.05).intent in NOT_ROUTED


# ───────────── 4. rules-only mode (encoder unavailable) ─────────────

def test_rules_only_mode_returns_the_rules_verdict(monkeypatch):
    monkeypatch.setattr(IC, "model_proba", lambda n: None)
    for q in ("How were sales this week?", "Recipe for dal makhani?", "kal mandi se kya kya lana hai?"):
        n = L.normalise(q)
        a, b = IC.classify(n, CAT), IC.rules_route(n, CAT)
        assert (a.intent, a.reason, a.source) == (b.intent, b.reason, "rules")


def test_the_encoder_switched_off_means_no_model(monkeypatch):
    monkeypatch.setattr(E, "available", lambda: False)
    assert IC.model_available() is False and IC.model_proba(L.normalise("sales?")) is None


# ───────────── 5. the learned layer's files ─────────────

@needs_model
def test_weights_are_small_and_trained_on_development_data_only():
    # round 6: the weights are a locally built artifact (never in git); this checks the one in use
    assert IC.model_path().is_file() and IC.model_path().stat().st_size < 1_500_000
    m = IC._load_model()
    meta = m["meta"]
    assert m["ng_W"].shape == (IC.NGRAM_DIM, len(IC.MODEL_CLASSES)) and m["enc_W"].shape == (2 * E.dim(), len(IC.MODEL_CLASSES))
    assert tuple(meta["classes"]) == IC.MODEL_CLASSES
    for s in meta["train_sets"]:
        assert s.startswith("dev") or s == "blind3", s  # blind3 is development data since round 4; never blind4 / holdout
        assert (FX / f"ask_questions_{s}.json").is_file()
    assert 0 <= meta["rules_weight"] <= 1 and 0 <= meta["margin"] <= 0.5


def test_ngram_features_are_deterministic():
    import numpy as np
    n = L.normalise("kal ki bikri kitni thi?")
    a, b = IC.ngram_features(n), IC.ngram_features(n)
    assert a.shape == (IC.NGRAM_DIM,) and np.array_equal(a, b) and a.sum() > 0


# ───────────── 6. development / validation floors ─────────────

def _load(name):
    return json.loads((FX / f"ask_questions_{name}.json").read_text(encoding="utf-8"))


def test_dev12_is_representative():
    qs = _load("dev12")
    fam = Counter(q["family"] for q in qs)
    assert len(qs) >= 200 and all(fam[f] >= 30 for f in ("en", "hi-deva", "hi-rom", "te-tel", "te-rom", "mixed")), fam
    assert len({q["question"] for q in qs}) == len(qs)
    intents = Counter(q["intent"] for q in qs)
    assert all(intents[i] >= 10 for i in IC.BUSINESS_INTENTS) and intents["unknown"] >= 30 and intents["clarify"] >= 15, intents


def _score(name: str):
    from secondseat.db import get_engine, set_business
    right, tot, wrong = Counter(), Counter(), 0
    with get_engine().connect() as cx:
        for q in _load(name):
            set_business(cx, q["business"])
            got = RZ.route(cx, q["business"], L.normalise(q["question"])).intent
            cx.rollback()
            fam = "mix" if q["family"] == "mixed" else q["family"]
            tot[fam] += 1
            right[fam] += _ok(got, q["intent"])
            wrong += (not _ok(got, q["intent"])) and got not in NOT_ROUTED  # includes out-of-scope answered as business
        set_business(cx, None)
    return right, tot, wrong


# Final measured values (development numbers: the rules were fixed on these sets' failures and the weights trained on them;
# the out-of-sample model-selection figures, dev10 before it was inspected or trained on, are in
# docs/sunday/INTELLIGENCE_AND_REASONING.md). Rules-only = SUNDAY_EMBED=off; model = the committed weights.
RULES_FLOORS = {"dev12": ({"en": 87, "hi-deva": 38, "hi-rom": 51, "mix": 41, "te-rom": 50, "te-tel": 36}, 0),
                "dev11": ({"en": 40, "hi-deva": 40, "hi-rom": 40, "mix": 40, "te-rom": 39, "te-tel": 39}, 2),
                "dev10": ({"en": 39, "hi-deva": 39, "hi-rom": 38, "mix": 38, "te-rom": 39, "te-tel": 37}, 7)}
MODEL_FLOORS = {"dev12": ({"en": 87, "hi-deva": 38, "hi-rom": 51, "mix": 41, "te-rom": 51, "te-tel": 37}, 0),
                "dev11": ({"en": 40, "hi-deva": 40, "hi-rom": 40, "mix": 40, "te-rom": 39, "te-tel": 39}, 2),
                "dev10": ({"en": 40, "hi-deva": 40, "hi-rom": 38, "mix": 38, "te-rom": 39, "te-tel": 38}, 7)}


@rules_only
@pytest.mark.parametrize("name", sorted(RULES_FLOORS))
def test_rules_only_floors(name, capsys):
    right, tot, wrong = _score(name)
    with capsys.disabled():
        print(f"\nask {name} (rules only):", {f: f"{right[f]}/{tot[f]}" for f in tot}, "confidently-wrong:", wrong)
    floors, max_wrong = RULES_FLOORS[name]
    for f, fl in floors.items():
        assert right[f] >= fl, (name, f, right[f], tot[f])
    assert wrong <= max_wrong, (name, wrong)


@needs_model
@pytest.mark.parametrize("name", sorted(MODEL_FLOORS))
def test_model_floors(name, capsys):
    right, tot, wrong = _score(name)
    with capsys.disabled():
        print(f"\nask {name} (rules + model):", {f: f"{right[f]}/{tot[f]}" for f in tot}, "confidently-wrong:", wrong)
    floors, max_wrong = MODEL_FLOORS[name]
    for f, fl in floors.items():
        assert right[f] >= fl, (name, f, right[f], tot[f])
    assert wrong <= max_wrong, (name, wrong)
