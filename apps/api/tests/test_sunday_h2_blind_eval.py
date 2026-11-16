"""Blind synthetic evaluation sets (fixtures/*_blind.*), written by a separate author WITHOUT reading the extraction code,
before the hardening round's changes were merged. They are held-out measurements: never tune rules against them (the
same rule as wovenwhale_meetings_holdout.json). Synthetic text only; they say nothing about real-world accuracy.

Floors are the values measured after the hardening round, so a drop is a regression. Measured on 6d7e79d (before) and on
the integrated hardening commit (after):
  meetings  decisions P0.333/R0.100 -> P0.600/R0.300; actions P1.0/R0.724 -> P1.0/R0.931; owners 1.0/1.0 -> 1.0/1.0;
            deadlines P1.0/R0.824 -> P1.0/R0.905; open questions P0.786/R1.0 -> P0.786/R1.0; invented owners/deadlines 0 -> 0;
            withdrawn decisions still kept 2 -> 2
  negotiations 6/15 -> 15/15
  questions (intent routing) hi-deva 2/25 -> 22/25, hi-rom 20/25 -> 23/25, te-tel 2/25 -> 19/25, te-rom 21/25 -> 23/25
The decision recall and the 13 misrouted questions are known gaps (see docs/sunday/FINAL_PRODUCT_STATUS.md)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import test_sunday_kirana_fixtures as KF
import test_sunday_meetings_eval as ME
from conftest import requires_db

FIXTURES = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures"
ME.SETS.setdefault("blind", FIXTURES / "wovenwhale_meetings_blind.json")

MEETING_FLOORS = {"decisions": (0.6, 0.3), "actions": (0.95, 0.9), "owners": (1.0, 0.95), "deadlines": (1.0, 0.9),
                  "open_questions": (0.75, 0.95)}
QUESTION_FLOORS = {"hi-deva": 22, "hi-rom": 23, "te-tel": 19, "te-rom": 23}


def test_blind_meetings_meet_their_floors_and_invent_nothing():
    t = ME.totals("blind")
    for cat, (p, r) in MEETING_FLOORS.items():
        s = t["scores"][cat]
        assert s["precision"] >= p and s["recall"] >= r, (cat, s)
    assert t["invented_owner"] == 0 and t["invented_due"] == 0 and t["wrong_owner"] == 0 and t["wrong_due"] == 0
    assert t["reversed_kept"] <= 2


def test_blind_negotiations_all_pass(monkeypatch):
    monkeypatch.setattr(KF, "FIXTURES", FIXTURES / "kirana_negotiations_blind.txt")
    cases = KF.load()
    assert len(cases) == 15
    failures = {c.id: KF.evaluate(c) for c in cases}
    assert {k: v for k, v in failures.items() if v} == {}


@requires_db
def test_blind_questions_route_at_or_above_their_floors():
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    qs = json.loads((FIXTURES / "ask_questions_blind.json").read_text(encoding="utf-8"))
    assert len(qs) == 100
    right: dict[str, int] = {}
    with get_engine().connect() as conn:
        for q in qs:
            set_business(conn, q["business"])
            right[q["family"]] = right.get(q["family"], 0) + (R.classify(conn, q["business"], q["question"])[0] == q["intent"])
            conn.rollback()
        set_business(conn, None)
    for fam, floor in QUESTION_FLOORS.items():
        assert right.get(fam, 0) >= floor, (fam, right)


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__, "-q"])
