"""Learned dialogue-act proposer for meeting extraction (round 5). It PROPOSES; meeting_extract VALIDATES.

A small softmax-regression head over (a) the local multilingual sentence encoder (encoder.py, e5-small int8) and (b) hashed
character / word n-grams, trained by `models/train_meeting_classifier.py` (deterministic, fixed seed) on development
fixtures only (see that script and docs/sunday/MEETING_CLASSIFIER.md). Weights: a locally built, git-ignored artifact
`meeting_acts.<encoder>.npz` + manifest in the model store (models/store.py; `python scripts/build_kaira_models.py`).

Classes (per sentence): decision (a decision / commitment of the group, or an agreement that takes one), conditional (a
decision that waits on a condition), proposal (a suggestion, not agreed), withdrawal (withdraws or revises a decision),
action (a task someone is asked to do or takes on), question, other (statements, reported speech, hopes, jokes,
hypotheticals, logistics).

What this module never does: create a decision, owner, deadline, agreement or completed action by itself. meeting_extract
uses the probabilities only to (1) route a sentence the rules left as a statement / directive into the existing decision
state machine, behind deterministic validators, (2) keep a conditional sentence out of the decisions, (3) list
mid-confidence sentences as `unresolved_candidates`, and (4) add a task the rules missed when the rules find its owner
or deadline. Owners come only from the explicit-name / first-person rules and
deadlines only from the date parser.

The proposer is opt-in (SUNDAY_MEETING_ACTS=on; see enabled()). When it is off, the encoder is unavailable (SUNDAY_EMBED=off,
files missing) or the artifact is missing / corrupt / built for another encoder or script version (logged once),
`available()` is False and meeting extraction is exactly the rules (rules-only
mode). Inference is deterministic: each sentence is embedded on its
own (the int8 model's dynamic quantisation makes a vector depend on what it is batched with), features are fixed hashes
(crc32), and the head is a fixed matrix product.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import zlib
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

KIND = "meeting_acts"
SCRIPT_VERSION = "meeting-acts/2"
CLASSES = ("decision", "conditional", "proposal", "withdrawal", "action", "question", "other")
HASH_DIM = 1 << 13
_lock = threading.Lock()
_states: dict[str, dict] = {}  # per encoder key
_override: dict = {}  # evaluation only (training / comparison scripts): {"W", "Wh", "mu", "sd", "mode", "thresholds", "embed"}
_hcache: dict[str, np.ndarray] = {}
_H_MAX = 8192
_CLEAN = re.compile(r"[^\w₹%' ]")


def weights_path() -> Path:
    """Where the artifact for the configured encoder is looked up (it may not exist)."""
    from . import encoder
    from .models import store
    return store.paths(KIND, encoder.key() or "unknown")[0]


def _st() -> dict:
    """The verified artifact for the configured encoder (loaded once per encoder and process). Never raises."""
    from . import encoder
    from .models import store
    s = encoder.spec()
    k = s.get("key") or "unknown"
    st = _states.get(k)
    if st is not None:
        return st
    with _lock:
        st = _states.get(k)
        if st is not None:
            return st
        st = {"W": None, "Wh": None, "mu": None, "sd": None, "meta": None, "error": None}
        try:
            z, meta = store.load(KIND, k, script_version=SCRIPT_VERSION,
                                 encoder={"repo": s.get("repo"), "revision": s.get("revision"), "file": s.get("file")})
            d = int(s.get("dim", 0)) if "e" in meta["mode"] else 0
            if (tuple(meta["classes"]) != CLASSES or meta["hash_dim"] != HASH_DIM
                    or z["W"].shape != ((HASH_DIM if "h" in meta["mode"] else 0) + d + 1, len(CLASSES))
                    or z["Wh"].shape != (HASH_DIM + 1, len(CLASSES)) or z["mu"].shape != (d,) or z["sd"].shape != (d,)):
                raise ValueError("weights do not match this module")
            st.update(W=z["W"].astype(np.float32), Wh=z["Wh"].astype(np.float32), mu=z["mu"].astype(np.float32),
                      sd=z["sd"].astype(np.float32), meta=meta)
        except Exception as e:  # never fatal: rules only (store.load logs its own reason once)
            st["error"] = type(e).__name__ + ": " + str(e)[:200]
            log.info("meeting classifier unavailable (%s); rules only", st["error"])
        _states[k] = st
        return st


def enabled() -> bool:
    """Opt-in: SUNDAY_MEETING_ACTS=on. Off by default because, although the development / validation numbers improve, two
    previously passing held-out aggregate floors (holdout decision precision, blind4 open-question precision; run in
    aggregate only, never inspected) fall in model mode (round 5); and in round 6 it lowered decision precision on
    first-sight dev13 with every encoder (acceptance bar P >= 0.90 not met); see docs/sunday/MEETING_CLASSIFIER.md."""
    return os.environ.get("SUNDAY_MEETING_ACTS", "off").lower() in ("on", "1", "true", "yes")


def ready() -> bool:
    """The weights and the sentence encoder are usable (whether or not the proposer is switched on)."""
    if _override:
        return True
    if _st()["W"] is None:
        return False
    from . import encoder
    return encoder.available()


def available() -> bool:
    """True only when the proposer is switched on and both the weights and the sentence encoder are usable."""
    if _override:
        return True
    if not enabled():
        return False
    if _st()["W"] is None:
        return False
    from . import encoder
    return encoder.available()


def meta() -> dict:
    return dict(_st()["meta"] or {})


def thresholds() -> dict:
    if _override:
        return dict(_override["thresholds"])
    return dict((meta().get("thresholds") or {}))


def hash_features(text: str) -> np.ndarray:
    """L2-normalised log counts of hashed character 2-5-grams (word-bounded text) and word uni/bigrams."""
    v = _hcache.get(text)
    if v is not None:
        return v
    t = " " + " ".join(_CLEAN.sub(" ", text.lower().replace("’", "'")).split()) + " "
    idx = []
    for n in (2, 3, 4, 5):
        idx.extend(zlib.crc32(("c" + t[i:i + n]).encode()) & (HASH_DIM - 1) for i in range(len(t) - n + 1))
    w = t.split()
    for i in range(len(w)):
        idx.append(zlib.crc32(("w" + w[i]).encode()) & (HASH_DIM - 1))
        if i + 1 < len(w):
            idx.append(zlib.crc32(("b" + w[i] + " " + w[i + 1]).encode()) & (HASH_DIM - 1))
    v = np.zeros(HASH_DIM, np.float32)
    if idx:
        np.add.at(v, np.asarray(idx, dtype=np.int64), 1.0)
        v = np.log1p(v)
        v /= max(float(np.linalg.norm(v)), 1e-9)
    if len(_hcache) >= _H_MAX:
        _hcache.clear()
    _hcache[text] = v
    return v


def _embed(texts: list[str]) -> np.ndarray:
    from . import encoder
    return encoder.embed(texts, batch=1)  # one text per run: a batch would change the vectors (dynamic int8 quantisation)


def features(texts: list[str], mode: str, mu=None, sd=None, embed=None) -> np.ndarray:
    """Hashed n-grams ("h") and / or standardised sentence embeddings ("e", scaled to unit expected norm), plus a bias."""
    parts = []
    if "h" in mode:
        parts.append(np.vstack([hash_features(t) for t in texts]))
    if "e" in mode:
        parts.append((((embed or _embed)(texts) - mu) / sd / np.sqrt(mu.shape[0])).astype(np.float32))
    X = np.hstack(parts) if parts else np.zeros((len(texts), 0), np.float32)
    return np.hstack([X, np.ones((len(texts), 1), np.float32)])


def softmax(a: np.ndarray) -> np.ndarray:
    a = a - a.max(axis=1, keepdims=True)
    e = np.exp(a)
    return e / e.sum(axis=1, keepdims=True)


def prefilter(texts: list[str]) -> np.ndarray:
    """(n, len(CLASSES)) probabilities from the n-gram-only head (no encoder; about 0.1 ms a sentence). Used only to choose
    which sentences are worth embedding, so the encoder cost stays bounded on long meetings."""
    if not texts:
        return np.zeros((0, len(CLASSES)), np.float32)
    Wh = _override.get("Wh") if _override else _st()["Wh"]
    if Wh is None:  # no n-gram head (no artifact; only reachable with a substituted predict): filter nothing
        return np.ones((len(texts), len(CLASSES)), np.float32)
    return softmax(features(texts, "h") @ Wh)


def predict(texts: list[str]) -> np.ndarray:
    """(n, len(CLASSES)) probabilities from the local artifact (or the evaluation override)."""
    if not texts:
        return np.zeros((0, len(CLASSES)), np.float32)
    if _override:
        o = _override
        return softmax(features(texts, o["mode"], o.get("mu"), o.get("sd"), o.get("embed")) @ o["W"])
    st = _st()
    return softmax(features(texts, st["meta"]["mode"], st["mu"], st["sd"]) @ st["W"])
