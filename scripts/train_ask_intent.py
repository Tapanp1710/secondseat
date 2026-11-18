"""Train Ask Kaira's learned intent layer into the local, git-ignored artifact store (round 6: no weights in git):
`ask_intent.<encoder>.npz` + `ask_intent.<encoder>.manifest.json` in SUNDAY_MODEL_DIR (default apps/api/.kaira-models).

Deterministic: zero-initialised weights, full-batch Adam, fixed iteration count, no shuffling, no randomness (SEED is
recorded and seeds numpy anyway); the artifact is written with fixed zip timestamps, so re-running on the same fixtures and
the same encoder files reproduces it byte for byte on the same machine (up to float rounding of the ONNX runtime on another
CPU; the manifest's weights_sha256 shows whether two builds agree).

Data: DEVELOPMENT question sets only (secondseat/sunday/fixtures/ask_questions_<set>.json, TRAIN_SETS below; `dev12r6` is
the round-6 independent dev12 set, stored under that name because `ask_questions_dev12.json` is the round-5 set). Never
read: *_blind4.*, *_blind.*, *holdout*, blind5, and dev13 (the round-6 first-sight validation set). Labels: the nine
business intents; "clarify" and "unknown" (not answerable from business data, or ambiguous) are merged into one class "none".

Model: two multinomial logistic-regression heads, averaged:
  * char n-grams: hashed 2-5-grams of the question and its gloss (intent.ngram_features), idf-weighted, L2-normalised;
  * sentence encoder: multilingual-e5 vectors (encoder.embed; small 384-d or base 768-d, SUNDAY_EMBED_MODEL / --encoder) of
    the question and its gloss, concatenated.
Class-balanced loss, L2 penalty. The combination with the rules (intent.combine: rules first, the model resolves rules
abstentions) uses rules_weight / margin stored in the manifest; see docs/sunday/INTELLIGENCE_AND_REASONING.md (Rounds 5, 6).

Usage (from the repo root):  python scripts/build_kaira_models.py            (everything)
                             python scripts/train_ask_intent.py [--encoder small|base] [--out-dir DIR] [--sets dev,dev5,...]
Needs the local encoder files (no download): see apps/api/requirements-intel.txt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from secondseat.sunday import encoder as E  # noqa: E402
from secondseat.sunday import intent as IC  # noqa: E402
from secondseat.sunday import lang as NL  # noqa: E402
from secondseat.sunday.models import store  # noqa: E402

FIXTURES = ROOT / "apps" / "api" / "secondseat" / "sunday" / "fixtures"
SCRIPT = "scripts/train_ask_intent.py"
TRAIN_SETS = ["dev", "dev5", "dev6", "blind3", "dev10", "dev11", "dev12", "dev12r6", "devtests"]
HELD_OUT_MARKERS = ("blind4", "_blind.", "holdout", "blind5", "dev13")
SEED = 20261117
HYPER = {"ng": {"lam": 1e-5, "iters": 400, "lr": 0.05}, "enc": {"lam": 1e-5, "iters": 400, "lr": 0.05}}
RULES_WEIGHT = 0.2
MARGIN = 0.05


def softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def train_lr(X: np.ndarray, y: np.ndarray, lam: float, iters: int, lr: float) -> tuple[np.ndarray, np.ndarray]:
    K = len(IC.MODEL_CLASSES)
    n, d = X.shape
    W = np.zeros((d, K), np.float32)
    b = np.zeros(K, np.float32)
    cnt = np.bincount(y, minlength=K).astype(np.float32)
    cw = (n / (K * np.maximum(cnt, 1)))[y]  # class-balanced
    Y = np.eye(K, dtype=np.float32)[y]
    mW, vW, mb, vb = np.zeros_like(W), np.zeros_like(W), np.zeros_like(b), np.zeros_like(b)
    for t in range(1, iters + 1):
        G = (softmax(X @ W + b) - Y) * cw[:, None] / n
        gW, gb = X.T @ G + lam * W, G.sum(0)
        for p, g, m, v in ((W, gW, mW, vW), (b, gb, mb, vb)):
            m *= 0.9
            m += 0.1 * g
            v *= 0.999
            v += 0.001 * g * g
            p -= lr * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
    return W, b


def load(sets: list[str]) -> list[dict]:
    out = []
    for s in sets:
        p = FIXTURES / f"ask_questions_{s}.json"
        assert not any(k in p.name for k in HELD_OUT_MARKERS), p
        for q in json.loads(p.read_text(encoding="utf-8")):
            out.append({"set": s, "question": q["question"], "intent": q["intent"]})
    return out


def label(intent: str) -> int:
    return IC.MODEL_CLASSES.index(intent if intent in IC.BUSINESS_INTENTS else "none")


def features(qs: list[dict], encoder: str | None = None) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
    """n-gram features, encoder vectors (None with encoder="none") and labels."""
    ns = [NL.normalise(" ".join(q["question"].split())) for q in qs]
    Xng = np.stack([IC.ngram_features(n) for n in ns])
    V = None
    if encoder != "none":
        texts = [t for n in ns for t in IC.encoder_texts(n)]
        V = E.embed(texts, name=encoder).reshape(len(ns), -1)
    y = np.array([label(q["intent"]) for q in qs])
    return Xng, V, y


def fit_arrays(Xng: np.ndarray, V: np.ndarray | None, y: np.ndarray) -> dict:
    np.random.seed(SEED)
    idf = (np.log((1 + len(Xng)) / (1 + (Xng > 0).sum(0))) + 1).astype(np.float32)
    Xn = Xng * idf
    Xn /= np.maximum(np.linalg.norm(Xn, axis=1, keepdims=True), 1e-9)
    ngW, ngb = train_lr(Xn, y, **HYPER["ng"])
    out = {"ng_idf": idf, "ng_W": ngW.astype(np.float16), "ng_b": ngb}
    if V is not None:
        Ve = V / np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
        encW, encb = train_lr(Ve, y, **HYPER["enc"])
        out.update(enc_W=encW.astype(np.float16), enc_b=encb)
    return out


def proba(w: dict, Xng: np.ndarray, V: np.ndarray | None) -> tuple[np.ndarray, np.ndarray | None]:
    """(n-gram head, encoder head) probabilities, as intent.model_proba computes them per question."""
    x = Xng * w["ng_idf"]
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    p_ng = softmax(x @ w["ng_W"].astype(np.float32) + w["ng_b"])
    if V is None or "enc_W" not in w:
        return p_ng, None
    e = V / np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
    return p_ng, softmax(e @ w["enc_W"].astype(np.float32) + w["enc_b"])


def build(encoder: str | None = None, out_dir: Path | None = None, sets: list[str] = TRAIN_SETS) -> dict:
    name = encoder or E.model_name()
    spec = E.spec(name)
    if not spec:
        raise SystemExit(f"unknown encoder {name!r}")
    if not E.available(name):
        raise SystemExit(f"the local encoder {name} is unavailable ({E.status(name)['error']}); nothing trained")
    qs = load(sets)
    Xng, V, y = features(qs, name)
    w = fit_arrays(Xng, V, y)
    p_ng, p_enc = proba(w, Xng, V)
    acc = lambda p: round(float((p.argmax(1) == y).mean()), 4)  # noqa: E731
    manifest = {
        "script": SCRIPT, "script_version": IC.MODEL_SCRIPT_VERSION, "classes": list(IC.MODEL_CLASSES),
        "training_files": {f"ask_questions_{s}.json": hashlib.sha256((FIXTURES / f"ask_questions_{s}.json").read_bytes()).hexdigest()
                           for s in sets},
        "train_sets": {s: sum(1 for q in qs if q["set"] == s) for s in sets},
        "seed": SEED, "hyper": HYPER, "ngram_dim": IC.NGRAM_DIM, "rules_weight": RULES_WEIGHT, "margin": MARGIN,
        "encoder": {"repo": spec["repo"], "revision": spec["revision"], "file": spec["file"], "dim": spec["dim"]},
        "metrics": {"questions": len(qs), "train_accuracy_ngram": acc(p_ng), "train_accuracy_encoder": acc(p_enc),
                    "train_accuracy_combined": acc((p_ng + p_enc) / 2)},
        "note": "development data only; 'clarify' and 'unknown' merged into 'none'; dev13 held out",
    }
    path = store.write(IC.MODEL_KIND, spec["key"], w, manifest, out_dir)
    return json.loads(store.paths(IC.MODEL_KIND, spec["key"], out_dir)[1].read_text(encoding="utf-8")) | {"path": str(path)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default=",".join(TRAIN_SETS))
    ap.add_argument("--encoder", default=None, help="small | base (default: SUNDAY_EMBED_MODEL or small)")
    ap.add_argument("--out-dir", default=None, help="artifact directory (default: SUNDAY_MODEL_DIR or apps/api/.kaira-models)")
    a = ap.parse_args()
    m = build(a.encoder, Path(a.out_dir) if a.out_dir else None, [s for s in a.sets.split(",") if s])
    print(json.dumps({k: m[k] for k in ("path", "artifact_sha256", "weights_sha256", "train_sets", "metrics")}, indent=1))


if __name__ == "__main__":
    main()
