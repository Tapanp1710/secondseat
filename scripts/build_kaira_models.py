"""Build Kaira's trained heads into the local, git-ignored artifact store. One command, from the repo root:

    python scripts/build_kaira_models.py                    # the configured encoder (SUNDAY_EMBED_MODEL, default small)
    python scripts/build_kaira_models.py --encoder all      # small and base
    python scripts/build_kaira_models.py --out-dir DIR      # somewhere else (default: SUNDAY_MODEL_DIR or apps/api/.kaira-models)

Builds `ask_intent.<encoder>` (scripts/train_ask_intent.py) and `meeting_acts.<encoder>`
(secondseat/sunday/models/train_meeting_classifier.py), each an .npz plus a manifest (training files and sha256, encoder
repo / revision, script version, metrics). Deterministic (fixed seeds, fixed data order, fixed zip timestamps).
Needs the optional packages (apps/api/requirements-intel.txt) and the encoder files already in the local Hugging Face cache
or SUNDAY_EMBED_MODEL_DIR; nothing is downloaded. Without them nothing is built and Kaira runs rules-only (exit code 0,
or 1 with --strict). Takes about 1-3 minutes per encoder on a laptop CPU.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from secondseat.sunday import encoder as E  # noqa: E402
from secondseat.sunday.models import store  # noqa: E402
from secondseat.sunday.models import train_meeting_classifier as TM  # noqa: E402


def _ask_trainer():
    spec = importlib.util.spec_from_file_location("train_ask_intent", ROOT / "scripts" / "train_ask_intent.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--encoder", default=None, help="small | base | all (default: SUNDAY_EMBED_MODEL or small)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--strict", action="store_true", help="exit 1 when an encoder is unavailable")
    a = ap.parse_args()
    if os.environ.get("SUNDAY_EMBED", "on").lower() in ("off", "0", "false", "no"):
        print("SUNDAY_EMBED=off: nothing built (rules-only mode)")
        return 1 if a.strict else 0
    names = sorted(E.SPECS) if a.encoder == "all" else [a.encoder or E.model_name()]
    out = Path(a.out_dir) if a.out_dir else store.artifact_dir()
    ask = _ask_trainer()
    rc = 0
    for name in names:
        if not E.spec(name):
            print(f"unknown encoder {name!r} (expected one of {sorted(E.SPECS)})")
            return 2
        if not E.available(name):
            print(f"encoder {name} unavailable ({E.status(name)['error']}): nothing built for it; Kaira runs rules-only")
            rc = 1 if a.strict else rc
            continue
        for label, fn in (("ask_intent", lambda: ask.build(name, out)), ("meeting_acts", lambda: TM.main(out, name))):
            t = time.perf_counter()
            m = fn()
            print(f"{label}.{E.key(name)}: {m['path']}  weights {m['weights_sha256'][:16]}  "
                  f"{time.perf_counter() - t:.0f} s  {m['metrics']}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
