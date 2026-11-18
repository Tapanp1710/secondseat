"""Round 6: measure what the learned heads actually contribute (development tool; results in
docs/sunday/MEETING_CLASSIFIER.md and docs/sunday/INTELLIGENCE_AND_REASONING.md, Round 6).

Configurations (heads trained here, in memory, with the committed training scripts' code, hyper-parameters, thresholds and
data; nothing tuned on the validation data):
  Ask       rules | rules + n-gram head | rules + (n-gram + e5-small) heads [shipped design] | rules + (n-gram + e5-base) heads
            (+ encoder-head-only variants, for information)
  Meetings  rules | rules + n-gram head (mode "h") | rules + n-grams + e5-small ("he") | rules + n-grams + e5-base ("he")

Phases:
  validate  train on the development training data (TRAIN_SETS / TRAIN_FILES: old dev sets + round-6 dev12; never dev13),
            score a validation set given by path (dev13: run ONCE, first sight). Aggregate output only.
  cv        leave-one-author-file-out over the training data (each file / set is one author).
  resources per-encoder latency (per sentence, per question, per meeting; >= 20 runs), load time, peak working set,
            determinism hash; run in a fresh process per encoder (`--encoder`).

    python scripts/compare_kaira_models.py validate --db URL --questions Q.json --meetings M.json --out out.json
    python scripts/compare_kaira_models.py cv --db URL --out cv.json
    python scripts/compare_kaira_models.py resources --db URL --encoder small --out res_small.json

Question scoring = the coordinator's scorer: correct when the routed intent equals the gold intent, or gold "clarify" is
routed to unknown / clarify. Meeting scoring = tests/test_sunday_meetings_eval.totals (strict) plus the tolerant decision
rule (ratified_by / decision_alt). 95% intervals: Wilson (questions), percentile bootstrap over meetings (5000, seed 5).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import pickle
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "apps" / "api" / "tests"))
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("LLM_PROVIDER", "none")

import numpy as np  # noqa: E402

CACHE = Path(os.environ.get("KAIRA_EVAL_CACHE", ROOT / "apps" / "api" / ".kaira-models" / "eval-cache"))
ENCODERS = ("small", "base")


# ───────────── helpers ─────────────

def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def _ask_trainer():
    spec = importlib.util.spec_from_file_location("train_ask_intent", ROOT / "scripts" / "train_ask_intent.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EmbCache:
    """Persistent per-encoder vector cache (texts -> vectors), so every configuration and fold reuses the same vectors."""

    def __init__(self, name: str):
        from secondseat.sunday import encoder as E
        self.E, self.name = E, name
        self.path = CACHE / f"emb-{E.key(name)}.pkl"
        self.d: dict = {}
        if self.path.is_file():
            self.d = pickle.loads(self.path.read_bytes())
        self.dirty = False

    def __call__(self, texts, prefix="query: "):
        out = []
        for t in texts:
            k = prefix + " ".join((t or "").split())
            v = self.d.get(k)
            if v is None:
                v = self.E.embed([t], prefix=prefix, name=self.name)[0]
                self.d[k] = v
                self.dirty = True
            out.append(v)
        return np.vstack(out) if out else np.zeros((0, self.E.dim(self.name)), np.float32)

    def save(self):
        if self.dirty:
            CACHE.mkdir(parents=True, exist_ok=True)
            self.path.write_bytes(pickle.dumps(self.d))
            self.dirty = False


# ───────────── Ask ─────────────

ASK_CONFIGS = ("rules", "ngram", "small", "base", "enc_small_only", "enc_base_only")


def _catalogues(db: str, businesses) -> dict:
    os.environ["DATABASE_URL"] = db
    from secondseat.db import get_engine, set_business
    from secondseat.sunday import reasoning as R
    out = {}
    with get_engine().connect() as conn:
        for b in sorted(businesses):
            set_business(conn, b)
            out[b] = R.catalogue(conn, b)
            conn.rollback()
        set_business(conn, None)
    return out


def ask_probs(T, train_qs, val_qs, embs: dict) -> dict:
    """{config: (n, K) probabilities or None} for val_qs, heads trained on train_qs."""
    from secondseat.sunday import intent as IC
    from secondseat.sunday import lang as NL
    norm = lambda qs: [NL.normalise(" ".join(q["question"].split())) for q in qs]  # noqa: E731
    ntr, nva = norm(train_qs), norm(val_qs)
    Xtr = np.stack([IC.ngram_features(n) for n in ntr])
    Xva = np.stack([IC.ngram_features(n) for n in nva])
    ytr = np.array([T.label(q["intent"]) for q in train_qs])
    out = {"rules": None}
    w = T.fit_arrays(Xtr, None, ytr)
    out["ngram"] = T.proba(w, Xva, None)[0]
    for name, emb in embs.items():
        V = lambda ns: emb([t for n in ns for t in IC.encoder_texts(n)]).reshape(len(ns), -1)  # noqa: E731
        w = T.fit_arrays(Xtr, V(ntr), ytr)
        p_ng, p_enc = T.proba(w, Xva, V(nva))
        out[name] = (p_ng + p_enc) / 2
        out[f"enc_{name}_only"] = p_enc
    return out


def ask_score(T, val_qs, cats: dict, probs: dict) -> dict:
    from secondseat.sunday import intent as IC
    from secondseat.sunday import lang as NL
    res = {}
    routed: dict[str, list[str]] = {}
    for cfg, P in probs.items():
        got = []
        for i, q in enumerate(val_qs):
            n = NL.normalise(q["question"])
            r = IC.rules_route(n, cats[q["business"]], q["business"])
            if P is not None:
                r = IC.combine(r, P[i], T.RULES_WEIGHT, T.MARGIN)
            got.append(r.intent)
        routed[cfg] = got
    base = routed["rules"]
    for cfg, got in routed.items():
        fam, scope = {}, {}
        k = wc = ans = ans_ok = bus = bus_ok = nb = nb_ok = 0
        fixed = broken = 0
        for q, g, g0 in zip(val_qs, got, base):
            good = g == q["intent"] or (q["intent"] in ("clarify", "unknown") and g in ("unknown", "clarify"))
            good0 = g0 == q["intent"] or (q["intent"] in ("clarify", "unknown") and g0 in ("unknown", "clarify"))
            fixed += good and not good0
            broken += good0 and not good
            k += good
            for d, key in ((fam, q["family"]), (scope, q.get("scope", "n/a"))):
                d.setdefault(key, [0, 0])
                d[key][0] += good
                d[key][1] += 1
            routed_business = g in IC.BUSINESS_INTENTS
            if routed_business:
                ans += 1
                ans_ok += g == q["intent"]
            if q["intent"] in IC.BUSINESS_INTENTS:
                bus += 1
                bus_ok += g == q["intent"]
            else:
                nb += 1
                nb_ok += good
            if not good and q["intent"] not in ("clarify", "unknown") and g not in ("unknown", "clarify"):
                wc += 1
        n = len(val_qs)
        res[cfg] = {"accuracy": f"{k}/{n}", "acc": round(k / n, 4), "ci95": wilson(k, n),
                    "answered_precision": f"{ans_ok}/{ans}", "answered_precision_ci95": wilson(ans_ok, ans),
                    "business_recall": f"{bus_ok}/{bus}", "business_recall_ci95": wilson(bus_ok, bus),
                    "non_business_held": f"{nb_ok}/{nb}", "wrong_confident": wc,
                    "vs_rules": {"fixed": fixed, "broken": broken},
                    "per_family": {a: {"score": f"{v[0]}/{v[1]}", "ci95": wilson(*v)} for a, v in sorted(fam.items())},
                    "per_scope": {a: f"{v[0]}/{v[1]}" for a, v in sorted(scope.items())}}
    return res


# ───────────── meetings ─────────────

MEET_CONFIGS = ("rules", "ngram", "small", "base")


def _boot(per, cat, reps=5000, seed=5):
    rnd = random.Random(seed)
    ids = list(per)
    ps, rs = [], []
    for _ in range(reps):
        s = {"tp": 0, "fp": 0, "fn": 0}
        for _ in ids:
            c = per[rnd.choice(ids)]["counts"][cat]
            for f in s:
                s[f] += c[f]
        if s["tp"] + s["fp"]:
            ps.append(s["tp"] / (s["tp"] + s["fp"]))
        if s["tp"] + s["fn"]:
            rs.append(s["tp"] / (s["tp"] + s["fn"]))
    q = lambda xs: (round(sorted(xs)[int(.025 * len(xs))], 3), round(sorted(xs)[int(.975 * len(xs)) - 1], 3)) if xs else (None, None)  # noqa: E731
    return q(ps), q(rs)


def _block(t, boot=True):
    out = {}
    first = next(iter(t["per_meeting"]))
    for cat, s in t["scores"].items():
        if cat not in t["per_meeting"][first]["counts"]:
            continue
        d = {"tp": s["tp"], "fp": s["fp"], "fn": s["fn"], "precision": s["precision"], "recall": s["recall"]}
        if boot:
            d["precision_ci95"], d["recall_ci95"] = _boot(t["per_meeting"], cat)
        out[cat] = d
    for k in ("invented_owner", "invented_due", "wrong_owner", "wrong_due", "reversed_kept", "false_active", "unsupported"):
        out[k] = t.get(k)
    return out


def meet_overrides(TM, train_files, embs: dict) -> dict:
    """{config: MC._override dict or None} with heads trained on train_files."""
    rows = TM.instances(train_files)
    out = {"rules": None}
    w = TM.fit(rows, "h")
    out["ngram"] = {"mode": "h", "W": w["W"], "Wh": w["Wh"], "mu": None, "sd": None, "thresholds": dict(TM.THRESHOLDS)}
    for name, emb in embs.items():
        w = TM.fit(rows, "he", embed=emb)
        out[name] = {"mode": "he", "W": w["W"], "Wh": w["Wh"], "mu": w["mu"], "sd": w["sd"], "thresholds": dict(TM.THRESHOLDS),
                     "embed": emb}
    return out


def meet_score(path: Path, name: str, overrides: dict, boot=True) -> dict:
    import test_sunday_meetings_eval as ME
    from secondseat.sunday import meeting_classifier as MC
    ME.SETS[name] = path
    res = {}
    orig = ME.run

    def tolerant_run(m):
        out = orig(m)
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

    for cfg, ov in overrides.items():
        MC._override.clear()
        if ov:
            MC._override.update(ov)
        try:
            ME.totals.cache_clear()
            strict = ME.totals(name)
            ME.run = tolerant_run
            ME.totals.cache_clear()
            tol = ME.totals(name)
        finally:
            ME.run = orig
            ME.totals.cache_clear()
            MC._override.clear()
        res[cfg] = {"strict": _block(strict, boot), "tolerant_decisions": _block(tol, boot)["decisions"],
                    "meetings": len(strict["per_meeting"]),
                    "_counts": {c: strict["scores"][c] for c in ("decisions", "actions")}}
    return res


# ───────────── phases ─────────────

def phase_validate(a) -> dict:
    os.environ.pop("SUNDAY_MEETING_ACTS", None)
    T = _ask_trainer()
    from secondseat.sunday.models import train_meeting_classifier as TM
    embs = {n: EmbCache(n) for n in ENCODERS}
    out = {"phase": "validate", "train_ask_sets": T.TRAIN_SETS, "train_meeting_files": TM.TRAIN_FILES}
    if a.questions:
        val = json.loads(Path(a.questions).read_text(encoding="utf-8"))
        cats = _catalogues(a.db, {q["business"] for q in val})
        tr = T.load(T.TRAIN_SETS)
        out["ask"] = ask_score(T, val, cats, ask_probs(T, tr, val, embs))
        out["ask_n"] = len(val)
    if a.meetings:
        p = Path(a.meetings)
        out["meetings"] = meet_score(p, "val_" + p.stem, meet_overrides(TM, TM.TRAIN_FILES, embs))
    for e in embs.values():
        e.save()
    return out


def phase_cv(a) -> dict:
    os.environ.pop("SUNDAY_MEETING_ACTS", None)
    T = _ask_trainer()
    from secondseat.sunday.models import train_meeting_classifier as TM
    embs = {n: EmbCache(n) for n in ENCODERS}
    out = {"phase": "cv (leave one author file out)"}
    # Ask: leave one question set out
    allq = T.load(T.TRAIN_SETS)
    cats = _catalogues(a.db, {"kirana", "wovenwhale"} | {q.get("business") for q in allq if q.get("business")})
    full = {}
    for s in T.TRAIN_SETS:
        src = json.loads((T.FIXTURES / f"ask_questions_{s}.json").read_text(encoding="utf-8"))
        full[s] = src
    agg: dict = {}
    for s in T.TRAIN_SETS:
        tr = [q for q in allq if q["set"] != s]
        val = [dict(q, family=("mix" if q.get("family") == "mixed" else q.get("family", "?"))) for q in full[s]]
        sc = ask_score(T, val, cats, ask_probs(T, tr, val, embs))
        for cfg, r in sc.items():
            g = agg.setdefault(cfg, {"k": 0, "n": 0, "fixed": 0, "broken": 0, "wc": 0, "ans_ok": 0, "ans": 0, "folds": {}})
            k, n = map(int, r["accuracy"].split("/"))
            ao, an = map(int, r["answered_precision"].split("/"))
            g["k"] += k
            g["n"] += n
            g["ans_ok"] += ao
            g["ans"] += an
            g["wc"] += r["wrong_confident"]
            g["fixed"] += r["vs_rules"]["fixed"]
            g["broken"] += r["vs_rules"]["broken"]
            g["folds"][s] = r["accuracy"]
    out["ask"] = {cfg: {"accuracy": f"{g['k']}/{g['n']}", "ci95": wilson(g["k"], g["n"]),
                        "answered_precision": f"{g['ans_ok']}/{g['ans']}", "wrong_confident": g["wc"],
                        "vs_rules": {"fixed": g["fixed"], "broken": g["broken"]}, "folds": g["folds"]} for cfg, g in agg.items()}
    for e in embs.values():
        e.save()
    # meetings: leave one fixture file out
    magg: dict = {}
    for f in TM.TRAIN_FILES:
        tr = [x for x in TM.TRAIN_FILES if x != f]
        sc = meet_score(TM.FIXTURES / f, "cv_" + f, meet_overrides(TM, tr, embs), boot=False)
        for cfg, r in sc.items():
            g = magg.setdefault(cfg, {c: {"tp": 0, "fp": 0, "fn": 0} for c in ("decisions", "actions")} | {"kept": 0, "inv_due": 0,
                                                                                                         "inv_owner": 0})
            for c in ("decisions", "actions"):
                for k in ("tp", "fp", "fn"):
                    g[c][k] += r["_counts"][c][k]
            g["kept"] += r["strict"]["reversed_kept"]
            g["inv_due"] += r["strict"]["invented_due"]
            g["inv_owner"] += r["strict"]["invented_owner"]
        for e in embs.values():
            e.save()
    pr = lambda c: {**c, "precision": round(c["tp"] / max(1, c["tp"] + c["fp"]), 3), "recall": round(c["tp"] / max(1, c["tp"] + c["fn"]), 3),  # noqa: E731
                    "precision_ci95": wilson(c["tp"], c["tp"] + c["fp"]), "recall_ci95": wilson(c["tp"], c["tp"] + c["fn"])}
    out["meetings"] = {cfg: {"decisions": pr(g["decisions"]), "actions": pr(g["actions"]), "reversed_kept": g["kept"],
                             "invented_due": g["inv_due"], "invented_owner": g["inv_owner"]} for cfg, g in magg.items()}
    return out


def _peak_ws_mb() -> float:
    """Peak working set of this process (Windows; ru_maxrss elsewhere), MB."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        c = PMC()
        c.cb = ctypes.sizeof(PMC)
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        f = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        f.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        f.restype = wintypes.BOOL
        if not f(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return round(c.PeakWorkingSetSize / 2 ** 20, 1), round(c.WorkingSetSize / 2 ** 20, 1)
    except Exception:
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        return round(r, 1), None


def _stats(xs):
    xs = sorted(xs)
    return {"n": len(xs), "median_ms": round(statistics.median(xs) * 1000, 2), "p95_ms": round(xs[int(0.95 * (len(xs) - 1))] * 1000, 2)}


def phase_resources(a) -> dict:
    """Fresh process per encoder (`--encoder small|base|none`). Uses the built artifacts (scripts/build_kaira_models.py)."""
    import datetime as dt
    out = {"phase": "resources", "encoder": a.encoder, "threads": int(os.environ.get("SUNDAY_EMBED_THREADS", "2")),
           "cpu_count": os.cpu_count(), "runs": a.runs}
    if a.encoder == "none":
        os.environ["SUNDAY_EMBED"] = "off"
    else:
        os.environ["SUNDAY_EMBED_MODEL"] = a.encoder
        os.environ["SUNDAY_MEETING_ACTS"] = "on"
    out["ws_start_mb"] = _peak_ws_mb()
    t = time.perf_counter()
    from secondseat.sunday import encoder as E
    from secondseat.sunday import intent as IC
    from secondseat.sunday import lang as NL
    from secondseat.sunday import meeting_classifier as MC
    from secondseat.sunday import meeting_extract as MX
    out["import_s"] = round(time.perf_counter() - t, 2)
    t = time.perf_counter()
    on = a.encoder != "none" and E.available() and IC.model_available() and MC.available()
    out["load_s"] = round(time.perf_counter() - t, 2)
    out["model_in_use"] = on
    out["ws_after_load_mb"] = _peak_ws_mb()
    fx = ROOT / "apps" / "api" / "secondseat" / "sunday" / "fixtures"
    ms = json.loads((fx / "wovenwhale_meetings_dev12.json").read_text(encoding="utf-8"))["meetings"]
    qs = json.loads((fx / "ask_questions_dev12r6.json").read_text(encoding="utf-8"))
    sents = []
    for m in ms:
        for _, text in m["utterances"]:
            if text not in sents:
                sents.append(text)
    sents = sents[:60]
    if on:
        lat = []
        for _ in range(a.runs):
            for s in sents:
                E._cache.clear()
                t = time.perf_counter()
                E.embed([s])
                lat.append(time.perf_counter() - t)
        out["per_sentence_embed"] = _stats(lat)
        E._cache.clear()
        V = np.vstack([E.embed([s]) for s in sents])
        out["determinism_sha256"] = hashlib.sha256(V.tobytes()).hexdigest()[:16]
    cats = _catalogues(a.db, {q["business"] for q in qs})
    qs = qs[:60]
    lat = []
    verdicts = None
    for _ in range(a.runs):
        cur = []
        for q in qs:
            if on:
                E._cache.clear()
            t = time.perf_counter()
            r = IC.classify(NL.normalise(q["question"]), cats[q["business"]], q["business"])
            lat.append(time.perf_counter() - t)
            cur.append(r.intent)
        verdicts = verdicts or cur
        assert cur == verdicts, "question verdicts differ between runs"
    out["per_question_classify"] = _stats(lat)
    lat = []
    ref = None
    for _ in range(a.runs):
        cur = []
        for m in ms[:10]:
            utts = [{"id": i + 1, "speaker": s, "text": tx} for i, (s, tx) in enumerate(m["utterances"])]
            if on:
                E._cache.clear()
            for f in (MX._content_t, MX._ack, MX._values, MX._topic, MX._key, MX._addressee):
                f.cache_clear()
            t = time.perf_counter()
            r = MX.analyse_meeting(utts, dt.date.fromisoformat(m["date"]))
            lat.append(time.perf_counter() - t)
            cur.append(json.dumps(r, sort_keys=True, default=str))
        ref = ref or cur
        assert cur == ref, "meeting outputs differ between runs"
    out["per_meeting_analyse"] = _stats(lat) | {"meetings": 10, "utterances_mean": round(statistics.mean(len(m["utterances"]) for m in ms[:10]), 1)}
    out["deterministic_across_runs"] = True
    out["ws_end_mb"] = _peak_ws_mb()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("validate", "cv", "resources"))
    ap.add_argument("--db", required=True)
    ap.add_argument("--questions")
    ap.add_argument("--meetings")
    ap.add_argument("--encoder", default="small")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.environ["DATABASE_URL"] = a.db
    res = {"validate": phase_validate, "cv": phase_cv, "resources": phase_resources}[a.phase](a)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str)[:20000])


if __name__ == "__main__":
    main()
