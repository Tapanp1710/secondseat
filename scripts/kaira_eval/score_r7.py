"""Round-7 set scorer (derived from r6score/score_set.py; adds per-language/per-kind breakdowns, AGREED P/R, optional files).
Score a sealed set ONCE after code freeze. Aggregate output only (no per-case details are printed or saved).
Usage: python blind5_score.py <repo_root> <database_url> <out.json>
Rules (declared before scoring, same as blind3/blind4):
 - meetings: test_sunday_meetings_eval.evaluate (decision_alt, *_optional, and the round-5 "conditional" category as
   implemented by the merged evaluator); tolerant decision score = blind3 rule (ratified_by / decision_alt).
   95% CIs: percentile bootstrap over meetings (5000 resamples, seed 5).
 - questions: intent equality; gold clarify is correct when routed to unknown/clarify; wrong_confident = non-clarify gold
   routed to a different real intent. 95% Wilson intervals.
 - negotiations: test_sunday_kirana_fixtures.evaluate (all expectations must hold). 95% Wilson interval.
"""
import json
import math
import os
import random
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
DB = sys.argv[2]
OUT = Path(sys.argv[3])
NAME = sys.argv[4]
B = Path(sys.argv[5])
os.environ.setdefault("DATABASE_URL", DB)
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("LLM_PROVIDER", "none")
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "apps" / "api" / "tests"))


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def pr(c):
    p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
    r = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
    return p, r


def boot(per, cat, reps=5000, seed=5):
    rnd = random.Random(seed)
    ids = list(per)
    ps, rs = [], []
    for _ in range(reps):
        s = {"tp": 0, "fp": 0, "fn": 0}
        for _ in ids:
            c = per[rnd.choice(ids)]["counts"][cat]
            for f in s:
                s[f] += c[f]
        p, r = pr(s)
        if p is not None:
            ps.append(p)
        if r is not None:
            rs.append(r)
    q = lambda xs: (round(sorted(xs)[int(.025 * len(xs))], 3), round(sorted(xs)[int(.975 * len(xs)) - 1], 3)) if xs else (None, None)
    return q(ps), q(rs)


res = {}
from secondseat.sunday import encoder  # noqa: E402
res["encoder"] = encoder.status()

import test_sunday_meetings_eval as ME  # noqa: E402

ME.SETS[NAME] = B / f"{NAME}_meetings.json"
HAS_M = ME.SETS[NAME].exists()


def meeting_block(t):
    out = {}
    for cat, s in t["scores"].items():
        if cat not in t["per_meeting"][next(iter(t["per_meeting"]))]["counts"]:
            continue
        pci, rci = boot(t["per_meeting"], cat)
        out[cat] = {"tp": s["tp"], "fp": s["fp"], "fn": s["fn"], "precision": s["precision"], "recall": s["recall"],
                    "precision_ci95": pci, "recall_ci95": rci}
    for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due", "reversed_kept", "false_active", "unsupported"):
        if k in t:
            out[k] = t[k]
    return out


if HAS_M:
    strict = ME.totals.__wrapped__(NAME) if hasattr(ME.totals, "__wrapped__") else ME.totals(NAME)
    res["meetings_strict"] = meeting_block(strict)
    orig_run = ME.run


    def tolerant_run(m):
        out = orig_run(m)
        gold = set(m["truth"]["decisions"])
        alt = {int(k): int(v) for k, v in (m.get("decision_alt") or {}).items() if not isinstance(v, list)}
        inv = {}
        for g, p in alt.items():
            inv.setdefault(p, []).append(g)
        for d in out["decisions"]:
            u = d["utterance_id"]
            if u in gold:
                continue
            r = (d.get("ratified_by") or {}).get("utterance_id")
            if r in gold:
                d["utterance_id"] = r
            elif any(g in gold for g in inv.get(u, [])):
                d["utterance_id"] = next(g for g in inv[u] if g in gold)
        return out


    ME.run = tolerant_run
    tol = ME.totals.__wrapped__(NAME) if hasattr(ME.totals, "__wrapped__") else ME.totals(NAME)
    ME.run = orig_run
    res["meetings_tolerant_decisions"] = meeting_block(tol)["decisions"]
    res["meetings_n"] = len(strict["per_meeting"])

    _meta = {m["id"]: m for m in json.loads(ME.SETS[NAME].read_text(encoding="utf-8"))["meetings"]}
    def _grp(keyf):
        g = {}
        for mid, pm in strict["per_meeting"].items():
            for k in keyf(_meta.get(mid, {})):
                for cat in ("decisions", "actions"):
                    c = g.setdefault(k, {}).setdefault(cat, {"tp": 0, "fp": 0, "fn": 0})
                    for f in c:
                        c[f] += pm["counts"][cat][f]
        out = {}
        for k, cats in sorted(g.items()):
            out[k] = {}
            for cat, c in cats.items():
                p, r = pr(c)
                out[k][cat] = {**c, "precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3),
                               "p_ci95": wilson(c["tp"], c["tp"] + c["fp"]), "r_ci95": wilson(c["tp"], c["tp"] + c["fn"])}
        return out
    res["meetings_by_lang"] = _grp(lambda m: [m.get("lang", "?")])
    res["meetings_by_kind"] = _grp(lambda m: (m.get("tags") or {}).get("kind") or ["untagged"])

import test_sunday_kirana_fixtures as KF  # noqa: E402

NEG = B / f"{NAME}_negotiations.txt"
if NEG.exists():
    from secondseat.sunday.negotiation import Utt, analyse
    import re as _re
    _kinds = {}
    _cur = None
    for _l in NEG.read_text(encoding="utf-8").splitlines():
        if _l.startswith("## "):
            _cur = _l[3:].split()[0]
        elif _cur and _l.startswith("# tags:"):
            _m = _re.match(r"# tags: kind=([a-z,]+);", _l)
            _kinds[_cur] = _m.group(1).split(",") if _m else ["untagged"]
    cases = KF.load(NEG)
    ok = 0; langs = {}; kinds = {}; pred = correct = exp_ag = 0
    for c in cases:
        good = not KF.evaluate(c)
        ok += good
        for d, k in ((langs, c.lang),) + tuple((kinds, kk) for kk in _kinds.get(c.id, ["untagged"])):
            d.setdefault(k, [0, 0]); d[k][0] += good; d[k][1] += 1
        an = analyse([Utt(i + 1, r, t, conf) for i, (r, t, conf) in enumerate(c.turns)], KF.CAT, ended=c.ended)
        exp = {KF.SKU[e["sku"]]: e for e in c.expect if e["state"] == "AGREED"}
        exp_ag += len(exp)
        for t in an.transactions:
            if t.state != "AGREED":
                continue
            pred += 1
            e = exp.get(t.product_id)
            if e and all(str(v) == e[k] for k, v in (("unit", t.agreed_price_paise), ("total", t.agreed_total_paise), ("qty", t.qty_milli)) if k in e):
                correct += 1
    res["negotiations"] = {"pass": ok, "total": len(cases), "ci95": wilson(ok, len(cases)),
                           "by_lang": {k: f"{v[0]}/{v[1]}" for k, v in sorted(langs.items())},
                           "by_kind": {k: f"{v[0]}/{v[1]}" for k, v in sorted(kinds.items())},
                           "agreed_pred": pred, "agreed_correct": correct, "agreed_expected": exp_ag,
                           "agreed_precision": round(correct / pred, 3) if pred else None, "agreed_precision_ci95": wilson(correct, pred),
                           "agreed_recall": round(correct / exp_ag, 3) if exp_ag else None, "agreed_recall_ci95": wilson(correct, exp_ag)}

from secondseat.db import get_engine, set_business  # noqa: E402
from secondseat.sunday import reasoning as R  # noqa: E402

QF = B / f"{NAME}_questions.json"
if QF.exists():
    qs = json.loads(QF.read_text(encoding="utf-8"))
    fam, inten, scopes = {}, {}, {}
    wrong_conf = 0
    with get_engine().connect() as conn:
        for q in qs:
            set_business(conn, q["business"])
            got = R.classify(conn, q["business"], q["question"])[0]
            conn.rollback()
            good = got == q["intent"] or (q["intent"] == "clarify" and got in ("unknown", "clarify"))
            for d, k in ((fam, q["family"]), (inten, q["intent"]), (scopes, q.get("scope", "n/a"))):
                d.setdefault(k, [0, 0])
                d[k][0] += good
                d[k][1] += 1
            if not good and q["intent"] != "clarify" and got not in ("unknown", "clarify"):
                wrong_conf += 1
        set_business(conn, None)
    k = sum(v[0] for v in fam.values())
    n = sum(v[1] for v in fam.values())
    res["questions"] = {"all": f"{k}/{n}", "accuracy": round(k / n, 4), "ci95": wilson(k, n),
                        "per_family": {a: {"score": f"{v[0]}/{v[1]}", "ci95": wilson(*v)} for a, v in sorted(fam.items())},
                        "per_intent": {a: f"{v[0]}/{v[1]}" for a, v in sorted(inten.items())},
                        "per_scope": {a: f"{v[0]}/{v[1]}" for a, v in sorted(scopes.items())},
                        "wrong_confident": wrong_conf}
OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
