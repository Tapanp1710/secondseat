"""Optional local sentence encoder for Sunday's classifiers (round 5).

Model: intfloat/multilingual-e5-small (MIT licence), int8-quantised ONNX export `onnx/model_qint8_avx512_vnni.onnx`
(118 MB) plus `onnx/tokenizer.json` (17 MB), pinned revision 614241f622f53c4eeff9890bdc4f31cfecc418b3. XLM-R vocabulary,
about 100 languages including Hindi and Telugu scripts; 384-dimensional embeddings, mean-pooled and L2-normalised.

Runtime: onnxruntime + tokenizers (CPU only). Inference is local and offline: the files are looked up in
SUNDAY_EMBED_MODEL_DIR or the local Hugging Face cache with `local_files_only=True`; nothing is ever downloaded at run
time. The encoder is OPTIONAL. `available()` is False when the packages or files are missing, when SUNDAY_EMBED=off, or
when loading fails; every caller must then fall back to the deterministic rules. The encoder only produces vectors; it
never decides anything, and no text is logged.
"""
from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

REPO_ID = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_FILE = "onnx/model_qint8_avx512_vnni.onnx"
TOKENIZER_FILE = "onnx/tokenizer.json"
DIM = 384
MAX_TOKENS = 128
_CACHE_SIZE = 4096

_lock = threading.Lock()
_state: dict = {"loaded": False, "session": None, "tokenizer": None, "error": None}
_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()


def _model_dir() -> Path | None:
    d = os.environ.get("SUNDAY_EMBED_MODEL_DIR")
    if d:
        p = Path(d)
        return p if (p / MODEL_FILE).is_file() and (p / TOKENIZER_FILE).is_file() else None
    try:
        from huggingface_hub import snapshot_download
        p = Path(snapshot_download(REPO_ID, revision=REVISION, local_files_only=True,
                                   allow_patterns=[MODEL_FILE, TOKENIZER_FILE]))
    except Exception:  # not cached, package missing, offline: the encoder is simply unavailable
        return None
    return p if (p / MODEL_FILE).is_file() and (p / TOKENIZER_FILE).is_file() else None


def _load() -> None:
    if _state["loaded"]:
        return
    with _lock:
        if _state["loaded"]:
            return
        try:
            if os.environ.get("SUNDAY_EMBED", "on").lower() in ("off", "0", "false", "no"):
                raise RuntimeError("disabled by SUNDAY_EMBED")
            d = _model_dir()
            if d is None:
                raise RuntimeError("model files not found locally")
            import onnxruntime as ort
            from tokenizers import Tokenizer
            so = ort.SessionOptions()
            so.intra_op_num_threads = int(os.environ.get("SUNDAY_EMBED_THREADS", "2"))
            so.inter_op_num_threads = 1
            sess = ort.InferenceSession(str(d / MODEL_FILE), sess_options=so, providers=["CPUExecutionProvider"])
            tok = Tokenizer.from_file(str(d / TOKENIZER_FILE))
            tok.enable_truncation(max_length=MAX_TOKENS)
            tok.enable_padding(pad_id=tok.token_to_id("<pad>") or 1, pad_token="<pad>")
            _state.update(session=sess, tokenizer=tok, inputs={i.name for i in sess.get_inputs()})
        except Exception as e:  # never fatal: callers fall back to rules
            _state["error"] = type(e).__name__ + ": " + str(e)[:200]
            log.info("sunday encoder unavailable (%s); using rules only", _state["error"])
        _state["loaded"] = True


def available() -> bool:
    _load()
    return _state["session"] is not None


def status() -> dict:
    """For health/diagnostics: whether the encoder is in use, and why not."""
    _load()
    return {"available": _state["session"] is not None, "model": REPO_ID, "revision": REVISION[:7],
            "file": MODEL_FILE, "error": _state["error"]}


def _run(texts: list[str]) -> np.ndarray:
    tok, sess = _state["tokenizer"], _state["session"]
    enc = tok.encode_batch(texts)
    ids = np.array([e.ids for e in enc], dtype=np.int64)
    mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
    feeds = {"input_ids": ids, "attention_mask": mask}
    if "token_type_ids" in _state["inputs"]:
        feeds["token_type_ids"] = np.zeros_like(ids)
    hidden = sess.run(None, feeds)[0]  # (n, t, 384)
    m = mask[..., None].astype(np.float32)
    v = (hidden * m).sum(1) / np.maximum(m.sum(1), 1e-9)
    return (v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)).astype(np.float32)


def embed(texts: list[str], prefix: str = "query: ", batch: int = 32) -> np.ndarray:
    """L2-normalised (n, 384) float32 vectors. Raises RuntimeError when unavailable (check available() first).
    Deterministic per text, independent of the other texts in the call; results are cached per text (bounded LRU)."""
    if not available():
        raise RuntimeError("sunday encoder unavailable")
    out = np.zeros((len(texts), DIM), dtype=np.float32)
    todo: list[tuple[int, str]] = []
    with _lock:
        for i, t in enumerate(texts):
            k = prefix + " ".join((t or "").split())
            v = _cache.get(k)
            if v is not None:
                _cache.move_to_end(k)
                out[i] = v
            else:
                todo.append((i, k))
    # one row per distinct text, in order
    uniq = list(dict.fromkeys(k for _, k in todo))
    vecs: dict[str, np.ndarray] = {}
    # One text per run. The int8 model quantises activations dynamically over the whole input tensor, so a text's vector
    # changed with whatever it was batched with (measured up to 0.02 per component, also at equal token length): the same
    # sentence could score differently, and the cache kept whichever variant came first. `batch` is kept for callers but
    # no longer groups texts.
    for k in uniq:
        vecs[k] = _run([k])[0]
    with _lock:
        for i, k in todo:
            out[i] = vecs[k]
            _cache[k] = vecs[k]
            _cache.move_to_end(k)
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return out
