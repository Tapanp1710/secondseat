"""Train the meeting dialogue-act head (secondseat/sunday/models/meeting_acts.npz). Deterministic: fixed file list, fixed
label derivation, crc32 feature hashing, one-text-per-run sentence embeddings, zero-initialised full-batch Adam for a fixed
number of steps (no sampling; SEED is recorded and seeds numpy only for completeness).

    python -m secondseat.sunday.models.train_meeting_classifier            # from apps/api; needs the local encoder

DATA (development only; see TRAIN_FILES): wovenwhale_meetings_eval.json, _dev2 .. _dev9, _blind3 (development since round
4) and _dev11 (independent author, round 5). NOT used: _dev10 (the round-5 model-selection validation set), _holdout,
_blind, _blind4, anything of blind5.

LABELS, per utterance, derived from each fixture's own truth (first rule that applies):
  decision     truth.decisions and truth.reversed (a decision act when said, even if withdrawn later), and the agreement
               line of a decision_alt pair (an alternative line AFTER the labelled decision)
  proposal     decision_alt lines BEFORE the labelled decision (the proposal it ratifies), truth.proposals(_optional), and
               hard negatives described as a proposal / suggestion / idea / option / counter ("u4 is a suggestion")
  conditional  truth.conditional (dev10 / dev11 schema) and hard negatives described as conditional
  withdrawal   the withdrawing / revising line of a lifecycle entry or of a hard negative "u3 ... withdrawn at u5" (when
               that line is not itself a labelled decision); revisions are folded in here (too few to learn apart)
  action       truth.actions
  question     any other utterance ending in "?"
  other        everything else (statements, reported speech, hopes, jokes, hypotheticals, logistics, deferrals)
decisions_optional and actions_optional lines (ambiguous by the author's own labelling) are left out of training.
Training instances: single-sentence utterances as they are; a multi-sentence utterance as a whole when it carries a label
other than 'other' (which sentence holds the act is not labelled); each sentence of an 'other' utterance on its own.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from secondseat.sunday import meeting_classifier as MC
from secondseat.sunday.meeting_extract import _sentences

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
OUT = Path(__file__).resolve().parent / "meeting_acts.npz"
TRAIN_FILES = ["wovenwhale_meetings_eval.json"] + [f"wovenwhale_meetings_dev{k}.json" for k in range(2, 10)] + \
    ["wovenwhale_meetings_blind3.json", "wovenwhale_meetings_dev11.json"]
FORBIDDEN = re.compile(r"holdout|_blind\.|_blind4|blind5|_dev10")
SEED = 20261117
MODE = "he"          # hashed n-grams + sentence embeddings (chosen on dev10; see docs/sunday/MEETING_CLASSIFIER.md)
LAM = 1e-4           # L2 (both heads)
STEPS = 400
LR = 0.05
THRESHOLDS = {"decision": 0.5, "unresolved": 0.3, "conditional": 0.5, "conditional_marked": 0.15, "veto": 0.1, "settle": 0.0,
              "action": 0.5, "prefilter": 0.3, "max_embed": 128}  # chosen on dev10 (aggregate), see docs/sunday/MEETING_CLASSIFIER.md
_SUB_PROPOSAL = re.compile(r"proposal|suggest|idea|option|counter|floated")


def labels(m: dict) -> dict[int, str]:
    t, lab = m["truth"], {}
    gold = set(t["decisions"]) | set(t.get("reversed", []))
    for g in gold:
        lab[g] = "decision"
    alt: dict[int, set] = {int(k): set(v) for k, v in t.get("decision_alt", {}).items()}
    for k, v in m.get("decision_alt", {}).items():
        alt.setdefault(int(k), set()).update(v if isinstance(v, list) else [v])
    for g, xs in sorted(alt.items()):
        for x in sorted(xs):
            if x not in gold:
                lab.setdefault(x, "proposal" if x < g else "decision")
    for c in t.get("conditional", []):
        u = c["u"] if isinstance(c, dict) else c
        if u not in gold:
            lab.setdefault(u, "conditional")
    for lc in t.get("lifecycle", []):
        if lc.get("by") and lc["by"] not in gold:
            lab.setdefault(lc["by"], "withdrawal")
    for u in t.get("proposals", []) + t.get("proposals_optional", []):
        lab.setdefault(u, "proposal")
    for h in m.get("hard_negatives", []):
        mm = re.match(r"u(\d+)\b(.*)", h)
        if not mm:
            continue
        u, rest = int(mm.group(1)), mm.group(2).lower()
        at = re.search(r"\b(?:at|by)\s+u(\d+)", rest)
        if at and int(at.group(1)) not in gold and re.search(r"withdrawn|reversed|scrapped|dropped|cancel|revised|superseded|"
                                                              r"reduced|replaced|changed", rest):
            lab.setdefault(int(at.group(1)), "withdrawal")
        first = rest.split(";")[0]
        if u not in gold and "conditional" in first and "not a conditional" not in first:
            lab.setdefault(u, "conditional")
        elif u not in gold and _SUB_PROPOSAL.search(first):
            lab.setdefault(u, "proposal")
    for a in t["actions"]:
        lab.setdefault(a["u"], "action")
    skip = set(t.get("decisions_optional", [])) | {a["u"] for a in t.get("actions_optional", []) if a["u"] not in lab}
    for u in skip:
        lab[u] = "_skip"
    return lab


def instances() -> list[tuple[str, str]]:
    rows = []
    for name in TRAIN_FILES:
        assert not FORBIDDEN.search(name), name
        for m in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["meetings"]:
            lab = labels(m)
            for i, (_, text) in enumerate(m["utterances"], 1):
                l = lab.get(i) or ("question" if text.strip().endswith("?") else "other")
                if l == "_skip":
                    continue
                sents = _sentences(text)
                if len(sents) == 1 or l in ("other", "question"):
                    rows += [(s, l if l != "other" or not s.endswith("?") else "question") for s in sents]
                else:
                    rows.append((" ".join(text.split()), l))
    return rows


def train(X: np.ndarray, y: np.ndarray, lam: float = LAM, steps: int = STEPS, lr: float = LR) -> np.ndarray:
    """Class-balanced (square-root inverse frequency) softmax regression, L2, full-batch Adam from zero."""
    k = len(MC.CLASSES)
    cnt = np.bincount(y, minlength=k).astype(np.float64)
    cw = np.where(cnt > 0, (cnt.sum() / np.maximum(cnt, 1) / k) ** 0.5, 0.0)
    sw = cw[y].astype(np.float32)
    sw /= sw.sum()
    W = np.zeros((X.shape[1], k), np.float32)
    m1, m2 = np.zeros_like(W), np.zeros_like(W)
    Y = np.eye(k, dtype=np.float32)[y]
    for t in range(1, steps + 1):
        G = X.T @ ((MC.softmax(X @ W) - Y) * sw[:, None]) + lam * W
        m1 = 0.9 * m1 + 0.1 * G
        m2 = 0.999 * m2 + 0.001 * G * G
        W -= lr * (m1 / (1 - 0.9 ** t)) / (np.sqrt(m2 / (1 - 0.999 ** t)) + 1e-8)
    return W


def main(out: Path = OUT, mode: str = MODE, embed=None) -> dict:
    np.random.seed(SEED)
    rows = instances()
    texts = [t for t, _ in rows]
    y = np.array([MC.CLASSES.index(l) for _, l in rows])
    mu = sd = np.zeros(0, np.float32)
    if "e" in mode:
        E = (embed or MC._embed)(texts)
        mu, sd = E.mean(0).astype(np.float32), (E.std(0) + 1e-6).astype(np.float32)
        emb_lookup = dict(zip(texts, E))
        embed = lambda ts: np.vstack([emb_lookup[t] if t in emb_lookup else MC._embed([t])[0] for t in ts])
    X = MC.features(texts, mode, mu, sd, embed)
    W = train(X, y)
    Wh = train(MC.features(texts, "h"), y)  # the n-gram-only head: the cheap prefilter of the cascade
    meta = {"classes": list(MC.CLASSES), "hash_dim": MC.HASH_DIM, "mode": mode, "lam": LAM, "steps": STEPS, "lr": LR,
            "seed": SEED, "thresholds": THRESHOLDS, "train_files": TRAIN_FILES, "instances": len(rows),
            "label_counts": dict(sorted(Counter(l for _, l in rows).items())), "encoder": "intfloat/multilingual-e5-small@614241f",
            "version": "v1"}
    np.savez_compressed(out, W=W.astype(np.float32), Wh=Wh.astype(np.float32), mu=mu, sd=sd, meta=np.array(json.dumps(meta, sort_keys=True)))
    return meta


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT), indent=1))
