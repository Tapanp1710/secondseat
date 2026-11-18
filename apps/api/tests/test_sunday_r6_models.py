"""Round 6: no model weights in git. Kaira's trained heads are built by committed, deterministic scripts into a local,
git-ignored artifact store (secondseat/sunday/models/store.py) and verified against a manifest at load time; anything
missing, corrupt or mismatched means rules-only behaviour (logged once, never fatal). The encoder is configurable
(SUNDAY_EMBED_MODEL=small|base) and never downloads.

Encoder-free tests run everywhere; tests that train need the local encoder and skip without it."""
from __future__ import annotations

import datetime as dt
import json
import logging
import subprocess
from pathlib import Path

import numpy as np
import pytest

from secondseat.sunday import encoder as E
from secondseat.sunday import intent as IC
from secondseat.sunday import lang as NL
from secondseat.sunday import meeting_classifier as MC
from secondseat.sunday import meeting_extract as MX
from secondseat.sunday.models import store

API = Path(__file__).resolve().parents[1]
REPO = API.parents[1]
ENC = {"repo": "intfloat/multilingual-e5-small", "revision": E.SPECS["small"]["revision"], "file": E.MODEL_FILE}
needs_encoder = pytest.mark.skipif(not E.available("small"), reason="local e5-small encoder not installed (rules-only mode)")


@pytest.fixture
def model_dir(tmp_path, monkeypatch):
    """An empty artifact store; the module-level artifact caches are reset before and after."""
    monkeypatch.setenv("SUNDAY_MODEL_DIR", str(tmp_path))
    monkeypatch.delenv("SUNDAY_EMBED_MODEL", raising=False)
    IC._model_state.clear()
    MC._states.clear()
    store._logged.clear()
    yield tmp_path
    IC._model_state.clear()
    MC._states.clear()


def _write(root, version="t/1", encoder=ENC, **arrays):
    arrays = arrays or {"W": np.arange(6, dtype=np.float32).reshape(2, 3)}
    return store.write("thing", "e5-small", arrays, {"script_version": version, "encoder": encoder}, root)


# ───────────── no weights in git ─────────────

def test_no_model_weights_are_tracked_in_git():
    try:
        out = subprocess.run(["git", "ls-files", "*.npz", "*.onnx", "*.safetensors", "*.pt", "*.bin"], cwd=REPO,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("git not available")
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    assert out.stdout.split() == []
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
    assert "apps/api/.kaira-models/" in ignore and "*.npz" in ignore


def test_default_artifact_dir_is_the_ignored_local_store(monkeypatch):
    monkeypatch.delenv("SUNDAY_MODEL_DIR", raising=False)
    assert store.artifact_dir() == API / ".kaira-models"
    monkeypatch.setenv("SUNDAY_MODEL_DIR", "/somewhere/else")
    assert store.artifact_dir() == Path("/somewhere/else")


# ───────────── the store: manifest checks ─────────────

def test_round_trip_and_byte_identical_rewrite(tmp_path):
    p = _write(tmp_path)
    h1 = store.sha256_file(p)
    _write(tmp_path)
    assert store.sha256_file(p) == h1  # deterministic container: fixed zip timestamps, sorted members
    arrays, m = store.load("thing", "e5-small", script_version="t/1", encoder=ENC, root=tmp_path)
    assert np.array_equal(arrays["W"], np.arange(6, dtype=np.float32).reshape(2, 3))
    assert m["format"] == store.FORMAT and m["artifact_sha256"] == h1 and m["arrays"]["W"]["shape"] == [2, 3]


@pytest.mark.parametrize("damage", ["missing", "corrupt_npz", "replaced_npz", "bad_manifest", "no_manifest", "old_format",
                                    "script_version", "other_encoder", "other_revision"])
def test_unusable_artifacts_are_rejected(tmp_path, damage):
    p = _write(tmp_path)
    man = store.paths("thing", "e5-small", tmp_path)[1]
    m = json.loads(man.read_text(encoding="utf-8"))
    kw = {"script_version": "t/1", "encoder": ENC}
    if damage == "missing":
        p.unlink()
    elif damage == "corrupt_npz":
        p.write_bytes(p.read_bytes()[:40])
    elif damage == "replaced_npz":
        np.savez(p.with_suffix(""), W=np.zeros((2, 3), np.float32))  # a valid npz, but not the one the manifest describes
    elif damage == "bad_manifest":
        man.write_text("{not json", encoding="utf-8")
    elif damage == "no_manifest":
        man.unlink()
    elif damage == "old_format":
        man.write_text(json.dumps(dict(m, format=1)), encoding="utf-8")
    elif damage == "script_version":
        kw["script_version"] = "t/2"
    elif damage == "other_encoder":
        kw["encoder"] = dict(ENC, repo="intfloat/multilingual-e5-base")
    elif damage == "other_revision":
        kw["encoder"] = dict(ENC, revision="0" * 40)
    with pytest.raises(store.ArtifactError):
        store.load("thing", "e5-small", root=tmp_path, **kw)


def test_rejection_is_logged_once(tmp_path, caplog):
    store._logged.clear()
    with caplog.at_level(logging.WARNING, logger=store.log.name):
        for _ in range(3):
            with pytest.raises(store.ArtifactError):
                store.load("absent", "e5-small", script_version="t/1", encoder=ENC, root=tmp_path)
    assert len([r for r in caplog.records if "absent.e5-small" in r.getMessage()]) == 1


# ───────────── runtime: missing / corrupt artifacts -> rules only ─────────────

def test_ask_without_artifact_is_rules_only(model_dir):
    assert IC._load_model() is None and IC.model_available() is False and IC.model_proba(NL.normalise("sales?")) is None
    for q in ("How were sales this week?", "Recipe for dal makhani?", "kal mandi se kya kya lana hai?"):
        n = NL.normalise(q)
        a, b = IC.classify(n, []), IC.rules_route(n, [])
        assert (a.intent, a.reason, a.source) == (b.intent, b.reason, "rules")
    st = IC.model_status()
    assert st["in_use"] is False and "not built" in st["artifact"]["error"]


def test_ask_artifact_with_wrong_shapes_is_ignored(model_dir):
    K = len(IC.MODEL_CLASSES)
    w = {"ng_idf": np.ones(IC.NGRAM_DIM, np.float32), "ng_W": np.zeros((IC.NGRAM_DIM, K), np.float16),
         "ng_b": np.zeros(K, np.float32), "enc_W": np.zeros((5, K), np.float16), "enc_b": np.zeros(K, np.float32)}
    meta = {"script_version": IC.MODEL_SCRIPT_VERSION, "classes": list(IC.MODEL_CLASSES), "rules_weight": 0.2, "margin": 0.05,
            "encoder": {"repo": E.SPECS["small"]["repo"], "revision": E.SPECS["small"]["revision"], "file": E.MODEL_FILE}}
    store.write(IC.MODEL_KIND, "e5-small", w, meta, model_dir)
    assert IC._load_model() is None  # enc_W is not (2 x 384, K): rules only


def test_ask_artifact_for_the_other_encoder_is_not_used(model_dir, monkeypatch):
    K = len(IC.MODEL_CLASSES)
    w = {"ng_idf": np.ones(IC.NGRAM_DIM, np.float32), "ng_W": np.zeros((IC.NGRAM_DIM, K), np.float16),
         "ng_b": np.zeros(K, np.float32), "enc_W": np.zeros((768, K), np.float16), "enc_b": np.zeros(K, np.float32)}
    meta = {"script_version": IC.MODEL_SCRIPT_VERSION, "classes": list(IC.MODEL_CLASSES), "rules_weight": 0.2, "margin": 0.05,
            "encoder": {"repo": E.SPECS["small"]["repo"], "revision": E.SPECS["small"]["revision"], "file": E.MODEL_FILE}}
    store.write(IC.MODEL_KIND, "e5-small", w, meta, model_dir)
    assert IC._load_model() is not None  # a well-formed small artifact (768 = 2 x 384) loads for small
    monkeypatch.setenv("SUNDAY_EMBED_MODEL", "base")
    assert IC._load_model() is None  # ... but there is no base artifact: base runs rules only


def test_meetings_without_artifact_are_rules_only_even_when_switched_on(model_dir, monkeypatch):
    utts = [{"id": 1, "speaker": "Ananya", "text": "We're going with Shiprocket for Pune from Monday."}]
    rules = MX.analyse_meeting(utts, dt.date(2026, 11, 16))
    monkeypatch.setenv("SUNDAY_MEETING_ACTS", "on")
    assert MC.ready() is False and MC.available() is False
    assert MX.analyse_meeting(utts, dt.date(2026, 11, 16)) == rules and "unresolved_candidates" not in rules


def test_meeting_artifact_with_corrupt_weights_is_rules_only(model_dir, monkeypatch):
    d = E.SPECS["small"]["dim"]
    z = {"W": np.zeros((MC.HASH_DIM + d + 1, len(MC.CLASSES)), np.float32), "Wh": np.zeros((MC.HASH_DIM + 1, len(MC.CLASSES)), np.float32),
         "mu": np.zeros(d, np.float32), "sd": np.ones(d, np.float32)}
    meta = {"script_version": MC.SCRIPT_VERSION, "classes": list(MC.CLASSES), "hash_dim": MC.HASH_DIM, "mode": "he",
            "thresholds": {}, "encoder": {"repo": E.SPECS["small"]["repo"], "revision": E.SPECS["small"]["revision"], "file": E.MODEL_FILE}}
    p = store.write(MC.KIND, "e5-small", z, meta, model_dir)
    assert MC._st()["W"] is not None  # well-formed
    MC._states.clear()
    p.write_bytes(b"PK\x03\x04garbage")
    assert MC._st()["W"] is None and "ArtifactError" in MC._st()["error"]
    monkeypatch.setenv("SUNDAY_MEETING_ACTS", "on")
    assert MC.available() is False


# ───────────── encoder configuration ─────────────

def test_encoder_choice_is_configurable_and_unknown_names_mean_rules_only(monkeypatch):
    monkeypatch.delenv("SUNDAY_EMBED", raising=False)
    monkeypatch.delenv("SUNDAY_EMBED_MODEL", raising=False)
    assert E.model_name() == "small" and E.key() == "e5-small" and E.dim() == 384
    monkeypatch.setenv("SUNDAY_EMBED_MODEL", "base")
    assert E.key() == "e5-base" and E.dim() == 768 and E.spec()["revision"].startswith("d128750")
    monkeypatch.setenv("SUNDAY_EMBED_MODEL", "large")
    assert E.available() is False and "unknown SUNDAY_EMBED_MODEL" in E.status()["error"]
    with pytest.raises(RuntimeError):
        E.embed(["hello"])
    assert IC.model_available() is False


def test_encoder_switch_is_honoured_after_loading(monkeypatch):
    monkeypatch.delenv("SUNDAY_EMBED_MODEL", raising=False)
    E.available()
    monkeypatch.setenv("SUNDAY_EMBED", "off")
    assert E.available() is False and IC.model_available() is False and MC.ready() is False


def test_encoder_never_downloads(monkeypatch, tmp_path):
    calls = []
    import huggingface_hub
    real = huggingface_hub.snapshot_download

    def spy(*a, **kw):
        calls.append(kw)
        return real(*a, **kw)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", spy)
    monkeypatch.delenv("SUNDAY_EMBED", raising=False)
    monkeypatch.delenv("SUNDAY_EMBED_MODEL_DIR", raising=False)
    monkeypatch.setitem(E.SPECS, "nowhere", dict(E.SPECS["small"], key="nowhere", repo="intfloat/not-a-cached-model"))
    assert E.available("nowhere") is False
    assert calls and all(c.get("local_files_only") is True for c in calls)
    E._states.pop("nowhere", None)


@pytest.mark.skipif(not E.available("base"), reason="e5-base not in the local cache")
def test_base_encoder_vectors_are_768_d_deterministic_and_batch_independent():
    xs = ["We will go with 1999 for the linen kurta.", "Haan theek hai, yahi karte hain."]
    E._cache.clear()
    a = E.embed(xs, name="base")
    E._cache.clear()
    b = np.vstack([E.embed([x], name="base") for x in xs])
    assert a.shape == (2, 768) and np.array_equal(a, b)


# ───────────── the build scripts (need the encoder) ─────────────

@needs_encoder
def test_ask_build_is_deterministic_and_loads_at_runtime(model_dir, tmp_path_factory, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("train_ask_intent", REPO / "scripts" / "train_ask_intent.py")
    T = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(T)
    other = tmp_path_factory.mktemp("again")
    m1 = T.build("small", model_dir, ["devtests"])
    m2 = T.build("small", other, ["devtests"])
    assert m1["weights_sha256"] == m2["weights_sha256"] and m1["artifact_sha256"] == m2["artifact_sha256"]
    assert m1["training_files"] == {"ask_questions_devtests.json": m1["training_files"]["ask_questions_devtests.json"]}
    assert len(m1["training_files"]["ask_questions_devtests.json"]) == 64  # full sha256
    assert m1["encoder"]["repo"] == "intfloat/multilingual-e5-small" and m1["script_version"] == IC.MODEL_SCRIPT_VERSION
    monkeypatch.delenv("SUNDAY_EMBED", raising=False)
    assert IC.model_available() is True and IC.model_proba(NL.normalise("aaj kitna becha?")).shape == (len(IC.MODEL_CLASSES),)
    # dev13 and the sealed sets can never be training data
    for bad in ("dev13", "blind5", "blind4", "holdout"):
        with pytest.raises(AssertionError):
            T.load([bad])


@needs_encoder
def test_meeting_build_writes_a_manifest_and_loads_at_runtime(model_dir, monkeypatch):
    from secondseat.sunday.models import train_meeting_classifier as TM
    monkeypatch.setattr(TM, "TRAIN_FILES", ["wovenwhale_meetings_dev2.json"])
    m = TM.main(model_dir, "small")
    assert list(m["training_files"]) == ["wovenwhale_meetings_dev2.json"] and m["script_version"] == MC.SCRIPT_VERSION
    assert m["encoder"]["revision"] == E.SPECS["small"]["revision"] and m["metrics"]["instances"] > 50
    monkeypatch.delenv("SUNDAY_EMBED", raising=False)
    assert MC.ready() is True and MC.predict(["We go with Jaipur."]).shape == (1, len(MC.CLASSES))
    with pytest.raises(AssertionError):
        TM.instances(["wovenwhale_meetings_dev13.json"])


def test_model_never_picks_one_of_two_joined_topics():
    # defect (round 6 retrained heads): "discount aur stock batao" names two topics; the rules offer a clarification with
    # both readings, and the model answered it as negotiators alone (silently dropping stock)
    n = NL.normalise("discount aur stock batao")
    r = IC.rules_route(n, [], "kirana")
    assert r.intent == "clarify" and r.reason == "two topics joined"
    p = np.zeros(len(IC.MODEL_CLASSES), np.float32)
    p[IC.MODEL_CLASSES.index("negotiators")] = 0.9
    p[IC.MODEL_CLASSES.index("none")] = 0.1
    out = IC.combine(r, p, 0.2, 0.05)
    assert out.intent == "clarify" and len(out.options) >= 2 and out.source == "rules"


def test_prefilter_without_an_artifact_filters_nothing(model_dir):
    # defect (round 6): with no artifact built, the prefilter multiplied by a missing head (ValueError in matmul); the
    # fake-classifier validator tests of test_sunday_r5_meeting_classifier failed in the artifacts-absent suite run
    assert MC._st()["Wh"] is None
    p = MC.prefilter(["We go with Jaipur.", "Okay."])
    assert p.shape == (2, len(MC.CLASSES)) and (p >= 1).all()
