"""Permission engine, employee workspace and people/work data integrity (migration 0010 + scripts/seed_people_work.py).

Accounts (local seed): priya (employee 5, analyst) reports to rohan (employee 4, manager); kabir (employee 6) is
priya's peer; arjun (employee 8, manager) runs a different team. The four original demo accounts are unmapped.
Constraint tests run as the database owner inside a transaction that is always rolled back.
"""
import os

import jwt
import pytest

from conftest import DEMO_PASSWORD, USERS, requires_db

pytestmark = requires_db
PRIYA, ROHAN, KABIR, ARJUN = ("priya.nambiar@demo.secondseat.app", "rohan.mehta@demo.secondseat.app",
                              "kabir.ahluwalia@demo.secondseat.app", "arjun.pillai@demo.secondseat.app")
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)


def _seeded() -> bool:
    try:
        import psycopg
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as c:
            return c.execute("select count(*) from ss.app_users where email = %s and employee_id = 5", (PRIYA,)).fetchone()[0] == 1
    except Exception:
        return False


seeded = pytest.mark.skipif(not _seeded(), reason="people/work seed not loaded (scripts/seed_people_work.py)")


def _login(app, email):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def owner():
    """Owner connection in a transaction that is always rolled back (constraint and what-if tests)."""
    from sqlalchemy import create_engine
    eng = create_engine(OWNER_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    with eng.connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()


def _p(conn, eid, role="analyst", active=True, user_id="u-test"):
    from secondseat.permissions import principal_for
    return principal_for(conn, {"id": user_id, "role": role, "employee_id": eid, "active": active})


# ───────────────────────── permission engine (positive and negative) ─────────────────────────

@seeded
def test_employee_reads_own_work_and_own_private_records(app):
    c = _login(app, PRIYA)
    assert c.get("/api/me/profile").json()["employee"]["id"] == 5
    j = c.get("/api/me/journal").json()["items"]
    assert any(x["privacy"] == "private" for x in j) and all(x["employee_id"] == 5 for x in j)


@seeded
def test_peer_cannot_read_another_employees_work(app):
    c = _login(app, KABIR)
    assert c.get("/api/employees/5/weekly-summary").status_code == 403
    assert c.get("/api/employees/5/journal").status_code == 403


@seeded
def test_manager_reads_direct_report_work_but_never_private_entries(app):
    c = _login(app, ROHAN)
    r = c.get("/api/employees/5/journal")
    assert r.status_code == 200
    items = r.json()["items"]
    assert items and all(x["privacy"] != "private" for x in items)
    assert "leave" not in str(items).lower()
    assert c.get("/api/employees/5/weekly-summary").status_code == 200


@seeded
def test_manager_outside_reporting_scope_is_denied(app):
    assert _login(app, ARJUN).get("/api/employees/5/weekly-summary").status_code == 403


@seeded
def test_manager_cannot_read_a_reports_private_assistant_conversation(app):
    pc = _login(app, PRIYA)
    cid = pc.post("/api/assistant/chat", json={"message": "Give me my weekly work update"}).json()["conversation_id"]
    assert pc.get(f"/api/assistant/conversations/{cid}").status_code == 200
    assert _login(app, ROHAN).get(f"/api/assistant/conversations/{cid}").status_code == 404
    assert _login(app, KABIR).get(f"/api/assistant/conversations/{cid}").status_code == 404


@seeded
def test_project_member_vs_non_member(app, owner):
    from secondseat.permissions import authorize
    assert authorize(owner, _p(owner, 5), "read", {"type": "project", "id": 3}).allowed          # member
    assert not authorize(owner, _p(owner, 16), "read", {"type": "project", "id": 3}).allowed     # marketing, not a member
    assert authorize(owner, _p(owner, 16), "read", {"type": "work_record", "employee_id": 17, "privacy": "project", "project_id": 1}).allowed
    assert not authorize(owner, _p(owner, 13), "read", {"type": "work_record", "employee_id": 17, "privacy": "project", "project_id": 1}).allowed


@seeded
def test_client_supplied_org_or_scope_parameters_are_ignored(app):
    c = _login(app, PRIYA)
    for params, headers in (({"org": "other"}, {}), ({"employee_id": 6}, {}), ({}, {"X-Org": "other", "X-Employee-Id": "6"})):
        assert c.get("/api/me/profile", params=params, headers=headers).json()["employee"]["id"] == 5


@seeded
def test_forged_or_edited_session_claims_are_rejected(app):
    c = _login(app, KABIR)
    claims = jwt.decode(c.cookies.get("ss_session"), options={"verify_signature": False})
    from fastapi.testclient import TestClient
    x = TestClient(app)
    x.cookies.set("ss_session", jwt.encode({**claims, "role": "executive", "employee_id": 4}, "not-the-secret-" + "x" * 30, algorithm="HS256"))
    assert x.get("/api/me/profile").status_code == 401


@seeded
def test_unknown_or_cross_tenant_employee_id_is_denied(app):
    c = _login(app, ROHAN)
    for eid in (99999, -1, 0):
        r = c.get(f"/api/employees/{eid}/weekly-summary")
        assert r.status_code == 403 and "employee" not in r.json()


def test_unmapped_account_is_safely_denied_personal_data(app):
    c = _login(app, USERS["analyst"])
    r = c.get("/api/me/profile")
    assert r.status_code == 403 and r.json()["error"]["code"] == "unmapped_account"
    j = c.post("/api/assistant/chat", json={"message": "Give me my weekly work update"}).json()
    assert "not linked to an employee record" in j["reply"]


@seeded
def test_client_safe_requires_an_explicit_disclosure_approval(app, owner):
    from secondseat.permissions import authorize
    p = _p(owner, 5)
    ok = {"type": "scope_item", "source_table": "project_scope_items", "source_id": 2, "client_id": 1, "project_id": 3}
    assert authorize(owner, p, "disclose", ok).allowed
    assert not authorize(owner, p, "disclose", {**ok, "source_id": 1}).allowed                     # superseded, never approved
    assert not authorize(owner, p, "disclose", {**ok, "source_table": "client_requests", "source_id": 2}).allowed  # unapproved request
    assert not authorize(owner, p, "disclose", {**ok, "client_id": 2}).allowed                     # other client
    assert not authorize(owner, _p(owner, 16), "disclose", ok).allowed                            # cannot read the project
    v = _login(app, PRIYA).get("/api/projects/3/client-view", params={"client_id": 2}).json()
    assert v["disclosable"] == []


@seeded
def test_confidence_never_grants_permission(owner):
    from secondseat.permissions import authorize
    p = _p(owner, 6)
    for res in ({"type": "employee", "id": 5, "confidence": 0.99}, {"type": "work_record", "employee_id": 5, "privacy": "team",
                                                                      "project_id": None, "confidence": 1.0, "verified": True}):
        action = "read_work" if res["type"] == "employee" else "read"
        if res["type"] == "work_record":
            res = {**res, "employee_id": 21}  # someone outside kabir's teams/projects/reporting line
        assert not authorize(owner, p, action, res).allowed


@seeded
def test_private_records_are_never_visible_to_managers_or_executives(owner):
    from secondseat.permissions import authorize
    rec = {"type": "work_record", "employee_id": 5, "privacy": "private", "project_id": None}
    assert authorize(owner, _p(owner, 5), "read", rec).allowed
    assert not authorize(owner, _p(owner, 4, "manager"), "read", rec).allowed
    assert not authorize(owner, _p(owner, 1, "executive"), "read", rec).allowed


@seeded
def test_multiple_teams(owner):
    from secondseat.permissions import authorize
    rec = {"type": "work_record", "employee_id": 7, "privacy": "team", "project_id": None}  # 7 is in Merchandising and Supply Chain
    assert authorize(owner, _p(owner, 9), "read", rec).allowed     # supply chain team-mate
    assert authorize(owner, _p(owner, 6), "read", rec).allowed     # merchandising team-mate
    assert not authorize(owner, _p(owner, 16), "read", rec).allowed


@seeded
def test_manager_scope_follows_reassignment(owner):
    from sqlalchemy import text

    from secondseat.permissions import authorize
    assert authorize(owner, _p(owner, 4, "manager"), "read_work", {"type": "employee", "id": 5}).allowed
    owner.execute(text("update ss.employees set manager_id = 8 where id = 5"))
    assert not authorize(owner, _p(owner, 4, "manager"), "read_work", {"type": "employee", "id": 5}).allowed
    assert authorize(owner, _p(owner, 8, "manager"), "read_work", {"type": "employee", "id": 5}).allowed
    assert authorize(owner, _p(owner, 2, "manager"), "read_work", {"type": "employee", "id": 5}).allowed  # still in 2's line (transitive)


@seeded
def test_disabled_employee_or_account_is_unmapped(owner):
    from sqlalchemy import text

    from secondseat.permissions import authorize
    assert not _p(owner, 5, active=False).mapped
    owner.execute(text("update ss.employees set active = false where id = 5"))
    p = _p(owner, 5)
    assert not p.mapped and not authorize(owner, p, "read_work", {"type": "employee", "id": 5}).allowed


# ───────────────────────── workspace behaviour ─────────────────────────

@seeded
def test_weekly_summary_is_evidence_backed_and_states_gaps(app):
    w = _login(app, PRIYA).get("/api/me/weekly-summary").json()
    items = [it for sec in w["sections"].values() for it in sec]
    assert items and all(it["evidence"] for it in items)
    assert all(it["basis"] in ("verified", "recorded statement", "inference", "unverified") for it in items)
    assert isinstance(w["not_recorded"], list)


@seeded
def test_empty_workspace_reports_nothing_recorded(owner):
    from secondseat.services import workspace as W
    w = W.weekly_summary(owner, _p(owner, 25), 25)   # Chief of Staff: no tasks or journal in the seed
    assert set(w["not_recorded"]) >= {"completed", "in_progress", "outstanding", "blockers"}


@seeded
def test_blockers_name_the_dependency_and_its_owner(app):
    b = _login(app, PRIYA).get("/api/me/blockers").json()["items"]
    assert any(x["task"]["id"] == 9 and any(w["id"] == 11 for w in x["waiting_on"]) for x in b)


@seeded
def test_unapproved_client_request_is_never_presented_as_approved_scope(app):
    reqs = _login(app, PRIYA).get("/api/me/client-requests").json()["items"]
    by = {r["id"]: r for r in reqs}
    assert by[1]["in_approved_scope"] is True
    assert by[2]["in_approved_scope"] is False and by[3]["in_approved_scope"] is False and by[4]["in_approved_scope"] is False


@seeded
def test_handover_separates_inferred_notes(app):
    h = _login(app, KABIR).get("/api/me/handover").json()
    assert all(n["epistemic_status"] in ("inferred", "unverified") for n in h["unverified_or_inferred_notes"])
    assert any("size charts" in n["summary"].lower() for n in h["unverified_or_inferred_notes"])


@seeded
def test_duplicate_note_ingestion_is_idempotent(app):
    c = _login(app, PRIYA)
    body = {"summary": "Checked the Coastal pick list.", "privacy": "project", "project_id": 3, "client_key": "test-dup-0001"}
    a, b = c.post("/api/me/journal", json=body).json(), c.post("/api/me/journal", json=body).json()
    assert a["id"] == b["id"] and b["created"] is False


@seeded
def test_note_cannot_be_attached_to_a_project_you_are_not_on(app):
    r = _login(app, KABIR).post("/api/me/journal", json={"summary": "x", "privacy": "project", "project_id": 3, "client_key": "test-np-0001"})
    assert r.status_code == 403


@seeded
def test_manager_access_to_a_report_is_audited(app, owner):
    from sqlalchemy import text
    _login(app, ROHAN).get("/api/employees/5/weekly-summary")
    n = owner.execute(text("select count(*) from ss.audit_events where action = 'workspace.read_other' and target = 'employee:5'")).scalar()
    assert n >= 1


@seeded
def test_assistant_respects_the_same_permissions(app):
    peer = _login(app, KABIR).post("/api/assistant/chat", json={"message": "How is Priya Nambiar doing this week?"}).json()
    assert "don't have access" in peer["reply"] and "Coastal" not in peer["reply"]
    mgr = _login(app, ROHAN).post("/api/assistant/chat", json={"message": "How is Priya Nambiar doing this week?"}).json()
    assert "Priya Nambiar's week" in mgr["reply"] and "leave" not in mgr["reply"].lower()
    own = _login(app, PRIYA).post("/api/assistant/chat", json={"message": "What is blocking my work?"}).json()
    assert "#11" in own["reply"] and own["evidence"]


# ───────────────────────── database integrity (owner, rolled back) ─────────────────────────

@seeded
@pytest.mark.parametrize("sql", [
    "insert into ss.task_dependencies values (3, 3, 'blocks')",                       # self-dependency
    "insert into ss.task_dependencies values (5, 3, 'blocks')",                       # 3 -> 4 -> 5 -> 3 cycle
    "update ss.employees set manager_id = 5 where id = 4",                            # 4 manages 5; 5 managing 4 is circular
    "update ss.employees set manager_id = 5 where id = 5",                            # own manager
    "insert into ss.tasks(id,project_id,title,assignee_id,status,created_at) values (999,3,'x',16,'todo',now())",  # not a member
    "update ss.work_journal set summary = 'rewritten' where id = (select min(id) from ss.work_journal)",   # append-only
    "delete from ss.work_journal where id = (select min(id) from ss.work_journal)",
    "update ss.project_scope_items set description = 'x' where id = 2",               # approved scope is append-only
    "insert into ss.work_journal(employee_id,event_type,occurred_at,summary,source_type,source_id,evidence,epistemic_status,privacy,idempotency_key) "
    "values (5,'note',now(),'claim','note','x','[]','observed','private','test-observed-no-evidence')",                    # observed needs evidence
    "insert into ss.client_requests(id,client_id,project_id,description,requested_at,source_type,source_ref,status,approval_status) "
    "values (999,1,3,'x',now(),'email','e','open','approved')",                      # approved without approver
    "insert into ss.app_users(email,display_name,role,employee_id,password_hash) values ('dup@x','d','viewer',5,'h')",  # duplicate mapping
])
def test_integrity_constraints(owner, sql):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    with pytest.raises(DBAPIError):
        with owner.begin_nested():
            owner.execute(text(sql))


@seeded
def test_supersession_links_corrections_without_rewriting(owner):
    from sqlalchemy import text

    from secondseat.services import workspace as W
    first = owner.execute(text("""insert into ss.work_journal(employee_id,event_type,occurred_at,summary,source_type,source_id,
                                 epistemic_status,privacy,idempotency_key) values (5,'note',now(),'Pick list is 180 units','note','t1','stated','project','test-sup-1')
                                 returning id""")).scalar()
    owner.execute(text("""insert into ss.work_journal(employee_id,event_type,occurred_at,summary,source_type,source_id,epistemic_status,
                          privacy,idempotency_key,supersedes) values (5,'note',now(),'Correction: pick list is 200 units','note','t2','stated',
                          'project','test-sup-2',:f)"""), {"f": first})
    j = {x["id"]: x for x in W.journal(owner, _p(owner, 5), 5)}
    assert j[first]["summary"] == "Pick list is 180 units" and j[first]["superseded_by"] is not None
