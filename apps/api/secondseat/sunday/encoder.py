"""Optional local sentence encoder for Kaira's classifiers (round 5; configurable in round 6).

Models (both MIT licence, int8-quantised ONNX export `onnx/model_qint8_avx512_vnni.onnx` + `onnx/tokenizer.json`, XLM-R
vocabulary, about 100 languages including Hindi and Telugu scripts; mean-pooled, L2-normalised):

    SUNDAY_EMBED_MODEL=small (default)  intfloat/multilingual-e5-small @ 614241f  118 MB + 17 MB, 384-d
    SUNDAY_EMBED_MODEL=base             intfloat/multilingual-e5-base  @ d128750  279 MB + 17 MB, 768-d

The default stays `small`: on the round-6 first-sight comparison `base` did not beat it by a clear margin (see
docs/sunday/INTELLIGENCE_AND_REASONING.md, Round 6, and docs/sunday/MEETING_CLASSIFIER.md).

Runtime: onnxruntime + tokenizers (CPU only). Inference is local and offline: the files are looked up in
SUNDAY_EMBED_MODEL_DIR or the local Hugging Face cache with `local_files_only=True`; nothing is ever downloaded. The encoder
is OPTIONAL. `available()` is False when the packages or files are missing, when SUNDAY_EMBED=off, when SUNDAY_EMBED_MODEL
names an unknown model, or when loading fails; every caller must then fall back to the deterministic rules. The encoder only
produces vectors; it never decides anything, and no text is logged.
"""
from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

MODEL_FILE = "onnx/model_qint8_avx512_vnni.onnx"
TOKENIZER_FILE = "onnx/tokenizer.json"
SPECS: dict[str, dict] = {
    "small": {"key": "e5-small", "repo": "intfloat/multilingual-e5-small", "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
              "file": MODEL_FILE, "tokenizer": TOKENIZER_FILE, "dim": 384},
    "base": {"key": "e5-base", "repo": "intfloat/multilingual-e5-base", "revision": "d128750597153bb5987e10b1c3493a34e5a4502a",
             "file": MODEL_FILE, "tokenizer": TOKENIZER_FILE, "dim": 768},
}
DEFAULT_MODEL = "small"
# round-5 names, kept for callers: the default model's identity
REPO_ID = SPECS[DEFAULT_MODEL]["repo"]
REVISION = SPECS[DEFAULT_MODEL]["revision"]
DIM = SPECS[DEFAULT_MODEL]["dim"]
MAX_TOKENS = 128
_CACHE_SIZE = 4096

_lock = threading.Lock()
_states: dict[str, dict] = {}
_cache: "OrderedDict[tuple[str, str], np.ndarray]" = OrderedDict()


def model_name() -> str:
    """The configured model: SUNDAY_EMBED_MODEL (small | base), default small."""
    return (os.environ.get("SUNDAY_EMBED_MODEL") or DEFAULT_MODEL).strip().lower()


def spec(name: str | None = None) -> dict:
    """The configured (or named) model's identity: key, repo, revision, file, tokenizer, dim. Unknown name: {}."""
    return dict(SPECS.get(name or model_name(), {}))


def key(name: str | None = None) -> str:
    """Short identity used to name trained artifacts ("e5-small" / "e5-base"); "" for an unknown model."""
    return spec(name).get("key", "")


def dim(name: str | None = None) -> int:
    return int(spec(name).get("dim", 0))


def _disabled() -> bool:
    return os.environ.get("SUNDAY_EMBED", "on").lower() in ("off", "0", "false", "no")


def _model_dir(s: dict) -> Path | None:
    d = os.environ.get("SUNDAY_EMBED_MODEL_DIR")
    if d:
        p = Path(d)
        return p if (p / s["file"]).is_file() and (p / s["tokenizer"]).is_file() else None
    try:
        from huggingface_hub import snapshot_download
        p = Path(snapshot_download(s["repo"], revision=s["revision"], local_files_only=True,
                                   allow_patterns=[s["file"], s["tokenizer"]]))
    except Exception:  # not cached, package missing, offline: the encoder is simply unavailable
        return None
    return p if (p / s["file"]).is_file() and (p / s["tokenizer"]).is_file() else None


def _state(name: str | None = None) -> dict:
    """The loaded state of the configured (or named) model; loads it once. Never raises."""
    name = name or model_name()
    st = _states.get(name)
    if st is not None:
        return st
    with _lock:
        st = _states.get(name)
        if st is not None:
            return st
        st = {"session": None, "tokenizer": None, "inputs": set(), "error": None, "name": name}
        try:
            if _disabled():
                raise RuntimeError("disabled by SUNDAY_EMBED")
            s = SPECS.get(name)
            if s is None:
                raise RuntimeError(f"unknown SUNDAY_EMBED_MODEL {name!r} (expected one of {sorted(SPECS)})")
            d = _model_dir(s)
            if d is None:
                raise RuntimeError(f"model files not found locally ({s['repo']}@{s['revision'][:7]})")
            import onnxruntime as ort
            from tokenizers import Tokenizer
            so = ort.SessionOptions()
            so.intra_op_num_threads = int(os.environ.get("SUNDAY_EMBED_THREADS", "2"))
            so.inter_op_num_threads = 1
            sess = ort.InferenceSession(str(d / s["file"]), sess_options=so, providers=["CPUExecutionProvider"])
            tok = Tokenizer.from_file(str(d / s["tokenizer"]))
            tok.enable_truncation(max_length=MAX_TOKENS)
            tok.enable_padding(pad_id=tok.token_to_id("<pad>") or 1, pad_token="<pad>")
            st.update(session=sess, tokenizer=tok, inputs={i.name for i in sess.get_inputs()})
        except Exception as e:  # never fatal: callers fall back to rules
            st["error"] = type(e).__name__ + ": " + str(e)[:200]
            log.info("kaira encoder unavailable (%s); using rules only", st["error"])
        _states[name] = st
        return st


def available(name: str | None = None) -> bool:
    if _disabled():  # the switch is honoured at call time, also after a model was loaded
        return False
    return _state(name)["session"] is not None


def status(name: str | None = None) -> dict:
    """For health/diagnostics: whether the encoder is in use, and why not."""
    name = name or model_name()
    s = SPECS.get(name, {})
    st = _state(name)
    err = "RuntimeError: disabled by SUNDAY_EMBED" if _disabled() else st["error"]
    return {"available": available(name), "name": name, "model": s.get("repo"), "revision": (s.get("revision") or "")[:7],
            "file": s.get("file"), "dim": s.get("dim"), "error": err}


def _run(st: dict, texts: list[str]) -> np.ndarray:
    tok, sess = st["tokenizer"], st["session"]
    enc = tok.encode_batch(texts)
    ids = np.array([e.ids for e in enc], dtype=np.int64)
    mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
    feeds = {"input_ids": ids, "attention_mask": mask}
    if "token_type_ids" in st["inputs"]:
        feeds["token_type_ids"] = np.zeros_like(ids)
    hidden = sess.run(None, feeds)[0]  # (n, t, dim)
    m = mask[..., None].astype(np.float32)
    v = (hidden * m).sum(1) / np.maximum(m.sum(1), 1e-9)
    return (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)).astype(np.float32)


def embed(texts: list[str], prefix: str = "query: ", batch: int = 32, name: str | None = None) -> np.ndarray:
    """L2-normalised (n, dim) float32 vectors of the configured (or named) model. Raises RuntimeError when unavailable
    (check available() first). Deterministic per text, independent of the other texts in the call; results are cached per
    (model, text) (bounded LRU)."""
    name = name or model_name()
    if not available(name):
        raise RuntimeError("kaira encoder unavailable")
    st = _state(name)
    out = np.zeros((len(texts), SPECS[name]["dim"]), dtype=np.float32)
    todo: list[tuple[int, tuple[str, str]]] = []
    with _lock:
        for i, t in enumerate(texts):
            k = (name, prefix + " ".join((t or "").split()))
            v = _cache.get(k)
            if v is not None:
                _cache.move_to_end(k)
                out[i] = v
            else:
                todo.append((i, k))
    uniq = list(dict.fromkeys(k for _, k in todo))
    vecs: dict[tuple[str, str], np.ndarray] = {}
    # One text per run. The int8 model quantises activations dynamically over the whole input tensor, so a text's vector
    # changed with whatever it was batched with (measured up to 0.02 per component, also at equal token length): the same
    # sentence could score differently, and the cache kept whichever variant came first. `batch` is kept for callers but
    # no longer groups texts.
    for k in uniq:
        vecs[k] = _run(st, [k[1]])[0]
    with _lock:
        for i, k in todo:
            out[i] = vecs[k]
            _cache[k] = vecs[k]
            _cache.move_to_end(k)
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return out
