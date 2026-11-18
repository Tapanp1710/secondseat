"""Branding check for the round-6 rename: the product formerly called Sunday is named Kaira ("Kaira — Your AI Business
Companion"). docs/sunday/KAIRA_RENAME.md explains the method and lists what remains.

Every case-insensitive "sunday" in the tracked files is classified into one of five classes:

  weekday         "Sunday" the day of the week (dates, schedules, meeting lines, weekday lexicons). Never changed.
  compatibility   a name something depends on: env vars SUNDAY_*, routes /api/sunday, the X-Sunday-Cron-Token header,
                  the RLS setting sunday.business_id, demo login e-mails @demo.sunday.app, the npm package sunday-web, and
                  file / directory / module names (apps/sunday, docs/sunday, secondseat.sunday, test_sunday_*.py, ...).
  internal        code identifiers, comments and docstrings that describe code, test descriptions, ops config comments,
                  fixture data.
  historical      round reports and dated history documents, migrations, the rename record and its one-line notes.
  user-facing     anything else: UI text, backend strings people see, README / current docs, script output. A remaining
                  user-facing "Sunday" is a FAILURE (exit 1) unless the exact line is in ALLOWED_USER_FACING below.

Sealed evaluation fixtures (held-out sets) are never opened: they are skipped by name and reported as a count of files.

Usage:  python scripts/check_branding.py [--root DIR] [--list CLASS|all] [--json]
Exit 0 when no unclassified user-facing occurrence remains, 1 otherwise. Standard library only; reads files, writes nothing.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

WORD = re.compile(r"sunday", re.I)
# Held-out evaluation data: never opened, grepped or printed (round-6 data rules). Matched on the file name.
SEALED = ["*_blind5.*", "blind5_notes.md", "*_blind.*", "*holdout*", "blind4_notes.md", "wovenwhale_meetings_blind4.*",
          "ask_questions_blind4.*"]
SEALED_DIRS = ("scratchpad/blind5/", "scratchpad/blind6/")
BINARY = (".npz", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".wav", ".mp3", ".onnx", ".bin", ".zip", ".pdf", ".woff", ".woff2")

HISTORICAL_DOCS = {
    "docs/AUTONOMOUS_BUILD_PLAN.md", "docs/DECISIONS.md", "docs/OVERNIGHT_SPRINT.md", "docs/PROJECT_STATE.md",
    "docs/sunday/FINAL_BUILD_AUDIT.md", "docs/sunday/FINAL_BUILD_REPORT.md", "docs/sunday/FINAL_CAPACITY_AND_COST_ANALYSIS.md",
    "docs/sunday/FINAL_EXECUTION_REPORT.md", "docs/sunday/FINAL_KIRANA_VALIDATION.md", "docs/sunday/FINAL_SECURITY_REVIEW.md",
    "docs/sunday/FINAL_TEST_REPORT.md", "docs/sunday/FINAL_WOVENWHALE_VALIDATION.md", "docs/sunday/NEGOTIATION_EVAL.md",
    "docs/sunday/NEXT_EXECUTION_REPORT.md", "docs/sunday/PHASE_2_DEFECT_REGISTER.md", "docs/sunday/PHASE_2_FINAL_REPORT.md",
    "docs/sunday/PHASE_2_SMOKE_TEST_REPORT.md", "docs/sunday/PHASE_2_VERIFICATION.md",
    "docs/sunday/PRODUCTION_READINESS_REPORT.md", "docs/sunday/SECURITY_REVIEW.md", "docs/sunday/SPEAKER_EVAL.md",
}
RENAME_RECORD = "docs/sunday/KAIRA_RENAME.md"
RENAME_NOTE = "Sunday was renamed Kaira on 2026-11-18"
# The one script whose job is to name "Sunday": this file.
SELF = "scripts/check_branding.py"
# Path prefixes whose remaining standalone mentions are internal by nature (not shown to people).
TEST_PATHS = ("apps/api/tests/", "apps/sunday/tests/", "apps/sunday/e2e/", "apps/web/tests/", "apps/web/e2e/")
OPS_PATHS = ("deploy/", ".github/", ".env.example", ".env.production.example", "apps/sunday/.env.local.example",
             "apps/api/requirements", "docker-compose.yml", "render.yaml")
FIXTURE_PATHS = ("apps/api/secondseat/sunday/fixtures/", "apps/sunday/tests/fixtures/")
# User-facing lines that deliberately keep "Sunday" (path suffix, exact substring, reason). Keep this list short.
ALLOWED_USER_FACING = [
    ("docs/sunday/acceptance/DATA_HANDLING.md", r"C:\SundayAcceptance", "example local folder name testers may already use"),
    ("docs/sunday/acceptance/KIRANA_RESULTS_TEMPLATE.md", r"C:\SundayAcceptance", "example local folder name"),
    ("docs/sunday/acceptance/WOVENWHALE_MEETING_PROCEDURE.md", r"C:\SundayAcceptance", "example local folder name"),
]

WEEKDAYS = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur)days?\b|\bravivaa?r\b|\bitvaa?r\b|\baadivaa?ram\b|\bweekends?\b"
                      r"|\bweekdays?\b|\bholiday\b|\b(january|february|august|september|october|november|december)\b", re.I)
WEEKDAY_CONTEXT = re.compile(
    r"\b(on|this|next|last|previous|till|until)\s+sunday(?![\w.\-])"
    r"|\bsunday\s+(night|evening|morning|afternoon|raatri|tak|ko|kuda|off|opening|shift|half-shift|delivery|dispatch|"
    r"sales|stays|wala|band|mundu|stock|ending)\b|\bsunday-ending\b|\bsundays\b|\bsunday\s*(\?|,\s*\d)", re.I)
COMPAT = [
    ("env var", re.compile(r"SUNDAY_[A-Z0-9_]*")),
    ("route", re.compile(r"/api/sunday\b", re.I)),
    ("http header", re.compile(r"X-Sunday-Cron-Token", re.I)),
    ("rls setting", re.compile(r"sunday\.business_id")),
    ("demo login", re.compile(r"[\w.+-]*@demo\.sunday\.app|demo\.sunday\.app")),
    ("npm package", re.compile(r"\bsunday-web\b")),
    ("render service name", re.compile(r"\bsunday-api\b")),
    ("git branch name", re.compile(r"hackathon/sunday-autonomous-build")),
    ("file/module/identifier name", re.compile(r"[\"']sunday[\"']\s*/|/\s*[\"']sunday[\"']")),  # pathlib joins: ROOT / "apps" / "sunday"
    ("file/module/identifier name", re.compile(r"(apps|docs|secondseat|lib|e2e|tests?)[/\\.]sunday\b|\bsunday/[\w.]+|[\w.]*_sunday[\w]*\.(py|ts|sql|yml|yaml)\b"
                               r"|\btest_sunday\w*|\bseed_sunday\b|\bsmoke_sunday\b|\bload_test_sunday\b|\bcreate_sunday_business\b"
                               r"|render\.sunday\.yaml|sunday-scheduler\.yml|\bsunday\.(spec|test)\.ts\b|['\"]@/lib/sunday['\"]"
                               r"|\.\.?/lib/sunday\b|from \.+sunday\b|\.sunday\b|\bsunday\.(py|ts)\b|\bsunday\.[a-z_]+|\bsunday_\w+\b", re.I)),
]


@dataclass
class Hit:
    path: str
    line: int
    cls: str
    sub: str
    text: str


def tracked_files(root: Path) -> list[str]:
    try:
        if not (root / ".git").exists():  # an exported tree (git archive) is walked instead
            raise OSError("not a git work tree root")
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout.decode("utf-8")
        return [p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        files = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", ".next", "__pycache__", "test-results")]
            files += [Path(d, n).relative_to(root).as_posix() for n in names]
        return files


def is_sealed(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, pat) for pat in SEALED) or any(s in path for s in SEALED_DIRS)


def python_internal_spans(src: str) -> tuple[set[int], dict[int, int]]:
    """Docstring lines (all of them) and, per line, the column where a # comment starts."""
    doc_lines: set[int] = set()
    comments: dict[int, int] = {}
    try:
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    doc_lines.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                comments.setdefault(tok.start[0], tok.start[1])
    except (SyntaxError, tokenize.TokenError, IndentationError):
        pass
    return doc_lines, comments


def js_comment_cols(lines: list[str]) -> dict[int, int]:
    """Per line (1-based), the column from which the line is a comment (0 = whole line). Approximate, strings ignored."""
    out, in_block = {}, False
    for i, line in enumerate(lines, 1):
        if in_block:
            out[i] = 0
            if "*/" in line:
                in_block = False
            continue
        s = line.lstrip()
        if s.startswith(("//", "*", "/*")):
            out[i] = 0
            if s.startswith("/*") and "*/" not in s:
                in_block = True
            continue
        m = re.search(r"(^|\s)(//|/\*)", line)
        if m:
            out[i] = m.start(2)
            if m.group(2) == "/*" and "*/" not in line[m.start(2):]:
                in_block = True
    return out


def hash_comment_col(line: str) -> int | None:
    m = re.search(r"(^|\s)#", line)
    return m.start() if m else None


def classify(path: str, lineno: int, line: str, m: re.Match, ctx: dict) -> tuple[str, str]:
    start, end = m.span()
    if path == RENAME_RECORD or (RENAME_NOTE in line and start == line.index(RENAME_NOTE)):
        return "historical", "rename record / note"
    if path == SELF:
        return "internal", "branding check script"
    if path.startswith("database/migrations/"):
        return "historical", "migration (never edited)"
    if path in HISTORICAL_DOCS:
        return "historical", "dated report / history document"
    # names something depends on (checked on the token around the match)
    for sub, rx in COMPAT:
        for cm in rx.finditer(line):
            if cm.start() <= start and end <= cm.end():
                return "compatibility", sub
    lo, hi = start, end
    while lo > 0 and re.match(r"[\w\-]", line[lo - 1]):
        lo -= 1
    while hi < len(line) and re.match(r"[\w]", line[hi]):
        hi += 1
    token = line[lo:hi]
    if token.lower() == "sundays" or WEEKDAY_CONTEXT.search(line) or WEEKDAYS.search(line):
        return "weekday", "day of the week"
    # the stored actor value 'sunday' (sd.actions.created_by, sd.action_events.actor_label: migration 0026 check constraints)
    if re.search(r"(created_by|actor_label|actor)\W[^\n]*['\"]sunday['\"]|['\"]sunday['\"][^\n]*(created_by|actor)", line) \
            and line[max(0, start - 1):start] in ("'", '"'):
        return "compatibility", "stored value (actor 'sunday')"
    for suffix, sub, _why in ALLOWED_USER_FACING:
        if path.endswith(suffix) and sub in line:
            return "user-facing-allowed", "listed in ALLOWED_USER_FACING"
    if token != m.group(0) and token.lower() != "sundays":  # glued to other identifier characters
        return "internal", "code identifier"
    if m.group(0) == "sunday":  # lowercase standalone word: a module / package / logger / dict key name
        return "internal", "code identifier"
    if path.startswith(FIXTURE_PATHS):
        return "internal", "fixture data"
    if path.startswith(TEST_PATHS):
        return "internal", "test description or negative assertion"
    if path.startswith(OPS_PATHS):
        return "internal", "ops config / env template comment"
    # comments and docstrings in code
    if path.endswith(".py"):
        doc_lines, comments = ctx["py"]
        if lineno in doc_lines:
            return "internal", "docstring"
        c = comments.get(lineno)
        if c is not None and c <= start:
            return "internal", "comment"
    elif path.endswith((".ts", ".tsx", ".mjs", ".js", ".cjs", ".mts")):
        c = ctx["js"].get(lineno)
        if c is not None and c <= start:
            return "internal", "comment"
    elif path.endswith((".ps1", ".sh", ".yml", ".yaml", ".toml", ".txt", ".cfg", ".ini")):
        c = hash_comment_col(line)
        if c is not None and c <= start:
            return "internal", "comment"
    return "user-facing", "UNCLASSIFIED: rename to Kaira or classify"


def scan(root: Path) -> tuple[list[Hit], int]:
    hits: list[Hit] = []
    sealed = 0
    for path in tracked_files(root):
        if is_sealed(path):
            sealed += 1
            continue
        if path.lower().endswith(BINARY):
            continue
        p = root / path
        try:
            src = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if not WORD.search(src) and "sunday" not in path.lower():
            continue
        lines = src.split("\n")
        ctx = {"py": python_internal_spans(src) if path.endswith(".py") else (set(), {}),
               "js": js_comment_cols(lines) if path.endswith((".ts", ".tsx", ".mjs", ".js", ".cjs", ".mts")) else {}}
        for i, line in enumerate(lines, 1):
            for m in WORD.finditer(line):
                cls, sub = classify(path, i, line, m, ctx)
                hits.append(Hit(path, i, cls, sub, line.strip()[:200]))
    return hits, sealed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List remaining 'Sunday' occurrences by class; fail on unclassified user-facing ones.")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--list", default="user-facing", help="class to print in full (or 'all', or 'none')")
    ap.add_argument("--json", action="store_true", help="print counts and the listed occurrences as JSON")
    a = ap.parse_args(argv)
    hits, sealed = scan(Path(a.root))
    by_cls = Counter(h.cls for h in hits)
    by_sub = Counter((h.cls, h.sub) for h in hits)
    files = {c: len({h.path for h in hits if h.cls == c}) for c in by_cls}
    listed = [h for h in hits if a.list == "all" or h.cls == a.list]
    bad = [h for h in hits if h.cls == "user-facing"]
    if a.json:
        print(json.dumps({"total": len(hits), "files": len({h.path for h in hits}), "sealed_files_skipped": sealed,
                          "by_class": dict(by_cls), "files_by_class": files,
                          "by_subclass": {f"{c}: {s}": n for (c, s), n in sorted(by_sub.items())},
                          "listed": [h.__dict__ for h in listed]}, ensure_ascii=False, indent=1))
    else:
        print(f"'sunday' occurrences (case-insensitive): {len(hits)} in {len({h.path for h in hits})} files; "
              f"{sealed} sealed fixture files skipped unread")
        for c, n in by_cls.most_common():
            print(f"  {c:20} {n:5}  ({files[c]} files)")
            for (c2, s), n2 in sorted(by_sub.items(), key=lambda kv: -kv[1]):
                if c2 == c:
                    print(f"      {s:45} {n2:5}")
        if a.list != "none":
            for h in listed:
                print(f"{h.path}:{h.line}: [{h.cls}: {h.sub}] {h.text}")
    if bad:
        print(f"FAIL: {len(bad)} user-facing 'Sunday' occurrence(s) not renamed or classified", file=sys.stderr)
        return 1
    print("OK: no unclassified user-facing 'Sunday' remains", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
