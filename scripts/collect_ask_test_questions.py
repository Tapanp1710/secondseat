"""Collect the labelled Ask questions that live inside the development test modules into a fixture the intent trainer reads
(apps/api/secondseat/sunday/fixtures/ask_questions_devtests.json). Sources: tests/test_sunday_reasoning.py QUESTIONS and
tests/test_sunday_h2_multilingual.py CASES / ENGLISH (development data written for earlier rounds). The formerly-blind
DISCLOSED list of test_sunday_r3_lang.py is NOT collected (those lines come from the held-out blind sets 1/2).

Usage (repo root): python scripts/collect_ask_test_questions.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
sys.path[:0] = [str(API), str(API / "tests")]
os.environ.setdefault("DATABASE_URL", "postgresql://ss_api:unused@127.0.0.1:1/none")  # never connected

import test_sunday_h2_multilingual as M  # noqa: E402
import test_sunday_reasoning as R  # noqa: E402

FAMILY = {"hi-deva": "hi-deva", "hi-rom": "hi-rom", "te-tel": "te-tel", "te-script": "te-tel", "te-rom": "te-rom", "mixed": "mixed",
          "mix": "mixed"}
# round-5 convention (decisions across meetings over a period are past decisions; see docs INTELLIGENCE_AND_REASONING.md)
RELABEL = {"what did we decide in meetings last month": "past_decisions"}


def main() -> None:
    out, seen = [], set()

    def add(q: str, intent: str, family: str, source: str) -> None:
        if q in seen:
            return
        seen.add(q)
        intent = RELABEL.get(q, intent)
        out.append({"id": f"dt-{len(out) + 1:03d}", "family": family, "business": "kirana", "question": q, "intent": intent,
                    "source": source})

    for q, intent in R.QUESTIONS:
        add(q, intent, "en", "tests/test_sunday_reasoning.py QUESTIONS")
    for fam, q, intent, *_ in M.CASES:
        add(q, intent, FAMILY.get(fam, fam), "tests/test_sunday_h2_multilingual.py CASES")
    for q, intent in M.ENGLISH:
        add(q, intent, "en", "tests/test_sunday_h2_multilingual.py ENGLISH")
    p = API / "secondseat" / "sunday" / "fixtures" / "ask_questions_devtests.json"
    p.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n]\n", encoding="utf-8", newline="\n")
    print(f"wrote {p} ({len(out)} questions)")


if __name__ == "__main__":
    main()
