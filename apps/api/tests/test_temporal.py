"""Temporal integrity (ADR-008): the organisation clock, event time vs recorded time for meetings, late ingestion,
future-event rejection, event-time ordering for cross-meeting memory, org timezone, legacy rows, future business dates."""
import os
import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from conftest import requires_db
from test_permissions_workspace import PRIYA, ROHAN, _login, seeded

pytestmark = requires_db
OWNER_URL = os.environ["DATABASE_URL"].replace("ss_api:", "postgres:", 1)
IST = timezone(timedelta(hours=5, minutes=30))
SIM_END = datetime(2026, 11, 10, 23, 59, 59, tzinfo=IST)  # end of the sim day (seed: sim_as_of 2026-11-10, Asia/Kolkata)


def k():
    return uuid.uuid4().hex[:12]


def tag():
    return "".join(chr(97 + int(c, 16) % 26) for c in uuid.uuid4().hex[:7])


def _meeting(c, title, **extra):
    r = c.post("/api/meetings", json={"title": title, "mode": "internal", "consent_confirmed": True, "project_id": 3, **extra})
    assert r.status_code == 200, r.text
    s = r.json()
    return s, s["participants"][0]["id"]


def _say(c, sid, pid, text, **extra):
    return c.post(f"/api/meetings/{sid}/utterances", json={"participant_id": pid, "text": text, "client_key": k(), **extra})


def _ts(v):
    return datetime.fromisoformat(v)


def test_clock_caps_at_the_end_of_the_sim_day():
    from secondseat import clock as C

    class FakeConn:  # clock only reads org_settings through db.scalar
        pass
    import secondseat.clock as mod
    orig = mod.scalar
    mod.scalar = lambda conn, sql, **kw: "2026-11-10" if "sim_as_of" in sql else None
    try:
        assert C.sim_day_end(FakeConn()) == SIM_END
        assert C.sim_now(FakeConn(), datetime(2026, 11, 15, tzinfo=timezone.utc)) == SIM_END          # real time later: capped
        early = datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc)
        assert C.sim_now(FakeConn(), early) == early                                                  # real time earlier: real
        mod.scalar = lambda conn, sql, **kw: "2026-11-10" if "sim_as_of" in sql else "UTC"
        assert C.sim_day_end(FakeConn()) == datetime(2026, 11, 10, 23, 59, 59, tzinfo=timezone.utc)   # org timezone respected
        mod.scalar = lambda conn, sql, **kw: "2026-11-10" if "sim_as_of" in sql else "Not/AZone"
        assert C.sim_day_end(FakeConn()) == SIM_END                                                   # invalid tz: safe default
    finally:
        mod.scalar = orig


@seeded
def test_sql_sim_now_uses_the_org_timezone_setting(app):
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        q = "select least(timestamptz '2030-01-01', ('2026-11-10'::date + 1)::timestamp at time zone coalesce((select value from ss.org_settings where key = 'timezone'), 'Asia/Kolkata') - interval '1 second')"
        assert o.execute(q).fetchone()[0] == SIM_END
        had = o.execute("select value from ss.org_settings where key = 'timezone'").fetchone()
        o.execute("insert into ss.org_settings(key, value) values ('timezone', 'UTC') on conflict (key) do update set value = 'UTC'")
        try:
            assert o.execute(q).fetchone()[0] == datetime(2026, 11, 10, 23, 59, 59, tzinfo=timezone.utc)
        finally:
            if had:
                o.execute("update ss.org_settings set value = %s where key = 'timezone'", (had[0],))
            else:
                o.execute("delete from ss.org_settings where key = 'timezone' and value = 'UTC'")


@seeded
def test_live_meeting_is_on_the_org_clock_and_keeps_real_recorded_time(app):
    c = _login(app, PRIYA)
    s, me = _meeting(c, "Clock check")
    assert s["time_basis"] == "event" and _ts(s["occurred_at"]) <= SIM_END
    assert _ts(s["occurred_at"]).astimezone(IST).date().isoformat() == "2026-11-10"
    assert _ts(s["recorded_at"]) >= _ts(s["occurred_at"])  # the real recorded time is kept, not rewritten
    _say(c, s["id"], me, "Kick-off.")
    t = c.get(f"/api/meetings/{s['id']}/transcript").json()["items"][0]
    assert t["time_basis"] == "event" and _ts(t["occurred_at"]) <= SIM_END and t["recorded_at"]


@seeded
def test_future_events_and_naive_times_are_rejected_not_clamped(app):
    c = _login(app, PRIYA)
    r = c.post("/api/meetings", json={"title": "Future", "mode": "internal", "consent_confirmed": True, "occurred_at": "2026-11-12T10:00:00+05:30"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "future_event"
    r = c.post("/api/meetings", json={"title": "Naive", "mode": "internal", "consent_confirmed": True, "occurred_at": "2026-11-09T10:00:00"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_time"
    s, me = _meeting(c, "Past meeting", occurred_at="2026-11-08T10:00:00+05:30")
    assert _say(c, s["id"], me, "Too early.", occurred_at="2026-11-08T09:00:00+05:30").status_code == 422   # before the meeting
    assert _say(c, s["id"], me, "Too late.", occurred_at="2026-11-11T09:00:00+05:30").status_code == 422    # org future
    assert c.get(f"/api/meetings/{s['id']}/transcript").json()["items"] == []


@seeded
def test_late_ingestion_preserves_event_and_recorded_time(app):
    c = _login(app, PRIYA)
    s, me = _meeting(c, "Held on Sunday", occurred_at="2026-11-08T10:00:00+05:30")
    assert _ts(s["occurred_at"]) == datetime(2026, 11, 8, 10, 0, tzinfo=IST)
    assert _say(c, s["id"], me, "Explicit time.", occurred_at="2026-11-08T10:05:00+05:30").status_code == 200
    assert _say(c, s["id"], me, "Default time.").status_code == 200
    items = c.get(f"/api/meetings/{s['id']}/transcript").json()["items"]
    by = {i["text"]: i for i in items}
    assert _ts(by["Explicit time."]["occurred_at"]) == datetime(2026, 11, 8, 10, 5, tzinfo=IST)
    # default: meeting start + real elapsed time (seconds), so still on 8 Nov and never moved to "today";
    # the transcript is ordered by event time, so this turn comes first
    assert _ts(by["Default time."]["occurred_at"]).astimezone(IST).date().isoformat() == "2026-11-08"
    assert [i["text"] for i in items] == ["Default time.", "Explicit time."]
    assert all(_ts(i["recorded_at"]) > _ts(i["occurred_at"]) for i in items)


@seeded
def test_cross_meeting_memory_follows_event_time_not_ingestion_order(app):
    c, t = _login(app, PRIYA), tag()
    now_s, p1 = _meeting(c, "Today")
    _say(c, now_s["id"], p1, f"Coastal {t} trims arrive at the unit on 21 Nov.")
    old_s, p2 = _meeting(c, "Last week (ingested late)", occurred_at="2026-11-05T11:00:00+05:30")
    r = _say(c, old_s["id"], p2, f"Coastal {t} trims arrive at the unit on 18 Nov.").json()
    # the older statement is compared only with statements that happened before it: nothing earlier exists
    assert not any("Unresolved" in i["title"] for i in r["insights"])
    new_s, p3 = _meeting(c, "Later today")
    r = _say(c, new_s["id"], p3, f"Coastal {t} trims arrive at the unit on 23 Nov.").json()
    titles = [i["title"] for i in r["insights"] if i["title"].startswith("Unresolved")]
    assert titles and "21 Nov" in titles[0] and "18 Nov" not in titles[0]   # latest by event time, not the latest recorded


@seeded
def test_meet_import_with_a_future_entry_imports_nothing(app):
    c = _login(app, PRIYA)
    s, _ = _meeting(c, "Import", occurred_at="2026-11-10T09:00:00+05:30")
    payload = {"participants": [{"name": "p/1", "signedinUser": {"displayName": "Priya Nambiar"}}],
               "entries": [{"name": "e1", "participant": "p/1", "text": "Fine.", "startTime": "2026-11-10T04:00:00Z"},
                           {"name": "e2", "participant": "p/1", "text": "From the future.", "startTime": "2026-11-13T04:00:00Z"}]}
    r = c.post(f"/api/meetings/{s['id']}/import-meet-transcript", json={"transcript": payload})
    assert r.status_code == 422 and r.json()["error"]["code"] == "future_event"
    assert c.get(f"/api/meetings/{s['id']}/transcript").json()["items"] == []


@seeded
def test_legacy_rows_without_event_time_are_labelled_recorded(app):
    c = _login(app, PRIYA)
    s, me = _meeting(c, "Legacy")
    _say(c, s["id"], me, "Old style.")
    with psycopg.connect(OWNER_URL, autocommit=True) as o:  # simulate a row written before migration 0014
        o.execute("update ss.meeting_sessions set occurred_at = null, occurred_at_source = null where id = %s", (s["id"],))
    d = c.get(f"/api/meetings/{s['id']}").json()
    assert d["time_basis"] == "recorded" and d["occurred_at"] == d["recorded_at"]


@seeded
def test_future_business_dates_are_accepted_and_overdue_uses_the_org_date(app):
    r_ = _login(app, ROHAN)
    s = r_.post("/api/meetings", json={"title": "Plan", "mode": "internal", "consent_confirmed": True, "project_id": 3,
                                       "participants": [{"employee_id": 5}]}).json()
    pid = next(x["id"] for x in s["participants"] if x["employee_id"] == 5)
    cap = _say(r_, s["id"], pid, f"I'll ship the {tag()} swatches by 25 Nov.").json()["captures"][0]
    assert cap["due_on"] == "2026-11-25"                                        # a future due date is legitimate
    cid = int(r_.post(f"/api/meetings/{s['id']}/captures/{cap['id']}/confirm").json()["linked_id"])
    row = next(x for x in _login(app, PRIYA).get("/api/meetings/follow-through").json()["commitments"] if x["commitment_id"] == cid)
    assert row["overdue_days"] == 0


# ───────── ChatGPT review O1r: provenance, idempotent and atomic import, ties, DST, sim-date change, mixed evidence ─────────

def _fake_clock(sim="2026-11-10", tz=None):
    import secondseat.clock as mod
    mod.scalar = lambda conn, sql, **kw: sim if "sim_as_of" in sql else tz
    return mod


def test_dst_and_midnight_boundaries_and_sim_date_changes():
    import secondseat.clock as mod
    orig = mod.scalar
    try:
        # America/New_York leaves DST on 1 Nov 2026: the day ends at 23:59:59 EST (UTC-5), not EDT
        c = _fake_clock("2026-11-01", "America/New_York")
        assert c.sim_day_end(None).utcoffset() == timedelta(hours=-5)
        assert c.sim_day_end(None).astimezone(timezone.utc) == datetime(2026, 11, 2, 4, 59, 59, tzinfo=timezone.utc)
        c = _fake_clock("2026-03-08", "America/New_York")    # DST starts: the day ends in EDT (UTC-4)
        assert c.sim_day_end(None).utcoffset() == timedelta(hours=-4)
        # midnight boundary in the org timezone: 18:30Z on 10 Nov is already 11 Nov in Asia/Kolkata, so beyond the sim day
        c = _fake_clock("2026-11-10", "Asia/Kolkata")
        assert c.sim_now(None, datetime(2026, 11, 10, 18, 30, tzinfo=timezone.utc)) == SIM_END
        assert c.sim_now(None, datetime(2026, 11, 10, 18, 29, tzinfo=timezone.utc)) == datetime(2026, 11, 10, 18, 29, tzinfo=timezone.utc)
        # documented: monotonicity holds only while sim_as_of and the timezone stay fixed; moving sim_as_of back moves sim_now back
        later = c.sim_now(None, datetime(2026, 11, 15, tzinfo=timezone.utc))
        c = _fake_clock("2026-11-09", "Asia/Kolkata")
        assert c.sim_now(None, datetime(2026, 11, 15, tzinfo=timezone.utc)) < later
    finally:
        mod.scalar = orig


@seeded
def test_event_time_provenance_is_exposed(app):
    c = _login(app, PRIYA)
    live, me = _meeting(c, "Live")
    assert live["time_source"] == "sim_clock"
    late, me2 = _meeting(c, "Late", occurred_at="2026-11-07T10:00:00+05:30")
    assert late["time_source"] == "source"
    _say(c, late["id"], me2, "Given.", occurred_at="2026-11-07T10:01:00+05:30")
    _say(c, late["id"], me2, "Derived.")
    src = {t["text"]: t["time_source"] for t in c.get(f"/api/meetings/{late['id']}/transcript").json()["items"]}
    assert src == {"Given.": "source", "Derived.": "session_offset"}


@seeded
def test_meet_import_is_idempotent_and_atomic(app):
    c = _login(app, PRIYA)
    s, _ = _meeting(c, "Import twice", occurred_at="2026-11-10T09:00:00+05:30")
    good = {"participants": [{"name": "p/1", "signedinUser": {"displayName": "Priya Nambiar"}}],
            "entries": [{"name": f"e-{tag()}", "participant": "p/1", "text": "One.", "startTime": "2026-11-10T03:31:00Z"},
                        {"name": f"e-{tag()}", "participant": "p/1", "text": "Two.", "startTime": "2026-11-10T03:32:00Z"}]}
    first = c.post(f"/api/meetings/{s['id']}/import-meet-transcript", json={"transcript": good}).json()
    again = c.post(f"/api/meetings/{s['id']}/import-meet-transcript", json={"transcript": good}).json()
    assert (first["imported"], again["imported"], again["duplicates"]) == (2, 0, 2)
    assert len(c.get(f"/api/meetings/{s['id']}/transcript").json()["items"]) == 2
    # one entry before the meeting started: nothing from the batch is stored, and the error names the entry, not its text
    bad = {"participants": good["participants"],
           "entries": [{"name": "ok-entry", "participant": "p/1", "text": "Fine.", "startTime": "2026-11-10T03:40:00Z"},
                       {"name": "bad-entry", "participant": "p/1", "text": "SECRET TEXT", "startTime": "2026-11-09T03:40:00Z"}]}
    r = c.post(f"/api/meetings/{s['id']}/import-meet-transcript", json={"transcript": bad})
    assert r.status_code == 422 and "bad-entry" in r.json()["error"]["message"] and "SECRET" not in r.json()["error"]["message"]
    assert len(c.get(f"/api/meetings/{s['id']}/transcript").json()["items"]) == 2


@seeded
def test_tied_clock_times_are_ordered_by_recording_and_flagged(app):
    c, t = _login(app, PRIYA), tag()
    a, pa = _meeting(c, "First (after the sim day)")
    _say(c, a["id"], pa, f"Coastal {t} buttons arrive at the unit on 19 Nov.")
    b, pb = _meeting(c, "Second (after the sim day)")
    r = _say(c, b["id"], pb, f"Coastal {t} buttons arrive at the unit on 22 Nov.").json()
    ins = [i for i in r["insights"] if i["title"].startswith("Unresolved")]
    assert ins and "19 Nov" in ins[0]["title"]
    # both live statements fall at the capped organisation time (the real clock is past the sim day): ordering came from
    # recording time, and the insight says so instead of claiming event-time certainty
    assert "Temporal certainty: limited" in ins[0]["detail"]


@seeded
def test_mixed_temporal_evidence_is_labelled(app):
    c = _login(app, PRIYA)
    t = " ".join(tag() for _ in range(3))  # every topic word unique to this run: no other statement can match
    a, pa = _meeting(c, "Legacy-style statement")
    _say(c, a["id"], pa, f"{t} on 17 Nov.")
    with psycopg.connect(OWNER_URL, autocommit=True) as o:  # simulate a pre-0014 utterance (append-only: owner session only)
        o.execute("alter table ss.meeting_utterances disable trigger user")
        try:
            o.execute("update ss.meeting_utterances set occurred_at = null, occurred_at_source = null where session_id = %s", (a["id"],))
        finally:
            o.execute("alter table ss.meeting_utterances enable trigger user")
    b, pb = _meeting(c, "Now")
    r = _say(c, b["id"], pb, f"{t} on 26 Nov.").json()
    ins = [i for i in r["insights"] if i["title"].startswith("Unresolved")]
    assert ins and "only a recording time" in ins[0]["detail"]


@seeded
def test_meeting_times_have_a_lower_bound_and_legacy_sessions_take_no_explicit_times(app):
    c = _login(app, PRIYA)
    r = c.post("/api/meetings", json={"title": "Ancient", "mode": "internal", "consent_confirmed": True, "occurred_at": "2020-01-01T10:00:00+05:30"})
    assert r.status_code == 422 and "records begin" in r.json()["error"]["message"]
    s, me = _meeting(c, "Legacy floor")
    with psycopg.connect(OWNER_URL, autocommit=True) as o:
        o.execute("update ss.meeting_sessions set occurred_at = null, occurred_at_source = null where id = %s", (s["id"],))
    assert _say(c, s["id"], me, "Backdated.", occurred_at="2026-06-01T10:00:00+05:30").status_code == 422


@seeded
def test_statements_in_other_peoples_meetings_never_feed_my_discrepancies(app):
    """Security review #2: another organiser can attribute words to me in their meeting; those must not plant history."""
    t = " ".join(tag() for _ in range(2))
    r_ = _login(app, ROHAN)
    planted = r_.post("/api/meetings", json={"title": "Planted", "mode": "internal", "consent_confirmed": True, "project_id": 3,
                                             "occurred_at": "2026-11-01T10:00:00+05:30", "participants": [{"employee_id": 5}]}).json()
    pid = next(x["id"] for x in planted["participants"] if x["employee_id"] == 5)
    _say(r_, planted["id"], pid, f"The {t} delivery is on 15 Nov.", occurred_at="2026-11-01T10:05:00+05:30")
    c = _login(app, PRIYA)
    s, me = _meeting(c, "Mine")
    r = _say(c, s["id"], me, f"The {t} delivery is on 25 Nov.").json()
    assert not any("15 Nov" in i["title"] for i in r["insights"])
