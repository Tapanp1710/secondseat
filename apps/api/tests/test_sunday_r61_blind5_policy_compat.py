"""POLICY-COMPATIBILITY test for the sealed blind5 negotiation set (round 6.1). It does NOT replace or relax the original
record: `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures` keeps its limit of 11 and stays red.

Why it exists. The blind5 author was told (round-5 author spec, rule 6) that "an acceptance by an unidentified voice (U@)
still counts as AGREED". The round-6 owner policy says the opposite: an unidentified voice can never establish
acceptance. So blind5 expectations of that shape now conflict with an approved product rule.

What was measured (round 6.1, aggregate only; no case was opened, printed or recorded; counts from a script that reads
only two structural flags per case: "has a U@ line" and "has an AGREED expectation"):
  c9ced38 (before the policy): 11 failing of 25 = 1 policy-affected + 10 not policy-affected
  d6a593f (policy introduced) and 7ffadb7 / b442e44: 12 failing = 2 policy-affected + 10 not policy-affected
  exactly one case changed from passing to failing between c9ced38 and d6a593f, none the other way, and that case is
  policy-affected (2 of the 25 cases are policy-affected in total).
Interpretation: an expected policy incompatibility, not a regression in the part of the set the policy cannot touch. This
is consistent with, not proof of, the cause: the set stays sealed, so the individual case was not verified.

This test guards the unaffected part: failures among cases WITHOUT (a U@ line AND an AGREED expectation) must not rise
above the pre-policy count. Never print or record case ids here."""
from __future__ import annotations

from pathlib import Path

import test_sunday_kirana_fixtures as KF

FIXTURE = Path(__file__).resolve().parents[1] / "secondseat" / "sunday" / "fixtures" / "kirana_negotiations_blind5.txt"
MAX_FAILURES_NOT_POLICY_AFFECTED = 10  # measured at c9ced38, before the round-6 unidentified-voice policy
POLICY_AFFECTED_CASES = 2


def _policy_affected() -> dict[str, bool]:
    flags: dict[str, list[bool]] = {}
    cur = None
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            cur = line[3:].split()[0]
            flags[cur] = [False, False]
        elif cur:
            if line.startswith("U@"):
                flags[cur][0] = True
            if line.startswith("expect:") and " AGREED" in line:
                flags[cur][1] = True
    return {k: all(v) for k, v in flags.items()}


def test_blind5_failures_outside_the_policy_conflict_do_not_rise():
    affected = _policy_affected()
    assert sum(affected.values()) == POLICY_AFFECTED_CASES  # the fixture is unchanged (sealed)
    cases = KF.load(FIXTURE)
    assert len(cases) == 25
    unaffected_failures = sum(1 for c in cases if not affected[c.id] and KF.evaluate(c))
    assert unaffected_failures <= MAX_FAILURES_NOT_POLICY_AFFECTED, unaffected_failures  # a count only
