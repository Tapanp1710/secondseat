"""Round-3 blind evaluation sets (fixtures/*_blind3.*): written by a separate author who never read the engine code, before
any round-3 change was merged. Synthetic text only; no real-world accuracy implied.

ROUND 4: these sets are now DEVELOPMENT data. Their failures were analysed in the open and fixed at the start of round 4,
so their scores (all 1.0 / 25 of 25 / 160 of 160) no longer measure generalisation. The held-out measure is blind4
(test_sunday_r4_blind4_eval.py). The round-3 history below is kept for the record.

Scored three times by the coordinator only (aggregate numbers): on c90a90e (before), after the first round-3 merge, and
after the round-3c generalisation round (final). The floors below are the final measured values, so a drop is a regression.
  meetings   decisions P 0.333/R 0.176 -> 0.700/0.412 -> 0.917/0.647   (engineering target P>=0.90, R>=0.80: recall NOT met)
             actions   P 0.929/R 0.897 -> 0.963/0.897 -> 1.000/0.931   (target 0.90/0.90: met)
             withdrawn decisions still current 5 -> 2 -> 1             (target 0: NOT met); invented owners/deadlines 0 -> 0 -> 0
  negotiations 18/25 -> 21/25 -> 22/25
  questions  126/160 -> 144/160 -> 150/160 (93.75%; target 95%: NOT met); confidently wrong 21 -> 6 -> 4
A ratified decision may be cited on the agreement line (the label) or the proposal line (meeting-level "decision_alt");
"clarify" questions count as correct when routed to unknown/clarify. Both rules were declared before any result was seen."""
from __future__ import annotations

import json
from pathlib import Path

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind3", FIXTURES / "wovenwhale_meetings_blind3.json")

# R4 (blind3 used as development data): decisions 0.917/0.647 -> 1.000/1.000, actions 1.000/0.931 -> 1.000/1.000, open
# questions 0.900/0.818 -> 1.000/1.000, withdrawn decisions kept 1 -> 0. Floors raised accordingly (with a small margin).
MEETING_FLOORS = {"decisions": (0.95, 0.95), "actions": (0.95, 0.95), "owners": (1.0, 0.95), "deadlines": (1.0, 0.95),
                  "open_questions": (0.95, 0.95)}
NEGOTIATIONS_KNOWN_FAILING: set[str] = set()  # round 4: all 25 pass (was {"b3-cs-01", "b3-cs-02", "b3-en-02"})
# round 4 (ques4): the 10 question failures analysed in the open as development data and fixed by class; raised to 160/160, 0
QUESTION_FLOORS = {"en": 20, "hi-deva": 30, "hi-rom": 30, "mix": 20, "te-rom": 30, "te-tel": 30}
MAX_WRONG_CONFIDENT = 0


def test_blind3_meetings_meet_their_floors_and_invent_nothing():
    t = ME.totals("blind3")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, (cat, s)
    assert t["invented_owner"] == 0 and t["invented_due"] == 0 and t["wrong_owner"] == 0 and t["wrong_due"] == 0
    assert t["reversed_kept"] == 0


def test_blind3_negotiations_no_new_failures():
    cases = KF.load(FIXTURES / "kirana_negotiations_blind3.txt")
    assert len(cases) == 25
    failing = {c.id for c in cases if KF.evaluate(c)}
    assert failing <= NEGOTIATIONS_KNOWN_FAILING, failing - NEGOTIATIONS_KNOWN_FAILING


@requires_db
def test_blind3_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind3.json").read_text(encoding="utf-8"))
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
        assert right.get(fam, 0) >= floor, (fam, right)
    assert wrong_confident <= MAX_WRONG_CONFIDENT
