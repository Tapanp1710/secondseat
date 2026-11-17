"""Round-4 blind evaluation sets (fixtures/*_blind4.*, notes in fixtures/blind4_notes.md): written by a separate author who
never read the engine code, any test or any other fixture, while round 4 was in progress. HELD-OUT: never open, print or
tune against them; never record case ids here. Synthetic text only; no real-world accuracy implied.

Scored by the coordinator only, in aggregate: once on 30b8f7c (before round 4) and on the merged round-4 code (6f1153d,
then the final code after the QA fixes, identical numbers). Nothing was changed in response to these numbers.
  meetings   decisions P 0.833 / R 0.147 -> 0.895 / 0.500   (target P>=0.90, R>=0.80: both NOT met)
             actions   P 0.895 / R 0.607 -> 0.900 / 0.643   (target 0.90 / 0.90: recall NOT met)
             deadlines R 0.75 -> 0.882; owners 1.0 -> 1.0; open questions P 0.778 / R 0.778 -> 0.833 / 0.556 (recall fell)
             withdrawn decisions still current 1 -> 0; invented owners/deadlines 0 -> 0
  negotiations 19/25 -> 19/25
  questions  138/160 (86.25%) -> 147/160 (91.9%; target 95%: NOT met); confidently wrong 11 -> 8
The floors are the final measured values, so any drop is a regression. Same scoring rules as blind3.

Round 5: with the owner's approval the blind4 NEGOTIATIONS (kirana_negotiations_blind4.txt only) are DEVELOPMENT data: the six
failing cases were inspected and their failure categories fixed generally (tests/test_sunday_r5_kirana.py), so the
negotiation number no longer measures held-out accuracy. Negotiations 19/25 -> 24/25. The remaining case expects a bare
"Ok done" about one product to accept another product's earlier, unaddressed quote; the documented rule (a bare acceptance
covers only the offers of the turn it answers) does not, so it is reported, not changed. The blind4 meetings and questions
stay held-out."""
from __future__ import annotations

import json
from pathlib import Path

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind4", FIXTURES / "wovenwhale_meetings_blind4.json")

MEETING_FLOORS = {"decisions": (0.89, 0.5), "actions": (0.9, 0.64), "owners": (1.0, 1.0), "deadlines": (1.0, 0.88),
                  "open_questions": (0.83, 0.55)}
MAX_NEGOTIATION_FAILURES = 1  # count-based; raised in round 5 (development data since then)
QUESTION_FLOORS = {"en": 18, "hi-deva": 29, "hi-rom": 26, "mix": 18, "te-rom": 28, "te-tel": 28}
MAX_WRONG_CONFIDENT = 8


def test_blind4_meetings_meet_their_floors_and_invent_nothing():
    t = ME.totals("blind4")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, cat  # aggregate only: never print per-case details
    assert t["invented_owner"] == 0 and t["invented_due"] == 0 and t["wrong_owner"] == 0 and t["wrong_due"] == 0
    assert t["reversed_kept"] == 0


def test_blind4_negotiations_no_more_failures():
    cases = KF.load(FIXTURES / "kirana_negotiations_blind4.txt")
    assert len(cases) == 25
    failures = sum(1 for c in cases if KF.evaluate(c))
    assert failures <= MAX_NEGOTIATION_FAILURES, failures


@requires_db
def test_blind4_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind4.json").read_text(encoding="utf-8"))
    assert len(qs) == 160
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
