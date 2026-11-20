"""Round 8, Kirana negotiation analysis (Kaira): explicit number roles with evidence, and the R8.1 commercial rules
(AUTHOR_ADDENDUM_R8.md section A, rules 11-18). Steps, hypotheses and before -> after numbers: scratchpad/r8/kir8/STEPS.md.

Development numbers only (dev10-dev19 negotiations, tuned on; not evidence of generalisation). Examples in this file and in
fixtures/kirana_negotiations_r8eng.txt are ENGINEER-WRITTEN minimal examples (labelled as such), not author data.
"""
from __future__ import annotations

import re
import unicodedata

import pytest

from secondseat.sunday.negotiation import NUMBER_ROLES, PRICE_ROLES, NumberRole, Utt, analyse
from test_sunday_kirana_fixtures import CAT, FIXTURES, SKU, evaluate, load

ENG_FILE = FIXTURES.parent / "kirana_negotiations_r8eng.txt"
ENG = load(ENG_FILE)
NONPRICE = {"qty", "qty_rejected", "change_due", "payment", "time", "other"}


def _numbers(path=ENG_FILE) -> dict[str, list[tuple[int, str, str]]]:
    out: dict[str, list] = {}
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            cur = line[3:].split()[0]
        elif cur and line.startswith("# numbers:"):
            out[cur] = [(int(u), tok, role) for u, tok, role in re.findall(r'u(\d+):"([^"]+)"=(\w+)', line)]
    return out


NUMS = _numbers()


def run(turns, ended=True):
    """turns: [(role letter, text)] with C / S / U<conf>."""
    us = []
    for i, (who, text) in enumerate(turns, start=1):
        if who == "C":
            us.append(Utt(i, "customer", text))
        elif who == "S":
            us.append(Utt(i, "shopkeeper", text))
        else:
            us.append(Utt(i, "unknown", text, float(who[1:])))
    return analyse(us, CAT, ended=ended)


def _case_analysis(c):
    return analyse([Utt(i + 1, r, t, conf) for i, (r, t, conf) in enumerate(c.turns)], CAT, ended=c.ended)


def _fold(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def role_mismatches(c) -> list[str]:
    """Every annotated number whose engine role differs (any price role matches any price role) or that the engine did
    not report. Annotated tokens are matched to ``NumberRole.text`` in order within the utterance."""
    a = _case_analysis(c)
    pool = {}
    for r in a.number_roles:
        pool.setdefault(r.utterance_id, []).append(r)
    errs = []
    for u, tok, role in NUMS.get(c.id, []):
        cands = [r for r in pool.get(u, []) if _fold(r.text) == _fold(tok)]
        if not cands:
            errs.append(f"u{u} {tok!r}: not reported ({[(r.text, r.role) for r in pool.get(u, [])]})")
            continue
        r = cands[0]
        pool[u].remove(r)
        same = r.role == role or (r.role in PRICE_ROLES and role in PRICE_ROLES | {"price_rejected"})
        if not same:
            errs.append(f"u{u} {tok!r}: expected {role}, got {r.role}")
    return errs


def price_bound_nonprice(c) -> list[str]:
    """The scorer's number-role error (score_r8.py), extended to number words through ``number_roles``: a number
    annotated with a non-price role that the engine bound as a price."""
    a = _case_analysis(c)
    pool = {}
    for r in a.number_roles:
        pool.setdefault(r.utterance_id, []).append(r)
    bad = []
    for u, tok, role in NUMS.get(c.id, []):
        if role not in NONPRICE:
            continue
        cands = [r for r in pool.get(u, []) if _fold(r.text) == _fold(tok)]
        if cands:
            r = cands[0]
            pool[u].remove(r)
            if r.role in PRICE_ROLES:
                bad.append(f"u{u} {tok!r} ({role}) bound as {r.role}")
    return bad


# --------------------------------------------------------------------------- step 1: the number-role schema
def test_number_role_schema_and_evidence_are_exact():
    a = run([("C", "Aloo 3 kilo, kitne ka?"), ("S", "40 kilo."), ("C", "Theek hai, 100 ka chhutta dena.")])
    assert a.number_roles and all(isinstance(r, NumberRole) for r in a.number_roles)
    texts = {1: "Aloo 3 kilo, kitne ka?", 2: "40 kilo.", 3: "Theek hai, 100 ka chhutta dena."}
    for r in a.number_roles:
        assert r.role in NUMBER_ROLES
        assert r.exact and r.text in texts[r.utterance_id]
    got = [(r.utterance_id, r.text, r.role) for r in a.number_roles]
    assert got == [(1, "3", "qty"), (2, "40", "unit_price"), (3, "100", "payment")]


def test_number_roles_keep_the_native_script_source():
    # engineer-written: Devanagari and Telugu number words keep their own spelling as evidence, with the romanised reading
    a = run([("C", "दो पैकेट दूध।"), ("S", "अट्ठाईस का एक।")])
    assert [(r.text, r.norm, r.role, r.exact) for r in a.number_roles][:2] == [
        ("दो", "do", "qty", True), ("अट्ठाईस", "atthais", "unit_price", True)]
    a = run([("C", "పాలు రెండు ప్యాకెట్లు."), ("S", "ఒక్కటి ఇరవై ఎనిమిది.")])
    r = [x for x in a.number_roles if x.utterance_id == 2 and x.role == "unit_price"][0]
    assert r.text == "ఇరవై ఎనిమిది" and r.value == "28" and r.exact


def test_number_roles_never_raise_on_odd_input():
    a = analyse([Utt(1, "customer", None), Utt(2, "shopkeeper", "₹ 40"), Utt(3, None, "5 - 6 kilo")], CAT, ended=True)
    assert all(r.role in NUMBER_ROLES for r in a.number_roles)
    assert analyse([], CAT).number_roles == []
