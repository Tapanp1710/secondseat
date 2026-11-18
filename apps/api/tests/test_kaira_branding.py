"""Round 6 product rename: Sunday is now Kaira ("Kaira — Your AI Business Companion"). See docs/sunday/KAIRA_RENAME.md.

Code identifiers keep their names (package secondseat.sunday, routes /api/sunday, SUNDAY_* env vars, schema sd), but every
string the backend can show to a person (answers, errors, notifications, labels, endpoint descriptions) says Kaira.

1. Static: no string literal in the API package (docstrings and comments excluded, except route-handler docstrings, which
   FastAPI publishes as OpenAPI descriptions) names "Sunday" as a word, except the weekday lexicons listed below.
2. Behaviour on the seeded demo data: the answers, errors and labels that used to say Sunday now say Kaira, for both
   businesses (Kirana and WovenWhale)."""
import ast
import re
from pathlib import Path

import pytest

from secondseat.routers import sunday_memory as MEM
from secondseat.sunday import actions as A
from test_sunday_api import ANANYA, RAVI, login, seeded

PKG = Path(A.__file__).resolve().parents[1]  # apps/api/secondseat
PRODUCT_WORD = re.compile(r"\bSunday\b")
# "Sunday" as the day of the week, which must never change (round-6 rule). File -> the exact literals allowed there.
WEEKDAY_LITERALS = {"sunday/meeting_extract.py": {"Sunday"}}  # capitalised-word stop list of weekday/month names
ROUTE_DECORATORS = {"get", "post", "put", "patch", "delete"}


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                is_route = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                    isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ROUTE_DECORATORS
                    for d in node.decorator_list)
                if not is_route:  # a route handler's docstring is the OpenAPI description: user-facing API prose
                    ids.add(id(first.value))
    return ids


def _product_literals() -> list[tuple[str, int, str]]:
    found = []
    for path in sorted(PKG.rglob("*.py")):
        rel = path.relative_to(PKG).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = _docstring_nodes(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip \
                    and PRODUCT_WORD.search(node.value) and node.value not in WEEKDAY_LITERALS.get(rel, set()):
                found.append((rel, node.lineno, node.value[:120]))
    return found


def test_no_backend_string_shown_to_people_names_sunday():
    assert _product_literals() == []


def test_the_static_scan_would_catch_a_regression(tmp_path):
    # guard the guard: the scanner flags a user-facing literal and a route docstring, and ignores a plain docstring
    src = ('"""Module about Sunday."""\n'
           'MSG = "Sunday could not answer that."\n'
           '@router.get("/x")\ndef r():\n    """Sunday route."""\n'
           'def f():\n    """Sunday helper."""\n')
    tree = ast.parse(src)
    skip = _docstring_nodes(tree)
    hits = sorted(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and id(n) not in skip and PRODUCT_WORD.search(n.value))
    assert hits == ["Sunday could not answer that.", "Sunday route."]


def test_user_facing_templates_say_kaira():
    assert "Kaira never sends" in A.DRAFT_LABEL and "Sunday" not in A.DRAFT_LABEL
    assert MEM.DATA_LABEL.startswith("Business memory: facts Kaira learned") and "Sunday" not in MEM.DATA_LABEL


@seeded
def test_api_answers_errors_and_labels_say_kaira_for_both_businesses(app):
    r = login(app, RAVI)
    err = r.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": False})
    assert err.status_code == 422
    msg = err.json()["error"]["message"]
    assert "Kaira is listening" in msg and "Sunday" not in msg
    ask = r.post("/api/sunday/b/kirana/ask", json={"question": "is mahine kharcha kitna hua?"})
    assert ask.status_code == 200, ask.text
    assert "Kaira keeps no records of" in ask.json()["answer"] and "Sunday" not in ask.json()["answer"]
    w = login(app, ANANYA)
    for c, biz in ((r, "kirana"), (w, "wovenwhale")):
        mem = c.get(f"/api/sunday/b/{biz}/memories")
        assert mem.status_code == 200 and "Kaira" in mem.json()["data_label"] and "Sunday" not in mem.json()["data_label"]
    for c, biz in ((r, "kirana"), (w, "wovenwhale")):
        rec = c.get(f"/api/sunday/b/{biz}/analytics")  # reorder explanations (the shared reorder calculation)
        assert rec.status_code == 200, rec.text
        assert "Sunday never" not in rec.text and "because Sunday" not in rec.text


@seeded
def test_openapi_descriptions_say_kaira(app):
    from fastapi.testclient import TestClient
    spec = TestClient(app).get("/api/openapi.json")
    if spec.status_code != 200:
        pytest.skip("OpenAPI document disabled in this configuration")
    text = spec.text
    assert "Kaira" in text and not re.search(r"\bSunday\b", text)


def _check_script():
    import importlib.util
    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location("check_branding", root / "scripts" / "check_branding.py")
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules.setdefault("check_branding", mod)  # dataclasses resolve the module by name
    spec.loader.exec_module(mod)
    return mod, root


def test_branding_check_script_finds_no_unclassified_user_facing_sunday_in_the_repository():
    mod, root = _check_script()
    hits, sealed = mod.scan(root)
    assert [h for h in hits if h.cls == "user-facing"] == []
    assert sealed >= 1  # held-out fixtures are skipped unread, never scanned
    assert not any(mod.is_sealed(h.path) for h in hits)


def test_branding_check_script_fails_on_a_user_facing_sunday_and_keeps_weekdays_and_identifiers(tmp_path, capsys):
    mod, _ = _check_script()
    page = tmp_path / "apps" / "sunday" / "app" / "page.tsx"
    page.parent.mkdir(parents=True)
    page.write_text("import { x } from '@/lib/sunday';\n// Sunday comment\nconst api = '/api/sunday/b';\n"
                    "export const T = 'Open on Sunday';\n", encoding="utf-8")
    assert mod.main(["--root", str(tmp_path), "--list", "none"]) == 0
    page.write_text(page.read_text(encoding="utf-8") + "export const H = <h1>Sunday is listening</h1>;\n", encoding="utf-8")
    assert mod.main(["--root", str(tmp_path), "--list", "none"]) == 1
    sealed = tmp_path / "apps" / "api" / "x_blind5.json"
    sealed.parent.mkdir(parents=True)
    sealed.write_text("Sunday is listening", encoding="utf-8")
    hits, n = mod.scan(tmp_path)
    assert n == 1 and not any(h.path.endswith("x_blind5.json") for h in hits)
    capsys.readouterr()
