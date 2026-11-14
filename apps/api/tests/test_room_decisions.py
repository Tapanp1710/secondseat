"""Room-permission decisions are recorded per insight with a reason class and an explanation (T3), and the room rule holds
for account-less employees, deactivated participants and role mixes (T4). Explanations never name a participant."""
import os
import uuid

import psycopg

from conftest import requires_db
from test_permissions_workspace import PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)
NAMES = ("Priya", "Kabir", "Farah", "Rohan", "Visitor", "Lakshmi", "role", "project")


def _m(c, mode="internal", employees=(), guests=(), **extra):
    body = {"title": f"Room {uuid.uuid4().hex[:6]}", "mode": mode, "consent_confirmed": True, "project_id": 3,
            "participants": [{"employee_id": e} for e in employees] + [{"display_name": g, "external": mode == "client"} for g in guests], **extra}
    s = c.post("/api/meetings", json=body).json()
    return s["id"], {x["display_name"]: x["id"] for x in s["participants"]}


def _say(c, sid, pid, text, **kw):
    body = {"text": text, "client_key": uuid.uuid4().hex[:12], **kw}
    if pid is not None:
        body["participant_id"] = pid
    r = c.post(f"/api/meetings/{sid}/utterances", json=body)
    assert r.status_code == 200, r.text
    return r.json()["insights"]


def _decision(insights, kind):
    i = next(i for i in insights if i["kind"] == kind)
    assert i["room_explanation"] and not any(n in i["room_explanation"] for n in NAMES)
    return i["room_decision"], i["audience"]


@seeded
def test_each_room_decision_is_recorded_and_explained(app):
    r_ = _login(app, ROHAN)
    sid, p = _m(r_, employees=(5,))
    assert _decision(_say(r_, sid, p["Priya Nambiar"], "The warehouse stock confirmation is done."), "CORRECTION") == ("room", "meeting")
    assert _decision(_say(r_, sid, p["Rohan Mehta"], "SecondSeat, how is Priya Nambiar doing this week?"), "ANSWER") == ("personal_data", "private")
    assert _decision(_say(r_, sid, None, "The warehouse stock confirmation is done.", speaker_label="Someone"), "CLARIFY") == ("low_confidence", "private")
    sid, p = _m(r_, employees=(5,), guests=("Visitor",))
    assert _decision(_say(r_, sid, p["Priya Nambiar"], "The warehouse stock confirmation is done."), "CORRECTION") == ("unverified_participant", "private")
    sid, p = _m(r_, employees=(6,))  # Kabir is not on project 3
    assert _decision(_say(r_, sid, p["Rohan Mehta"], "The warehouse stock confirmation is done."), "CORRECTION") == ("project_access", "private")
    pr = _login(app, PRIYA)
    sid, p = _m(pr, mode="client", guests=("Coastal buyer",), client_id=1)
    assert _decision(_say(pr, sid, p["Coastal buyer"], "Can we get a 10% discount on this order?"), "WARNING") == ("client_mode", "private")
    sid, p = _m(pr, mode="confidential")
    assert _decision(_say(pr, sid, p["Priya Nambiar"], "The warehouse stock confirmation is done."), "CORRECTION") == ("confidential_mode", "private")


@seeded
def test_an_employee_without_an_account_counts_as_the_lowest_role(app):
    r_ = _login(app, ROHAN)
    sid, p = _m(r_, employees=(13,))  # Farah: on project 3, no account → viewer; supplier status needs analyst
    assert _decision(_say(r_, sid, p["Rohan Mehta"], "SecondSeat, which supplier is least reliable?"), "ANSWER") == ("role", "private")
    # the same project fact may be corrected in the room: Farah may read project 3
    assert _decision(_say(r_, sid, p["Rohan Mehta"], "The warehouse stock confirmation is done."), "CORRECTION") == ("room", "meeting")


@seeded
def test_a_deactivated_participant_closes_the_room(app):
    r_ = _login(app, ROHAN)
    sid, p = _m(r_, employees=(13,))
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        o.execute("update ss.employees set active = false where id = 13")
    try:
        assert _decision(_say(r_, sid, p["Rohan Mehta"], "The warehouse stock confirmation is done."), "CORRECTION") == ("unverified_participant", "private")
    finally:
        with psycopg.connect(OWNER_URL, autocommit=True) as o:
            o.execute("update ss.employees set active = true where id = 13")


@seeded
def test_shared_view_never_contains_restricted_items(app):
    r_ = _login(app, ROHAN)
    sid, p = _m(r_, employees=(5,), guests=("Visitor",))
    _say(r_, sid, p["Rohan Mehta"], "SecondSeat, which supplier is least reliable?")
    _say(r_, sid, p["Priya Nambiar"], "The warehouse stock confirmation is done.")
    assert r_.get(f"/api/meetings/{sid}/shared-view").json()["items"] == []


@seeded
def test_role_and_project_restrictions_share_one_generic_wording_in_a_small_meeting(app):
    r_ = _login(app, ROHAN)
    a, pa = _m(r_, employees=(13,))           # two people: a role restriction would point straight at Farah
    b, pb = _m(r_, employees=(6,))            # two people: a project restriction would point straight at Kabir
    role = next(i for i in _say(r_, a, pa["Rohan Mehta"], "SecondSeat, which supplier is least reliable?") if i["kind"] == "ANSWER")
    proj = next(i for i in _say(r_, b, pb["Rohan Mehta"], "The warehouse stock confirmation is done.") if i["kind"] == "CORRECTION")
    assert (role["room_decision"], proj["room_decision"]) == ("role", "project_access")   # precise internally
    assert role["room_explanation"] == proj["room_explanation"] == "Not shared with the room: audience permissions do not allow this response to be shared."

