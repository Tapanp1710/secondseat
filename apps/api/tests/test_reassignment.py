"""Commitment reassignment (T7): authority from the reporting line only, a reason is required, every attempt is an
append-only action record, and the database lets the API role change only owner/department of an open commitment."""
import os
import uuid

import psycopg
import pytest

from conftest import requires_db
from test_permissions_workspace import ARJUN, KABIR, PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)


def _commitment(app, owner_name="Priya Nambiar", employees=(5,)):
    r_ = _login(app, ROHAN)
    s = r_.post("/api/meetings", json={"title": f"Sync {uuid.uuid4().hex[:6]}", "mode": "internal", "consent_confirmed": True,
                                       "project_id": 3, "participants": [{"employee_id": e} for e in employees]}).json()
    pid = next(x["id"] for x in s["participants"] if x["display_name"] == owner_name)
    cap = r_.post(f"/api/meetings/{s['id']}/utterances", json={"participant_id": pid, "client_key": uuid.uuid4().hex[:12],
                                                               "text": f"I'll send the {uuid.uuid4().hex[:5]} trims list by 20 Nov."}).json()["captures"][0]
    return int(r_.post(f"/api/meetings/{s['id']}/captures/{cap['id']}/confirm").json()["linked_id"])


def _actions(cid):
    with psycopg.connect(OWNER_URL) as o:
        return [r[0] for r in o.execute("select outcome from ss.action_requests where action = 'reassign_commitment' and resource_id = %s order by id",
                                        (str(cid),)).fetchall()]


@seeded
def test_manager_reassigns_within_the_line_with_a_reason(app):
    cid = _commitment(app)
    r_ = _login(app, ROHAN)
    assert r_.post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 6, "reason": " "}).status_code == 422
    r = r_.post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 6, "reason": "Priya is on leave next week"})
    assert r.status_code == 200 and r.json()["owner_id"] == 6 and r.json()["previous_owner_id"] == 5
    assert any(x["commitment_id"] == cid for x in _login(app, KABIR).get("/api/meetings/follow-through").json()["commitments"])
    assert all(x["commitment_id"] != cid for x in _login(app, PRIYA).get("/api/meetings/follow-through").json()["commitments"])
    assert _actions(cid) == ["executed"]


@seeded
def test_peers_and_managers_outside_the_line_are_denied_and_recorded(app):
    cid = _commitment(app)
    assert _login(app, KABIR).post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 6, "reason": "x"}).status_code == 403
    assert _login(app, ARJUN).post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 8, "reason": "x"}).status_code == 403
    # the new owner must also be in the caller's line (Arjun, #8, is not in Rohan's)
    assert _login(app, ROHAN).post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 8, "reason": "x"}).status_code == 403
    assert _actions(cid) == ["denied", "denied", "denied"]
    assert _login(app, ROHAN).post("/api/team/commitments/999999/reassign", json={"new_owner_id": 6, "reason": "x"}).status_code == 404


@seeded
def test_a_closed_commitment_cannot_be_reassigned(app):
    cid = _commitment(app)
    assert _login(app, PRIYA).post(f"/api/me/commitments/{cid}/complete", json={}).status_code == 200
    assert _login(app, ROHAN).post(f"/api/team/commitments/{cid}/reassign", json={"new_owner_id": 6, "reason": "late"}).status_code == 409
    assert _actions(cid) == ["conflict"]


@seeded
def test_the_api_role_can_only_change_owner_of_open_commitments():
    with psycopg.connect(os.environ["DATABASE_URL"]) as api:
        done, owner = api.execute("select id, owner_id from ss.commitments where status = 'done' and owner_id <> 6 limit 1").fetchone()
        opened = api.execute("select id from ss.commitments where status = 'open' limit 1").fetchone()[0]
        n = api.execute("update ss.commitments set owner_id = 6 where id = %s", (done,)).rowcount   # RLS: closed rows are not updatable
        assert n == 0 and api.execute("select owner_id from ss.commitments where id = %s", (done,)).fetchone()[0] == owner
        api.rollback()
        for sql in ("update ss.commitments set description = 'x' where id = %s",           # column not granted
                    "update ss.commitments set status = 'missed' where id = %s"):             # not a permitted transition
            with pytest.raises(psycopg.Error):
                api.execute(sql, (opened,))
            api.rollback()
