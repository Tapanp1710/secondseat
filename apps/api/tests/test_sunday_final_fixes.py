"""Regression tests for the final review's verified findings (each fails on the code before the fix):
1. LLM grounding: the model sees display figures only; a 100x rupee figure, swapped week figures or a wrong direction are
   rejected and the deterministic answer is kept.
2. Daily report: the previous complete IST day, from a morning hour, with a bounded idempotent backfill.
3. Memory extraction: a dead job does not block a re-queue, a re-analysed meeting is extracted again, rejected and stale
   decisions are extracted (hook and sweep).
4. IST day boundaries for meeting deadlines and "today".
5. A reminder with a naive due_at is IST, not a 500.
6. A batch job whose lease was lost before it ran is skipped, never run twice."""
import json
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest
from sqlalchemy import text

from test_sunday_api import ANANYA, OWNER_URL, RAVI, _enough_stock, counter, k, login, open_decisions, pid, seeded  # noqa: F401
from test_sunday_meetings_intel import analyse, make, purge
from test_sunday_reasoning import Stub, _direct

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402

SALES_Q = "why did sales decline this week"


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def _fig(out, label):
    return next(f["value"] for f in out["figures"] if f["label"] == label)


# ───────────── 1. LLM grounding ─────────────

def test_the_model_sees_display_figures_never_raw_paise():
    from secondseat.sunday.analytics import rupees
    seen = Stub("Here is what your records show, as computed from your sales.")
    base = _direct("kirana", SALES_Q, seen)
    facts = json.loads(seen.prompts[0][1])["FACTS"]
    tw = _fig(base, "revenue this week")
    shown = {f["label"]: f["value"] for f in facts["figures"]}
    assert shown["revenue this week"] == rupees(tw)
    if tw >= 100:
        assert str(tw) not in json.dumps(facts["figures"]), "raw paise are not given to the model"
    if "change" in shown:
        assert shown["change"][0] in "+-" and shown["change"].endswith("%")


def test_a_100x_rupee_figure_is_rejected():
    from secondseat.sunday.analytics import _indian
    base = _direct("kirana", SALES_Q, None)
    tw = _fig(base, "revenue this week")
    assert tw >= 100, "the seed has sales this week"
    bad = Stub(f"Revenue this week was ₹{_indian(tw)}, as recorded in your orders.")  # paise read as rupees
    out = _direct("kirana", SALES_Q, bad)
    assert bad.prompts and out["method"] == "deterministic" and out["answer"] == base["answer"]


def test_swapped_week_figures_are_rejected():
    from secondseat.sunday.analytics import rupees
    base = _direct("kirana", SALES_Q, None)
    a, b = rupees(_fig(base, "revenue this week")), rupees(_fig(base, "revenue last week"))
    if a == b:
        pytest.skip("both weeks have the same revenue")
    swapped = base["answer"].replace(a, "\0").replace(b, a).replace("\0", b)
    out = _direct("kirana", SALES_Q, Stub("Here is what your records show. " + swapped))
    assert out["method"] == "deterministic" and out["answer"] == base["answer"]
    ok = _direct("kirana", SALES_Q, Stub("Here is what your records show. " + base["answer"]))
    assert ok["method"] == "llm:stub", "the verbatim figures in a framed answer are still accepted"


def test_a_direction_that_contradicts_the_computed_change_is_rejected():
    base = _direct("kirana", SALES_Q, None)
    change = _fig(base, "revenue this week") - _fig(base, "revenue last week")
    wrong = "up" if change <= 0 else "down"
    out = _direct("kirana", SALES_Q, Stub(f"Good news: sales went {wrong} this week. " + base["answer"]))
    assert out["method"] == "deterministic" and out["answer"] == base["answer"]
    right = "up" if change > 0 else "down" if change < 0 else None
    if right:
        ok = _direct("kirana", SALES_Q, Stub(f"In short, sales went {right}. " + base["answer"]))
        assert ok["method"] == "llm:stub"


def test_a_count_cannot_be_passed_off_as_rupees_or_a_percentage():
    from secondseat.sunday import llm as L
    facts = {"answer": "You have 34 orders and ₹1,200 revenue (down 5%).", "figures": [{"label": "orders", "value": "34 orders"}]}
    assert L.grounded_display("34 orders brought ₹1,200, down 5%.", facts)
    assert not L.grounded_display("Revenue was ₹34.", facts)
    assert not L.grounded_display("Orders fell 34%.", facts)
    assert not L.grounded_display("Revenue was ₹1,20,000.", facts)


# ───────────── 2. daily report ─────────────

def test_daily_report_is_for_the_previous_complete_ist_day_from_the_morning_hour():
    from secondseat.config import Settings, get_settings
    assert Settings.model_fields["sunday_daily_report_hour_ist"].default == 7
    s = get_settings().model_copy(update={"sunday_daily_report_hour_ist": 7})
    night = datetime(2026, 11, 16, 17, 0, tzinfo=timezone.utc)    # 22:30 IST on the 16th: the 16th is not over yet
    assert "2026-11-16" not in next(x for x in J._slots(night, s) if x[0] == "report.daily_all")[3]["dates"]
    early = datetime(2026, 11, 16, 20, 0, tzinfo=timezone.utc)    # 01:30 IST on the 17th: before the report hour
    assert "report.daily_all" not in {x[0] for x in J._slots(early, s)}
    morning = datetime(2026, 11, 17, 2, 0, tzinfo=timezone.utc)   # 07:30 IST on the 17th
    slot = next(x for x in J._slots(morning, s) if x[0] == "report.daily_all")
    assert slot[1] == "2026-11-17", "one slot per IST run day"
    assert slot[3]["date"] == "2026-11-16", "the report covers the whole previous IST day (incl. 21:00-24:00)"
    assert slot[3]["dates"] == ["2026-11-16", "2026-11-15", "2026-11-14"], "bounded backfill of missed days"
    # an instance that slept through the 17th wakes on the 18th: the 17th is still reported
    late = J._slots(datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc), s)
    assert "2026-11-17" in next(x for x in late if x[0] == "report.daily_all")[3]["dates"]


def test_daily_all_backfills_complete_days_once_and_never_today():
    today = datetime.now(J.IST).date()
    days = [(today - timedelta(days=i)).isoformat() for i in (0, 1, 2)]
    with get_engine().connect() as c:
        out = J._daily_all(c, None, {"dates": days})
        c.commit()
        again = J._daily_all(c, None, {"dates": days})
        c.commit()
    assert out["dates"] == days[1:] == again["dates"], "today is never reported (it is not complete)"
    for d in days[1:]:
        n = owner("select count(*) from sd.jobs where dedupe_key = %s and status <> 'dead'", f"kirana:report.daily:{d}")[0][0]
        assert n == 1, "one report job per business and day, however often the backfill runs"
    assert not owner("select 1 from sd.jobs where dedupe_key = %s and created_at > now() - interval '1 minute'", f"kirana:report.daily:{days[0]}")
    # a report job that died may be queued again by a later backfill (it was suppressed forever before)
    owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null, finished_at = now() where dedupe_key = %s and status in ('queued', 'done')",
          f"kirana:report.daily:{days[2]}")
    with get_engine().connect() as c:
        J._daily_all(c, None, {"dates": days})
        c.commit()
    # (a worker thread left by another test may already have picked it up: queued, running or done all count)
    assert owner("select count(*) from sd.jobs where dedupe_key = %s and status <> 'dead'", f"kirana:report.daily:{days[2]}")[0][0] == 1
    owner("update sd.jobs set status = 'dead', finished_at = now() where kind = 'report.daily' and status = 'queued' and dedupe_key like %s",
          "%:report.daily:%")  # leave nothing queued for other tests' workers


# ───────────── 3. memory extraction ─────────────

def test_a_dead_once_job_does_not_suppress_a_new_one():
    key = "once-dead-" + uuid.uuid4().hex
    with get_engine().connect() as c:
        a = J.enqueue(c, "memory.extract_order", "kirana", {"order_id": 1}, dedupe_key=key, once=True)
        c.commit()
    owner("update sd.jobs set status = 'done' where id = %s", a)
    with get_engine().connect() as c:
        assert J.enqueue(c, "memory.extract_order", "kirana", {"order_id": 1}, dedupe_key=key, once=True) == a, "done still suppresses"
        c.commit()
    owner("update sd.jobs set status = 'dead' where id = %s", a)
    with get_engine().connect() as c:
        b = J.enqueue(c, "memory.extract_order", "kirana", {"order_id": 1}, dedupe_key=key, once=True)
        c.commit()
    assert b and b != a
    owner("update sd.jobs set status = 'dead' where id = %s", b)


def test_re_analysing_a_meeting_queues_extraction_for_the_new_generation(app):
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "Regen sync " + uuid.uuid4().hex[:6], [("Sam", "We've decided to drop the silk line.")],
               "2026-03-02T10:00:00+00:00")
    try:
        analyse(c, "wovenwhale", cid)
        analyse(c, "wovenwhale", cid)
        keys = {r[0] for r in owner("select dedupe_key from sd.jobs where kind = 'memory.extract_meeting' and payload->>'conversation_id' = %s", cid)}
        assert keys == {f"wovenwhale:memory.extract_meeting:{cid}:g1", f"wovenwhale:memory.extract_meeting:{cid}:g2"}
    finally:
        owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where payload->>'conversation_id' = %s and status in ('queued', 'running')", cid)
        purge(cid)


def test_rejected_and_stale_decisions_queue_memory_extraction_and_the_sweep_catches_up(app):
    c = login(app, RAVI)
    cid, _ = counter(c, [("customer", "2 kg tomatoes for 60"), ("shopkeeper", "ok 60")])
    d = open_decisions(c, cid)[0]
    r = c.post(f"/api/sunday/b/kirana/decisions/{d['id']}/reject", json={"idempotency_key": k(), "reason": "customer left"})
    assert r.status_code == 200, r.text
    key = f"kirana:memory.extract_decision:{d['id']}"
    assert owner("select count(*) from sd.jobs where dedupe_key = %s", key)[0][0] == 1, "rejecting queues extraction"
    # stale: confirming after the stock ran out marks it stale and queues extraction
    paneer = pid(c, "Paneer")
    cid2, _ = counter(c, [("customer", "one kg paneer for 360"), ("shopkeeper", "okay 360")])
    d2 = open_decisions(c, cid2)[0]
    owner("update sd.products set stock_milli = 100 where id = %s", paneer["id"])
    try:
        r = c.post(f"/api/sunday/b/kirana/decisions/{d2['id']}/confirm", json={"idempotency_key": k(), "expected_version": d2["version"]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    finally:
        owner("update sd.products set stock_milli = 5000 where id = %s", paneer["id"])
    key2 = f"kirana:memory.extract_decision:{d2['id']}"
    assert owner("select count(*) from sd.jobs where dedupe_key = %s", key2)[0][0] == 1, "a stale decision queues extraction"
    # both jobs died (e.g. the engine was down): the sweep queues them again, rejected and stale included
    owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where dedupe_key = any(%s)", [key, key2])
    with get_engine().connect() as cx:
        J._memory_sweep(cx, None, {})
        cx.commit()
    for kk in (key, key2):
        assert owner("select count(*) from sd.jobs where dedupe_key = %s and status = 'queued'", kk)[0][0] == 1, kk


# ───────────── 4. IST day boundaries ─────────────

def test_meeting_deadlines_use_the_ist_date_of_the_start(app):
    c = login(app, ANANYA)
    # 20:00 UTC on 2 March = 01:30 IST on 3 March: "tomorrow" is 4 March
    cid = make(c, "wovenwhale", "Late sync " + uuid.uuid4().hex[:6], [("Sam", "I'll book the venue tomorrow.")], "2026-03-02T20:00:00+00:00")
    try:
        ins = analyse(c, "wovenwhale", cid)
        assert {a["text"]: a["due"] for a in ins["action_items"]}["I'll book the venue tomorrow."] == "2026-03-04"
    finally:
        owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where payload->>'conversation_id' = %s and status in ('queued', 'running')", cid)
        purge(cid)


def test_open_actions_today_is_the_ist_date(app, monkeypatch):
    from secondseat.sunday import conversations as CV, core
    from test_sunday_meetings_intel import conn, member

    class FrozenDT(datetime):  # 20:00 UTC on 4 March = 01:30 IST on 5 March
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 3, 4, 20, 0, tzinfo=timezone.utc).astimezone(tz) if tz else datetime(2026, 3, 4, 20, 0)

    class UtcDate(date):  # what date.today() says on a UTC server at that instant
        @classmethod
        def today(cls):
            return date(2026, 3, 4)
    monkeypatch.setattr(core, "datetime", FrozenDT)
    monkeypatch.setattr(CV, "date", UtcDate)
    c = login(app, ANANYA)
    cid = make(c, "wovenwhale", "IST today " + uuid.uuid4().hex[:6], [("Sam", "I'll book the venue tomorrow.")], "2026-03-03T06:00:00+00:00")
    try:
        analyse(c, "wovenwhale", cid)  # due 4 March
        with conn() as cx:
            item = next(a for a in CV.open_actions(cx, member()) if a["source"]["conversation_id"] == cid)
        assert item["due"] == "2026-03-04" and item["overdue"] and item["days_overdue"] == 1
    finally:
        owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where payload->>'conversation_id' = %s and status in ('queued', 'running')", cid)
        purge(cid)


# ───────────── 5. reminder with a naive due_at ─────────────

def test_a_naive_reminder_due_at_is_ist_not_a_500(app):
    c = login(app, RAVI)
    r = c.post("/api/sunday/b/kirana/operations", json={"kind": "reminder", "text": "Call the milk supplier", "due_at": "2026-11-20T09:00:00",
                                                       "idempotency_key": k()})
    assert r.status_code == 200, r.text
    a = r.json()["action"]
    assert a["payload"]["due_at"] == "2026-11-20T03:30:00+00:00"
    assert datetime.fromisoformat(a["due_at"]) == datetime(2026, 11, 20, 3, 30, tzinfo=timezone.utc)
    owner("update sd.actions set status = 'cancelled' where id = %s", a["id"])


# ───────────── 6. job lease within a batch ─────────────

RUNS: list = []


@J.handler("test.lease_steal")
def _steal(conn, b, p):
    """Runs long enough (simulated) for the next job's lease to expire and be recovered by another worker."""
    RUNS.append(("steal", p["token"]))
    owner("update sd.jobs set locked_by = 'other-worker', locked_at = now() where kind = 'test.lease_victim' and payload->>'token' = %s",
          p["token"])


@J.handler("test.lease_victim")
def _victim(conn, b, p):
    RUNS.append(("victim", p["token"]))


def test_a_batch_job_whose_lease_was_lost_is_skipped_not_run_twice():
    token = uuid.uuid4().hex
    with get_engine().connect() as c:  # a batch runs in id order: the stealer first
        first = J.enqueue(c, "test.lease_steal", "kirana", {"token": token})
        c.commit()
        victim = J.enqueue(c, "test.lease_victim", "kirana", {"token": token})
        c.commit()
    # only these two jobs are due, the stealer first
    owner("update sd.jobs set run_after = now() + interval '10 years' where status = 'queued' and id <> all(%s)", [victim, first])
    owner("update sd.jobs set run_after = now() - interval '2 seconds' where id = %s", first)
    owner("update sd.jobs set run_after = now() - interval '1 second' where id = %s", victim)
    try:
        with get_engine().connect() as c:
            out = J.run_batch(c, "batch-worker", 2, 10)
        assert out["done"] == 1 and out["lost"] == 1
        assert ("steal", token) in RUNS and ("victim", token) not in RUNS, "the victim's handler never ran on the batch worker"
        st = owner("select status, locked_by from sd.jobs where id = %s", victim)[0]
        assert st == ("running", "other-worker"), "the new lease holder's run is untouched"
    finally:
        owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null, finished_at = now() where id = any(%s)", [victim, first])
        owner("update sd.jobs set run_after = now() where status = 'queued' and run_after > now() + interval '5 years'")


def test_renew_lease_refreshes_only_the_holder_s_lease():
    with get_engine().connect() as c:
        jid = J.enqueue(c, "test.lease_victim", "kirana", {"token": "renew"})
        c.commit()
    owner("update sd.jobs set status = 'running', locked_by = 'w1', locked_at = now() - interval '9 minutes', attempts = 1 where id = %s", jid)
    try:
        with get_engine().connect() as c:
            assert J.renew_lease(c, {"id": jid}, "w1")
            assert owner("select locked_at > now() - interval '1 minute' from sd.jobs where id = %s", jid)[0][0]
            J.recover_stuck(c, 10)
            assert owner("select status from sd.jobs where id = %s", jid)[0][0] == "running", "a renewed lease is not recovered"
            assert not J.renew_lease(c, {"id": jid}, "w2")
    finally:
        owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null, finished_at = now() where id = %s", jid)
