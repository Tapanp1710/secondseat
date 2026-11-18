"""Round-5 blind evaluation sets (fixtures/*_blind5.*, notes in fixtures/blind5_notes.md): written by a separate author
who read only a format specification and the seed catalogue (no code, tests, docs or earlier evaluation examples).
HELD-OUT: never open, print or tune against them; never record case ids here. Synthetic text only.

Scored ONCE by the coordinator, in aggregate, after the code was frozen at c401835, under a protocol written before
scoring (one run per shipped configuration: default = local encoder available, meeting proposer off; rules-only =
SUNDAY_EMBED=off). Nothing was changed in response. 95% CIs: meeting-level bootstrap / Wilson.
  meetings (24; 42 gold decisions, 9 conditional, 52 actions), identical in both configurations:
    decisions P 0.783 [0.63, 0.93] (18/23)  R 0.429 [0.29, 0.60] (18/42)   target P>=0.90, R>=0.80: NOT met
    actions   P 0.850 [0.74, 0.94] (34/40)  R 0.654 [0.49, 0.81] (34/52)   target 0.90 / 0.90: NOT met
    conditional P 1.000 (8/8) R 0.889 (8/9); withdrawn decisions still current 0 (met); invented owners 0 (met);
    invented deadlines 1 (target 0: NOT met); open questions P 0.296 / R 0.615
  negotiations 14/25 [0.37, 0.73]                                           target 25/25: NOT met
  questions default 185/200 = 92.5% [0.880, 0.954]; rules-only 184/200; confidently wrong 12; clarify 32/32
                                                                            target 95%: NOT met
The floors are the measured values, so any drop is a regression; they are not targets."""
from __future__ import annotations

import json
from pathlib import Path

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db


FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind5", FIXTURES / "wovenwhale_meetings_blind5.json")

MEETING_FLOORS = {"decisions": (0.78, 0.42), "actions": (0.85, 0.65), "owners": (1.0, 0.94), "deadlines": (0.94, 0.78),
                  "open_questions": (0.29, 0.61), "conditional": (1.0, 0.88)}
MAX_INVENTED_DUE = 1  # measured; the target is 0 (not met)
MAX_NEGOTIATION_FAILURES = 11
QUESTION_FLOORS = {"en": 38, "hi-deva": 28, "hi-rom": 37, "mix": 28, "te-rom": 27, "te-tel": 27}
QUESTION_FLOORS_RULES_ONLY = {**QUESTION_FLOORS, "hi-rom": 36}
MAX_WRONG_CONFIDENT = 12


def test_blind5_meetings_meet_their_floors():
    t = ME.totals("blind5")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, cat  # aggregate only: never print per-case details
    assert t["invented_owner"] == 0 and t["wrong_owner"] == 0 and t["wrong_due"] == 0
    assert t["invented_due"] <= MAX_INVENTED_DUE
    assert t["reversed_kept"] == 0


def test_blind5_negotiations_no_more_failures():
    cases = KF.load(FIXTURES / "kirana_negotiations_blind5.txt")
    assert len(cases) == 25
    failures = sum(1 for c in cases if KF.evaluate(c))
    assert failures <= MAX_NEGOTIATION_FAILURES, failures


@requires_db
def test_blind5_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind5.json").read_text(encoding="utf-8"))
    assert len(qs) == 200
    # round 6: the learned layer runs only with the encoder AND a built artifact (no weights in git); choose the floors of
    # the configuration actually in use (was encoder.available(), which assumed committed weights)
    from secondseat.sunday import intent as IC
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
