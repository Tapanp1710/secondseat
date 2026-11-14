"""Migration identifier integrity (ChatGPT review O3r, migration assessment R2). Run in CI before any migration executes.

    python scripts/check_migrations.py [--against <git ref> ...]

The runner (scripts/migrate.py) applies files by filename order and records checksums; it has no revision ids. Two branches
claiming the same number with different files would let fresh and upgraded databases diverge silently. This check fails:
  * a filename that is not NNNN_lowercase_name.sql;
  * two files on this branch with the same number;
  * a number reserved for another branch (RESERVED) used by a different file here;
  * a number present on another branch (--against) with a different filename or different content.
It never renames or rewrites a migration. A missing --against ref is reported as a warning (e.g. a shallow clone without it).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIG_DIR = "database/migrations"
NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
# Allocation policy: numbers owned by another branch. Changing this needs a reviewed commit, never an automatic fix.
RESERVED = {"0008": "0008_business_extensions.sql", "0009": "0009_marketing_spend_scenario.sql"}  # PR #6


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n")


def check(files: dict[str, str], others: dict[str, dict[str, str]] | None = None, reserved: dict[str, str] = RESERVED) -> list[str]:
    errors: list[str] = []
    by_num: dict[str, str] = {}
    for name in sorted(files):
        m = NAME.match(name)
        if not m:
            errors.append(f"{name}: not NNNN_lowercase_name.sql")
            continue
        num = m.group(1)
        if num in by_num:
            errors.append(f"{name}: number {num} already used by {by_num[num]}")
        by_num[num] = name
        if num in reserved and reserved[num] != name:
            errors.append(f"{name}: number {num} is reserved for {reserved[num]}")
    for ref, theirs in (others or {}).items():
        for tname, tcontent in theirs.items():
            m = NAME.match(tname)
            if not m or m.group(1) not in by_num:
                continue
            mine = by_num[m.group(1)]
            if mine != tname:
                errors.append(f"{mine}: number {m.group(1)} is also used by {tname} on {ref}")
            elif _norm(files[mine]) != _norm(tcontent):
                errors.append(f"{mine}: same file name on {ref} but different content")
    return errors


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _ref_files(ref: str) -> dict[str, str]:
    names = [n.split("/")[-1] for n in _git("ls-tree", "--name-only", f"{ref}:{MIG_DIR}").split() if n.endswith(".sql")]
    return {n: _git("show", f"{ref}:{MIG_DIR}/{n}") for n in names}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--against", action="append", default=[])
    a = ap.parse_args()
    files = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / MIG_DIR).glob("*.sql"))}
    others = {}
    for ref in a.against:
        try:
            others[ref] = _ref_files(ref)
        except subprocess.CalledProcessError:
            print(f"warning: {ref} not available; cross-branch comparison skipped for it")
    errors = check(files, others)
    for e in errors:
        print(f"error: {e}")
    print(f"{len(files)} migrations checked against {len(others)} other ref(s): {'FAIL' if errors else 'OK'}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
