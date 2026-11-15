"""Manager console (/api/team/*) and the first authorised action (decide a client request into scope, migration 0011).

Accounts (local seed): vikram (employee 2, COO, owns the Coastal project), rohan (4) manages priya (5), kabir (6),
sunita (7); arjun (8) manages a different team; kabir has no reports.
"""
import os

import psycopg
import pytest

from conftest import requires_db
from test_permissions_workspace import ARJUN, KABIR, PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
VIKRAM = "vikram.sethi@demo.secondseat.app"


def _has_vikram() -> bool:
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as c:
            return c.execute("select 1 from ss.app_users where email = %s", (VIKRAM,)).fetchone() is not None
    except Exception:
        return False


coo = pytest.mark.skipif(not _has_vikram(), reason="COO demo account not seeded")
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)


@seeded
def test_team_view_requires_a_reporting_line(app):
    assert _login(app, KABIR).get("/api/team/overview").status_code == 403
    assert _login(app, PRIYA).get("/api/team/projects").status_code == 403


@seeded
def test_manager_sees_only_their_reporting_line(app):
    names = {x["employee"]["name"] for x in _login(app, ROHAN).get("/api/team/overview").json()["people"]}
    assert names == {"Priya Nambiar", "Kabir Ahluwalia", "Sunita Bhatt"}
    other = {x["employee"]["name"] for x in _login(app, ARJUN).get("/api/team/overview").json()["people"]}
    assert not (names & other)


@seeded
def test_team_views_never_include_private_records(app):
    c = _login(app, ROHAN)
    blob = str(c.get("/api/team/summary").json()) + str(c.get("/api/team/overview").json()) + str(c.get("/api/team/risks").json())
    assert "leave in December" not in blob and "interview with another company" not in blob


@seeded
def test_project_health_is_rule_based_and_evidenced(app):
    pv = _login(app, ROHAN).get("/api/team/projects").json()
    assert pv["rules"]["health"]
    for it in pv["items"]:
        assert it["health"] in ("red", "amber", "green") and it["evidence"]
    fest = next(i for i in pv["items"] if i["project"]["code"] == "FEST26")
    assert fest["health"] == "red" and any(b["id"] == 4 for b in fest["blocked_tasks"])


@seeded
def test_risks_cite_evidence(app):
    r = _login(app, ROHAN).get("/api/team/risks").json()["items"]
    assert r and all(x["evidence"] for x in r)


@coo
@seeded
def test_only_authorised_managers_can_decide_scope(app):
    from fastapi.testclient import TestClient  # noqa: F401
    rid = _new_request()
    for email in (ROHAN, ARJUN, KABIR, PRIYA):
        r = _login(app, email).post(f"/api/team/client-requests/{rid}/approve", json={"reason": "try"})
        assert r.status_code == 403, email
    with psycopg.connect(OWNER_URL) as c:
        denied = c.execute("select count(*) from ss.action_requests where resource_id = %s and outcome = 'denied'", (str(rid),)).fetchone()[0]
        status = c.execute("select approval_status from ss.client_requests where id = %s", (rid,)).fetchone()[0]
    assert denied == 4 and status == "unapproved"


@coo
@seeded
def test_owner_approval_creates_scope_once_and_is_audited(app):
    rid = _new_request()
    v = _login(app, VIKRAM)
    a = v.post(f"/api/team/client-requests/{rid}/approve", json={"reason": "AUDIT-PROBE Agreed with finance."})
    assert a.status_code == 200 and a.json()["scope_item_id"]
    assert v.post(f"/api/team/client-requests/{rid}/approve", json={}).status_code == 409
    assert v.post(f"/api/team/client-requests/{rid}/reject", json={}).status_code == 409
    with psycopg.connect(OWNER_URL) as c:
        sid = a.json()["scope_item_id"]
        assert c.execute("select request_id from ss.project_scope_items where id = %s", (sid,)).fetchone()[0] == rid
        outcomes = [r[0] for r in c.execute("select outcome from ss.action_requests where resource_id = %s order by id", (str(rid),))]
        assert outcomes == ["executed", "conflict", "conflict"]
        # the free-text reason is kept in the action record only, never copied into the audit log (PR review finding)
        assert c.execute("select count(*) from ss.action_requests where resource_id = %s and reason like 'AUDIT-PROBE%%'",
                         (str(rid),)).fetchone()[0] == 1
        details = [r[0] for r in c.execute("select detail from ss.audit_events where target = %s", (f"client_request:{rid}",))]
        assert len(details) == 3 and not any("AUDIT-PROBE" in str(d) or "reason" in d for d in details)
        # Approval into scope does not disclose anything to the client.
        assert c.execute("select count(*) from ss.disclosure_approvals where source_table = 'project_scope_items' and source_id = %s",
                         (str(sid),)).fetchone()[0] == 0


@coo
@seeded
def test_rejection_never_creates_scope(app):
    rid = _new_request()
    r = _login(app, VIKRAM).post(f"/api/team/client-requests/{rid}/reject", json={"reason": "Out of scope."})
    assert r.status_code == 200 and r.json()["scope_item_id"] is None
    with psycopg.connect(OWNER_URL) as c:
        assert c.execute("select count(*) from ss.project_scope_items where request_id = %s", (rid,)).fetchone()[0] == 0


@seeded
def test_confidence_cannot_authorise_an_action(app):
    from sqlalchemy import create_engine

    from secondseat.permissions import authorize, principal_for
    eng = create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    with eng.connect() as conn:
        p = principal_for(conn, {"id": "u", "role": "manager", "employee_id": 4, "active": True})
        assert not authorize(conn, p, "approve_client_request", {"type": "client_request", "id": 2, "confidence": 1.0, "verified": True}).allowed


@seeded
def test_decision_is_append_only_at_the_database(app):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError
    eng = create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    with eng.connect() as conn:
        tx = conn.begin()
        try:
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(text("update ss.client_requests set approval_status = 'unapproved', approved_by = null, approved_at = null where id = 1"))
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(text("update ss.client_requests set description = 'changed' where id = 2"))
        finally:
            tx.rollback()


@seeded
def test_assistant_team_status_is_scoped(app):
    mgr = _login(app, ROHAN).post("/api/assistant/chat", json={"message": "What is my team's project status?"}).json()
    assert "Team status" in mgr["reply"] and mgr["evidence"] and "leave" not in mgr["reply"].lower()
    peer = _login(app, KABIR).post("/api/assistant/chat", json={"message": "What is my team's project status?"}).json()
    assert "Nobody reports to you" in peer["reply"]


def _new_request() -> int:
    """A fresh unapproved request on the Coastal project, committed by the owner role (test data, local/CI only)."""
    with psycopg.connect(OWNER_URL) as c:
        rid = c.execute("select coalesce(max(id), 0) + 1 from ss.client_requests").fetchone()[0]
        c.execute("""insert into ss.client_requests(id, client_id, project_id, description, requested_at, source_type, source_ref, status)
                     values (%s, 1, 3, %s, now(), 'email', 'test', 'open')""", (rid, f"Test request {rid}"))
        c.commit()
    return rid


@seeded
def test_a_non_manager_cannot_tell_which_client_request_ids_exist(app):
    """PR review finding: the role check runs before the lookup, so the denial is identical for real and unknown ids."""
    rid, c = _new_request(), _login(app, PRIYA)
    real = c.post(f"/api/team/client-requests/{rid}/approve", json={"reason": "probe"})
    fake = c.post("/api/team/client-requests/987654321/approve", json={"reason": "probe"})
    assert real.status_code == fake.status_code == 403
    assert real.json()["error"] == fake.json()["error"]
