"""Round-6 blind evaluation sets (fixtures/*_blind6.*, notes in fixtures/blind6_notes.md): written by a separate author
who read only the round-6 format specification and the seed catalogue (no code, tests, docs or earlier evaluation
examples), every item by hand. HELD-OUT: never open, print or tune against them; never record case ids here.
Synthetic text only; no real-world accuracy implied.

Scored ONCE by the coordinator, in aggregate, after the code was frozen at 7ffadb7, under a protocol written before
scoring: out-of-the-box (no model artifacts), model mode (artifacts built, e5-small, meeting proposer off) and
SUNDAY_EMBED=off. Nothing was changed in response. 95% CIs: meeting-level bootstrap / Wilson.
  meetings (30; 68 gold decisions, 9 conditional, 71 actions, 14 blockers), identical in all three configurations:
    decisions P 0.667 [0.50, 0.83] (20/30)  R 0.294 [0.19, 0.40] (20/68)   target P>=0.90, R>=0.80: NOT met
    actions   P 0.850 [0.77, 0.94] (51/60)  R 0.718 [0.57, 0.85] (51/71)   target 0.90 / 0.90: NOT met
    withdrawn decisions still current 2 (target 0: NOT met); invented owners 0 (met); invented deadlines 0 (met)
    conditional P 1.000 (6/6) R 0.667 (6/9); blockers P 1.000 (4/4) R 0.286 (4/14); open questions P 0.242 / R 0.889
  negotiations 19/25 [0.57, 0.89]                                           target 25/25: NOT met
  questions rules-only 232/240 = 96.7% [0.936, 0.983]; model mode 235/240 = 97.9% [0.952, 0.991];
            confidently wrong 3; non-business scopes 58/60                  target 95%: met
The floors are the measured values, so any drop is a regression; they are not targets."""
from __future__ import annotations

import json
from pathlib import Path

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind6", FIXTURES / "wovenwhale_meetings_blind6.json")

MEETING_FLOORS = {"decisions": (0.66, 0.29), "actions": (0.85, 0.71), "owners": (0.98, 0.98), "deadlines": (1.0, 0.86),
                  "open_questions": (0.24, 0.88), "conditional": (1.0, 0.66), "blockers": (1.0, 0.28)}
MAX_REVERSED_KEPT = 2  # measured; the target is 0 (not met)
MAX_WRONG_OWNER = 1
MAX_NEGOTIATION_FAILURES = 6
QUESTION_FLOORS_RULES_ONLY = {"en": 48, "hi-deva": 35, "hi-rom": 41, "mix": 39, "te-rom": 35, "te-tel": 34}
QUESTION_FLOORS = {**QUESTION_FLOORS_RULES_ONLY, "hi-rom": 43, "mix": 40}
MAX_WRONG_CONFIDENT = 3


def test_blind6_meetings_meet_their_floors():
    t = ME.totals("blind6")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, cat  # aggregate only: never print per-case details
    assert t["invented_owner"] == 0 and t["invented_due"] == 0 and t["wrong_due"] == 0
    assert t["wrong_owner"] <= MAX_WRONG_OWNER
    assert t["reversed_kept"] <= MAX_REVERSED_KEPT


def test_blind6_negotiations_no_more_failures():
    cases = KF.load(FIXTURES / "kirana_negotiations_blind6.txt")
    assert len(cases) == 25
    failures = sum(1 for c in cases if KF.evaluate(c))
    assert failures <= MAX_NEGOTIATION_FAILURES, failures


@requires_db
def test_blind6_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import intent as IC
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind6.json").read_text(encoding="utf-8"))
    assert len(qs) == 240
    floors = QUESTION_FLOORS if IC.model_available() else QUESTION_FLOORS_RULES_ONLY
    right: dict[str, int] = {}
    wrong_confident = 0
    with get_engine().connect() as conn:
        for q in qs:
            set_business(conn, q["business"])
            got = R.classify(conn, q["business"], q["question"])[0]
            conn.rollback()
            ok = got == q["intent"] or (q["intent"] == "clarify" and got in ("unknown", "clarify"))
            right[q["family"]] = right.get(q["family"], 0) + ok
            wrong_confident += (not ok) and q["intent"] != "clarify" and got not in ("unknown", "clarify")
        set_business(conn, None)
    for fam, floor in floors.items():
        assert right.get(fam, 0) >= floor, fam
    assert wrong_confident <= MAX_WRONG_CONFIDENT
