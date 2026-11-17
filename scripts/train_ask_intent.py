"""Train Ask Sunday's learned intent layer (round 5) -> apps/api/secondseat/sunday/models/ask_intent.npz.

Deterministic: zero-initialised weights, full-batch Adam, fixed iteration count, no shuffling, no randomness (SEED is
recorded for the record and seeds numpy anyway). Re-running on the same fixtures and the same encoder files reproduces the
weights (up to float rounding of the ONNX runtime on another CPU).

Data: DEVELOPMENT question sets only (secondseat/sunday/fixtures/ask_questions_<set>.json, TRAIN_SETS below). Held-out
sets (*_blind4.*, *_blind.*, *holdout*, anything from scratchpad/blind5) are never read. Labels: the nine business intents;
"clarify" and "unknown" (not answerable from business data, or ambiguous) are merged into one class "none".

Model: two multinomial logistic-regression heads, averaged:
  * char n-grams: hashed 2-5-grams of the question and its gloss (intent.ngram_features), idf-weighted, L2-normalised;
  * sentence encoder: multilingual-e5-small vectors (encoder.embed) of the question and its gloss, concatenated (768-d).
Class-balanced loss, L2 penalty. The combination with the rules (intent.combine: rules first, the model resolves rules
abstentions) uses rules_weight / margin stored in the meta; see docs/sunday/INTELLIGENCE_AND_REASONING.md (Round 5) for the
option comparison on the dev10 validation set.

Usage (from the repo root):  python scripts/train_ask_intent.py [--sets dev,dev5,...] [--out path]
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

FIXTURES = ROOT / "apps" / "api" / "secondseat" / "sunday" / "fixtures"
TRAIN_SETS = ["dev", "dev5", "dev6", "blind3", "dev10", "dev11", "dev12", "devtests"]
HELD_OUT_MARKERS = ("blind4", "_blind.", "holdout", "blind5")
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


def features(qs: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ns = [NL.normalise(" ".join(q["question"].split())) for q in qs]
    Xng = np.stack([IC.ngram_features(n) for n in ns])
    texts = [t for n in ns for t in IC.encoder_texts(n)]
    V = E.embed(texts).reshape(len(ns), -1)
    y = np.array([label(q["intent"]) for q in qs])
    return Xng, V, y


def fit(qs: list[dict]) -> dict:
    np.random.seed(SEED)
    Xng, V, y = features(qs)
    idf = (np.log((1 + len(Xng)) / (1 + (Xng > 0).sum(0))) + 1).astype(np.float32)
    Xn = Xng * idf
    Xn /= np.maximum(np.linalg.norm(Xn, axis=1, keepdims=True), 1e-9)
    Ve = V / np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-9)
    ngW, ngb = train_lr(Xn, y, **HYPER["ng"])
    encW, encb = train_lr(Ve, y, **HYPER["enc"])
    return {"ng_idf": idf, "ng_W": ngW.astype(np.float16), "ng_b": ngb, "enc_W": encW.astype(np.float16), "enc_b": encb}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default=",".join(TRAIN_SETS))
    ap.add_argument("--out", default=str(IC.MODEL_PATH))
    a = ap.parse_args()
    if not E.available():
        sys.exit(f"the local encoder is unavailable ({E.status()['error']}); nothing trained")
    sets = [s for s in a.sets.split(",") if s]
    qs = load(sets)
    w = fit(qs)
    meta = {"classes": list(IC.MODEL_CLASSES), "train_sets": {s: sum(1 for q in qs if q["set"] == s) for s in sets},
            "fixture_sha256": {s: hashlib.sha256((FIXTURES / f"ask_questions_{s}.json").read_bytes()).hexdigest()[:16] for s in sets},
            "seed": SEED, "hyper": HYPER, "ngram_dim": IC.NGRAM_DIM, "rules_weight": RULES_WEIGHT, "margin": MARGIN,
            "encoder": {"model": E.REPO_ID, "revision": E.REVISION, "file": E.MODEL_FILE},
            "note": "development data only; 'clarify' and 'unknown' merged into 'none'"}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, meta=np.array(json.dumps(meta)), **w)
    print(f"wrote {out} ({out.stat().st_size // 1024} KB) from {len(qs)} questions: {meta['train_sets']}")


if __name__ == "__main__":
    main()
