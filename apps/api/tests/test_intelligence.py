"""Early warning, organisational memory lifecycle, decision records and scenarios (v1.2 additions)."""
import os
import uuid

import psycopg
import pytest

from conftest import requires_db

pytestmark = requires_db
API_URL = os.environ["DATABASE_URL"]


def _uid() -> str:
    return uuid.uuid4().hex[:8]


# ───────────────────────── alerts ─────────────────────────

def test_alerts_have_evidence_and_are_deduplicated(client_for):
    c = client_for("manager")
    first = c.get("/api/alerts", params={"min_severity": "low"}).json()
    assert first["items"], "the seeded organisation has known operational problems"
    for a in first["items"]:
        assert a["evidence"] and a["severity"] in ("high", "medium", "low")
        assert a["basis"] in ("observed", "forecast") and a["recommended_response"]
        assert "caused" not in a["description"].lower()
    keys = [a["dedup_key"] for a in first["items"]]
    assert len(keys) == len(set(keys))
    again = c.post("/api/alerts/scan").json()
    assert again["new"] == 0, "re-scanning unchanged data must not create alerts"


def test_alert_lifecycle_and_permissions(client_for):
    mgr, analyst, viewer = client_for("manager"), client_for("analyst"), client_for("viewer")
    items = mgr.get("/api/alerts", params={"status": "all", "min_severity": "low"}).json()["items"]
    target = next((a for a in items if a["status"] == "open"), None)
    if target is None:
        target = items[0]
        if target["status"] == "acknowledged":
            mgr.post(f"/api/alerts/{target['id']}/resolve", json={})
        mgr.post(f"/api/alerts/{target['id']}/reopen", json={})
    aid = target["id"]
    assert viewer.post(f"/api/alerts/{aid}/acknowledge", json={}).status_code == 403
    r = analyst.post(f"/api/alerts/{aid}/acknowledge", json={"note": "Looking into it"})
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"
    assert analyst.post(f"/api/alerts/{aid}/acknowledge", json={}).status_code == 409
    assert analyst.post(f"/api/alerts/{aid}/resolve", json={}).status_code == 403
    r = mgr.post(f"/api/alerts/{aid}/resolve", json={"note": "Supplier confirmed dispatch"}).json()
    assert r["status"] == "resolved" and r["cooldown_until"]
    # Cooldown: a scan over the same data does not reopen it.
    mgr.post("/api/alerts/scan")
    assert mgr.get(f"/api/alerts/{aid}").json()["status"] == "resolved"
    hist = mgr.get(f"/api/alerts/{aid}").json()["history"]
    assert [h["action"] for h in hist][-2:] == ["acknowledged", "resolved"]
    assert mgr.post(f"/api/alerts/{aid}/reopen", json={}).json()["status"] == "open"
    assert mgr.get(f"/api/alerts/{uuid.uuid4()}").status_code == 404
    assert mgr.get("/api/alerts/not-a-uuid").status_code == 404


def test_alert_history_is_append_only():
    with psycopg.connect(API_URL) as c:
        for sql in ("update ss.alert_events set note = 'x'", "delete from ss.alert_events", "delete from ss.alerts",
                    "update ss.alerts set dedup_key = 'x'"):
            with pytest.raises(psycopg.Error):
                c.execute(sql)
            c.rollback()


# ───────────────────────── memory notes ─────────────────────────

def _note(**kw):
    t = _uid()
    return {"category": "fact", "title": f"Kaveri dispatch cut-off {t}", "body": f"Kaveri Weaves dispatches on Fridays only ({t}).",
            "entities": [{"type": "supplier", "id": 1, "name": "Kaveri Weaves"}], **kw}


def test_note_lifecycle_supersession_and_history(client_for):
    analyst = client_for("analyst")
    assert client_for("viewer").post("/api/memory/notes", json=_note()).status_code == 403
    body = _note()
    r = analyst.post("/api/memory/notes", json=body)
    assert r.status_code == 200, r.text
    note = r.json()["item"]
    assert note["epistemic_status"] == "stated" and note["author"] and note["source"] == "user"
    assert analyst.post("/api/memory/notes", json=body).status_code == 409          # duplicate
    nid = note["id"]
    found = analyst.get("/api/memory", params={"q": body["title"]}).json()["items"]
    assert [i["id"] for i in found] == [nid]

    corr = analyst.post(f"/api/memory/notes/{nid[5:]}/correct",
                        json={"reason": "Supplier changed schedule", "body": "Kaveri Weaves now dispatches Tue and Fri."}).json()
    new_id = corr["item"]["id"]
    assert corr["item"]["supersedes"] == nid and len(corr["history"]) == 2
    found = analyst.get("/api/memory", params={"q": body["title"]}).json()["items"]
    assert [i["id"] for i in found] == [new_id], "superseded notes leave the current view"
    old = analyst.get(f"/api/memory/{nid}").json()
    assert old["item"]["superseded"] and old["current_id"] == new_id
    assert analyst.post(f"/api/memory/notes/{nid[5:]}/correct", json={"reason": "again", "body": "x"}).status_code == 409

    # Another analyst's note can't be corrected by a viewer-level user; a manager can retract.
    r = client_for("manager").post(f"/api/memory/notes/{new_id[5:]}/retract", json={"reason": "Duplicate of the SOP"}).json()
    assert r["item"]["retracted"]
    assert analyst.get("/api/memory", params={"q": body["title"]}).json()["items"] == []


def test_note_citations_must_resolve(client_for):
    a = client_for("analyst")
    bad = a.post("/api/memory/notes", json=_note(evidence=[{"table": "decisions", "id": 999999}]))
    assert bad.status_code == 422 and "does not exist" in bad.json()["error"]["message"]
    bad = a.post("/api/memory/notes", json=_note(evidence=[{"table": "pg_authid", "id": 1}]))
    assert bad.status_code == 422
    assert a.post("/api/memory/notes", json=_note(epistemic_status="observed")).status_code == 422
    ok = a.post("/api/memory/notes", json=_note(epistemic_status="observed", evidence=[{"table": "decisions", "id": 122}]))
    assert ok.status_code == 200 and ok.json()["item"]["epistemic_status"] == "observed"


def test_note_permissions_and_staleness(client_for):
    mgr, analyst = client_for("manager"), client_for("analyst")
    secret = _note(min_role="manager")
    nid = mgr.post("/api/memory/notes", json=secret).json()["item"]["id"]
    assert analyst.get("/api/memory", params={"q": secret["title"]}).json()["total"] == 0
    assert analyst.get(f"/api/memory/{nid}").status_code == 404
    assert mgr.get("/api/memory", params={"q": secret["title"]}).json()["total"] == 1
    assert analyst.post("/api/memory/notes", json=_note(min_role="executive")).status_code == 422

    stale = _note(valid_from="2026-01-01", valid_until="2026-02-01")
    analyst.post("/api/memory/notes", json=stale)
    assert analyst.get("/api/memory", params={"q": stale["title"]}).json()["total"] == 0
    assert analyst.get("/api/memory", params={"q": stale["title"], "include_stale": True}).json()["total"] == 1


def test_seeded_memory_is_labelled_observed_with_source(client_for):
    items = client_for("viewer").get("/api/memory", params={"kind": "decision", "limit": 5}).json()["items"]
    assert items and all(i["epistemic_status"] == "observed" and i["source_table"] == "decisions" for i in items)


def test_memory_notes_are_append_only():
    with psycopg.connect(API_URL) as c:
        for sql in ("update ss.memory_notes set body = 'x'", "delete from ss.memory_notes",
                    "update ss.decision_review_notes set body = 'x'"):
            with pytest.raises(psycopg.Error):
                c.execute(sql)
            c.rollback()


# ───────────────────────── decision records ─────────────────────────

def test_review_retrieves_real_precedents_and_records_follow_up(client_for):
    mgr = client_for("manager")
    r = mgr.post("/api/decisions/review",
                 json={"proposal": "Accept a wholesale order of 200 units of Indigo Slub Linen Shirt within 10 days"}).json()
    assert r["expected_outcome"] and r["follow_up_on"]
    decisions = [p for p in r["precedents"] if p["type"] == "decision"]
    assert decisions, "the seeded history contains earlier decisions about this shirt"
    with psycopg.connect(API_URL) as c:
        for p in decisions:   # every precedent is a real record, not generated text
            row = c.execute("select title from ss.decisions where id = %s", (p["id"],)).fetchone()
            assert row and row[0] == p["title"]
    rid = r["id"]
    assert mgr.post(f"/api/decisions/reviews/{rid}/notes", json={"kind": "follow_up", "body": "check"}).status_code == 422
    mgr.post(f"/api/decisions/reviews/{rid}/final", json={"final_decision": "modified", "note": "80 units now"})
    mgr.post(f"/api/decisions/reviews/{rid}/outcome", json={"outcome": "80 units shipped on time"})
    mgr.post(f"/api/decisions/reviews/{rid}/outcome", json={"outcome": "Customer re-ordered 60 units"})
    d = mgr.post(f"/api/decisions/reviews/{rid}/notes", json={"kind": "lesson", "body": "Partial acceptance protected retail stock"}).json()
    kinds = [n["kind"] for n in d["notes"]]
    assert kinds == ["outcome", "outcome", "lesson"], "both outcomes are kept, not overwritten"
    assert d["outcome"] == "Customer re-ordered 60 units"
    assert client_for("analyst").post(f"/api/decisions/reviews/{rid}/notes", json={"kind": "note", "body": "x"}).status_code == 403


def test_follow_ups_endpoint(client_for):
    r = client_for("viewer").get("/api/decisions/follow-ups")
    assert r.status_code == 200 and isinstance(r.json()["items"], list)


# ───────────────────────── scenarios ─────────────────────────

def test_shock_scenario_is_reproducible_and_hypothetical(client_for):
    a = client_for("analyst")
    body = {"kind": "demand_supply_shock", "inputs": {"product_id": 1, "demand_change_pct": 20, "supplier_extra_delay_days": 10, "days": 30}}
    with psycopg.connect(API_URL) as c:
        before = c.execute("select count(*) from ss.predictions").fetchone()[0]
    r1, r2 = a.post("/api/scenarios/run", json=body).json(), a.post("/api/scenarios/run", json=body).json()
    assert r1["hypothetical"] and r1["results"]["reproducibility"]["fingerprint"] == r2["results"]["reproducibility"]["fingerprint"]
    assert r1["results"]["metrics"] == r2["results"]["metrics"]
    m = {x["label"]: x for x in r1["results"]["metrics"]}
    assert m["Probability of any shortfall"]["scenario"] >= m["Probability of any shortfall"]["baseline"]
    with psycopg.connect(API_URL) as c:
        assert c.execute("select count(*) from ss.predictions").fetchone()[0] == before
    bad = a.post("/api/scenarios/run", json={**body, "inputs": {**body["inputs"], "demand_change_pct": 900}})
    assert bad.status_code == 422


def test_scenario_compare_selects_by_explicit_rule(client_for):
    a = client_for("analyst")
    r = a.post("/api/scenarios/compare", json={"kind": "order_quantity", "variants": [
        {"label": "small", "inputs": {"product_id": 1, "quantity": 5, "ship_within_days": 14}},
        {"label": "huge", "inputs": {"product_id": 1, "quantity": 5000, "ship_within_days": 14}}]}).json()
    assert len(r["variants"]) == 2 and r["table"] and r["selection_rule"]
    assert r["recommended_index"] in (0, None) and r["hypothetical"]
    assert a.post("/api/scenarios/compare", json={"kind": "order_quantity", "variants": [{"inputs": {}}]}).status_code == 422


# ───────────────────────── prediction scorecard ─────────────────────────

def test_scorecard_reports_log_loss_assessment_and_sample(client_for):
    d = client_for("viewer").get("/api/predictions/summary").json()
    by = {x["domain"]: x for x in d["domains"]}
    for dom in ("stockout", "supplier_delay"):
        assert by[dom]["model"]["log_loss"] is not None and by[dom]["calibration_error"] is not None
        assert all("log_loss" in b for b in by[dom]["baselines"].values())
    for x in d["domains"]:
        assert x["assessment"]["verdict"] in ("model_better", "baseline_better", "no_material_difference", "insufficient_data")
        assert x["sample_note"]
        if x["drift"]:
            assert x["drift"]["status"] in ("degrading", "improving", "stable", "insufficient_data")
