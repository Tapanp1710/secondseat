"""Round-7 blind evaluation sets (fixtures/*_blind7.*, notes in fixtures/blind7_notes.md): written by two separate authors
(A7-bm7 meetings; A7-bn7 negotiations and questions) who read only the author spec (docs/sunday/datasets/AUTHOR_SPEC_R6.md),
the round-7 addendum (AUTHOR_ADDENDUM_R7.md) and the seed data block; every item by hand. HELD-OUT: never open, print or
tune against them; never record case ids here. Synthetic text only; no real-world accuracy implied.

Scored ONCE by the coordinator, in aggregate, after the code was frozen at c5c0609, under the protocol written before any
round-7 data existed (docs/sunday/datasets/PROTOCOL_R7.md). Four configurations (no artifacts, model artifacts,
SUNDAY_EMBED=off, base c81f365) gave identical numbers. Nothing was changed in response. 95% CIs: meeting-level bootstrap /
Wilson.
  meetings (30; 71 gold decisions, 9 conditional, 77 actions, 12 blockers):
    decisions P 0.636 [0.48, 0.77] (21/33)  R 0.296 [0.19, 0.41] (21/71)   target P>=0.90, R>=0.80: NOT met
    actions   P 0.907 [0.84, 0.98] (49/54)  R 0.636 [0.52, 0.75] (49/77)   target 0.90 / 0.90: P met (point), R NOT met
    withdrawn decisions still current 4 (target 0: NOT met); invented owners 0 (met); invented deadlines 0 (met)
    conditional P 1.000 (4/4) R 0.444 (4/9); blockers P 0.750 (6/8) R 0.500 (6/12); open questions P 0.234 / R 0.688
  negotiations 17/25 [0.48, 0.83]; AGREED precision 16/17, recall 16/21          target 25/25: NOT met
  questions 55/60 = 91.7% [0.819, 0.964] rules-only and model mode; confidently wrong 1    target 95%: NOT met
The floors are the measured values, so any drop is a regression; they are not targets."""
from __future__ import annotations

import json
from pathlib import Path

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind7", FIXTURES / "wovenwhale_meetings_blind7.json")

MEETING_FLOORS = {"decisions": (0.63, 0.29), "actions": (0.90, 0.63), "open_questions": (0.23, 0.68),
                  "conditional": (1.0, 0.44), "blockers": (0.75, 0.50)}
MAX_REVERSED_KEPT = 4  # measured; the target is 0 (not met)
MAX_NEGOTIATION_FAILURES = 8
QUESTION_FLOORS = {"en": 9, "hi-deva": 9, "hi-rom": 10, "mix": 8, "te-rom": 9, "te-tel": 10}
MAX_WRONG_CONFIDENT = 1


def test_blind7_meetings_meet_their_floors():
    t = ME.totals("blind7")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, cat  # aggregate only: never print per-case details
    assert t["invented_owner"] == 0 and t["invented_due"] == 0 and t["wrong_due"] == 0 and t["wrong_owner"] == 0
    assert t["reversed_kept"] <= MAX_REVERSED_KEPT


def test_blind7_negotiations_no_more_failures():
    cases = KF.load(FIXTURES / "kirana_negotiations_blind7.txt")
    assert len(cases) == 25
    failures = sum(1 for c in cases if KF.evaluate(c))
    assert failures <= MAX_NEGOTIATION_FAILURES, failures


@requires_db
def test_blind7_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind7.json").read_text(encoding="utf-8"))
    assert len(qs) == 60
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
    for fam, floor in QUESTION_FLOORS.items():
        assert right.get(fam, 0) >= floor, fam
    assert wrong_confident <= MAX_WRONG_CONFIDENT
