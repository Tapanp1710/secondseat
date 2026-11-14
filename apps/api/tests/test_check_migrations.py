"""Migration identifier integrity check (scripts/check_migrations.py). Pure tests; no database needed."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("check_migrations", ROOT / "scripts" / "check_migrations.py")
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)


def test_a_valid_set_passes():
    assert cm.check({"0001_core.sql": "a", "0002_more.sql": "b"}) == []


def test_duplicate_numbers_and_bad_names_fail():
    errs = cm.check({"0001_core.sql": "a", "0001_other.sql": "b", "12_bad.sql": "c"})
    assert any("already used" in e for e in errs) and any("not NNNN" in e for e in errs)


def test_reserved_numbers_cannot_be_reused():
    assert any("reserved" in e for e in cm.check({"0008_mine.sql": "x"}))
    assert cm.check({"0008_business_extensions.sql": "x"}) == []


def test_cross_branch_collisions_fail():
    mine = {"0010_people_work.sql": "a", "0011_actions.sql": "b"}
    assert any("also used by" in e for e in cm.check(mine, {"pr6": {"0010_wovenwhale.sql": "z"}}))
    assert any("different content" in e for e in cm.check(mine, {"pr6": {"0011_actions.sql": "changed"}}))
    assert cm.check(mine, {"pr6": {"0011_actions.sql": "b", "0009_marketing.sql": "q"}}) == []


def test_line_endings_do_not_count_as_different_content():
    assert cm.check({"0002_x.sql": "a\nb\n"}, {"r": {"0002_x.sql": "a\r\nb\r\n"}}) == []


def test_the_repository_itself_passes():
    files = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "database" / "migrations").glob("*.sql")}
    assert cm.check(files) == []
