"""Synthetic multilingual Kirana negotiation fixtures (secondseat/sunday/fixtures/kirana_negotiations.txt) run through the
real negotiation engine with the seeded Kirana catalogue (scripts/seed_sunday.py, local-language aliases included).

Each fixture asserts product, state, quantity, agreed per-unit price and total, whether a human decision is asked for,
and (for unknown speakers) a confidence cap. Hard negatives (inquiry only, walk-away, price quoted but not agreed,
unknown or ambiguous product, out of stock) assert that nothing is agreed. Known-unsupported cases carry an explicit
``xfail:`` reason in the fixture file; their assertions are never weakened.

Per-language accuracy: ``python -m pytest tests/test_sunday_kirana_fixtures.py -q -s -k accuracy`` prints the table.
These are typed transcripts: the numbers measure the text -> negotiation step only, never speech recognition.
"""
from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from secondseat.sunday.negotiation import CatalogueItem, Utt, analyse

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "apps" / "api" / "secondseat" / "sunday" / "fixtures" / "kirana_negotiations.txt"
LANGS = ("en", "hi-rom", "hi", "te-rom", "te", "mix")
ROLE = {"C": "customer", "S": "shopkeeper"}


def _seed_catalogue() -> tuple[list[CatalogueItem], dict[str, int]]:
    spec = importlib.util.spec_from_file_location("_seed_sunday_for_fixtures", ROOT / "scripts" / "seed_sunday.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cat, ids = [], {}
    for i, (sku, name, _cat, unit, price, *_rest, aliases) in enumerate(mod.KIRANA, start=1):
        cat.append(CatalogueItem(i, name, list(aliases), unit, int(price) * 100))
        ids[sku] = i
    return cat, ids


CAT, SKU = _seed_catalogue()


@dataclass
class Case:
    id: str
    title: str
    lang: str
    ended: bool
    turns: list[tuple[str, str, float]] = field(default_factory=list)
    expect: list[dict] = field(default_factory=list)
    none: bool = False
    unresolved: int = 0
    xfail: str | None = None
    overridden: str | None = None  # a round-6 policy override replaced an older expectation (see POLICY_OVERRIDES)


# Round-6 owner policy: "an unidentified speaker can never establish customer acceptance (it stays unagreed, pending
# decision, unresolved)". Older development fixtures (written under the round-3/4 rule "an unknown voice's acceptance is
# AGREED with confidence capped at 0.5") expected AGREED for these cases. The fixture files are never edited; the new
# expectation is applied here, case id -> replacement expect line(s) (same SKU) and the minimum unresolved count. Sealed
# blind files are never overridden. Listed in the round-6 report.
POLICY_OVERRIDES: dict[str, tuple[list[str], int]] = {
    # kirana_negotiations.txt
    "en-10": (["SPC-SUG NEGOTIATING qty=1000 decision=yes agreement=not_agreed"], 1),
    "hi-10": (["VEG-TOM NEGOTIATING qty=2000 decision=yes agreement=not_agreed"], 1),
    "hd-11": (["VEG-GIN NEGOTIATING qty=500 decision=yes agreement=not_agreed"], 1),
    "tr-12": (["SPC-SAL NEGOTIATING qty=1000 decision=yes agreement=not_agreed"], 1),
    "ts-09": (["SPC-SAL NEGOTIATING qty=1000 decision=yes agreement=not_agreed"], 1),
    # a revised price "accepted" only by an unknown voice: still revised and unaccepted, now also not AGREED
    "en-26": (["VEG-TOM NEGOTIATING qty=1000 decision=yes agreement=revised_unaccepted"], 1),
    # kirana_negotiations_dev5.txt
    "tr-d5-05": (["DAI-MLK NEGOTIATING qty=4000 decision=yes agreement=not_agreed"], 1),
    # kirana_negotiations_dev6.txt
    "d6-en-07": (["BAK-BRD NEGOTIATING qty=2000 decision=yes agreement=not_agreed"], 1),
    "d6-cs-04": (["DAI-CUR NEGOTIATING qty=2000 decision=yes agreement=not_agreed"], 1),
    "d6-cs-05": (["VEG-TOM NEGOTIATING qty=1000 decision=yes agreement=revised_unaccepted"], 1),
    # kirana_negotiations_dev10.txt / dev11.txt
    "d10-hi-04": (["FRU-BAN NEGOTIATING qty=2000 decision=yes agreement=not_agreed"], 1),
    "d11-en-05": (["BAK-BRD NEGOTIATING qty=2000 decision=yes agreement=not_agreed"], 1),
}
OVERRIDE_REASON = "round-6 owner policy: an unidentified speaker can never establish customer acceptance"

# Round 8 (scratchpad/r8/PROTOCOL_R8.md, "Annotation conventions applied to older development fixtures"): guideline R8.1
# rule 11 -- a product only named or asked about (no quantity, no price stated for it) is PENDING decision=no. Two older
# development expectations wrote it as "NEGOTIATING decision=no"; the fixtures are never edited, the R8.1 line is applied
# here (case id -> replacement expect line, same SKU). Sealed sets are never overridden.
R8_OVERRIDES: dict[str, list[str]] = {
    "dev13n20": ["SPC-CHL PENDING decision=no"],  # kirana_negotiations_dev13.txt: "Aur lal mirch..." (named only)
    "d18-n21": ["SPC-CHL PENDING decision=no"],  # kirana_negotiations_dev18.txt: "Karam packet kuda undha?" (asked only)
}
R8_OVERRIDE_REASON = "guideline R8.1 rule 11: a product only identified is PENDING (protocol R8 listed override)"


def _expect(val: str) -> dict:
    sku, state, *kv = val.split()
    e = {"sku": sku, "state": state}
    for item in kv:
        key, v = item.split("=")
        e[key] = v
    return e


def load(path: Path = FIXTURES) -> list[Case]:
    cases = _load(path)
    for c in cases:
        if c.id in POLICY_OVERRIDES and "blind" not in path.name.replace("blind3", "").replace("blind4", ""):
            lines, unresolved = POLICY_OVERRIDES[c.id]
            for e in map(_expect, lines):
                c.expect = [x if x["sku"] != e["sku"] else e for x in c.expect]
            c.unresolved = max(c.unresolved, unresolved)
            c.overridden = OVERRIDE_REASON
        if c.id in R8_OVERRIDES and "blind" not in path.name:
            for e in map(_expect, R8_OVERRIDES[c.id]):
                c.expect = [x if x["sku"] != e["sku"] else e for x in c.expect]
            c.overridden = R8_OVERRIDE_REASON
    return cases


def _load(path: Path = FIXTURES) -> list[Case]:
    cases: list[Case] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or (line.startswith("#") and not line.startswith("## ")):
            continue
        if line.startswith("## "):
            head, lang, ended = [x.strip() for x in line[3:].split("|")]
            cid, _, title = head.partition(" ")
            assert lang in LANGS and ended in ("ended=true", "ended=false"), line
            cases.append(Case(cid, title, lang, ended == "ended=true"))
            continue
        c = cases[-1]
        key, _, val = line.partition(":")
        val = val.strip()
        if key in ROLE:
            c.turns.append((ROLE[key], val, 1.0))
        elif key.startswith("U@"):
            c.turns.append(("unknown", val, float(key[2:])))
        elif key == "expect":
            if val == "none":
                c.none = True
                continue
            sku, state, *kv = val.split()
            e = {"sku": sku, "state": state}
            for item in kv:
                k, v = item.split("=")
                e[k] = v
            assert sku in SKU, f"{c.id}: unknown SKU {sku}"
            c.expect.append(e)
        elif key == "unresolved":
            c.unresolved = int(val)
        elif key == "xfail":
            c.xfail = val
        else:
            raise AssertionError(f"bad fixture line: {raw!r}")
    return cases


CASES = load()


def evaluate(c: Case) -> list[str]:
    """Every way the engine's output differs from the fixture (empty list = pass)."""
    us = [Utt(i + 1, r, t, conf) for i, (r, t, conf) in enumerate(c.turns)]
    a = analyse(us, CAT, ended=c.ended)
    errs: list[str] = []
    if any(t.state == "COMPLETED" for t in a.transactions):
        errs.append("a transaction is COMPLETED (agreement is never completion)")
    for t in a.transactions:
        if t.needs_decision and t.state == "AGREED" and not t.evidence:
            errs.append(f"{t.product_name}: agreed without evidence")
        if t.state == "AGREED" and not set(t.evidence) <= {u.id for u in us}:
            errs.append(f"{t.product_name}: evidence cites unknown utterances")
    if len(a.transactions) != len(c.expect):
        errs.append(f"expected {len(c.expect)} transaction(s), got "
                    f"{[(t.product_name, t.state, t.qty_milli, t.agreed_price_paise) for t in a.transactions]}")
    if len(a.unresolved) < c.unresolved:
        errs.append(f"expected >= {c.unresolved} unresolved mention(s), got {a.unresolved}")
    for e in c.expect:
        pid = SKU[e["sku"]]
        ts = [t for t in a.transactions if t.product_id == pid]
        if len(ts) != 1:
            errs.append(f"{e['sku']}: expected one transaction, got {len(ts)}")
            continue
        t = ts[0]
        got = {"state": t.state, "qty": t.qty_milli, "unit": t.agreed_price_paise, "total": t.agreed_total_paise,
               "decision": "yes" if t.needs_decision else "no", "agreement": t.agreement}
        for k in ("state", "qty", "unit", "total", "decision", "agreement"):
            if k in e and str(got[k]) != e[k]:
                errs.append(f"{e['sku']}: {k} expected {e[k]}, got {got[k]} ({t.uncertainty})")
        if e["state"] != "AGREED" and (t.agreed_price_paise is not None or t.agreed_total_paise is not None):
            errs.append(f"{e['sku']}: not agreed but carries an agreed price")
        if "maxconf" in e and t.confidence > float(e["maxconf"]):
            errs.append(f"{e['sku']}: confidence {t.confidence} above cap {e['maxconf']}")
    return errs


def test_fixture_set_is_large_and_covers_every_language():
    assert len(CASES) >= 60
    assert len({c.id for c in CASES}) == len(CASES)
    for lang in LANGS:
        assert sum(c.lang == lang for c in CASES) >= 10, lang
    kinds = " ".join(c.title for c in CASES)
    for needed in ("inquiry only", "walk-away", "no agreement", "two products", "correction", "refuses", "unknown speaker",
                   "not in the catalogue", "ambiguous product", "out of stock", "numbers in words"):
        assert needed in kinds, needed


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(reason=c.xfail, strict=True)] if c.xfail else [])
                                  for c in CASES])
def test_fixture(case: Case):
    errs = evaluate(case)
    assert not errs, f"{case.id} ({case.lang}) {case.title}:\n  " + "\n  ".join(errs)


def test_accuracy_per_language_report():
    """Prints per-language accuracy (run with -s). Fails only if a fixture NOT marked xfail fails (counted by test_fixture
    as well) so the table is always produced."""
    rows = []
    bad = []
    for lang in LANGS:
        cs = [c for c in CASES if c.lang == lang]
        ok = [c for c in cs if not evaluate(c)]
        rows.append((lang, len(ok), len(cs)))
        bad += [c.id for c in cs if c not in ok and not c.xfail]
    total_ok, total = sum(r[1] for r in rows), sum(r[2] for r in rows)
    print("\nKirana negotiation fixtures (synthetic, text only): accuracy per language")
    for lang, ok, n in rows:
        print(f"  {lang:7s} {ok:3d}/{n:<3d} {100 * ok / n:5.1f}%")
    print(f"  {'all':7s} {total_ok:3d}/{total:<3d} {100 * total_ok / total:5.1f}%")
    print("  xfail (known unsupported): " + (", ".join(c.id for c in CASES if c.xfail) or "none"))
    assert not bad, bad


def test_fixture_parser_rejects_nothing_silently():
    text = FIXTURES.read_text(encoding="utf-8")
    assert len(re.findall(r"^## ", text, flags=re.M)) == len(CASES)
    assert all(c.turns and (c.expect or c.none) for c in CASES)
