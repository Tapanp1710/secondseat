"""Meeting lifecycle audit (S13): creation, denied and rejected creation, rejected capture, ending. Audit rows carry actor,
organisation, meeting, action, outcome and reason; never transcript or consent-note text. audit_events.at is real time."""
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from conftest import requires_db
from test_permissions_workspace import KABIR, PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)


def _rows(target=None, actor=None, since=None):
    with psycopg.connect(OWNER_URL) as o:
        q, a = "select action, actor, target, detail, at from ss.audit_events where action like 'meeting.%%'", []
        if target:
            q += " and target = %s"; a.append(target)
        if actor:
            q += " and actor = %s"; a.append(actor)
        if since:
            q += " and at >= %s"; a.append(since)
        return o.execute(q + " order by id", a).fetchall()


def _now():
    with psycopg.connect(OWNER_URL) as o:
        return o.execute("select clock_timestamp()").fetchone()[0]


@seeded
def test_creation_is_audited_without_personal_content(app):
    c = _login(app, PRIYA)
    note = f"Told everyone by email; contact 98765-{uuid.uuid4().hex[:5]}"
    s = c.post("/api/meetings", json={"title": "Audit me", "mode": "internal", "consent_confirmed": True, "project_id": 3,
                                      "consent_note": note, "participants": [{"employee_id": 6}]}).json()
    rows = _rows(target=f"meeting:{s['id']}")
    assert [r[0] for r in rows] == ["meeting.created"]
    action, actor, _, d, at = rows[0]
    assert actor == PRIYA and d["outcome"] == "ok" and d["mode"] == "internal" and d["project_id"] == 3
    assert d["consent_confirmed"] is True and d["has_consent_note"] is True and d["organisation"]
    assert note not in json.dumps(d) and "Audit me" not in json.dumps(d)
    # audit time is the real recording time, not the organisation's (simulated) clock
    assert at > datetime(2026, 11, 11, tzinfo=timezone.utc) or at > _now() - timedelta(minutes=5)


@seeded
def test_refused_creations_are_audited_with_a_reason(app):
    since = _now()
    c = _login(app, PRIYA)
    assert c.post("/api/meetings", json={"title": "x", "mode": "internal"}).status_code == 422                       # no consent
    assert c.post("/api/meetings", json={"title": "x", "mode": "internal", "consent_confirmed": True,
                                         "occurred_at": "2026-12-01T10:00:00+05:30"}).status_code == 422             # future
    assert _login(app, KABIR).post("/api/meetings", json={"title": "x", "mode": "internal", "consent_confirmed": True,
                                                          "project_id": 3}).status_code == 403                       # no project access
    got = {(r[0], r[1], r[3].get("reason")) for r in _rows(since=since)}
    assert ("meeting.create_rejected", PRIYA, "consent_required") in got
    assert ("meeting.create_rejected", PRIYA, "future_event") in got
    assert ("meeting.create_denied", KABIR, "forbidden") in got


@seeded
def test_rejected_capture_and_ending_are_audited_and_contain_no_transcript(app):
    c = _login(app, PRIYA)
    off = c.post("/api/meetings", json={"title": "Off", "mode": "off"}).json()
    secret = f"secret-{uuid.uuid4().hex[:8]}"
    assert c.post(f"/api/meetings/{off['id']}/utterances", json={"text": secret, "client_key": uuid.uuid4().hex[:12]}).status_code == 409
    live = c.post("/api/meetings", json={"title": "Live", "mode": "internal", "consent_confirmed": True, "participants": [{"employee_id": 4}]}).json()
    assert _login(app, ROHAN).post(f"/api/meetings/{live['id']}/end").status_code == 403                             # not the organiser
    assert _login(app, ROHAN).post(f"/api/meetings/{live['id']}/utterances", json={"text": secret, "client_key": uuid.uuid4().hex[:12]}).status_code == 403
    # someone who cannot see the meeting gets the same 404 as an unknown id (PR review finding), and the attempt is still audited
    assert _login(app, KABIR).post(f"/api/meetings/{live['id']}/end").status_code == 404
    assert _login(app, KABIR).post(f"/api/meetings/{live['id']}/utterances", json={"text": secret, "client_key": uuid.uuid4().hex[:12]}).status_code == 404
    assert _login(app, KABIR).post(f"/api/meetings/{uuid.uuid4()}/end").status_code == 404
    assert c.post(f"/api/meetings/{live['id']}/end").status_code == 200
    assert c.post(f"/api/meetings/{live['id']}/utterances", json={"text": secret, "client_key": uuid.uuid4().hex[:12]}).status_code == 409
    off_rows = [(r[0], r[3].get("reason")) for r in _rows(target=f"meeting:{off['id']}")]
    assert ("meeting.capture_rejected", "capture_off") in off_rows
    live_rows = [(r[0], r[1], r[3].get("reason") or r[3]["outcome"]) for r in _rows(target=f"meeting:{live['id']}")]
    assert ("meeting.end_denied", ROHAN, "not_organiser") in live_rows
    assert ("meeting.capture_rejected", ROHAN, "not_organiser") in live_rows
    assert ("meeting.ended", PRIYA, "ok") in live_rows
    assert ("meeting.capture_rejected", PRIYA, "meeting_ended") in live_rows
    assert all(secret not in json.dumps(r[3]) for r in _rows(target=f"meeting:{off['id']}") + _rows(target=f"meeting:{live['id']}"))


@seeded
def test_mode_and_consent_cannot_be_changed_after_creation(app):
    c = _login(app, PRIYA)
    s = c.post("/api/meetings", json={"title": "Fixed", "mode": "client", "consent_confirmed": True, "project_id": 3, "client_id": 1}).json()
    for verb in ("put", "patch"):
        r = getattr(c, verb)(f"/api/meetings/{s['id']}", json={"mode": "internal", "consent_confirmed": False})
        assert r.status_code in (404, 405)
    assert c.get(f"/api/meetings/{s['id']}").json()["mode"] == "client"


@seeded
def test_the_api_role_cannot_alter_or_delete_audit_rows():
    with psycopg.connect(os.environ["DATABASE_URL"]) as api:
        for sql in ("update ss.audit_events set action = 'x' where action like 'meeting.%'", "delete from ss.audit_events where action like 'meeting.%'"):
            with pytest.raises(psycopg.Error):
                api.execute(sql)
            api.rollback()


@seeded
def test_audit_details_are_readable_only_by_executives(app):
    from conftest import USERS
    for who in (PRIYA, ROHAN, USERS["manager"], USERS["analyst"]):
        assert _login(app, who).get("/api/admin/audit").status_code == 403
    rows = _login(app, USERS["executive"]).get("/api/admin/audit", params={"limit": 50}).json()["items"]
    allowed = {"organisation", "outcome", "reason", "mode", "project_id", "client_id", "consent_confirmed", "source", "has_consent_note",
               "occurred_at", "time_source", "participants", "linked"}
    # live capture (migration 0020): ids, enums and counters only
    live_ids = {"stream", "utterance_id", "participant_id"}
    live_enums = {"provider": r"[a-z_]{1,60}", "provider_kind": r"local_stt|development", "source_kind": r"microphone|tab_audio",
                  "speaker_policy": r"organiser_only|unknown", "identity_status": r"verified|claimed|unverified"}
    live_counts = {"chunks", "finals", "missing", "duplicates", "captures_reassigned"}
    meeting_rows = [r for r in rows if str(r.get("action", "")).startswith("meeting.")]
    assert meeting_rows and all(set(r["detail"]) <= allowed | live_ids | set(live_enums) | live_counts for r in meeting_rows)  # no free text
    import re
    for r in meeting_rows:
        d = r["detail"]
        for k in live_counts & set(d):
            assert isinstance(d[k], int)
        for k in live_ids & set(d):
            assert isinstance(d[k], int) or re.fullmatch(r"[0-9a-f-]{36}", str(d[k]))
        for k, pat in live_enums.items():
            if k in d:
                assert re.fullmatch(pat, str(d[k]))


@seeded
def test_a_legacy_session_with_unknown_provenance_can_still_be_ended(app):
    c = _login(app, PRIYA)
    s = c.post("/api/meetings", json={"title": "Legacy end", "mode": "internal", "consent_confirmed": True}).json()
    with psycopg.connect(OWNER_URL, autocommit=True) as o:   # the state 0017 classifies: event time, provenance unknown
        o.execute("update ss.meeting_sessions set occurred_at_source = 'unknown' where id = %s", (s["id"],))
    assert c.get(f"/api/meetings/{s['id']}").json()["time_source"] == "unknown"
    assert c.post(f"/api/meetings/{s['id']}/end").status_code == 200

