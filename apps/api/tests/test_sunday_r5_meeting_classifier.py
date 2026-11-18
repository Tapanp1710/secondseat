"""Round 5: the learned dialogue-act proposer for meetings (secondseat/sunday/meeting_classifier.py) and the deterministic
validators in meeting_extract that decide what its proposals may become; plus the meeting-extraction performance budgets.

Three groups:
- validator tests with a FAKE classifier (fixed probabilities, monkeypatched): they run in both modes and pin the rules
  "the classifier proposes, deterministic code validates" (questions, conditions, reported speech, unknown speakers and
  same-speaker agreements never become decisions; owners and deadlines only from the explicit rules);
- model-mode tests with the locally built artifact (round 6: no weights in git; scripts/build_kaira_models.py), switched
  on per test (model mode is opt-in: SUNDAY_MEETING_ACTS=on; skipped when the encoder or the artifact is unavailable, e.g.
  SUNDAY_EMBED=off or not built);
- rules-only tests (the classifier switched off) that hold in either mode.
dev10 (fixtures/wovenwhale_meetings_dev10.json) was the model-selection validation set; its floors are the measured values
(development data, synthetic; not a held-out estimate)."""
from __future__ import annotations

import datetime as dt
import json
import random
import statistics
import time
from pathlib import Path

import numpy as np
import pytest

from secondseat.sunday import encoder
from secondseat.sunday import meeting_classifier as MC
from secondseat.sunday import meeting_extract as MX

TODAY = dt.date(2026, 11, 16)  # a Monday
FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
MODEL = MC.ready()
needs_model = pytest.mark.skipif(not MODEL, reason="sentence encoder or classifier weights unavailable (rules-only mode)")


@pytest.fixture
def acts_on(monkeypatch):
    """Model mode is opt-in (SUNDAY_MEETING_ACTS=on): these tests switch it on."""
    monkeypatch.setenv("SUNDAY_MEETING_ACTS", "on")
    assert MC.available()


def U(*pairs):
    return [{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(pairs)]


def _probs(**kw):
    p = {c: 0.0 for c in MC.CLASSES}
    p.update(kw)
    p["other"] = max(0.0, 1.0 - sum(v for k, v in p.items() if k != "other"))
    return [p[c] for c in MC.CLASSES]


@pytest.fixture
def fake(monkeypatch):
    """A classifier that returns, per sentence, the probabilities given in `table` (default: 'other')."""
    table: dict[str, list[float]] = {}
    monkeypatch.setattr(MC, "available", lambda: True)
    monkeypatch.setattr(MC, "thresholds", lambda: {"decision": 0.55, "unresolved": 0.35, "conditional": 0.5,
                                                   "conditional_marked": 0.15, "veto": 0.0, "settle": 0.0, "action": 0.6})
    monkeypatch.setattr(MC, "predict", lambda texts: np.array([table.get(t, _probs()) for t in texts], np.float32))
    return table


def _rules_only(monkeypatch):
    monkeypatch.setattr(MX, "_model_on", lambda: False)


# ───────────── validators (fake classifier: both modes) ─────────────

def test_fake_high_confidence_statement_enters_the_decision_pipeline_with_evidence(fake):
    s = "Okay team, the linen kurta goes to 1999 from the next drop."
    fake[s] = _probs(decision=0.9)
    r = MX.analyse_meeting(U(("Ananya", "Where do we land on the linen kurta price?"), ("Ananya", s)), TODAY)
    assert [(d["text"], d["utterance_id"], d["speaker"]) for d in r["decisions"]] == [(s, 2, "Ananya")]
    assert r["decisions"][0]["evidence"] == [2] and r["unresolved_candidates"] == []
    assert r["proposer"].startswith("meeting-acts:")


def test_fake_mid_confidence_is_unresolved_not_a_decision(fake):
    s = "The linen kurta goes to 1999 from the next drop."
    fake[s] = _probs(decision=0.45)
    r = MX.analyse_meeting(U(("Ananya", s)), TODAY)
    assert r["decisions"] == []
    assert [(x["utterance_id"], x["reason"], x["status"]) for x in r["unresolved_candidates"]] == [(1, "low_confidence", "unresolved")]
    assert r["unresolved_candidates"][0]["scores"]["decision"] == pytest.approx(0.45, abs=1e-3)


def test_fake_conditional_proposal_is_held_not_settled(fake):
    # a Telugu hortative with a condition ("if permission comes in two weeks, let's shoot at Golconda") read as conditional
    s = "Permission two weeks lo vasthe Golconda lo shoot cheddam."
    fake[s] = _probs(conditional=0.6, decision=0.2)
    r = MX.analyse_meeting(U(("Ananya", s), ("Kabir", "Golconda shoot ke liye main permission letter bhejta hoon.")), TODAY)
    assert r["decisions"] == [] and [x["reason"] for x in r["unresolved_candidates"]] == ["conditional"]


@pytest.mark.parametrize("text,reason", [
    ("Linen kurta at 1999 for the next drop, provided the mill confirms the rate.", "conditional"),
    ("The vendor said the linen kurta price is 1999 from the next drop.", None),  # reported: never sent
    ("Hopefully the linen kurta sells out at 1999 this season.", "hope_or_joke"),
    ("Maybe the linen kurta should go to 1999 next drop.", "hedged_or_deferred"),
])
def test_fake_decision_proposals_blocked_by_validators(fake, text, reason):
    fake[text] = _probs(decision=0.95)
    r = MX.analyse_meeting(U(("Ananya", text)), TODAY)
    assert r["decisions"] == []
    assert [x["reason"] for x in r["unresolved_candidates"]] == ([reason] if reason else [])


def test_fake_question_is_never_sent_or_decided(fake):
    q = "Do we take the linen kurta to 1999 from the next drop?"
    fake[q] = _probs(decision=0.99)
    r = MX.analyse_meeting(U(("Ananya", q)), TODAY)
    assert r["decisions"] == [] and r["unresolved_candidates"] == []


def test_fake_unknown_speaker_stays_unknown_and_decides_nothing(fake):
    s = "The linen kurta goes to 1999 from the next drop."
    fake[s] = _probs(decision=0.95)
    r = MX.analyse_meeting(U(("", s)), TODAY)
    assert r["decisions"] == []
    assert [(x["speaker"], x["reason"]) for x in r["unresolved_candidates"]] == [("Unknown speaker", "unknown_speaker")]


def test_fake_agreement_needs_a_different_identified_speaker(fake):
    p = "How about we move the linen kurta to 1999 for the next drop?"
    a = "Linen kurta at 1999 for the next drop works out for the margin."
    fake[a] = _probs(decision=0.9)
    same = MX.analyse_meeting(U(("Sandeep", p), ("Sandeep", a)), TODAY)
    assert same["decisions"] == []
    assert [x["reason"] for x in same["unresolved_candidates"]] == ["agreement_needs_another_speaker"]
    other = MX.analyse_meeting(U(("Sandeep", p), ("Ananya", a)), TODAY)
    assert [(d["utterance_id"], d["speaker"]) for d in other["decisions"]] == [(2, "Ananya")]
    assert other["decisions"][0]["evidence"] == [1, 2]


def test_fake_conditional_keeps_a_rule_decision_out(fake):
    s = "We're going with the Surat mill, as long as the samples pass."
    r0 = MX.analyse_meeting(U(("Ananya", s)), TODAY)  # the fake says 'other' for it: nothing changes
    fake[s] = _probs(conditional=0.3, decision=0.4)
    r1 = MX.analyse_meeting(U(("Ananya", s)), TODAY)
    assert r1["decisions"] == [] and [x["reason"] for x in r1["unresolved_candidates"]] == ["conditional"]
    assert len(r0["decisions"]) <= 1


def test_fake_action_owner_and_deadline_only_from_the_rules(fake):
    a1 = "Sandeep reworks the margin sheet with the new number by Wednesday."   # no stated owner form: left to the rules
    a2 = "I'm going to get the price note to the website team."              # first person: the speaker
    a3 = "Somebody sorts the courier labels at some point."                  # neither owner nor deadline: not added
    for t in (a1, a2, a3):
        fake[t] = _probs(action=0.9)
    r = MX.analyse_meeting(U(("Ananya", a1), ("Priyanka", a2), ("Kabir", a3)), TODAY)
    got = {a["text"]: (a["owner"], a["due"]) for a in r["action_items"]}
    assert a1 not in got  # an ownerless task is added only by the rules (an obligation plus a stated deadline)
    assert got.get(a2) == ("Priyanka", None)
    assert a3 not in got


def test_fake_unknown_speaker_first_person_task_has_no_owner(fake):
    t = "I'm going to get the price note out by Friday."
    fake[t] = _probs(action=0.9)
    r = MX.analyse_meeting(U(("", t)), TODAY)
    assert all(a["owner"] is None for a in r["action_items"])


# ───────────── rules-only mode ─────────────

def _dev(name):
    return json.loads((FIXTURES / f"wovenwhale_meetings_{name}.json").read_text(encoding="utf-8"))["meetings"]


def _run(m):
    return MX.analyse_meeting([{"id": i + 1, "speaker": s, "text": t} for i, (s, t) in enumerate(m["utterances"])],
                              dt.date.fromisoformat(m["date"]))


def test_model_mode_is_off_by_default(monkeypatch):
    monkeypatch.delenv("SUNDAY_MEETING_ACTS", raising=False)
    assert MC.enabled() is False and MC.available() is False
    r = MX.analyse_meeting(U(("Ananya", "We're going with Shiprocket for Pune from Monday.")), TODAY)
    assert "unresolved_candidates" not in r


def test_rules_only_output_has_no_model_keys(monkeypatch):
    _rules_only(monkeypatch)
    r = MX.analyse_meeting(U(("Ananya", "We're going with Shiprocket for Pune from Monday.")), TODAY)
    assert "unresolved_candidates" not in r and "proposer" not in r and len(r["decisions"]) == 1


def test_classifier_failure_falls_back_to_rules(monkeypatch):
    def boom():
        raise RuntimeError("weights corrupt")
    monkeypatch.setattr(MC, "available", boom)
    r = MX.analyse_meeting(U(("Ananya", "We're going with Shiprocket for Pune from Monday.")), TODAY)
    assert "unresolved_candidates" not in r and len(r["decisions"]) == 1


# ───────────── model mode (locally built artifact) ─────────────

@needs_model
def test_model_mode_is_deterministic_on_a_dev_meeting(acts_on):
    m = _dev("dev11")[0]
    encoder._cache.clear()
    a = _run(m)
    encoder.embed(["warm the cache with an unrelated sentence", m["utterances"][4][1]])
    b = _run(m)
    assert a == b and "unresolved_candidates" in a


@needs_model
def test_encoder_vectors_do_not_depend_on_the_batch():
    # was a defect: embed() ran up to 32 texts per session run, and the int8 model's dynamic quantisation made a text's
    # vector depend on its batch-mates (up to 0.02 per component), so classifier scores near a threshold could flip
    xs = ["We will go with 1999 for the linen kurta.", "Haan theek hai, yahi karte hain.", "Sounds good to me then.",
          "Priya will send the invoice by Friday."]
    encoder._cache.clear()
    together = encoder.embed(xs)
    encoder._cache.clear()
    alone = np.vstack([encoder.embed([x]) for x in xs])
    assert np.array_equal(together, alone)


@needs_model
def test_model_mode_question_and_conditional_are_never_decisions(acts_on):
    r = MX.analyse_meeting(U(("Ananya", "Should we take the linen kurta to 1999 from the next drop?"),
                             ("Kabir", "If the mill rate holds, we'll take the linen kurta to 1999."),
                             ("Meera", "Teal tabhi lenge agar Jaipur wale dye-lot ki guarantee dein; warna olive.")), TODAY)
    assert r["decisions"] == []


# ───────────── performance budgets ─────────────
# Workloads are built from varied development meetings (not one meeting repeated), plus the repetitive workload of
# test_sunday_meeting_extract.test_performance_1000_utterances. Measured on an i5-1135G7 (4 cores, 8 threads) with other
# jobs running, interleaved base (de898ca) vs this change, rules-only, cold caches, 20 runs: mix1000 median 1.25 s -> 0.86 s,
# repetitive 1000 0.89 s -> 0.22 s (on a quieter machine 1.53 s -> 0.41 s and 1.05 s -> 0.61 s -> 0.19 s). The quadratic parts
# were the action / decision de-duplication, the support and turn scans, open-question linking and the summary loop.
# Budgets leave room for a loaded machine; each is the median of 3.
PERF_FILES = ["eval"] + [f"dev{k}" for k in range(2, 10)] + ["blind3", "dev11"]
RULES_BUDGET_S = {50: 0.4, 200: 0.8, 1000: 2.0}  # ceilings for a loaded CI box (measured 0.03 / 0.15 / 0.86 s)
REPETITIVE_BUDGET_S = 0.5  # was 0.89-1.05 s before the fixes (the reported 1.0 s violations)
MODEL_BUDGET_S = {50: 2.0, 200: 4.0, 1000: 6.0}  # measured 0.25 / 0.84 / 2.15 s median under load


def _workload(n: int, seed: int = 7) -> list[dict]:
    ms = []
    for f in PERF_FILES:
        ms += json.loads((FIXTURES / f"wovenwhale_meetings_{f}.json").read_text(encoding="utf-8"))["meetings"]
    random.Random(seed).shuffle(ms)
    out = []
    for m in ms:
        for spk, text in m["utterances"]:
            out.append({"id": len(out) + 1, "speaker": spk, "text": text})
            if len(out) == n:
                return out
    return out


def _median_s(utts, runs=3):
    ts = []
    for _ in range(runs):
        for f in (MX._content_t, MX._ack, MX._values, MX._topic, MX._key, MX._addressee):
            f.cache_clear()  # cold: no help from an earlier test's caches
        t = time.perf_counter()
        MX.analyse_meeting(utts, TODAY)
        ts.append(time.perf_counter() - t)
    return statistics.median(ts)


@pytest.mark.parametrize("n", sorted(RULES_BUDGET_S))
def test_rules_only_latency_budget(monkeypatch, n):
    _rules_only(monkeypatch)
    w = _workload(n)
    assert len(w) == n
    assert _median_s(w) < RULES_BUDGET_S[n]


def test_rules_only_repetitive_meeting_is_not_quadratic(monkeypatch):
    import test_sunday_meeting_extract as T
    _rules_only(monkeypatch)
    base = T.parse(T.FIXTURE.read_text(encoding="utf-8"))
    assert _median_s([dict(base[i % len(base)], id=i) for i in range(1000)]) < REPETITIVE_BUDGET_S


@needs_model
@pytest.mark.parametrize("n", sorted(MODEL_BUDGET_S))
def test_model_mode_latency_budget(acts_on, n):
    w = _workload(n, seed=11)
    encoder._cache.clear()
    assert _median_s(w, runs=1) < MODEL_BUDGET_S[n]  # cold encoder cache: every candidate sentence is embedded


# ───────────── dev10 (model-selection validation) and dev11 (training) floors ─────────────
# Measured values (development data; dev10 was used to choose the option and thresholds, so it is not a held-out estimate).
# Rules-only: dev10 decisions 0.478/0.216, actions 0.952/0.678, withdrawn kept 4; dev11 0.633/0.574, 0.860/0.845, kept 7.
# Model mode: dev10 decisions 0.594/0.373, actions 0.952/0.678, kept 5; dev11 0.738/0.833, 0.860/0.845, kept 8.
# The withdrawn-kept counts are known failures of the "withdrawn decisions are never current" target, guarded only against
# getting worse. dev11 has 2 deadlines its author labels as not specific ("agle hafte tak", "next week"; both modes).
FLOORS = {
    ("rules", "dev10"): {"decisions": (0.47, 0.21), "actions": (0.95, 0.67), "kept": 4, "invented": (0, 0)},
    ("rules", "dev11"): {"decisions": (0.63, 0.57), "actions": (0.86, 0.84), "kept": 7, "invented": (0, 2)},
    ("model", "dev10"): {"decisions": (0.59, 0.37), "actions": (0.95, 0.67), "kept": 5, "invented": (0, 0)},
    ("model", "dev11"): {"decisions": (0.73, 0.83), "actions": (0.86, 0.84), "kept": 8, "invented": (0, 2)},
}


def _totals(which):
    import test_sunday_meetings_eval as ME
    ME.SETS.setdefault(which, FIXTURES / f"wovenwhale_meetings_{which}.json")
    ME.totals.cache_clear()
    try:
        return ME.totals(which)
    finally:
        ME.totals.cache_clear()  # the other mode must not reuse these numbers


def _check(t, f):
    for cat in ("decisions", "actions"):
        s = t["scores"][cat]
        assert s["precision"] >= f[cat][0] and s["recall"] >= f[cat][1], (cat, s)
    assert t["reversed_kept"] <= f["kept"]
    assert t["invented_owner"] == f["invented"][0] == 0 and t["invented_due"] <= f["invented"][1] and t["wrong_owner"] == 0


@pytest.mark.parametrize("which", ["dev10", "dev11"])
def test_rules_only_floors_on_the_round5_sets(monkeypatch, which):
    _rules_only(monkeypatch)
    _check(_totals(which), FLOORS[("rules", which)])


@needs_model
@pytest.mark.parametrize("which", ["dev10", "dev11"])
def test_model_mode_floors_on_the_round5_sets(acts_on, which):
    _check(_totals(which), FLOORS[("model", which)])
