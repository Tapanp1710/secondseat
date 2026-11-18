"""Local, git-ignored store for Kaira's trained heads (round 6: no model weights in git).

Artifacts are produced by the committed, deterministic training scripts (one command: `python scripts/build_kaira_models.py`)
into `artifact_dir()`:

    SUNDAY_MODEL_DIR            if set
    apps/api/.kaira-models/     otherwise (git-ignored)

Each artifact is a pair `<kind>.<encoder>.npz` + `<kind>.<encoder>.manifest.json`, e.g. `ask_intent.e5-small.npz`. The
manifest records the format, the kind, the producing script and its version, the encoder (repo, revision, file, dim), every
training file with its sha256, the hyper-parameters, the training metrics, and the sha256 of the .npz itself.

At run time `load()` accepts an artifact only when the manifest is present and parses, the format / kind / script version
are the ones this code expects, the encoder recorded is the encoder configured now, and the .npz hashes to the recorded
sha256. Anything else raises ArtifactError; callers then fall back to the rules (rules-only mode). The reason is logged once
per artifact and process; nothing is ever fatal and nothing is ever downloaded.

The .npz is written deterministically (fixed zip timestamps, sorted members, no pickles), so the same training data, script
and encoder files give byte-identical artifacts on the same machine.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import threading
import zipfile
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FORMAT = 2  # round 6: manifest-checked local artifacts (round 5 committed .npz files to git)
DEFAULT_DIR = Path(__file__).resolve().parents[3] / ".kaira-models"  # apps/api/.kaira-models (git-ignored)
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_logged: set[str] = set()
_log_lock = threading.Lock()


class ArtifactError(RuntimeError):
    """The artifact is missing, corrupt, or was built for something else: use the rules."""


def artifact_dir() -> Path:
    d = os.environ.get("SUNDAY_MODEL_DIR")
    return Path(d) if d else DEFAULT_DIR


def paths(kind: str, encoder_key: str, root: Path | None = None) -> tuple[Path, Path]:
    base = (root or artifact_dir()) / f"{kind}.{encoder_key}"
    return base.with_name(base.name + ".npz"), base.with_name(base.name + ".manifest.json")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def arrays_sha256(arrays: dict[str, np.ndarray]) -> str:
    """Content hash of the weights (names, dtypes, shapes, bytes), independent of the container."""
    h = hashlib.sha256()
    for k in sorted(arrays):
        a = np.ascontiguousarray(arrays[k])
        h.update(f"{k}|{a.dtype.str}|{a.shape}|".encode())
        h.update(a.tobytes())
    return h.hexdigest()


def _write_npz(p: Path, arrays: dict[str, np.ndarray]) -> None:
    tmp = p.with_name(p.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for k in sorted(arrays):
            buf = io.BytesIO()
            np.lib.format.write_array(buf, np.ascontiguousarray(arrays[k]), allow_pickle=False)
            zi = zipfile.ZipInfo(k + ".npy", date_time=_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, buf.getvalue())
    os.replace(tmp, p)


def write(kind: str, encoder_key: str, arrays: dict[str, np.ndarray], manifest: dict, root: Path | None = None) -> Path:
    """Write `<kind>.<encoder_key>.npz` and its manifest (adds format, kind, sha256s). Returns the .npz path."""
    npz, man = paths(kind, encoder_key, root)
    npz.parent.mkdir(parents=True, exist_ok=True)
    _write_npz(npz, arrays)
    m = dict(manifest, format=FORMAT, kind=kind, encoder_key=encoder_key, artifact=npz.name,
             artifact_sha256=sha256_file(npz), weights_sha256=arrays_sha256(arrays),
             arrays={k: {"dtype": np.asarray(v).dtype.str, "shape": list(np.asarray(v).shape)} for k, v in sorted(arrays.items())})
    tmp = man.with_name(man.name + ".tmp")
    tmp.write_text(json.dumps(m, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, man)
    return npz


def _log_once(key: str, msg: str) -> None:
    with _log_lock:
        if key in _logged:
            return
        _logged.add(key)
    log.warning(msg)


def load(kind: str, encoder_key: str, *, script_version: str, encoder: dict | None, root: Path | None = None
         ) -> tuple[dict[str, np.ndarray], dict]:
    """(arrays, manifest) of a verified artifact; ArtifactError (logged once) otherwise.
    `encoder`: {"repo", "revision", "file"} of the encoder configured now, or None for an encoder-free artifact."""
    npz, man = paths(kind, encoder_key, root)
    try:
        if not man.is_file() or not npz.is_file():
            raise ArtifactError(f"not built ({npz.name} / {man.name} missing in {npz.parent}; run scripts/build_kaira_models.py)")
        try:
            m = json.loads(man.read_text(encoding="utf-8"))
        except Exception as e:
            raise ArtifactError(f"manifest unreadable ({type(e).__name__})") from None
        if not isinstance(m, dict) or m.get("format") != FORMAT or m.get("kind") != kind:
            raise ArtifactError(f"manifest format/kind mismatch ({m.get('format') if isinstance(m, dict) else '?'})")
        if m.get("script_version") != script_version:
            raise ArtifactError(f"built by script version {m.get('script_version')!r}, this code expects {script_version!r}")
        if encoder is not None:
            got = m.get("encoder") if isinstance(m.get("encoder"), dict) else {}  # a malformed manifest is a mismatch
            for f in ("repo", "revision", "file"):
                if got.get(f) != encoder.get(f):
                    raise ArtifactError(f"built for encoder {got.get('repo')}@{str(got.get('revision'))[:7]}, "
                                        f"configured {encoder.get('repo')}@{str(encoder.get('revision'))[:7]}")
        if sha256_file(npz) != m.get("artifact_sha256"):
            raise ArtifactError("weights file does not match its manifest sha256 (corrupt or replaced)")
        try:
            with np.load(npz, allow_pickle=False) as z:
                arrays = {k: z[k] for k in z.files}
        except Exception as e:
            raise ArtifactError(f"weights unreadable ({type(e).__name__})") from None
        if arrays_sha256(arrays) != m.get("weights_sha256"):
            raise ArtifactError("weights content does not match the manifest")
        return arrays, m
    except ArtifactError as e:
        _log_once(f"{npz}", f"kaira model artifact {kind}.{encoder_key} unavailable: {e}; using rules only")
        raise
    except Exception as e:  # anything else about a malformed artifact is still "unavailable", logged once, never fatal
        _log_once(f"{npz}", f"kaira model artifact {kind}.{encoder_key} unavailable: malformed ({type(e).__name__}); "
                            "using rules only")
        raise ArtifactError(f"malformed artifact ({type(e).__name__})") from None


def status(kind: str, encoder_key: str, *, script_version: str, encoder: dict | None) -> dict:
    """Diagnostics: whether the artifact verifies, and why not."""
    try:
        _, m = load(kind, encoder_key, script_version=script_version, encoder=encoder)
        return {"available": True, "artifact": m.get("artifact"), "weights_sha256": m.get("weights_sha256", "")[:12]}
    except ArtifactError as e:
        return {"available": False, "error": str(e)}
