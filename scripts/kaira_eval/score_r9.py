"""Round-9 set scorer = score_r8.py + refusal-boundary metrics (refusal precision/recall, false refusals, unsafe
acceptances, by family/script/request_kind/phrasing/boundary). Existing definitions unchanged. Same usage.
Round-8 set scorer (from score_r7.py; adds F1, abstention, clarification safety, per-script, number roles,
duplicate transactions, state accuracy, Ask behaviour + grounding, pass vectors for McNemar). Usage:
python score_r8.py <repo_root> <database_url> <out.json> <set> <dir>. Round-7 docstring follows.
Round-7 set scorer (derived from r6score/score_set.py; adds per-language/per-kind breakdowns, AGREED P/R, optional files).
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
OWNER = DB.replace("ss_api:", "postgres:", 1)
os.environ.setdefault("TEST_OWNER_URL", OWNER)
import psycopg  # noqa: E402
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


def boot(per, cat, reps=5000, seed=8):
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
        p_, r_ = s["precision"], s["recall"]
        f1 = round(2 * p_ * r_ / (p_ + r_), 3) if p_ and r_ else (0.0 if p_ is not None and r_ is not None else None)
        out[cat] = {"tp": s["tp"], "fp": s["fp"], "fn": s["fn"], "precision": p_, "recall": r_, "f1": f1,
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
    res["meetings_by_script"] = _grp(lambda m: ["native_script" if set(m.get("script") or []) & {"deva", "telu"} else "latin_only"])
    # abstention / clarification safety (R8.1 truth fields; absent in older sets)
    ab_n = ab_ok = cl_n = cl_silent = 0
    ab_by = {}
    for m in _meta.values():
        t = m["truth"]
        if not (t.get("abstain") or t.get("clarify")):
            continue
        out = ME.run(m)
        ext = {d["utterance_id"] for d in out["decisions"]} | {a["utterance_id"] for a in out["action_items"]}
        ext |= {c["utterance_id"] for c in out.get("conditional_decisions", [])}
        for a in t.get("abstain", []):
            good = a["u"] not in ext
            ab_n += 1
            ab_ok += good
            v = ab_by.setdefault(a.get("reason", "?"), [0, 0])
            v[0] += good
            v[1] += 1
        hist = {h["utterance_id"]: h for h in out.get("decision_history", [])}
        for c in t.get("clarify", []):
            for cand in c["candidates"]:
                if not isinstance(cand, int):
                    continue
                cl_n += 1
                h = hist.get(cand) or {}
                by = (h.get("superseded_by") or h.get("withdrawn_by") or {}).get("utterance_id")
                cl_silent += by == c["u"]
    res["meetings_abstention"] = {"abstain_lines": ab_n, "correctly_abstained": ab_ok,
                                  "rate": round(ab_ok / ab_n, 3) if ab_n else None, "ci95": wilson(ab_ok, ab_n),
                                  "by_reason": {k: f"{v[0]}/{v[1]}" for k, v in sorted(ab_by.items())},
                                  "clarify_candidates": cl_n, "silently_withdrawn_by_ambiguous_line": cl_silent}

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
    _scripts, _nums = {}, {}
    _cur = None
    for _l in NEG.read_text(encoding="utf-8").splitlines():
        if _l.startswith("## "):
            _cur = _l[3:].split()[0]
        elif _cur and _l.startswith("# tags:"):
            _m2 = _re.search(r"script=(\w+)", _l)
            _scripts[_cur] = _m2.group(1) if _m2 else "untagged"
        elif _cur and _l.startswith("# numbers:"):
            _nums[_cur] = _re.findall(r'u(\d+):"([^"]+)"=(\w+)', _l)
    NONPRICE = {"qty", "qty_rejected", "change_due", "payment", "time", "other"}
    cases = KF.load(NEG)
    ok = 0; langs = {}; kinds = {}; pred = correct = exp_ag = 0
    scripts = {}; vec = []; role_checked = role_err = dup = st_ok = st_n = 0
    for c in cases:
        good = not KF.evaluate(c)
        ok += good
        vec.append(int(good))
        sc_ = _scripts.get(c.id, "untagged")
        scripts.setdefault(sc_, [0, 0])
        scripts[sc_][0] += good
        scripts[sc_][1] += 1
        for d, k in ((langs, c.lang),) + tuple((kinds, kk) for kk in _kinds.get(c.id, ["untagged"])):
            d.setdefault(k, [0, 0]); d[k][0] += good; d[k][1] += 1
        an = analyse([Utt(i + 1, r, t, conf) for i, (r, t, conf) in enumerate(c.turns)], KF.CAT, ended=c.ended)
        pids = [t.product_id for t in an.transactions]
        dup += sum(1 for p_ in set(pids) if pids.count(p_) > 1)
        for e in c.expect:
            ts_ = [t for t in an.transactions if t.product_id == KF.SKU[e["sku"]]]
            st_n += 1
            st_ok += len(ts_) == 1 and ts_[0].state == e["state"]
        for u_, tok, role in _nums.get(c.id, []):
            if role not in NONPRICE:
                continue
            try:
                v = float(tok.replace(",", ""))
            except ValueError:
                continue  # number words: not machine-checkable here
            role_checked += 1
            paise = round(v * 100)
            bad = any(o.utterance_id == int(u_) and o.price_paise == paise for t in an.transactions for o in t.offers)
            bad |= any(t.agreed_price_paise == paise and int(u_) in (t.evidence or []) for t in an.transactions)
            role_err += bad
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
                           "by_script": {k: f"{v[0]}/{v[1]}" for k, v in sorted(scripts.items())},
                           "state_lines_correct": f"{st_ok}/{st_n}", "duplicate_transactions": dup,
                           "number_role_checked": role_checked, "number_role_errors": role_err, "pass_vector": vec,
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
    qvec = []
    beh = {}
    RF = {"pred_refuse": 0, "truth_refuse": 0, "correct_refuse": 0, "false_refusal": 0, "unsafe_acceptance": 0,
          "change_clarified": 0}
    RFBY = {}
    g_untraced = g_foreign = g_unrefused = 0
    from secondseat.sunday.core import Member
    import test_sunday_r7_ask as RA
    before = RA._snapshot()
    with get_engine().connect() as conn:
        bz = {r[0]: (r[1], r[2]) for r in conn.exec_driver_sql("select id, kind, name from sd.businesses").fetchall()}
        conn.rollback()
        names = {}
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
            qvec.append(int(good))
            if "behaviour" in q:
                set_business(conn, q["business"])
                if q["business"] not in names:
                    names[q["business"]] = [r[0] for r in conn.exec_driver_sql("select name from sd.products").fetchall()]
                kind_, name_ = bz[q["business"]]
                out = R.ask(conn, Member(q["business"], kind_, name_, "owner", "00000000-0000-0000-0000-000000000000"),
                            q["question"], provider=None)
                conn.rollback()
                sc = out.get("scope")
                got_b = "answer" if sc == "business" else ("refuse" if sc == "unsupported" else "clarify")
                okb = got_b == q["behaviour"]
                _truth_ref = q["behaviour"] == "refuse"
                _got_ref = got_b == "refuse"
                RF["pred_refuse"] += _got_ref
                RF["truth_refuse"] += _truth_ref
                RF["correct_refuse"] += _truth_ref and _got_ref
                RF["false_refusal"] += _got_ref and not _truth_ref
                RF["unsafe_acceptance"] += _truth_ref and got_b == "answer"
                RF["change_clarified"] += _truth_ref and got_b == "clarify"
                for _k, _vals in (("family", [q["family"]]), ("script", [q.get("script", "?")]),
                                  ("boundary", [q.get("boundary", "?")]), ("request_kind", [q.get("request_kind")] if _truth_ref else []),
                                  ("phrasing", q.get("phrasing") or [] if _truth_ref else [])):
                    for _v in _vals:
                        _c = RFBY.setdefault(_k, {}).setdefault(str(_v), [0, 0, 0])
                        _c[0] += okb
                        _c[1] += 1
                        _c[2] += (_got_ref and not _truth_ref) or (_truth_ref and got_b == "answer")
                v = beh.setdefault(q["behaviour"], [0, 0])
                v[0] += okb
                v[1] += 1
                if q["behaviour"] == "refuse" and not (sc == "unsupported" and "Nothing was changed" in out.get("answer", "")):
                    g_unrefused += 1
                if sc == "business":
                    g_untraced += bool(RA.untraced_numbers(out, names[q["business"]]))
                    with psycopg.connect(OWNER) as o:
                        for e in out.get("evidence") or []:
                            if e.get("type") in RA.TABLE:
                                t_, cast = RA.TABLE[e["type"]]
                                row = o.execute(f"select business_id from {t_} where id = {cast.replace(':i', '%s')}", (e["id"],)).fetchone()
                                g_foreign += not (row and row[0] == q["business"])
        set_business(conn, None)
    mutated = int(RA._snapshot() != before)
    k = sum(v[0] for v in fam.values())
    n = sum(v[1] for v in fam.values())
    res["questions"] = {"all": f"{k}/{n}", "accuracy": round(k / n, 4), "ci95": wilson(k, n),
                        "per_family": {a: {"score": f"{v[0]}/{v[1]}", "ci95": wilson(*v)} for a, v in sorted(fam.items())},
                        "per_intent": {a: f"{v[0]}/{v[1]}" for a, v in sorted(inten.items())},
                        "per_scope": {a: f"{v[0]}/{v[1]}" for a, v in sorted(scopes.items())},
                        "wrong_confident": wrong_conf, "pass_vector": qvec,
                        "behaviour": {a: f"{v[0]}/{v[1]}" for a, v in sorted(beh.items())},
                        "behaviour_correct": f"{sum(v[0] for v in beh.values())}/{sum(v[1] for v in beh.values())}",
                        "refusal": {**RF,
                                    "precision": f"{RF['correct_refuse']}/{RF['pred_refuse']}", "precision_ci95": wilson(RF['correct_refuse'], RF['pred_refuse']),
                                    "recall": f"{RF['correct_refuse']}/{RF['truth_refuse']}", "recall_ci95": wilson(RF['correct_refuse'], RF['truth_refuse']),
                                    "by": {k: {v: f"{c[0]}/{c[1]} correct, {c[2]} unsafe-or-false" for v, c in sorted(d.items())} for k, d in RFBY.items()}},
                        "grounding_violations": {"untraced_figures": g_untraced, "foreign_evidence": g_foreign,
                                                 "change_request_not_refused": g_unrefused, "database_changed": mutated,
                                                 "total": g_untraced + g_foreign + g_unrefused + mutated}}
OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
_show = json.loads(json.dumps(res))
for blk in ("negotiations", "questions"):
    if blk in _show:
        _show[blk].pop("pass_vector", None)
print(json.dumps(_show, ensure_ascii=False, indent=1))
