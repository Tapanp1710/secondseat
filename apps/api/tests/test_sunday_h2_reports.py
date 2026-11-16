"""Scheduled daily reports under failure (workstream H5: automation reliability).

A failed daily report for (business, IST day) must be retried through the job queue's backoff up to the job's
max_attempts, then dead-lettered (job `dead`, action `failed` with a redacted error and a dead-letter event); retries and
every recovery path must leave exactly ONE report per business-day computed for the ORIGINAL IST day window.

Failures are simulated by monkeypatching the report builder (`actions.daily_report_data`) or the report executor (to fail
after it wrote the report row). Each test uses its own past date; rows from earlier runs on the persistent test database
are neutralised first (scheduled actions of that date cancelled, its jobs dead-lettered)."""
import hashlib
import json
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from test_sunday_api import OWNER_URL, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import actions as A  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402

BIZ = ("kirana", "wovenwhale")
REAL_DATA = A.daily_report_data
REAL_EXEC = A._exec_report


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


@pytest.fixture()
def only():
    """Park every queued job far in the future; a test un-parks its own jobs with `due(ids)`. Restored afterwards."""
    owner("update sd.jobs set run_after = now() + interval '20 years' where status = 'queued' and run_after < now() + interval '15 years'")

    def due(ids):
        owner("update sd.jobs set run_after = now() where id = any(%s) and status = 'queued'", list(ids))
    yield due
    owner("update sd.jobs set run_after = now() where status = 'queued' and run_after > now() + interval '15 years'")


@pytest.fixture()
def day(request):
    """A past IST day private to this test (the persistent DB may hold earlier runs: neutralise them)."""
    n = int(hashlib.sha256(request.node.name.encode()).hexdigest(), 16) % 3000
    d = (date(2015, 1, 1) + timedelta(days=n)).isoformat()
    owner("update sd.actions set status = 'cancelled', updated_at = now() where source = 'schedule' and kind = 'daily_report' "
          "and payload->>'date' = %s and status <> 'cancelled'", d)
    owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where kind = 'report.daily' and payload->>'date' = %s "
          "and status <> 'dead'", d)
    floor = owner("select coalesce(max(id), 0) from sd.actions")[0][0]
    yield {"date": d, "floor": floor}
    owner("delete from sd.orders where idempotency_key like 'h2rep-%%'")


def enqueue_report(b, d, max_attempts=5, dedupe=True):
    """What report.daily_all queues for one business-day (or, dedupe=False, a duplicate/manual trigger of the same day)."""
    with get_engine().connect() as c:
        jid = J.enqueue(c, "report.daily", b, {"date": d}, max_attempts=max_attempts,
                        dedupe_key=f"report.daily:{d}" if dedupe else None, once=dedupe)
        c.commit()
    return jid


def job(jid):
    r = owner("""select status, attempts, last_error, extract(epoch from run_after - updated_at)::float delay, finished_at
                 from sd.jobs where id = %s""", jid)[0]
    return dict(zip(("status", "attempts", "last_error", "delay", "finished_at"), r))


def run(wid="h2-w", n=10):
    with get_engine().connect() as c:
        return J.run_batch(c, wid, n, 10)


def sched_actions(b, ctx):
    return owner("""select id, status, error from sd.actions where business_id = %s and source = 'schedule' and kind = 'daily_report'
                    and payload->>'date' = %s and id > %s order by id""", b, ctx["date"], ctx["floor"])


def reports(b, ctx):
    return owner("""select r.id, r.action_id, r.report_date::text, r.data from sd.reports r join sd.actions a on a.id = r.action_id
                    where r.business_id = %s and a.source = 'schedule' and r.report_date = %s and a.id > %s order by r.id""",
                 b, ctx["date"], ctx["floor"])


def events(aid):
    return owner("select event, actor_label, detail from sd.action_events where action_id = %s order by id", aid)


def flaky_builder(monkeypatch, fails: int, only_business=None, msg="builder exploded"):
    """daily_report_data raises `fails` times (for `only_business`, or for every business), then works."""
    left = {"n": fails}
    calls = []

    def f(conn, b, d):
        calls.append((b, d.isoformat()))
        if (only_business is None or b == only_business) and left["n"] > 0:
            left["n"] -= 1
            raise RuntimeError(msg)
        return REAL_DATA(conn, b, d)
    monkeypatch.setattr(A, "daily_report_data", f)
    return calls


# ───────────── retry with backoff, then success ─────────────

def test_failed_report_is_retried_with_backoff_and_succeeds_once(only, day, monkeypatch):
    d = day["date"]
    flaky_builder(monkeypatch, fails=2)
    jid = enqueue_report("kirana", d)
    only([jid])
    r1 = run()
    j1 = job(jid)
    assert r1["retry"] == 1 and j1["status"] == "queued" and j1["attempts"] == 1, (r1, j1)
    assert 27 <= j1["delay"] <= 33, j1  # 30 s x 2^0, +-10 %
    acts = sched_actions("kirana", day)
    assert [a[1] for a in acts] == ["failed"] and acts[0][2]
    assert reports("kirana", day) == []

    only([jid])
    run()
    j2 = job(jid)
    assert j2["status"] == "queued" and j2["attempts"] == 2 and 54 <= j2["delay"] <= 66, j2  # 30 s x 2^1

    only([jid])
    r3 = run()
    assert r3["done"] == 1 and job(jid)["status"] == "done" and job(jid)["attempts"] == 3
    acts = sched_actions("kirana", day)
    assert [a[1] for a in acts] == ["executed"], "the failed action is retried, not duplicated"
    reps = reports("kirana", day)
    assert len(reps) == 1 and reps[0][1] == acts[0][0] and reps[0][2] == d
    ev = [(e, l) for e, l, _ in events(acts[0][0])]
    assert ev.count(("failed", "worker")) == 2 and ev.count(("approved", "policy")) == 3 and ev[-2:] == [("executed", "worker"), ("verified", "worker")]
    # once done, the queue suppresses the same business-day key: nothing is queued again
    assert enqueue_report("kirana", d) == jid


# ───────────── dead letter ─────────────

def test_report_dead_letters_after_the_limit_with_a_redacted_error(only, day, monkeypatch):
    d = day["date"]
    calls = flaky_builder(monkeypatch, fails=99, msg="db said password=hunter2 at postgresql://u:pw@h/db token: sk-live-abcdef123456")
    jid = enqueue_report("kirana", d, max_attempts=3)
    seen = []
    for _ in range(3):
        only([jid])
        r = run()
        seen.append((r["retry"], r["dead"]))
    assert seen == [(1, 0), (1, 0), (0, 1)]
    # dead: never claimed again, even when due, and no fourth build
    owner("update sd.jobs set run_after = now() - interval '1 day' where id = %s", jid)
    assert run()["dead"] == 0 and len(calls) == 3
    j = job(jid)
    assert j["status"] == "dead" and j["attempts"] == 3 and j["finished_at"] is not None
    acts = sched_actions("kirana", day)
    assert len(acts) == 1 and acts[0][1] == "failed"
    ev = events(acts[0][0])
    dl = [x for e, _, x in ev if e == "failed" and x.get("dead_lettered")]
    assert len(dl) == 1 and dl[0]["attempts"] == 3
    assert "dead-lettered" in acts[0][2]
    for text in (j["last_error"], acts[0][2], json.dumps([x for *_y, x in ev])):
        for leak in ("hunter2", "sk-live-abcdef123456", "postgresql://", "pw@h"):
            assert leak not in text, text
    assert reports("kirana", day) == []
    with get_engine().connect() as c:
        assert J.health(c)["queue"]["dead"] >= 1


# ───────────── partial write ─────────────

def test_failure_after_writing_the_report_row_rolls_back_and_the_retry_writes_one(only, day, monkeypatch):
    d = day["date"]
    left = {"n": 1}
    wrote = []

    def half(conn, b, a):
        out = REAL_EXEC(conn, b, a)  # the report row is inserted ...
        wrote.append(out["report_id"])
        if left["n"]:
            left["n"] -= 1
            raise RuntimeError("crash after the insert")  # ... and then the run fails
        return out
    monkeypatch.setitem(A.EXECUTORS, "daily_report", half)
    jid = enqueue_report("kirana", d)
    only([jid])
    run()
    assert job(jid)["status"] == "queued" and len(wrote) == 1
    assert owner("select count(*) from sd.reports where id = %s", wrote[0])[0][0] == 0, "the partial write was rolled back"
    only([jid])
    run()
    assert job(jid)["status"] == "done"
    reps = reports("kirana", day)
    assert len(reps) == 1 and reps[0][0] == wrote[-1]


# ───────────── races and duplicate triggers ─────────────

def test_two_workers_and_duplicate_triggers_make_one_report_per_business_day(only, day, monkeypatch):
    d = day["date"]

    def slow(conn, b, dd):
        conn.execute(J.text("select pg_sleep(0.3)"))
        return REAL_DATA(conn, b, dd)
    monkeypatch.setattr(A, "daily_report_data", slow)
    # the cron endpoint's and the inline scheduler's report.daily_all for the same run day ...
    with get_engine().connect() as c:
        J.set_business_context(c, None)
        J._daily_all(c, None, {"dates": [d]})
        J._daily_all(c, None, {"dates": [d]})
        c.commit()
    ids = [x[0] for x in owner("select id from sd.jobs where kind = 'report.daily' and payload->>'date' = %s and status = 'queued'", d)]
    nb = owner("select count(*) from sd.businesses")[0][0]
    assert len(ids) == nb, "one job per business-day"
    # ... plus duplicate deliveries without a dedupe key (a manual trigger), run by two workers at once
    ids += [enqueue_report(b, d, dedupe=False) for b in BIZ for _ in range(2)]
    only(ids)
    out = []
    ts = [threading.Thread(target=lambda w=w: out.append(run(w, 20))) for w in ("h2-race-a", "h2-race-b")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert sum(r["done"] for r in out) == len(ids), out
    for b in BIZ:
        assert len(reports(b, day)) == 1, b
        assert [a[1] for a in sched_actions(b, day)] == ["executed"], b


def test_concurrent_direct_runs_of_the_same_day_make_one_report(day, monkeypatch):
    d = day["date"]

    def slow(conn, b, dd):
        conn.execute(J.text("select pg_sleep(0.2)"))
        return REAL_DATA(conn, b, dd)
    monkeypatch.setattr(A, "daily_report_data", slow)
    res, errs = [], []

    def go():
        try:
            with get_engine().connect() as c:
                J.set_business_context(c, "kirana")
                res.append(A.scheduled_daily_report(c, "kirana", d))
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=go) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errs, errs
    assert len({r["action_id"] for r in res}) == 1
    assert len(reports("kirana", day)) == 1


# ───────────── killed worker / stale lease ─────────────

class Killed(BaseException):
    """Not an Exception: nothing in the worker catches it, like a process being killed mid-run."""


def test_worker_killed_mid_report_is_recovered_after_the_lease_expires_once(only, day, monkeypatch):
    d = day["date"]
    jid = enqueue_report("kirana", d)
    only([jid])

    def die(conn, b, a):
        REAL_EXEC(conn, b, a)
        raise Killed()
    monkeypatch.setitem(A.EXECUTORS, "daily_report", die)
    with pytest.raises(Killed):
        with get_engine().connect() as c:
            J.run_batch(c, "h2-doomed", 5, 10)
    # the dead worker's lease is still held; its action was left `executing`, nothing was stored
    assert job(jid)["status"] == "running"
    acts = sched_actions("kirana", day)
    assert [a[1] for a in acts] == ["executing"] and reports("kirana", day) == []
    monkeypatch.setitem(A.EXECUTORS, "daily_report", REAL_EXEC)
    run("h2-live")
    assert job(jid)["status"] == "running", "a live lease is not stolen"
    owner("update sd.jobs set locked_at = now() - interval '11 minutes' where id = %s", jid)
    r = run("h2-live")
    assert r["recovered"] >= 1 and job(jid)["status"] == "done", (r, job(jid))
    assert [a[1] for a in sched_actions("kirana", day)] == ["executed"]
    assert len(reports("kirana", day)) == 1


# ───────────── manual re-run after success ─────────────

def test_rerun_after_success_is_idempotent(only, day):
    d = day["date"]
    jid = enqueue_report("kirana", d)
    only([jid])
    assert run()["done"] == 1
    first = reports("kirana", day)
    assert len(first) == 1
    notes = owner("select count(*) from sd.notifications where business_id = 'kirana'")[0][0]
    # the once-key suppresses the same scheduled key; a manual duplicate job and a direct call change nothing
    assert enqueue_report("kirana", d) == jid
    dup = enqueue_report("kirana", d, dedupe=False)
    only([dup])
    assert run()["done"] == 1
    with get_engine().connect() as c:
        J.set_business_context(c, "kirana")
        again = A.scheduled_daily_report(c, "kirana", d)
    assert again["created"] is False and again["action_id"] == first[0][1]
    assert reports("kirana", day) == first
    assert [a[1] for a in sched_actions("kirana", day)] == ["executed"]
    assert owner("select count(*) from sd.notifications where business_id = 'kirana'")[0][0] == notes, "a report never notifies twice"


# ───────────── tenant isolation ─────────────

def test_one_business_failing_does_not_touch_another(only, day, monkeypatch):
    d = day["date"]
    flaky_builder(monkeypatch, fails=1, only_business="kirana")
    jk, jw = enqueue_report("kirana", d), enqueue_report("wovenwhale", d)
    assert jk != jw, "business A's key never blocks business B"
    only([jk, jw])
    run()
    assert job(jk)["status"] == "queued" and job(jw)["status"] == "done" and job(jw)["attempts"] == 1
    assert len(reports("wovenwhale", day)) == 1 and reports("kirana", day) == []
    only([jk])
    run()
    assert job(jk)["status"] == "done"
    for b in BIZ:
        reps = reports(b, day)
        assert len(reps) == 1 and [a[1] for a in sched_actions(b, day)] == ["executed"]
        assert owner("select business_id from sd.actions where id = %s", reps[0][1])[0][0] == b


# ───────────── the window is the original IST day ─────────────

def _order(b, at_utc, paise):
    owner("""insert into sd.orders(business_id, channel, status, total_paise, idempotency_key, created_at)
             values (%s, 'counter', 'completed', %s, %s, %s)""", b, paise, "h2rep-" + uuid.uuid4().hex, at_utc)


def test_retry_after_midnight_reports_the_original_ist_day(only, day, monkeypatch):
    d = day["date"]
    dd = date.fromisoformat(d)
    start = datetime(dd.year, dd.month, dd.day, tzinfo=timezone.utc) - timedelta(hours=5, minutes=30)  # 00:00 IST
    _order("kirana", start - timedelta(seconds=1), 111)                          # previous IST day
    _order("kirana", start, 2200)                                               # first instant
    _order("kirana", start + timedelta(hours=23, minutes=59, seconds=59), 3300)  # last second
    _order("kirana", start + timedelta(days=1), 44)                             # next IST day
    calls = flaky_builder(monkeypatch, fails=1)
    jid = enqueue_report("kirana", d)
    only([jid])
    run()
    # the retry runs on a later day (every run of this past date is "after midnight"): same window
    only([jid])
    run()
    assert job(jid)["status"] == "done" and [c[1] for c in calls] == [d, d]
    rep = reports("kirana", day)
    assert len(rep) == 1
    data = rep[0][3]
    exp = owner("""select count(*), coalesce(sum(total_paise), 0) from sd.orders where business_id = 'kirana' and status = 'completed'
                   and created_at >= %s and created_at < %s""", start, start + timedelta(days=1))[0]
    assert data["date"] == d and (data["orders"], data["revenue_paise"]) == (exp[0], exp[1]) and data["revenue_paise"] >= 5500


def test_report_job_without_a_complete_day_is_dead_lettered_not_computed_for_today(only, monkeypatch):
    calls = flaky_builder(monkeypatch, fails=0)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    ids = []
    with get_engine().connect() as c:
        for p in ({}, {"date": today}, {"date": "not-a-date"}):
            ids.append(J.enqueue(c, "report.daily", "kirana", p))
        c.commit()
    only(ids)
    r = run()
    assert r["dead"] == 3 and calls == [], "no report is built for a moving or incomplete window"
    for jid in ids:
        assert job(jid)["status"] == "dead" and job(jid)["attempts"] == 1
