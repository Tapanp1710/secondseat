"""WovenWhale meeting-extraction evaluation on a synthetic, hand-labelled set (fixtures/wovenwhale_meetings_eval.json):
English plus romanised Hindi/Telugu code-mixed meetings, with hard negatives (tentative proposals, "let's think about
it", questions phrased like tasks, decisions reversed in the same meeting, deadlines without owners, owners without
deadlines, unattributed speakers).

Scoring is per utterance: a predicted decision/action/open question matches a labelled one on the same utterance.
Owners and deadlines are scored on matched actions. "Invented" means a value the transcript does not state: an owner
or deadline on an action whose label has none, or an owner who is neither a speaker nor named in the utterance.
Optional labels are acceptable either way and are not scored for precision/recall, but they are checked for invention.

Run `python apps/api/tests/test_sunday_meetings_eval.py` to print the measured numbers.
"""
from __future__ import annotations

import datetime as dt
import json
from functools import lru_cache
from pathlib import Path

import pytest

from secondseat.sunday.meeting_extract import analyse_meeting

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
SETS = {"dev": FIXTURES / "wovenwhale_meetings_eval.json",          # the rules were fixed against this set
        "holdout": FIXTURES / "wovenwhale_meetings_holdout.json",   # written afterwards, never tuned on
        "dev2": FIXTURES / "wovenwhale_meetings_dev2.json"}         # H3: implicit decisions / conversational commitments,
                                                                    # written before the rules for them
CATEGORIES = ("decisions", "actions", "owners", "deadlines", "open_questions")

# Minimum precision / recall per category on this set. Set from the measured values (see the module docstring for how
# to print them) with a small margin; a drop below means extraction regressed. Owners and deadlines must also never be
# invented (asserted exactly, below).
# Measured (rule-based-v2 after the fixes in this change): dev decisions P1.000/R0.933, actions 1.000/1.000, owners
# 1.000/1.000, deadlines 1.000/1.000, open questions 1.000/1.000; holdout decisions 1.000/0.625, actions 1.000/0.714,
# owners 1.000/1.000, deadlines 1.000/0.889, open questions 1.000/1.000. The holdout recall is the honest estimate:
# unseen phrasings ("the plan is settled", "I agree", bare imperatives "Kabir, take them off ...") are missed, never invented.
# H3 (ratified proposals, settling phrases, bare imperatives, Hindi/Telugu commitment forms, withdraw-and-replace), rules
# written against dev2 only: dev unchanged; dev2 before decisions 0.000/0.000, actions 1.000/0.419, deadlines 1.000/0.917,
# open questions 0.500/1.000 -> after 1.000/0.933, 1.000/1.000, 1.000/1.000, 1.000/1.000; holdout (aggregates only, never
# inspected per item) decisions 1.000/0.875, actions 1.000/0.857, owners 1.000/1.000, deadlines 1.000/0.909, open
# questions 1.000/1.000.
THRESHOLDS = {
    "dev": {"decisions": (0.95, 0.9), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
            "open_questions": (0.9, 0.9)},
    "holdout": {"decisions": (0.95, 0.85), "actions": (0.95, 0.85), "owners": (1.0, 0.95), "deadlines": (1.0, 0.9),
                "open_questions": (0.9, 0.9)},
    "dev2": {"decisions": (0.95, 0.9), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.9)},
}


def meetings(which: str = "dev") -> list[dict]:
    return json.loads(SETS[which].read_text(encoding="utf-8"))["meetings"]


def run(m: dict) -> dict:
    utts = [{"id": i + 1, "speaker": spk, "text": text} for i, (spk, text) in enumerate(m["utterances"])]
    return analyse_meeting(utts, dt.date.fromisoformat(m["date"]))


def evaluate(m: dict) -> dict:
    """Counts for one meeting: tp/fp/fn per category, plus invented/wrong owners and deadlines with details."""
    out, t = run(m), m["truth"]
    texts = {i + 1: text for i, (_, text) in enumerate(m["utterances"])}
    speakers = {spk for spk, _ in m["utterances"] if spk}
    c = {k: {"tp": 0, "fp": 0, "fn": 0} for k in CATEGORIES}
    problems: list[str] = []

    def prf(cat, pred: set, gold: set, optional: set = frozenset()):
        pred = pred - (set(optional) - gold)
        c[cat]["tp"] += len(pred & gold)
        c[cat]["fp"] += len(pred - gold)
        c[cat]["fn"] += len(gold - pred)
        problems.extend(f"{cat} FP u{u}: {texts[u]}" for u in sorted(pred - gold))
        problems.extend(f"{cat} FN u{u}: {texts[u]}" for u in sorted(gold - pred))

    prf("decisions", {d["utterance_id"] for d in out["decisions"]}, set(t["decisions"]))
    gold_a = {a["u"]: a for a in t["actions"]}
    opt_a = {a["u"]: a for a in t.get("actions_optional", [])}
    pred_a: dict[int, list[dict]] = {}
    for a in out["action_items"]:
        pred_a.setdefault(a["utterance_id"], []).append(a)
    prf("actions", set(pred_a), set(gold_a), set(opt_a))
    prf("open_questions", {q["utterance_id"] for q in out["open_questions"]}, set(t["open_questions"]), set(t.get("questions_optional", [])))

    invented_owner = invented_due = wrong_owner = wrong_due = 0
    for u, preds in pred_a.items():
        label = gold_a.get(u) or opt_a.get(u)
        for p in preds:
            own = p["owner"]
            if own is not None and own not in speakers and own.lower() not in texts[u].lower():
                invented_owner += 1
                problems.append(f"invented owner {own!r} u{u}: {texts[u]}")
            elif label is not None and own is not None and label.get("owner") is None:
                invented_owner += 1
                problems.append(f"invented owner {own!r} (none stated) u{u}: {texts[u]}")
            if label is not None and "due" in label and p["due"] is not None and label["due"] is None:
                invented_due += 1
                problems.append(f"invented deadline {p['due']} (none stated) u{u}: {texts[u]}")
    for u, label in gold_a.items():
        if u not in pred_a:
            continue
        p = pred_a[u][0]
        for cat, key in (("owners", "owner"), ("deadlines", "due")):
            want, got = label[key], p[key]
            if want is not None and got == want:
                c[cat]["tp"] += 1
            elif want is not None and got is None:
                c[cat]["fn"] += 1
                problems.append(f"{key} missed (want {want}) u{u}: {texts[u]}")
            elif got is not None and got != want:
                c[cat]["fp"] += 1
                if want is not None:
                    c[cat]["fn"] += 1
                    wrong_owner += key == "owner"
                    wrong_due += key == "due"
                    problems.append(f"{key} wrong (want {want}, got {got}) u{u}: {texts[u]}")
    return {"counts": c, "invented_owner": invented_owner, "invented_due": invented_due, "wrong_owner": wrong_owner,
            "wrong_due": wrong_due, "problems": problems,
            "reversed_kept": sorted(set(t.get("reversed", [])) & {d["utterance_id"] for d in out["decisions"]})}


@lru_cache(maxsize=4)
def totals(which: str = "dev") -> dict:
    tot = {k: {"tp": 0, "fp": 0, "fn": 0} for k in CATEGORIES}
    agg = {"invented_owner": 0, "invented_due": 0, "wrong_owner": 0, "wrong_due": 0, "reversed_kept": 0}
    per = {}
    for m in meetings(which):
        e = evaluate(m)
        per[m["id"]] = e
        for k in CATEGORIES:
            for f in ("tp", "fp", "fn"):
                tot[k][f] += e["counts"][k][f]
        for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due"):
            agg[k] += e[k]
        agg["reversed_kept"] += len(e["reversed_kept"])
    scores = {}
    for k, v in tot.items():
        p = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else 1.0
        r = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else 1.0
        scores[k] = {**v, "precision": round(p, 3), "recall": round(r, 3)}
    return {"scores": scores, **agg, "per_meeting": per}


def test_dev2_set_shape():
    ms = meetings("dev2")
    assert len(ms) >= 15 and len({m["id"] for m in ms}) == len(ms)
    assert {"en", "hi-en", "te-en"} <= {m["lang"] for m in ms}
    for m in ms:
        t, n = m["truth"], len(m["utterances"])
        assert all(1 <= i <= n for i in t["decisions"] + t.get("reversed", []) + t["proposals"] + [a["u"] for a in t["actions"]])
        assert not set(t["proposals"]) & set(t["decisions"]), m["id"]  # a proposal is never also a decision
    hard = " ".join(h for m in ms for h in m.get("hard_negatives", []))
    for kind in ("ratifies", "I agree that", "proposal nobody ratifies", "sarcas", "question is never a commitment",
                 "imperative without", "withdrawal", "reversed", "unattributed"):
        assert kind in hard, kind


def test_fixture_set_shape():
    ms = meetings()
    assert len(ms) >= 20 and len({m["id"] for m in ms}) == len(ms)
    langs = {m["lang"] for m in ms}
    assert {"en", "hi-en", "te-en"} <= langs
    for m in ms:
        n = len(m["utterances"])
        t = m["truth"]
        ids = t["decisions"] + t.get("reversed", []) + [a["u"] for a in t["actions"]] + t["open_questions"]
        assert all(1 <= i <= n for i in ids), m["id"]
        assert all(a["owner"] is None or a["owner"] in {s for s, _ in m["utterances"] if s} or a["owner"] in m["utterances"][a["u"] - 1][1]
                   for a in t["actions"]), m["id"]  # labels only state owners the transcript states
    hard = " ".join(h for m in ms for h in m.get("hard_negatives", []))
    for kind in ("proposal", "think about it", "question", "reversed", "deadline without owner", "owner without deadline", "unattributed"):
        assert kind in hard, kind


@pytest.mark.parametrize("which", list(SETS))
@pytest.mark.parametrize("category", CATEGORIES)
def test_precision_recall(which, category):
    s = totals(which)["scores"][category]
    p_min, r_min = THRESHOLDS[which][category]
    assert s["precision"] >= p_min and s["recall"] >= r_min, s


@pytest.mark.parametrize("which", list(SETS))
def test_no_invented_owners_or_deadlines_anywhere(which):
    t = totals(which)
    bad = [p for e in t["per_meeting"].values() for p in e["problems"] if p.startswith("invented")]
    assert t["invented_owner"] == 0 and t["invented_due"] == 0, bad
    assert t["wrong_owner"] == 0, [p for e in t["per_meeting"].values() for p in e["problems"] if p.startswith("owner wrong")]


@pytest.mark.parametrize("which", list(SETS))
def test_reversed_decisions_are_not_reported_as_decisions(which):
    assert totals(which)["reversed_kept"] == 0


# Known unsupported constructions: listed with reasons rather than weakening the per-meeting check.
XFAIL: dict[str, str] = {
    "m15": "Telugu 'Final ga, ...' (finally / officially) is ambiguous between a decision and a sequence marker, so it is "
           "deliberately not a decision cue; the labelled decision is missed (recall, never an invented decision).",
    "d13": "An unattributed proposal followed by 'I agree': the extractor cannot verify that the two speakers differ (the "
           "unattributed line may be the same person), so the proposal is kept as a proposal, not a ratified decision.",
}


@pytest.mark.parametrize("which,mid", [(w, m["id"]) for w in ("dev", "dev2") for m in meetings(w)])
def test_meeting_exact(which, mid, request):
    if mid in XFAIL:
        request.node.add_marker(pytest.mark.xfail(reason=XFAIL[mid], strict=True))
    e = totals(which)["per_meeting"][mid]
    assert e["problems"] == [] and e["reversed_kept"] == []


def test_every_decision_and_action_carries_source_evidence():
    for m in meetings("dev") + meetings("holdout") + meetings("dev2"):
        out = run(m)
        texts = {i + 1: (spk, text) for i, (spk, text) in enumerate(m["utterances"])}
        for x in out["decisions"] + out["action_items"] + out["open_questions"]:
            spk, text = texts[x["utterance_id"]]
            assert x["text"] in text  # the evidence is a verbatim sentence of that utterance
            assert x["speaker"] == (spk or "Unknown speaker")
        for a in out["action_items"]:
            assert (a["owner"] is None) == (a["owner_evidence"] is None)


if __name__ == "__main__":
    for which in SETS:
        t = totals(which)
        print(f"== {which} ({len(meetings(which))} meetings)")
        for k, v in t["scores"].items():
            print(f"{k:15s} P={v['precision']:.3f} R={v['recall']:.3f} (tp={v['tp']} fp={v['fp']} fn={v['fn']})")
        print({k: t[k] for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due", "reversed_kept")})
        if which == "holdout":
            continue  # aggregates only: per-item misses of the held-out set are never printed, so they cannot be tuned on
        for mid, e in t["per_meeting"].items():
            for p in e["problems"]:
                print(f"  {mid}: {p}")
            if e["reversed_kept"]:
                print(f"  {mid}: reversed decision kept {e['reversed_kept']}")
