"""Iteration 4 QA: employee memory answers (scenario A), cross-meeting memory correctness and privacy (C), follow-through and
meeting preparation (D), and simulated-clock dating of everything the app writes into organisational history."""
import os
import uuid

import psycopg

from conftest import USERS, requires_db
from test_permissions_workspace import KABIR, PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)
VIKRAM = "vikram.sethi@demo.secondseat.app"
BASES = {"record", "stated", "observed", "inferred", "unverified"}


def k():
    return uuid.uuid4().hex[:16]


def _say(c, sid, pid, text):
    r = c.post(f"/api/meetings/{sid}/utterances", json={"participant_id": pid, "text": text, "client_key": k()})
    assert r.status_code == 200, r.text
    return r.json()


def _meeting(c, title, mode="internal", project_id=3, participants=(), **extra):
    body = {"title": title, "mode": mode, "consent_confirmed": True, "participants": [{"employee_id": e} for e in participants], **extra}
    if project_id is not None:
        body["project_id"] = project_id
    r = c.post("/api/meetings", json=body)
    assert r.status_code == 200, r.text
    s = r.json()
    return s["id"], {x["display_name"]: x["id"] for x in s["participants"]}


def _cross(insights):
    """Cross-meeting discrepancy or change notes (not 'Consistent:' agreement notes, which T5 added)."""
    return [i for i in insights if i["kind"] == "INSIGHT" and any(e["table"] == "meeting_sessions" for e in (i["evidence"] or []))
            and not i["title"].startswith("Consistent:")]


def _sim_end(o):
    return o.execute("select ((value)::date + 1)::timestamp at time zone 'Asia/Kolkata' from ss.org_settings where key = 'sim_as_of'").fetchone()[0]


# ───────── scenario A: employee organisational memory ─────────

@seeded
def test_employee_memory_views_are_grounded_dated_and_labelled(app):
    c = _login(app, PRIYA)
    # The seed has no overdue task, so add one for the duration of this test; otherwise the per-line checks below would
    # never run for overdue-tasks (PR review finding: vacuous loop). Test data on the local/CI database only.
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        tid = o.execute("select coalesce(max(id), 0) + 1 from ss.tasks").fetchone()[0]
        o.execute("""insert into ss.tasks(id, project_id, title, assignee_id, status, created_at, due_on)
                     values (%s, 3, 'Overdue probe', 5, 'todo', '2026-11-01T09:00:00Z', '2026-11-05')""", (tid,))
    try:
        for path in ("responsibilities", "overdue-tasks", "project-decisions", "changes-since-last-meeting", "focus"):
            r = c.get(f"/api/me/{path}")
            assert r.status_code == 200, (path, r.text)
            d = r.json()
            assert d["as_of"] == "2026-11-10" and d["title"]
            assert d["lines"], (path, "no lines: the checks below would pass vacuously")
            for ln in d["lines"]:
                assert ln["basis"] in BASES and ln["evidence"] and all("table" in e for e in ln["evidence"]), (path, ln)
        od = c.get("/api/me/overdue-tasks").json()["lines"]
        assert any(f"Task #{tid} Overdue probe" in ln["text"] and "5 days overdue" in ln["text"] for ln in od), od
    finally:
        with psycopg.connect(OWNER_URL, autocommit=True) as o:
            o.execute("delete from ss.tasks where id = %s and title = 'Overdue probe'", (tid,))
    resp = c.get("/api/me/responsibilities").json()
    assert any(e["table"] == "tasks" and e["id"] == 9 for ln in resp["lines"] for e in ln["evidence"])  # task #9 is Priya's
    ch = c.get("/api/me/changes-since-last-meeting").json()
    assert ch["since"]["meeting_id"] == 78 and ch["since"]["evidence"][0]["table"] == "meetings"
    assert any(ln["basis"] == "stated" for ln in ch["lines"])  # journal notes are statements, not facts
    assert c.get("/api/me/focus").json()["ordering"]["basis"] == "rule"


@seeded
def test_employee_memory_views_never_leak_other_peoples_private_notes(app):
    with psycopg.connect(OWNER_URL) as o:
        private = [r[0] for r in o.execute("select summary from ss.work_journal where employee_id <> 5 and privacy = 'private'").fetchall()]
    text_ = " ".join(ln["text"] for path in ("responsibilities", "project-decisions", "changes-since-last-meeting", "focus")
                     for ln in _login(app, PRIYA).get(f"/api/me/{path}").json()["lines"])
    assert private and not any(s[:60] in text_ for s in private)


@seeded
def test_assistant_answers_the_six_scenario_a_questions_from_records(app):
    c = _login(app, PRIYA)
    expect = {"What am I currently responsible for?": "responsible", "What commitments did I make in previous meetings?": "meetings",
              "Which tasks are overdue?": "overdue", "What decisions affect my project?": "Decisions",
              "What changed since my last meeting?": "Changes since", "What should I focus on this week?": "focus"}
    for q, word in expect.items():
        j = c.post("/api/assistant/chat", json={"message": q}).json()
        reply = j.get("reply") or j.get("answer") or ""
        assert word.lower() in reply.lower(), (q, reply[:300])
        assert "as of 2026-11-10" in reply


@seeded
def test_unmapped_account_gets_no_personal_memory(app):
    assert _login(app, USERS["analyst"]).get("/api/me/focus").status_code == 403


# ───────── scenario C: cross-meeting memory ─────────

@seeded
def test_unresolved_discrepancy_cites_both_statements_and_decides_nothing(app):
    c = _login(app, PRIYA)
    a, pa = _meeting(c, "Linen sample sync", project_id=2)
    _say(c, a, pa["Priya Nambiar"], "The linen swatch book reaches the mill on 18 Nov.")
    b, pb = _meeting(c, "Linen follow-up", project_id=2)
    r = _say(c, b, pb["Priya Nambiar"], "The linen swatch book reaches the mill on 21 Nov.")
    ins = _cross(r["insights"])
    assert len(ins) == 1
    i = ins[0]
    assert i["title"].startswith("Unresolved") and i["basis"] == "inferred" and i["confidence"] <= 0.6 and i["audience"] == "private"
    assert "has not decided" in i["detail"]
    labels = [e.get("label") or "" for e in i["evidence"] if e["table"] == "meeting_utterances"]
    assert len(labels) == 2 and "18 Nov" in labels[0] and "21 Nov" in labels[1]  # both source statements, with dates
    # the earlier statement is inspectable by the organiser
    tr = c.get(f"/api/meetings/{a}/transcript").json()["items"]
    assert any(t["id"] == i["evidence"][0]["id"] for t in tr)


@seeded
def test_a_change_explained_by_approved_scope_is_not_a_discrepancy(app):
    c = _login(app, PRIYA)
    a, pa = _meeting(c, "Coastal delivery check")
    _say(c, a, pa["Priya Nambiar"], "Coastal shirt delivery target is 24 Nov.")
    b, pb = _meeting(c, "Coastal delivery recheck")
    r = _say(c, b, pb["Priya Nambiar"], "Coastal shirt delivery target is 28 Nov.")  # 28 Nov is in approved scope #1
    ins = _cross(r["insights"])
    assert ins and not ins[0]["title"].startswith("Unresolved") and ins[0]["basis"] == "verified"
    assert any(e["table"] == "project_scope_items" for e in ins[0]["evidence"])


@seeded
def test_cross_meeting_isolation_projects_confidential_off_and_other_people(app):
    c = _login(app, PRIYA)
    other, po = _meeting(c, "Festive sync", project_id=1)
    _say(c, other, po["Priya Nambiar"], "The courier pickup for hang tags is on 3 Dec.")           # different project
    conf, pc = _meeting(c, "Restricted", mode="confidential")
    _say(c, conf, pc["Priya Nambiar"], "The courier pickup for hang tags is on 4 Dec.")             # confidential
    off = c.post("/api/meetings", json={"title": "Off", "mode": "off", "project_id": 3}).json()
    assert c.post(f"/api/meetings/{off['id']}/utterances", json={"text": "The courier pickup for hang tags is on 6 Dec.",
                                                                 "client_key": k()}).status_code == 409  # off records nothing
    v = _login(app, VIKRAM)
    vs, pv = _meeting(v, "Owner-only call")
    _say(v, vs, pv["Vikram Sethi"], "The courier pickup for hang tags is on 7 Dec.")                 # someone else's meeting
    mine, pm = _meeting(c, "Hang tag courier")
    r = _say(c, mine, pm["Priya Nambiar"], "The courier pickup for hang tags is on 9 Dec.")
    titles = " ".join(i["title"] for i in _cross(r["insights"]))
    for d in ("03 Dec", "04 Dec", "06 Dec", "07 Dec"):
        assert d not in titles


@seeded
def test_ambiguous_duplicate_and_dateless_statements_are_not_paired(app):
    c = _login(app, PRIYA)
    a, pa = _meeting(c, "Ambiguity", project_id=2)
    _say(c, a, pa["Priya Nambiar"], "Linen dye lot approval is on 12 Nov or 14 Nov.")  # two dates: ambiguous
    r = _say(c, a, pa["Priya Nambiar"], "Linen dye lot approval is on 16 Nov.")
    assert _cross(r["insights"]) == []
    r = _say(c, a, pa["Priya Nambiar"], "Linen dye lot approval is on 16 Nov.")  # same statement again: duplicate, no change
    assert _cross(r["insights"]) == []
    r = _say(c, a, pa["Priya Nambiar"], "Linen dye lot approval is still pending.")  # no date
    assert _cross(r["insights"]) == []


@seeded
def test_revoked_project_access_is_respected_at_retrieval_time(app):
    c = _login(app, PRIYA)
    a, pa = _meeting(c, "Before revocation")
    _say(c, a, pa["Priya Nambiar"], "Coastal carton labels go out on 19 Nov.")
    b, pb = _meeting(c, "Still open")
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        role, since = o.execute("delete from ss.project_members where project_id = 3 and employee_id = 5 returning role, since").fetchone()
    try:
        r = _say(c, b, pb["Priya Nambiar"], "Coastal carton labels go out on 26 Nov.")
        assert _cross(r["insights"]) == [] and not any(i["kind"] == "CORRECTION" for i in r["insights"])
        assert c.get("/api/meetings/prep", params={"project_id": 3}).status_code == 404
    finally:
        with psycopg.connect(OWNER_URL, autocommit=True) as o:
            o.execute("insert into ss.project_members(project_id, employee_id, role, since) values (3, 5, %s, %s) on conflict do nothing",
                      (role, since))
    assert c.get("/api/meetings/prep", params={"project_id": 3}).status_code == 200


# ───────── scenario D: follow-through and preparation ─────────

def _confirmed_commitment(r_, text, participants=(5,)):
    sid, p = _meeting(r_, f"Sync {k()}", participants=participants)
    cap = _say(r_, sid, p["Priya Nambiar"], text)["captures"][0]
    done = r_.post(f"/api/meetings/{sid}/captures/{cap['id']}/confirm").json()
    return sid, cap, int(done["linked_id"])


@seeded
def test_follow_through_ownership_completion_and_reassignment(app):
    r_ = _login(app, ROHAN)
    sid, cap, cid = _confirmed_commitment(r_, "I'll send the Coastal carton spec by 5 Nov.", participants=(5, 6))
    pri = _login(app, PRIYA).get("/api/meetings/follow-through").json()
    assert any(x["commitment_id"] == cid and x["overdue_days"] == 5 for x in pri["overdue"])  # 10 Nov - 5 Nov
    # a fellow attendee does not receive Priya's commitment
    assert all(x["commitment_id"] != cid for x in _login(app, KABIR).get("/api/meetings/follow-through").json()["commitments"])
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        o.execute("update ss.commitments set owner_id = 6 where id = %s", (cid,))  # reassigned to Kabir
    try:
        assert all(x["commitment_id"] != cid for x in _login(app, PRIYA).get("/api/meetings/follow-through").json()["commitments"])
        kab = _login(app, KABIR).get("/api/meetings/follow-through").json()
        assert any(x["commitment_id"] == cid for x in kab["commitments"])
        with psycopg.connect(OWNER_URL, autocommit=True) as o:
            o.execute("update ss.commitments set status = 'done', resolved_at = made_at where id = %s", (cid,))
        kab = _login(app, KABIR).get("/api/meetings/follow-through").json()
        assert all(x["commitment_id"] != cid for x in kab["commitments"] + kab["overdue"])
        assert any(x["commitment_id"] == cid and x["status"] == "done" for x in kab["closed"])
    finally:
        with psycopg.connect(OWNER_URL, autocommit=True) as o:
            o.execute("update ss.commitments set owner_id = 5 where id = %s", (cid,))


@seeded
def test_unconfirmed_and_discarded_captures_never_become_commitments(app):
    r_ = _login(app, ROHAN)
    sid, p = _meeting(r_, f"Sync {k()}", participants=(5,))
    cap = _say(r_, sid, p["Priya Nambiar"], "I'll draft the Coastal packing note by 4 Nov.")["captures"][0]
    pri = _login(app, PRIYA).get("/api/meetings/follow-through").json()
    assert all("packing note" not in x["description"] for x in pri["commitments"])   # proposed ≠ committed
    assert any(x["id"] == cap["id"] for x in r_.get("/api/meetings/follow-through").json()["pending_captures"])
    r_.post(f"/api/meetings/{sid}/captures/{cap['id']}/discard")
    assert all(x["id"] != cap["id"] for x in r_.get("/api/meetings/follow-through").json()["pending_captures"])
    assert all("packing note" not in x["description"] for x in _login(app, PRIYA).get("/api/meetings/follow-through").json()["commitments"])


@seeded
def test_prep_sources_scope_requests_dependencies_and_privacy(app):
    c = _login(app, PRIYA)
    prep = c.get("/api/meetings/prep", params={"project_id": 3, "mode": "client"}).json()
    for section in ("scope", "open_client_requests", "attention_tasks", "open_commitments", "my_earlier_notes"):
        assert all(x["evidence"] for x in prep[section]), section
    assert all(p["evidence"] or p["basis"] == "policy" for p in prep["talking_points"])
    reqs = {r["id"]: r for r in prep["open_client_requests"]}
    assert 2 in reqs and reqs[2]["in_approved_scope"] is False and 3 in reqs        # in_review requests are open too
    t9 = next(t for t in prep["attention_tasks"] if t["id"] == 9)
    assert any(w["id"] == 11 for w in t9["waiting_on"]) and "waiting on" in t9["reason"]
    # another employee's private notes never appear in my prep
    r_ = _login(app, ROHAN)
    assert all(n["evidence"][0]["table"] == "meeting_insights" for n in prep["my_earlier_notes"])
    rohan_notes = {n["id"] for n in r_.get("/api/meetings/prep", params={"project_id": 3}).json()["my_earlier_notes"]} \
        if r_.get("/api/meetings/prep", params={"project_id": 3}).status_code == 200 else set()
    assert not ({n["id"] for n in prep["my_earlier_notes"]} & rohan_notes)


@seeded
def test_prep_for_a_project_with_no_scope_is_explicitly_empty(app):
    prep = _login(app, PRIYA).get("/api/meetings/prep", params={"project_id": 2}).json()
    assert prep["scope"] == [] and isinstance(prep["talking_points"], list)


# ───────── no future-dated organisational history ─────────

@seeded
def test_app_writes_never_run_ahead_of_the_simulated_clock(app):
    c = _login(app, PRIYA)
    c.post("/api/me/journal", json={"summary": "Clock check note", "privacy": "private", "client_key": f"clock-{k()}"})
    s = c.post("/api/meetings", json={"title": "Clock", "mode": "client", "consent_confirmed": True, "project_id": 3, "client_id": 1,
                                      "participants": [{"display_name": "Coastal buyer", "external": True}]}).json()
    buyer = next(x["id"] for x in s["participants"] if x["external"])
    words = " ".join("".join(chr(97 + int(ch, 16) % 26) for ch in k()[:7]) for _ in range(3))  # unique, so never already in scope
    cap = _say(c, s["id"], buyer, f"Could you also add {words} to the shipment?")["captures"][0]
    rid = int(c.post(f"/api/meetings/{s['id']}/captures/{cap['id']}/confirm").json()["linked_id"])
    v = _login(app, VIKRAM)
    assert v.post(f"/api/team/client-requests/{rid}/approve", json={"reason": "clock check"}).status_code == 200
    with psycopg.connect(OWNER_URL) as o:
        end = _sim_end(o)
        assert o.execute("select count(*) from ss.work_journal where summary = 'Clock check note' and occurred_at >= %s", (end,)).fetchone()[0] == 0
        assert o.execute("select requested_at < %s and approved_at < %s and approved_at >= requested_at from ss.client_requests where id = %s",
                         (end, end, rid)).fetchone()[0]
        assert o.execute("select count(*) from ss.project_scope_items where request_id = %s and approved_at >= %s", (rid, end)).fetchone()[0] == 0


@seeded
def test_only_the_owner_completes_a_commitment_once_and_it_is_audited(app):
    r_ = _login(app, ROHAN)
    _, _, cid = _confirmed_commitment(r_, "I'll share the Coastal fabric test report by 7 Nov.")
    assert r_.post(f"/api/me/commitments/{cid}/complete", json={}).status_code == 404            # manager of the owner: no
    assert _login(app, KABIR).post(f"/api/me/commitments/{cid}/complete", json={}).status_code == 404  # peer: no
    pri = _login(app, PRIYA)
    done = pri.post(f"/api/me/commitments/{cid}/complete", json={"note": "PRIVATE-NOTE sent"}).json()
    assert done["status"] == "done" and done["evidence"][0]["table"] == "commitments"
    assert pri.post(f"/api/me/commitments/{cid}/complete", json={}).status_code == 409
    ft = pri.get("/api/meetings/follow-through").json()
    assert any(x["commitment_id"] == cid and x["status"] == "done" for x in ft["closed"])
    assert all(x["commitment_id"] != cid for x in ft["overdue"])
    with psycopg.connect(OWNER_URL) as o:
        end = _sim_end(o)
        assert o.execute("select resolved_at < %s and resolved_at >= made_at from ss.commitments where id = %s", (end, cid)).fetchone()[0]
        details = o.execute("select detail from ss.audit_events where action = 'commitment.completed' and target = %s",
                            (f"commitment:{cid}",)).fetchall()
        # exactly one event, and the owner's note text is not copied into the audit log (PR review finding)
        assert len(details) == 1 and details[0][0] == {"has_note": True} and "PRIVATE-NOTE" not in str(details)


@seeded
def test_api_role_can_only_move_commitments_from_open_to_done():
    with psycopg.connect(os.environ["DATABASE_URL"]) as api:
        cid = api.execute("select id from ss.commitments where status = 'done' limit 1").fetchone()[0]
        for sql in ("update ss.commitments set description = 'x' where id = %s",          # column not granted
                    "update ss.commitments set status = 'open', resolved_at = null where id = %s"):  # done → open
            try:
                api.execute(sql, (cid,))
                changed = api.execute("select status, description from ss.commitments where id = %s", (cid,)).fetchone()
                assert changed[0] == "done" and changed[1] != "x"  # RLS filtered the row: nothing changed
            except psycopg.Error:
                pass
            api.rollback()
        with __import__("pytest").raises(psycopg.Error):
            api.execute("delete from ss.commitments where id = %s", (cid,))
