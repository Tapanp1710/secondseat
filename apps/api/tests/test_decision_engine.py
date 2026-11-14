"""Decision intelligence: premises are challenged against records, options are compared
quantitatively, and promotion / supplier-switch proposals get their own analysis."""
import pytest

from conftest import requires_db

pytestmark = requires_db


def _review(c, proposal):
    r = c.post("/api/decisions/review", json={"proposal": proposal})
    assert r.status_code == 200, r.text
    return r.json()


def test_unsupported_premises_are_challenged_not_accepted(client_for):
    c = client_for("manager")
    r = _review(c, "Accept 200 units of the Indigo Slub Linen Shirt within 10 days. Kaveri Weaves is always on time "
                   "and we have plenty of stock.")
    by_claim = {ch["claim"]: ch for ch in r["challenges"]}
    sup = next(ch for k, ch in by_claim.items() if "on time" in k)
    stock = next(ch for k, ch in by_claim.items() if "plenty of stock" in k)
    # The seeded supplier is unreliable and stock does not cover the order: both premises are contradicted,
    # and every verdict cites the records it was checked against.
    assert sup["verdict"] == "contradicted" and sup["evidence"]
    assert stock["verdict"] == "contradicted" and stock["evidence"]
    assert r["verdict"] != "proceed"
    assert any(x["title"] == "Proposal premise contradicted by records" for x in r["risks"])
    assert r["assumptions"], "the analysis must state its own assumptions"


def test_stated_stock_figure_is_checked_and_not_used_as_the_order_quantity(client_for):
    c = client_for("manager")
    r = _review(c, "We have 500 units of the Indigo Slub Linen Shirt, so accept 50 units in 7 days.")
    assert r["parsed"]["quantity"] == 50
    ch = next(ch for ch in r["challenges"] if "500 units" in ch["claim"])
    assert ch["verdict"] == "contradicted"


def test_order_options_are_simulated_and_one_is_recommended(client_for):
    c = client_for("manager")
    r = _review(c, "Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt within 10 days?")
    opts = r["options"]
    assert len(opts) >= 2 and opts[0]["units_committed"] == 0
    assert sum(o["recommended"] for o in opts) == 1
    for o in opts:
        assert 0 <= o["p_shortfall_pct"] <= 100 and o["expected_unmet_units"] >= 0
    # Deterministic: the same proposal gives the same comparison.
    again = _review(c, "Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt within 10 days?")
    assert again["options"] == opts
    # Frozen with the review.
    stored = c.get(f"/api/decisions/reviews/{r['id']}").json()
    assert stored["options"] == opts and stored["assumptions"] == r["assumptions"]


def test_promotion_proposal_uses_promotion_history(client_for):
    c = client_for("manager")
    r = _review(c, "Should we run a 30% discount on kurtas for 10 days? Discounts always boost sales.")
    assert r["parsed"]["intent"] == "promotion"
    labels = [o["label"] for o in r["options"]]
    assert "No promotion" in labels and any("30%" in x for x in labels)
    assert r["verdict"] in ("proceed", "proceed_with_conditions", "advise_against")
    promo = next(ch for ch in r["challenges"] if "discounts always boost" in ch["claim"].lower())
    assert promo["verdict"] in ("supported", "partly_supported", "contradicted")
    assert any(e["table"] == "promotions" for e in promo["evidence"])


def test_supplier_switch_is_compared_on_delivery_history(client_for):
    c = client_for("manager")
    r = _review(c, "Switch the Indigo Slub Linen Shirt supplier to Coimbatore Fabrics")
    assert r["parsed"]["intent"] == "supplier_change"
    assert r["parsed"]["switch_to"]["name"] == "Coimbatore Fabrics"
    assert len(r["options"]) == 2 and sum(o["recommended"] for o in r["options"]) == 1
    assert any("quality" in x["detail"].lower() for x in r["risks"]), "limits of the data must be stated"


@pytest.mark.parametrize("text,verdict", [("Demand is rising for the Indigo Slub Linen Shirt, accept 20 units in 7 days", None)])
def test_demand_claims_report_measured_trend(client_for, text, verdict):
    r = _review(client_for("manager"), text)
    ch = next(ch for ch in r["challenges"] if "demand is rising" in ch["claim"].lower())
    assert ch["verdict"] in ("supported", "contradicted", "not_supported")
    assert "not a cause" in ch["detail"]


def test_assistant_surfaces_contradicted_premise(client_for):
    c = client_for("manager")
    r = c.post("/api/assistant/chat", json={"message": "Should we accept 200 units of the Indigo Slub Linen Shirt within 10 days? "
                                                        "Kaveri Weaves is always on time.", "channel": "text"})
    assert r.status_code == 200
    reply = r.json()["reply"]
    assert "records say otherwise" in reply


def test_order_review_reports_sensitivity_and_freezes_it(client_for):
    c = client_for("manager")
    r = _review(c, "Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt within 10 days?")
    s = r["sensitivity"]
    assert [x["case"] for x in s["cases"]] == ["Demand 20% lower", "As recorded", "Demand 20% higher", "Supplier 7 days later than usual"]
    p = {x["case"]: x["p_shortfall_pct"] for x in s["cases"]}
    assert p["Demand 20% lower"] <= p["As recorded"] <= p["Demand 20% higher"], "more demand cannot reduce shortfall risk"
    assert isinstance(s["robust"], bool) and s["note"] in r["uncertainty"]
    assert c.get(f"/api/decisions/reviews/{r['id']}").json()["sensitivity"] == s


def test_inferred_note_cannot_be_promoted_to_observed_without_evidence(client_for):
    import uuid
    a = client_for("analyst")
    n = a.post("/api/memory/notes", json={"category": "fact", "epistemic_status": "inferred", "confidence": 0.6,
                                          "title": f"Assistant inference {uuid.uuid4().hex[:6]}", "body": "Kaveri is the least reliable supplier."}).json()
    nid = n["item"]["id"].split(":", 1)[1]
    r = a.post(f"/api/memory/notes/{nid}/correct", json={"reason": "promote", "epistemic_status": "observed"})
    assert r.status_code == 422, "an AI-generated inference must not become an observed fact without cited records"
