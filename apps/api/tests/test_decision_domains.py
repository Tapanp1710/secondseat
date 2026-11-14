"""General decision categories: grounded facts, explicit gaps, no fabricated figures."""
import re

import pytest

from conftest import requires_db

pytestmark = requires_db


def _review(c, text):
    r = c.post("/api/decisions/review", json={"proposal": text})
    assert r.status_code == 200, r.text
    return r.json()


CASES = [
    ("Should we hire two more people in Customer Experience?", "hiring", "payroll"),
    ("Should we spend Rs 5 lakh on an influencer campaign next month?", "marketing_spend", "advertising performance"),
    ("Should we launch a loyalty programme costing 2 lakh to improve retention?", "retention", "lifetime value"),
    ("Should we expand into Maharashtra with a new store?", "expansion", "costs"),
    ("Should we launch a new linen kurta collection?", "product_launch", "cost"),
    ("Should we raise prices on kurtas by 8%?", "pricing", "competitor"),
    ("We need to cut costs this quarter", "cost_control", "expense"),
    ("Which supplier should we choose for sarees?", "vendor_selection", "quality"),
]


@pytest.mark.parametrize("text,category,gap", CASES)
def test_each_category_is_grounded_and_states_what_is_missing(client_for, text, category, gap):
    r = _review(client_for("manager"), text)
    assert r["parsed"]["category"] == category
    assert r["facts"], "every analysis cites records"
    assert all(f["basis"] in ("record", "calculation", "simulation", "user_claim") for f in r["facts"])
    assert all(f["evidence"]["table"] for f in r["facts"])
    assert any(gap in m.lower() for m in r["missing_information"]), r["missing_information"]
    assert r["verdict"] in ("proceed", "proceed_with_conditions", "advise_against", "insufficient_information")
    stored = client_for("manager").get(f"/api/decisions/reviews/{r['id']}").json()
    assert stored["facts"] == r["facts"], "analysis is frozen with the review"


def test_marketing_break_even_is_arithmetic_on_records(client_for):
    r = _review(client_for("manager"), "Should we spend Rs 5 lakh on an influencer campaign?")
    gm = float(next(f for f in r["facts"] if f["label"].startswith("Gross margin"))["value"].rstrip("%"))
    be = next(f for f in r["facts"] if f["label"].startswith("Extra revenue needed"))
    assert be["basis"] == "calculation"
    assert abs(int(re.sub(r"[^\d]", "", be["value"])) - 500000 / (gm / 100)) < 2
    spend = next(f for f in r["facts"] if f["label"] == "Stated campaign spend")
    assert spend["basis"] == "user_claim", "the user's figure is labelled as theirs, not as a record"


def test_unrecognised_decisions_are_not_given_false_confidence(client_for):
    r = _review(client_for("manager"), "Should we buy a new office coffee machine?")
    assert r["verdict"] == "insufficient_information" and not r["facts"] and r["missing_information"]


def test_hiring_without_a_department_asks_for_one(client_for):
    r = _review(client_for("manager"), "Should we hire 3 more people?")
    assert r["verdict"] == "insufficient_information"
    assert any("department" in m.lower() for m in r["missing_information"])


def test_pricing_options_are_simulated_under_the_same_assumptions(client_for):
    r = _review(client_for("manager"), "Should we cut kurta prices by 10%?")
    labels = [o["label"] for o in r["options"]]
    assert "Keep prices" in labels and any(l.startswith("-10%") for l in labels) and any(l.startswith("-5%") for l in labels)
    assert sum(o["recommended"] for o in r["options"]) == 1
    assert not re.search(r"-(1\d\d|[2-9]\d\d)%", r["recommendation"]), "units cannot fall by more than 100%"
