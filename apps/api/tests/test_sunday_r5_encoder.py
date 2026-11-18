"""Round 5: the optional local sentence encoder (secondseat/sunday/encoder.py).

The encoder must never be required: when it is switched off or its files are missing it reports unavailable, embed()
raises, and nothing is downloaded. When the model is present locally, embeddings are deterministic, normalised and
multilingual. Tests that need the model skip when it is not installed (e.g. CI)."""
from __future__ import annotations

import importlib

import numpy as np
import pytest

from secondseat.sunday import encoder as E


def _fresh(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    mod = importlib.reload(E)
    return mod


def test_switched_off_is_unavailable_and_embed_refuses(monkeypatch):
    mod = _fresh(monkeypatch, SUNDAY_EMBED="off")
    assert mod.available() is False
    assert "disabled" in mod.status()["error"]
    with pytest.raises(RuntimeError):
        mod.embed(["hello"])
    monkeypatch.delenv("SUNDAY_EMBED")
    importlib.reload(E)


def test_missing_model_dir_is_unavailable_without_download(monkeypatch, tmp_path):
    monkeypatch.delenv("SUNDAY_EMBED", raising=False)  # the suite may run with SUNDAY_EMBED=off; test the missing-files path
    mod = _fresh(monkeypatch, SUNDAY_EMBED_MODEL_DIR=str(tmp_path))
    assert mod.available() is False
    assert "not found" in mod.status()["error"]
    monkeypatch.delenv("SUNDAY_EMBED_MODEL_DIR")
    importlib.reload(E)


needs_model = pytest.mark.skipif(not E.available(), reason="local encoder model not installed")


@needs_model
def test_embeddings_are_deterministic_normalised_and_cached():
    s = ["Okay, let's go with Jaipur.", "Sare, 500 metres order cheddam.", "అలాగే, సోమవారం లాంచ్ చేద్దాం.",
         "हम अगले हफ्ते से फ्री शिपिंग बंद कर देंगे।"]
    a = E.embed(s)
    E._cache.clear()
    b = E.embed(s)
    assert a.shape == (4, E.dim()) and a.dtype == np.float32
    assert np.array_equal(a, b)
    assert np.allclose(np.linalg.norm(a, axis=1), 1.0, atol=1e-4)
    c = E.embed(s[:1] + s[:1])  # duplicates and cache hits give the same vectors
    assert np.array_equal(c[0], a[0]) and np.array_equal(c[1], a[0])


@needs_model
def test_empty_and_long_inputs_do_not_crash():
    v = E.embed(["", "x" * 20000, "1," * 4000])
    assert v.shape == (3, E.dim()) and np.isfinite(v).all()
