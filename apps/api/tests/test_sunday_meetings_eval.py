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
        "dev2": FIXTURES / "wovenwhale_meetings_dev2.json",         # H3: implicit decisions / conversational commitments,
                                                                    # written before the rules for them
        "dev3": FIXTURES / "wovenwhale_meetings_dev3.json",         # R3: decision lifecycle (withdrawals, corrections,
                                                                    # replacements, agreements with content), written first
        "dev4": FIXTURES / "wovenwhale_meetings_dev4.json",         # R3 robustness: paraphrases, written before running on it
        # R3c: written by an independent author who never saw the code. d5-01..d5-20 are used for development; d5-21..d5-30
        # are a check set scored only in aggregate (their per-item problems are never printed)
        "dev5": FIXTURES / "wovenwhale_meetings_dev5.json",
        "dev5-dev": FIXTURES / "wovenwhale_meetings_dev5.json",
        "dev5-check": FIXTURES / "wovenwhale_meetings_dev5.json",
        # R4: dev6 written before the R4 changes (one or more meetings per failure class plus hard negatives); dev7..dev9 each
        # written by a separate independent author (an agent given only the schema and labelling rules) and scored once on
        # the code of that moment before being used for development (see the R4 note below)
        "dev6": FIXTURES / "wovenwhale_meetings_dev6.json",
        "dev7": FIXTURES / "wovenwhale_meetings_dev7.json",
        "dev8": FIXTURES / "wovenwhale_meetings_dev8.json",
        "dev9": FIXTURES / "wovenwhale_meetings_dev9.json"}
# R5: dev10 (independent author, informal) and dev11 (independent author, formal) label conditional decisions. They are scored
# here for the "conditional" category only (their other categories are the decision-act layer's development data).
COND_SETS = {"dev10": FIXTURES / "wovenwhale_meetings_dev10.json",
             "dev11": FIXTURES / "wovenwhale_meetings_dev11.json"}
DEV5_DEV = {f"d5-{i:02d}" for i in range(1, 21)}
CATEGORIES = ("decisions", "actions", "owners", "deadlines", "open_questions")
# R5: conditional decisions ("If the samples look good, we're going with Jaipur") are scored in their own category against
# truth["conditional"] (by utterance id; decision_alt applies) and never in "decisions". A set without a "conditional" key has
# no conditional gold, so a conditional predicted there counts as a false positive.
COND = "conditional"
# R6: blockers / dependencies ("we can't launch until the fabric arrives", "tab tak nahi jab tak ...") are scored by utterance
# against truth["blockers"] in the meetings that label them (a meeting without the key has no blocker gold and is not scored);
# the link to what a blocker blocks is reported as blocker_links_ok / blocker_links_n.
BLOCK = "blockers"
# R6 owner policy: a vague or relative deadline ("end of month", "end of week", "next week", "agle hafte") gives no due date;
# the expression is kept as due_text. Older sets labelled some of these with a computed date; the policy overrides those
# labels here (the fixture files are never edited). (meeting id, utterance) -> the expression, which must appear in that
# utterance for the override to apply.
POLICY_DUE_OVERRIDES = {
    ("m05", 4): "by end of week",            # dev (eval): "Anita, can you prepare the stock transfer list by end of week?"
    ("m09", 3): "by end of month",           # dev (eval): "I'll reconcile the November returns by end of month."
    ("m20", 2): "by the end of the month",   # dev (eval): "I'll send the GST summary by the end of the month."
    ("d6-16", 4): "by the end of the month",  # dev6
    ("c7-04", 7): "by the end of the month",  # dev7
    ("c7-24", 6): "end of the month lopala",  # dev7
    ("c8-24", 8): "end of the month lopala",  # dev8
    ("c9-08", 9): "by the end of the month",  # dev9
}


def _labels(m: dict, key: str) -> list[dict]:
    """truth[key] actions with the R6 deadline policy applied (see POLICY_DUE_OVERRIDES)."""
    out = []
    for a in m["truth"].get(key, []):
        exp = POLICY_DUE_OVERRIDES.get((m["id"], a["u"]))
        if exp is not None and exp.lower() in m["utterances"][a["u"] - 1][1].lower():
            a = {**a, "due": None, "due_text": exp}
        out.append(a)
    return out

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
# R3 (decision lifecycle pipeline: act classification + state machine; decisions now match on the labelled utterance or
# another line of the same decision chain, see evaluate). dev3 (written first) before: decisions 0.556/0.500, 8 withdrawn
# decisions kept, lifecycle 0.000 -> after 1.000/1.000, 0 kept, lifecycle 1.000. dev4 (paraphrases, written after dev3
# passed and before running on it) before generalising: decisions 0.500/0.385, 5 kept, lifecycle 0.333 -> after
# 1.000/1.000, 0 kept, lifecycle 1.000. dev decisions 1.000/0.933 -> 1.000/1.000 (m15), dev2 unchanged 1.000/0.933 (d13).
# Holdout (aggregates only): decisions 1.000/0.875 -> 1.000/1.000 (strict, exact evidence line: 0.875/0.875), actions
# 1.000/0.857 unchanged, deadlines 1.000/0.909 unchanged.
# R3c (dev5, an independent author who never saw the code; meeting-level decision_alt and decisions_optional are scored).
# First pass on the unchanged code, all 30 meetings (the honest generalisation estimate): decisions 0.700/0.318 (strict
# 0.500/0.227), actions 0.929/0.684, open questions 0.556/1.000, 2 withdrawn kept, 3 false active, 0 invented. Developed on
# d5-01..d5-20 only: dev5-dev 0.857/0.400 -> 1.000/1.000, actions 0.895/0.739 -> 1.000/1.000. Check set d5-21..d5-30 (never
# inspected per item, scored only at the end): decisions 0.333/0.143 -> 0.500/0.286, actions 1.000/0.600 -> 1.000/0.667,
# open questions 0.714 -> 0.833 precision, withdrawn kept 2 -> 2. dev..dev4 unchanged; holdout unchanged (strict 0.875).
# The check-set thresholds below only guard against regression; they are far from the targets (see XFAIL_REVERSED).
# R4 (announced plans of the group in English / Hindi / Telugu, revision by whoever took the decision, withdrawal with a return
# to the status quo, short and anaphoric agreements, uncontested hortatives that resolve a discussion, terse settling, named
# Hindi / Telugu imperatives, relative deadlines, deferral / non-answer open questions). Before -> after (decisions P/R):
# dev6 0.600/0.146 -> 1.000/0.976 (6 withdrawn kept -> 0); blind3 0.917/0.647 -> 1.000/1.000 (1 kept -> 0); dev5 0.895/0.773
# -> 1.000/1.000 (2 kept -> 0, so XFAIL_REVERSED is empty); dev7 0.833/0.109 -> first unseen score 0.857/0.391 -> 1.000/0.957;
# dev8 0.833/0.111 -> first unseen 0.905/0.422 -> 0.944/0.756; dev9 1.000/0.067 -> first unseen 0.900/0.400 -> 0.966/0.622.
# The first unseen scores (about 0.40 recall) are the honest generalisation estimate. dev..dev4 unchanged at their floors;
# holdout (aggregates only) decisions unchanged 1.000/1.000, actions 1.000/0.857 -> 1.000/0.929, deadlines recall 0.909 -> 1.000.
THRESHOLDS = {
    "dev": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
            "open_questions": (0.9, 0.9)},
    "holdout": {"decisions": (0.95, 0.95), "actions": (0.95, 0.9), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
                "open_questions": (0.9, 0.9)},
    "dev2": {"decisions": (0.95, 0.9), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.9)},
    "dev3": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.9)},
    "dev4": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.9)},
    "dev5-dev": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
                 "open_questions": (0.9, 0.9)},
    "dev5": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.95)},
    "dev5-check": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
                   "open_questions": (0.8, 0.95)},
    "dev6": {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.9, 0.95)},
    "dev7": {"decisions": (0.95, 0.93), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.95, 0.8)},
    # dev8 / dev9: open-question precision is low because their authors count a proposal-question that gets any reply as
    # answered, which dev4 / dev5 label as open; the conventions conflict, so only regression is guarded
    "dev8": {"decisions": (0.93, 0.74), "actions": (0.95, 0.93), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.28, 0.8)},
    "dev9": {"decisions": (0.95, 0.6), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
             "open_questions": (0.4, 0.95)},
}
# Conditional decisions: floors on the sets that label them (precision, recall). Measured (rule-based conditional detection,
# conditional.py): dev10 1.000/1.000 (tp 10, fp 0, fn 0), dev11 1.000/1.000 (tp 11, fp 0, fn 0); decisions on the same sets
# before -> after: dev10 0.478/0.216 -> 0.571/0.235, dev11 0.633/0.574 -> 0.696/0.593 (the conditional lines left the
# decisions; two in-meeting confirmations, d10m08 and d11m14, are found). Sets without conditional labels: dev6 d6-12 ("Agar
# rate 450 ho gaya toh hum cotton pe shift kar lenge") is a conditional decision the set does not label (counted as a false
# positive there; dev6 has no conditional floor); d6-23 labels its conditional line decisions_optional.
COND_THRESHOLDS = {"dev10": (0.95, 0.95), "dev11": (0.95, 0.95)}
# Withdrawn decisions still reported as current on the dev5 check set (measured once at the end, never inspected per item,
# so not fixed): listed rather than weakening the check.
XFAIL_REVERSED: dict[str, str] = {}  # R4: the 2 withdrawn decisions of d5-21..d5-30 are no longer kept


def meetings(which: str = "dev") -> list[dict]:
    ms = json.loads({**SETS, **COND_SETS}[which].read_text(encoding="utf-8"))["meetings"]
    if which == "dev5-dev":
        return [m for m in ms if m["id"] in DEV5_DEV]
    if which == "dev5-check":
        return [m for m in ms if m["id"] not in DEV5_DEV]
    return ms


def run(m: dict) -> dict:
    utts = [{"id": i + 1, "speaker": spk, "text": text} for i, (spk, text) in enumerate(m["utterances"])]
    return analyse_meeting(utts, dt.date.fromisoformat(m["date"]))


def evaluate(m: dict) -> dict:
    """Counts for one meeting: tp/fp/fn per category, plus invented/wrong owners and deadlines with details."""
    out, t = run(m), m["truth"]
    texts = {i + 1: text for i, (_, text) in enumerate(m["utterances"])}
    speakers = {spk for spk, _ in m["utterances"] if spk}
    c = {k: {"tp": 0, "fp": 0, "fn": 0} for k in CATEGORIES + (COND, BLOCK)}
    problems: list[str] = []

    def prf(cat, pred: set, gold: set, optional: set = frozenset()):
        pred = pred - (set(optional) - gold)
        c[cat]["tp"] += len(pred & gold)
        c[cat]["fp"] += len(pred - gold)
        c[cat]["fn"] += len(gold - pred)
        problems.extend(f"{cat} FP u{u}: {texts[u]}" for u in sorted(pred - gold))
        problems.extend(f"{cat} FN u{u}: {texts[u]}" for u in sorted(gold - pred))

    # A predicted decision matches a labelled one when its evidence utterance is the labelled utterance or another line of the
    # same decision chain (decision_alt: the proposal it ratifies or the agreeing line), or when its evidence lines include
    # the labelled utterance. Evidence attribution = the predicted evidence utterance is exactly the labelled one.
    # decision_alt: in truth {gold: [alternatives]}, or at meeting level (dev5) {agreement_u: proposal_u}
    alt = {int(k): set(v) for k, v in t.get("decision_alt", {}).items()}
    for k, v in m.get("decision_alt", {}).items():
        alt.setdefault(int(k), set()).update(v if isinstance(v, list) else [v])
    gold_d = set(t["decisions"])
    opt_d = set(t.get("decisions_optional", [])) - gold_d  # acceptable either way: neither a hit nor a false positive
    pred_d: dict[int, int | None] = {}
    for d in out["decisions"]:
        if d.get("status", "accepted") != "accepted":
            continue  # only accepted decisions are scored as decisions (conditional ones are scored below)
        ev = {d["utterance_id"], *(d.get("evidence") or []), (d.get("ratified_by") or {}).get("utterance_id")}
        g = next((g for g in sorted(gold_d) if d["utterance_id"] == g), None)
        g = g or next((g for g in sorted(gold_d) if d["utterance_id"] in alt.get(g, ()) or g in ev), None)
        if g is None and (d["utterance_id"] in opt_d or ev & opt_d):
            continue
        pred_d[d["utterance_id"]] = g
    hit = {g for g in pred_d.values() if g is not None}
    c["decisions"]["tp"] += len(hit)
    c["decisions"]["fp"] += sum(1 for g in pred_d.values() if g is None) + (len([g for g in pred_d.values() if g is not None]) - len(hit))
    c["decisions"]["fn"] += len(gold_d - hit)
    problems.extend(f"decisions FP u{u}: {texts[u]}" for u, g in sorted(pred_d.items()) if g is None)
    problems.extend(f"decisions FN u{u}: {texts[u]}" for u in sorted(gold_d - hit))
    evidence_ok = sum(1 for u, g in pred_d.items() if g is not None and u == g)
    problems.extend(f"decision evidence u{u} (labelled u{g}): {texts[u]}" for u, g in sorted(pred_d.items())
                    if g is not None and u != g and u not in alt.get(g, ()))
    strict_tp = len(set(pred_d) & gold_d)  # strict: the predicted evidence utterance is exactly the labelled one
    lifecycle_ok = lifecycle_n = 0
    hist = {h["utterance_id"]: h for h in out.get("decision_history", [])}
    for lc in t.get("lifecycle", []):
        lifecycle_n += 1
        h = hist.get(lc["u"])
        by = (h or {}).get("superseded_by") or (h or {}).get("withdrawn_by") or {}
        if h and h["status"] == lc["status"] and (lc.get("by") is None or by.get("utterance_id") == lc["by"]
                                                   or lc["by"] in alt.get(by.get("utterance_id"), ()) or by.get("utterance_id") in alt.get(lc["by"], ())):
            lifecycle_ok += 1
        else:
            problems.append(f"lifecycle u{lc['u']}: want {lc['status']} by u{lc.get('by')}, got {(h or {}).get('status')} by u{by.get('utterance_id')}")
    unsupported = sum(1 for d in out["decisions"] if d["utterance_id"] not in texts or d["text"] not in texts[d["utterance_id"]]
                      or any(e not in texts for e in d.get("evidence") or []))
    # conditional decisions: matched by utterance id, or by another line of the same chain (decision_alt) or its evidence
    gold_c = {x["u"] if isinstance(x, dict) else int(x) for x in t.get("conditional", [])}
    pred_c: dict[int, int | None] = {}
    for k in out.get("conditional_decisions", []):
        ev = {k["utterance_id"], *(k.get("evidence") or [])}
        g = next((g for g in sorted(gold_c) if k["utterance_id"] == g), None)
        g = g or next((g for g in sorted(gold_c) if k["utterance_id"] in alt.get(g, ()) or g in ev), None)
        if g is None and (k["utterance_id"] in opt_d):
            continue
        pred_c[k["utterance_id"]] = g
    hit_c = {g for g in pred_c.values() if g is not None}
    c[COND]["tp"] += len(hit_c)
    c[COND]["fp"] += sum(1 for g in pred_c.values() if g is None) + (sum(1 for g in pred_c.values() if g is not None) - len(hit_c))
    c[COND]["fn"] += len(gold_c - hit_c)
    problems.extend(f"conditional FP u{u}: {texts[u]}" for u, g in sorted(pred_c.items()) if g is None)
    problems.extend(f"conditional FN u{u}: {texts[u]}" for u in sorted(gold_c - hit_c))
    gold_a = {a["u"]: a for a in _labels(m, "actions")}
    opt_a = {a["u"]: a for a in _labels(m, "actions_optional")}
    pred_a: dict[int, list[dict]] = {}
    for a in out["action_items"]:
        pred_a.setdefault(a["utterance_id"], []).append(a)
    prf("actions", set(pred_a), set(gold_a), set(opt_a))
    prf("open_questions", {q["utterance_id"] for q in out["open_questions"]}, set(t["open_questions"]), set(t.get("questions_optional", [])))
    blocker_links_ok = blocker_links_n = 0
    if BLOCK in t:  # R6: blockers / dependencies, by utterance; the link to what is blocked is reported separately
        pred_b = {b["utterance_id"]: b for b in out.get("blockers", [])}
        gold_b = {b["u"]: b for b in t[BLOCK]}
        prf(BLOCK, set(pred_b), set(gold_b))
        for u, g in gold_b.items():
            if g.get("blocks") is not None and u in pred_b:
                blocker_links_n += 1
                got = (pred_b[u].get("blocks") or {}).get("utterance_id")
                blocker_links_ok += got == g["blocks"]
                if got != g["blocks"]:
                    problems.append(f"blocker link u{u}: want u{g['blocks']}, got u{got}")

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
    owner_ok = due_ok = matched_a = 0
    rel_n = rel_hit = 0  # R6: relative deadlines (gold due_text) whose expression the prediction keeps as due_text
    for u, label in gold_a.items():
        if u not in pred_a:
            continue
        p = pred_a[u][0]
        matched_a += 1
        owner_ok += p["owner"] == label["owner"]
        due_ok += p["due"] == label["due"]
        if label.get("due_text"):
            rel_n += 1
            rel_hit += bool(p.get("due_text"))
            if not p.get("due_text"):
                problems.append(f"due_text missed (want {label['due_text']!r}) u{u}: {texts[u]}")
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
            "wrong_due": wrong_due, "problems": problems, "relative_due_n": rel_n, "relative_due_hit": rel_hit,
            "blocker_links_ok": blocker_links_ok, "blocker_links_n": blocker_links_n,
            "reversed_kept": sorted(set(t.get("reversed", [])) & {d["utterance_id"] for d in out["decisions"]}),
            "false_active": sum(1 for g in pred_d.values() if g is None), "evidence_ok": evidence_ok, "evidence_n": len(hit),
            "lifecycle_ok": lifecycle_ok, "lifecycle_n": lifecycle_n, "unsupported": unsupported,
            "owner_ok": owner_ok, "due_ok": due_ok, "matched_actions": matched_a,
            "strict_tp": strict_tp, "pred_decisions": len(pred_d), "gold_decisions": len(gold_d)}


@lru_cache(maxsize=16)
def totals(which: str = "dev") -> dict:
    tot = {k: {"tp": 0, "fp": 0, "fn": 0} for k in CATEGORIES + (COND, BLOCK)}
    agg = {"invented_owner": 0, "invented_due": 0, "wrong_owner": 0, "wrong_due": 0, "reversed_kept": 0, "false_active": 0,
           "relative_due_n": 0, "relative_due_hit": 0, "blocker_links_ok": 0, "blocker_links_n": 0,
           "evidence_ok": 0, "evidence_n": 0, "lifecycle_ok": 0, "lifecycle_n": 0, "unsupported": 0, "owner_ok": 0, "due_ok": 0,
           "matched_actions": 0, "strict_tp": 0, "pred_decisions": 0, "gold_decisions": 0}
    per = {}
    for m in meetings(which):
        e = evaluate(m)
        per[m["id"]] = e
        for k in CATEGORIES + (COND, BLOCK):
            for f in ("tp", "fp", "fn"):
                tot[k][f] += e["counts"][k][f]
        for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due", "false_active", "evidence_ok", "evidence_n",
                  "lifecycle_ok", "lifecycle_n", "unsupported", "owner_ok", "due_ok", "matched_actions", "strict_tp",
                  "pred_decisions", "gold_decisions", "relative_due_n", "relative_due_hit", "blocker_links_ok",
                  "blocker_links_n"):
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


@pytest.mark.parametrize("which", list(COND_THRESHOLDS))
def test_conditional_precision_recall(which):
    s = totals(which)["scores"][COND]
    p_min, r_min = COND_THRESHOLDS[which]
    assert s["tp"] + s["fn"] >= 5, s  # the set labels conditional decisions
    assert s["precision"] >= p_min and s["recall"] >= r_min, s


@pytest.mark.parametrize("which", list(SETS))
def test_no_invented_owners_or_deadlines_anywhere(which):
    t = totals(which)
    bad = [p for e in t["per_meeting"].values() for p in e["problems"] if p.startswith("invented")]
    assert t["invented_owner"] == 0 and t["invented_due"] == 0, bad
    assert t["wrong_owner"] == 0, [p for e in t["per_meeting"].values() for p in e["problems"] if p.startswith("owner wrong")]


@pytest.mark.parametrize("which", list(SETS))
def test_reversed_decisions_are_not_reported_as_decisions(which, request):
    if which in XFAIL_REVERSED:
        request.node.add_marker(pytest.mark.xfail(reason=XFAIL_REVERSED[which], strict=True))
    assert totals(which)["reversed_kept"] == 0


# Known unsupported constructions: listed with reasons rather than weakening the per-meeting check.
# (m15, Telugu "Final ga, campaign December 5 nunchi start avutundi", was listed here; R3 accepts "final ga" only with a
# first person plural verb or a dated future, which keeps the sequence-marker reading out and now finds this decision.)
XFAIL: dict[str, str] = {
    "d13": "An unattributed proposal followed by 'I agree': the extractor cannot verify that the two speakers differ (the "
           "unattributed line may be the same person), so the proposal is kept as a proposal, not a ratified decision.",
}


@pytest.mark.parametrize("which,mid", [(w, m["id"]) for w in ("dev", "dev2", "dev3", "dev4", "dev5-dev") for m in meetings(w)])
def test_meeting_exact(which, mid, request):
    if mid in XFAIL:
        request.node.add_marker(pytest.mark.xfail(reason=XFAIL[mid], strict=True))
    e = totals(which)["per_meeting"][mid]
    assert e["problems"] == [] and e["reversed_kept"] == []


@pytest.mark.parametrize("which", ["dev3", "dev4"])
def test_lifecycle_targets_on_the_lifecycle_sets(which):
    """Engineering targets (synthetic): decisions P >= 0.90 / R >= 0.80, actions P/R >= 0.90, lifecycle status and the
    replacing line right, no withdrawn or superseded decision reported as current, nothing invented or unsupported."""
    r = report(which)
    assert r["decision_P"] >= 0.9 and r["decision_R"] >= 0.8 and r["action_P"] >= 0.9 and r["action_R"] >= 0.9, r
    assert r["lifecycle_accuracy"] >= 0.95 and r["withdrawn_retained"] == 0 and r["false_active_decisions"] == 0, r
    assert r["invented_owners"] == 0 and r["invented_deadlines"] == 0 and r["unsupported_decisions"] == 0, r


def test_dev3_and_dev4_cover_every_lifecycle_family_and_language():
    for which in ("dev3", "dev4"):
        ms = meetings(which)
        assert {"en", "hi-en", "te-en"} <= {m["lang"] for m in ms}
        for m in ms:
            t, n = m["truth"], len(m["utterances"])
            assert all(1 <= i <= n for i in t["decisions"] + t["reversed"] + [a["u"] for a in t["actions"]]), m["id"]
            assert {lc["u"] for lc in t.get("lifecycle", [])} == set(t["reversed"]), m["id"]
    statuses = {lc["status"] for w in ("dev3", "dev4") for m in meetings(w) for lc in m["truth"].get("lifecycle", [])}
    assert statuses == {"withdrawn", "superseded"}


def test_every_decision_and_action_carries_source_evidence():
    for m in meetings("dev") + meetings("holdout") + meetings("dev2") + meetings("dev5") + sum((meetings(f"dev{k}") for k in range(6, 10)), []):
        out = run(m)
        texts = {i + 1: (spk, text) for i, (spk, text) in enumerate(m["utterances"])}
        for x in out["decisions"] + out["action_items"] + out["open_questions"]:
            spk, text = texts[x["utterance_id"]]
            assert x["text"] in text  # the evidence is a verbatim sentence of that utterance
            assert x["speaker"] == (spk or "Unknown speaker")
        for a in out["action_items"]:
            assert (a["owner"] is None) == (a["owner_evidence"] is None)


def report(which: str) -> dict:
    """The evaluation report for one set (aggregates only; per-item problems are returned separately)."""
    t = totals(which)
    sc = t["scores"]
    ratio = lambda a, b: round(a / b, 3) if b else None
    return {"set": which, "meetings": len(meetings(which)),
            "decision_P": sc["decisions"]["precision"], "decision_R": sc["decisions"]["recall"],
            "decision_P_strict": ratio(t["strict_tp"], t["pred_decisions"]) or 0.0 if t["pred_decisions"] else 1.0,
            "decision_R_strict": ratio(t["strict_tp"], t["gold_decisions"]) or 0.0 if t["gold_decisions"] else 1.0,
            "action_P": sc["actions"]["precision"], "action_R": sc["actions"]["recall"],
            "owner_accuracy": ratio(t["owner_ok"], t["matched_actions"]), "deadline_accuracy": ratio(t["due_ok"], t["matched_actions"]),
            "evidence_attribution": ratio(t["evidence_ok"], t["evidence_n"]), "lifecycle_accuracy": ratio(t["lifecycle_ok"], t["lifecycle_n"]),
            "false_active_decisions": t["false_active"], "withdrawn_retained": t["reversed_kept"],
            "invented_owners": t["invented_owner"], "invented_deadlines": t["invented_due"], "unsupported_decisions": t["unsupported"],
            "open_question_P": sc["open_questions"]["precision"], "open_question_R": sc["open_questions"]["recall"],
            # R6: relative deadlines kept as due_text (gold due_text present), blockers by utterance and their links
            "relative_due_R": ratio(t["relative_due_hit"], t["relative_due_n"]),
            "blocker_P": sc[BLOCK]["precision"] if sc[BLOCK]["tp"] + sc[BLOCK]["fp"] + sc[BLOCK]["fn"] else None,
            "blocker_R": sc[BLOCK]["recall"] if sc[BLOCK]["tp"] + sc[BLOCK]["fp"] + sc[BLOCK]["fn"] else None,
            "blocker_links": ratio(t["blocker_links_ok"], t["blocker_links_n"])}


if __name__ == "__main__":
    for which in list(SETS) + list(COND_SETS):
        t = totals(which)
        print(f"== {which} ({len(meetings(which))} meetings)")
        for k, v in t["scores"].items():
            print(f"{k:15s} P={v['precision']:.3f} R={v['recall']:.3f} (tp={v['tp']} fp={v['fp']} fn={v['fn']})")
        print({k: t[k] for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due", "reversed_kept")})
        print("report:", report(which))
        if which in ("holdout", "dev5", "dev5-check"):
            continue  # aggregates only: per-item misses of the held-out set are never printed, so they cannot be tuned on
        for mid, e in t["per_meeting"].items():
            for p in e["problems"]:
                print(f"  {mid}: {p}")
            if e["reversed_kept"]:
                print(f"  {mid}: reversed decision kept {e['reversed_kept']}")
