"""Sunday background automation under simulated failure (workstream: automation reliability).

Every test uses the real queue tables of the test database and simulates the failure directly: handlers monkeypatched to
raise, a worker "killed" mid-job (a running row whose lease timestamp is old), two workers in parallel threads and in two
separate OS processes, the cron endpoint called twice in one slot, and reports/alerts run twice."""
import json
import os
import subprocess
import sys
import textwrap
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import text

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import actions as _A  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402
from secondseat.sunday import proactive as _P  # noqa: E402
from conftest import scoped  # noqa: E402

A = scoped(_A)
P = scoped(_P)
KB, WB = "/api/sunday/b/kirana", "/api/sunday/b/wovenwhale"
API_DIR = Path(__file__).resolve().parents[1]
RAN: dict[str, list] = {}
LOCK = threading.Lock()


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


@J.handler("test.auto_count")
def _count(conn, b, p):
    with LOCK:
        RAN.setdefault(p["token"], []).append(p["n"])
    return {"ok": True}


@J.handler("test.auto_flaky")
def _flaky(conn, b, p):
    raise RuntimeError("upstream said {'password': 'hunter2', 'api_key': 'sk-live-abcdef123456'} Authorization: Bearer abc123def")


@J.handler("test.auto_proc")
def _proc(conn, b, p):  # registered here only so it can be enqueued; the two worker processes run their own copy
    return {"ok": True}


@J.handler("test.auto_peek")
def _peek(conn, b, p):  # an unscoped query (no business filter): row-level security alone must hide other businesses
    seen = [r[0] for r in conn.execute(text("select distinct business_id from sd.products order by 1"))]
    with LOCK:
        RAN.setdefault(p["token"], []).append((b, seen))


def job(jid):
    r = owner("select status, attempts, last_error, locked_by, finished_at from sd.jobs where id = %s", jid)[0]
    return dict(zip(("status", "attempts", "last_error", "locked_by", "finished_at"), r))


def enqueue(kind, b=None, payload=None, **kw):
    with get_engine().connect() as c:
        jid = J.enqueue(c, kind, b, payload or {}, **kw)
        c.commit()
    return jid


@pytest.fixture()
def only(request):
    """Park every queued job far in the future; the test un-parks the ids it owns with `mine(ids)`. Restored afterwards."""
    tag = "parked-" + uuid.uuid4().hex[:8]
    owner("update sd.jobs set run_after = now() + interval '20 years' where status = 'queued' and run_after < now() + interval '15 years'")

    def mine(ids):
        owner("update sd.jobs set run_after = now() where id = any(%s)", list(ids))
    yield mine
    owner("update sd.jobs set run_after = now() where status = 'queued' and run_after > now() + interval '15 years'")


# ───────────── redaction of dead-letter errors ─────────────

def test_sanitise_redacts_quoted_and_bearer_secrets():
    e = RuntimeError("bad config {'password': 'hunter2', \"token\": \"tok_live_9\", 'api_key': 'sk-live-abcdef123456'} "
                     "Authorization: Bearer abc123def")
    s = J.sanitise(e)
    for leak in ("hunter2", "tok_live_9", "sk-live-abcdef123456", "abc123def"):
        assert leak not in s, s
    assert s.startswith("RuntimeError")
    # the plain forms stay redacted as before
    s2 = J.sanitise(J.JobError("boom password=hunter2 at postgresql://u:secret@db/x token: zzz"))
    assert "hunter2" not in s2 and "secret" not in s2 and "zzz" not in s2 and "boom" in s2


def test_failing_handler_retries_with_backoff_then_dead_letters_once_visible_and_redacted(only):
    jid = enqueue("test.auto_flaky", "kirana", max_attempts=3)
    only([jid])
    wid = "auto-retry"
    statuses = []
    with get_engine().connect() as c:
        for _ in range(3):
            owner("update sd.jobs set run_after = now() where id = %s and status = 'queued'", jid)
            r = J.run_batch(c, wid, 5, 10)
            statuses.append((r["retry"], r["dead"]))
        # dead: never claimed again, even when due
        owner("update sd.jobs set run_after = now() - interval '1 day' where id = %s", jid)
        assert J.run_batch(c, wid, 5, 10)["dead"] == 0
        h = J.health(c)
    assert statuses == [(1, 0), (1, 0), (0, 1)]
    j = job(jid)
    assert j["status"] == "dead" and j["attempts"] == 3 and j["finished_at"] is not None
    for leak in ("hunter2", "sk-live-abcdef123456", "abc123def"):
        assert leak not in j["last_error"], j["last_error"]
    assert h["queue"]["dead"] >= 1


# ───────────── worker crash recovery ─────────────

def test_killed_worker_lease_is_reclaimed_only_after_the_timeout_and_runs_once(only):
    token = uuid.uuid4().hex
    jid = enqueue("test.auto_count", "kirana", {"token": token, "n": 1})
    only([jid])
    # a worker leased it and died: a running row with a lock older than / younger than the timeout
    owner("update sd.jobs set status = 'running', attempts = 1, locked_by = 'dead-worker', locked_at = now() - interval '4 minutes' where id = %s", jid)
    with get_engine().connect() as c:
        r = J.run_batch(c, "w-live", 5, lock_timeout_min=5)
    assert job(jid)["status"] == "running" and job(jid)["locked_by"] == "dead-worker" and token not in RAN, "a live lease is not stolen"
    owner("update sd.jobs set locked_at = now() - interval '6 minutes' where id = %s", jid)
    with get_engine().connect() as c:
        r = J.run_batch(c, "w-live", 5, lock_timeout_min=5)
        r2 = J.run_batch(c, "w-live2", 5, lock_timeout_min=5)
    assert r["recovered"] >= 1 and r2["done"] == 0
    assert RAN[token] == [1] and job(jid)["status"] == "done" and job(jid)["attempts"] == 2


def test_external_worker_restart_recovers_with_configured_timeout(only, monkeypatch):
    from secondseat.config import get_settings
    from secondseat.sunday import worker as Wk
    monkeypatch.setattr(get_settings(), "sunday_job_lock_timeout_min", 3)
    token = uuid.uuid4().hex
    jid = enqueue("test.auto_count", "kirana", {"token": token, "n": 7})
    only([jid])
    owner("update sd.jobs set status = 'running', attempts = 1, locked_by = 'external:old', locked_at = now() - interval '4 minutes' where id = %s", jid)
    w = Wk.Worker(mode="external", schedule=False)
    assert w.lock_timeout_min == 3
    # Recovery is global: stale leases left by earlier tests are requeued too and are claimed first (older ids, batch of
    # 5), so this job may need a few passes. It must still run exactly once.
    recovered = 0
    for _ in range(20):
        recovered += w.run_once()["recovered"]
        if job(jid)["status"] == "done":
            break
    assert recovered >= 1 and RAN[token] == [7] and job(jid)["status"] == "done"


def test_two_worker_processes_never_run_the_same_job(only, tmp_path):
    ids = [enqueue("test.auto_proc", "kirana" if i % 2 else "wovenwhale", {"n": i}) for i in range(30)] \
        if "test.auto_proc" in J.HANDLERS else None
    if ids is None:
        J.handler("test.auto_proc")(lambda conn, b, p: {"ok": True})
        ids = [enqueue("test.auto_proc", "kirana" if i % 2 else "wovenwhale", {"n": i}) for i in range(30)]
    only(ids)
    script = tmp_path / "proc_worker.py"
    script.write_text(textwrap.dedent(f"""
        import json, sys, time
        sys.path.insert(0, {str(API_DIR)!r})
        from secondseat.db import get_engine
        from secondseat.sunday import jobs as J
        ran = []
        @J.handler("test.auto_proc")
        def h(conn, b, p):
            ran.append(p["n"])
            conn.execute(J.text("select pg_sleep(0.01)"))
            return {{"ok": True}}
        wid = J.worker_id(sys.argv[1])
        with get_engine().connect() as c:
            idle = 0
            while idle < 3:
                r = J.run_batch(c, wid, 2, 10)
                idle = idle + 1 if r["done"] + r["retry"] + r["dead"] == 0 else 0
                if idle:
                    time.sleep(0.05)
        print("RAN=" + json.dumps(ran))
    """))
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    procs = [subprocess.Popen([sys.executable, str(script), f"p{i}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
             for i in range(2)]
    outs = [p.communicate(timeout=120) for p in procs]
    runs = []
    for (out, err), p in zip(outs, procs):
        assert p.returncode == 0, err[-2000:]
        line = [x for x in out.splitlines() if x.startswith("RAN=")][-1]
        runs.append(json.loads(line[4:]))
    assert sorted(runs[0] + runs[1]) == list(range(30)), "every job ran exactly once across two processes"
    assert not set(runs[0]) & set(runs[1])
    assert owner("select status, count(*) from sd.jobs where id = any(%s) group by 1", ids) == [("done", 30)]


# ───────────── cron endpoint ─────────────

def test_cron_endpoint_is_idempotent_per_slot(app, monkeypatch):
    from fastapi.testclient import TestClient
    from secondseat.config import get_settings
    token = "cron-" + uuid.uuid4().hex
    monkeypatch.setattr(get_settings(), "sunday_cron_token", token)
    owner("delete from sd.scheduler_slots where name in ('proactive.scan_all', 'memory.sweep', 'actions.sweep', 'report.daily_all', 'transcripts.retention')")
    c = TestClient(app)
    h = {"X-Sunday-Cron-Token": token}
    r1 = c.post("/api/sunday/internal/scheduled", headers=h)
    r2 = c.post("/api/sunday/internal/scheduled", headers=h)
    assert r1.status_code == 200 and r2.status_code == 200, r1.text + r2.text
    assert r1.json()["scheduled"] and r2.json()["scheduled"] == [], "the same time slot is never scheduled twice"
    assert c.post("/api/sunday/internal/scheduled", headers={"X-Sunday-Cron-Token": token + "x"}).status_code == 401


# ───────────── daily reports ─────────────

def _order(b, at_utc, paise):
    owner("""insert into sd.orders(business_id, channel, status, total_paise, idempotency_key, created_at)
             values (%s, 'counter', 'completed', %s, %s, %s)""", b, paise, "auto-" + uuid.uuid4().hex, at_utc)


def test_daily_report_uses_the_ist_day_window_and_matches_sql():
    d = date(2025, 3, 11)  # a quiet past day in the test database
    owner("delete from sd.reports where business_id = 'kirana' and report_date = %s", d)
    ist_start = datetime(2025, 3, 10, 18, 30, tzinfo=timezone.utc)  # 2025-03-11 00:00 IST
    _order("kirana", ist_start - timedelta(seconds=1), 111)        # 2025-03-10 23:59:59 IST: previous day
    _order("kirana", ist_start, 2200)                                # first instant of the day
    _order("kirana", ist_start + timedelta(hours=23, minutes=59, seconds=59), 3300)  # last second of the day
    _order("kirana", ist_start + timedelta(days=1), 44)              # next IST day
    _order("wovenwhale", ist_start + timedelta(hours=1), 999999)     # another business
    try:
        with get_engine().connect() as c:
            data = A.daily_report_data(c, "kirana", d)
        exp = owner("""select count(*), coalesce(sum(total_paise), 0) from sd.orders where business_id = 'kirana' and status = 'completed'
                       and created_at >= %s and created_at < %s""", ist_start, ist_start + timedelta(days=1))[0]
        assert (data["orders"], data["revenue_paise"]) == (exp[0], exp[1])
        assert data["revenue_paise"] >= 5500 and data["timezone"] == "Asia/Kolkata"
    finally:
        owner("delete from sd.orders where idempotency_key like 'auto-%%' and created_at < '2025-03-13'")


def test_daily_report_job_run_twice_makes_one_report_per_business_per_day(only):
    d = "2025-03-12"
    owner("""update sd.actions set status = 'cancelled' where source = 'schedule' and payload->>'date' = %s and status <> 'cancelled'""", d)
    owner("update sd.jobs set status = 'dead' where dedupe_key like %s and status in ('queued', 'running')", f"%report.daily:{d}")
    before = dict(owner("""select r.business_id, count(*) from sd.reports r join sd.actions a on a.id = r.action_id
                           where r.report_date = %s and a.status = 'executed' group by 1""", d) or [])
    ids = []
    for _ in range(2):  # the same report job delivered twice (e.g. a dead key re-queued, or a duplicate trigger)
        for b in ("kirana", "wovenwhale"):
            ids.append(owner("""insert into sd.jobs(business_id, kind, payload) values (%s, 'report.daily', %s) returning id""",
                             b, json.dumps({"date": d}))[0][0])
    only(ids)
    with get_engine().connect() as c:
        r = J.run_batch(c, "w-report", 10, 10)
    assert r["done"] == 4, r
    after = dict(owner("""select r.business_id, count(*) from sd.reports r join sd.actions a on a.id = r.action_id
                          where r.report_date = %s and a.status = 'executed' and a.source = 'schedule' group by 1""", d))
    assert after == {"kirana": 1, "wovenwhale": 1}, (before, after)


def test_daily_all_twice_queues_each_business_day_once(only):
    days = ["2025-02-01", "2025-01-31"]
    owner("update sd.jobs set status = 'dead' where kind = 'report.daily' and payload->>'date' = any(%s) and status <> 'dead'", days)
    owner("delete from sd.jobs where kind = 'report.daily' and payload->>'date' = any(%s)", days)
    with get_engine().connect() as c:
        J.set_business_context(c, None)
        for _ in range(2):
            J._daily_all(c, None, {"dates": days})
            c.commit()
    got = owner("""select business_id, payload->>'date', count(*) from sd.jobs where kind = 'report.daily' and payload->>'date' = any(%s)
                   group by 1, 2 order by 1, 2""", days)
    nb = owner("select count(*) from sd.businesses")[0][0]
    assert len(got) == nb * 2 and all(n == 1 for *_x, n in got)
    owner("update sd.jobs set status = 'dead' where kind = 'report.daily' and payload->>'date' = any(%s) and status = 'queued'", days)


# ───────────── low-stock alerts ─────────────

@pytest.fixture()
def fresh_alerts():
    owner("update sd.notifications set created_at = created_at - interval '400 days' where kind = 'low_stock'")
    owner("update sd.actions set status = 'cancelled', updated_at = now() - interval '400 days' where status in ('proposed', 'approved') and detector = 'low_stock'")
    owner("update sd.actions set updated_at = now() - interval '400 days' where detector = 'low_stock'")
    owner("delete from sd.alert_settings")
    yield
    owner("delete from sd.alert_settings")


def _scan(b):
    with get_engine().connect() as c:
        r = P.scan(c, b)
        c.commit()
    return r


def test_low_stock_threshold_cooldown_and_per_business(fresh_alerts):
    # the detector's own sales rate (completed sales over the last 14 days): an alert is due at or below the low-stock level, or
    # below 3 days of cover (the default setting)
    prods = owner("""select p.id, p.name, p.low_stock_milli, p.stock_milli,
                            coalesce((select sum(i.qty_milli) from sd.order_items i join sd.orders o on o.id = i.order_id
                                      where i.product_id = p.id and o.status = 'completed' and o.created_at >= now() - interval '14 days'), 0) / 14
                     from sd.products p where p.business_id = 'kirana' and p.active and p.low_stock_milli > 1000 order by 5, p.id limit 2""")
    (at_id, at_name, at_low, at_s0, _r), (above_id, above_name, above_low, above_s0, above_rate) = prods
    owner("update sd.products set stock_milli = low_stock_milli where id = %s", at_id)            # exactly at the level: alert
    # just above the level, with at least 3 days of cover: no alert
    owner("update sd.products set stock_milli = greatest(low_stock_milli + 1, %s) where id = %s", int(above_rate) * 3 + 1, above_id)
    w0 = owner("select count(*) from sd.notifications where business_id = 'wovenwhale'")[0][0]
    try:
        for _ in range(3):  # three scans inside the cooldown
            _scan("kirana")
        titles = [r[0] for r in owner("""select title from sd.notifications where business_id = 'kirana' and kind = 'low_stock'
                                         and created_at > now() - interval '1 hour'""")]
        assert sum(t.startswith(f"Low stock: {at_name} (") for t in titles) == 1, titles
        assert not any(t.startswith(f"Low stock: {above_name} (") for t in titles), titles
        assert owner("select count(*) from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{at_id}")[0][0] == 1
        assert owner("select count(*) from sd.notifications where business_id = 'wovenwhale'")[0][0] == w0
        # after the cooldown it may alert again, once
        owner("update sd.notifications set created_at = now() - interval '13 hours' where business_id = 'kirana' and kind = 'low_stock'")
        _scan("kirana")
        _scan("kirana")
        n = owner("""select count(*) from sd.notifications where business_id = 'kirana' and kind = 'low_stock' and title like %s
                     and created_at > now() - interval '1 hour'""", f"Low stock: {at_name} (%")[0][0]
        assert n == 1
    finally:
        owner("update sd.products set stock_milli = %s where id = %s", at_s0, at_id)
        owner("update sd.products set stock_milli = %s where id = %s", above_s0, above_id)


# ───────────── stale approvals and the operations state machine ─────────────

@pytest.fixture(scope="module")
def K(app):
    return login(app, RAVI)


@pytest.fixture(scope="module")
def W(app):
    return login(app, ANANYA)


def _request(c, base=KB, **body):
    r = c.post(f"{base}/operations", json={"idempotency_key": k(), **body})
    assert r.status_code == 200, r.text
    return r.json()["action"]


def _approve(c, a, base=KB, key=None):
    return c.post(f"{base}/operations/{a['id']}/approve", json={"expected_version": a["version"], "idempotency_key": key or k(),
                                                                 "expected_payload_hash": a["payload_hash"]})


def test_expired_or_unapproved_proposals_are_never_executed_by_the_worker(K, only):
    a = _request(K, kind="inventory_adjustment", product_id=owner("select id from sd.products where business_id = 'kirana' order by id limit 1")[0][0],
                 delta_milli=1000, reason="automation stale test")
    pid = a["payload"]["product_id"]
    s0 = owner("select stock_milli from sd.products where id = %s", pid)[0][0]
    # a worker job naming a proposal that was never approved does nothing
    jid = enqueue("action.execute", "kirana", {"action_id": a["id"]})
    only([jid])
    with get_engine().connect() as c:
        J.run_batch(c, "w-stale", 5, 10)
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "proposed"
    # past SUNDAY_PROPOSAL_TTL_HOURS: the sweep expires it and an approval is refused; still nothing executed
    owner("update sd.actions set expires_at = now() - interval '1 minute' where id = %s", a["id"])
    with get_engine().connect() as c:
        J.set_business_context(c, None)
        J._actions_sweep(c, None, {})
        c.commit()
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "expired"
    r = _approve(K, a)
    assert r.status_code == 409
    jid2 = enqueue("action.execute", "kirana", {"action_id": a["id"]}, dedupe_key=f"action.execute:{a['id']}")
    only([jid2])
    with get_engine().connect() as c:
        J.run_batch(c, "w-stale", 5, 10)
    assert owner("select stock_milli from sd.products where id = %s", pid)[0][0] == s0
    assert not owner("select 1 from sd.inventory_movements where ref = %s", f"action:{a['id']}")


def test_proposal_whose_terms_changed_cannot_be_approved_with_the_old_terms(K):
    a = _request(K, kind="daily_report")
    owner("""update sd.actions set payload = jsonb_set(payload, '{date}', '"2025-01-01"'), version = version + 1 where id = %s""", a["id"])
    r = _approve(K, a)
    assert r.status_code == 409
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "proposed"
    assert not owner("select 1 from sd.reports where action_id = %s", a["id"])


def test_concurrent_double_approve_and_worker_execute_runs_once(K, only):
    pid = owner("select id from sd.products where business_id = 'kirana' order by id limit 1")[0][0]
    a = _request(K, kind="inventory_adjustment", product_id=pid, delta_milli=2000, reason="double approve race")
    s0 = owner("select stock_milli from sd.products where id = %s", pid)[0][0]
    from fastapi.testclient import TestClient
    codes, barrier = [], threading.Barrier(3)

    def approve_it():
        barrier.wait()
        codes.append(_approve(K, a).status_code)

    def worker_it():
        barrier.wait()
        jid = enqueue("action.execute", "kirana", {"action_id": a["id"]}, dedupe_key=f"action.execute:{a['id']}")
        owner("update sd.jobs set run_after = now() where id = %s", jid)
        with get_engine().connect() as c:
            J.run_batch(c, "w-race", 5, 10)
    ts = [threading.Thread(target=approve_it), threading.Thread(target=approve_it), threading.Thread(target=worker_it)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    # and one more execution attempt afterwards
    with get_engine().connect() as c:
        A.run(c, "kirana", a["id"])
    assert sorted(codes) == [200, 409], codes
    assert owner("select status from sd.actions where id = %s", a["id"])[0][0] == "executed"
    assert owner("select count(*) from sd.inventory_movements where ref = %s", f"action:{a['id']}")[0][0] == 1
    assert owner("select stock_milli from sd.products where id = %s", pid)[0][0] == s0 + 2000
    assert TestClient  # imported for parity with the HTTP tests


def test_cancel_after_execution_and_reject_after_approval_are_refused(K):
    a = _request(K, kind="daily_report")
    assert _approve(K, a).json()["action"]["status"] == "executed"
    assert K.post(f"{KB}/operations/{a['id']}/cancel", json={"idempotency_key": k()}).status_code == 409
    assert K.post(f"{KB}/operations/{a['id']}/reject", json={"idempotency_key": k()}).status_code == 409
    b = _request(K, kind="reminder", text="automation cancel test", due_at=(datetime.now(timezone.utc) + timedelta(hours=3)).isoformat())
    assert _approve(K, b).json()["action"]["status"] == "approved"
    assert K.post(f"{KB}/operations/{b['id']}/reject", json={"idempotency_key": k()}).status_code == 409
    assert K.post(f"{KB}/operations/{b['id']}/cancel", json={"idempotency_key": k()}).json()["action"]["status"] == "cancelled"
    owner("update sd.actions set due_at = now() - interval '1 minute' where id = %s", b["id"])
    with get_engine().connect() as c:
        assert A.run(c, "kirana", b["id"])["ran"] is False
    assert not owner("select 1 from sd.notifications where action_id = %s", b["id"])
    owner("update sd.jobs set status = 'dead' where dedupe_key = %s and status = 'queued'", f"kirana:action.execute:{b['id']}")


# ───────────── deferred decisions resurface ─────────────

def test_deferred_decision_resurfaces_once_it_is_due(fresh_alerts):
    owner("update sd.notifications set created_at = created_at - interval '400 days' where kind = 'decision_ageing'")
    d = owner("""select id from sd.decisions where business_id = 'kirana' and status in ('pending', 'deferred', 'needs_clarification')
                 order by id limit 1""")
    if not d:
        pytest.skip("no open decision in the seed")
    did = d[0][0]
    orig = owner("select status, created_at from sd.decisions where id = %s", did)[0]
    try:
        owner("update sd.decisions set created_at = now() where business_id = 'kirana' and status in ('pending', 'deferred', 'needs_clarification')")
        owner("update sd.decisions set status = 'deferred' where id = %s", did)
        before = owner("select count(*) from sd.decision_events where decision_id = %s and action = 'deferred'", did)[0][0]
        if before < 2:
            _scan("kirana")
            assert not owner("""select 1 from sd.notifications where business_id = 'kirana' and kind = 'decision_ageing'
                                and created_at > now() - interval '1 hour'"""), "a fresh deferral is not nagged"
        owner("update sd.decisions set created_at = now() - interval '25 hours' where id = %s", did)
        _scan("kirana")
        ev = owner("""select evidence from sd.notifications where business_id = 'kirana' and kind = 'decision_ageing'
                      and created_at > now() - interval '1 hour'""")
        assert len(ev) == 1 and any(e["id"] == did for e in ev[0][0])
    finally:
        owner("update sd.decisions set status = %s, created_at = %s where id = %s", orig[0], orig[1], did)


# ───────────── notifications ─────────────

def test_notification_read_and_read_all_stay_inside_the_business(K, W):
    with get_engine().connect() as c:
        kid = P.notify(c, "kirana", "low_stock", "info", "auto-k", "b", dedupe_key=f"auto:{uuid.uuid4().hex}", cooldown_hours=1)
        wid = P.notify(c, "wovenwhale", "low_stock", "info", "auto-w", "b", dedupe_key=f"auto:{uuid.uuid4().hex}", cooldown_hours=1)
        c.commit()
    assert W.post(f"{WB}/notifications/{kid}/read").status_code == 404
    assert W.post(f"{KB}/notifications/{kid}/read").status_code == 404
    assert W.post(f"{WB}/notifications/read-all").status_code == 200
    assert owner("select read_at from sd.notifications where id = %s", kid)[0][0] is None
    assert owner("select read_at is not null from sd.notifications where id = %s", wid)[0][0] is True
    r1 = K.post(f"{KB}/notifications/{kid}/read").json()["read_at"]
    r2 = K.post(f"{KB}/notifications/{kid}/read").json()["read_at"]
    assert r1 == r2, "marking read twice keeps the first read time"


def test_low_stock_proposal_whose_condition_no_longer_holds_is_expired_and_cannot_execute(K, fresh_alerts):
    p = owner("select id from sd.products where business_id = 'kirana' and name = 'Paneer'")[0][0]
    s0 = owner("select stock_milli from sd.products where id = %s", p)[0][0]
    try:
        owner("update sd.products set stock_milli = 0 where id = %s", p)
        _scan("kirana")
        aid = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{p}")[0][0]
        a = K.get(f"{KB}/operations/{aid}").json()
        owner("update sd.products set stock_milli = 500000 where id = %s", p)  # restocked: the reason for the proposal is gone
        _scan("kirana")
        assert owner("select status from sd.actions where id = %s", aid)[0][0] == "expired"
        r = _approve(K, a)
        assert r.status_code == 409
        assert not owner("select 1 from sd.purchase_orders where action_id = %s", aid)
        # a user's own purchase-order request is never expired by the detector
        u = _request(K, kind="purchase_order_draft", lines=[{"product_id": p, "qty_milli": 1000}])
        _scan("kirana")
        assert owner("select status from sd.actions where id = %s", u["id"])[0][0] == "proposed"
        owner("update sd.actions set status = 'cancelled' where id = %s", u["id"])
    finally:
        owner("update sd.products set stock_milli = %s where id = %s", s0, p)


def test_price_flag_for_a_decision_that_was_rejected_meanwhile_is_expired(K, fresh_alerts):
    owner("update sd.actions set status = 'cancelled' where detector = 'price_anomaly' and status = 'proposed'")
    p = owner("select id from sd.products where business_id = 'kirana' and name = 'Basmati rice'")[0][0]
    cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                   (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
    did = owner("""insert into sd.decisions(business_id, conversation_id, kind, product_id, qty_milli, unit_price_paise, total_paise, confidence,
                   question) values ('kirana', %s, 'record_sale', %s, 1000, 6000, 6000, 0.9, 'q?') returning id""", cid, p)[0][0]
    _scan("kirana")
    aid = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"price:decision:{did}")[0][0]
    a = K.get(f"{KB}/operations/{aid}").json()
    owner("update sd.decisions set status = 'rejected' where id = %s", did)  # the flagged deal never happened
    _scan("kirana")
    assert owner("select status from sd.actions where id = %s", aid)[0][0] == "expired"
    assert _approve(K, a).status_code == 409
    assert not owner("select 1 from sd.notifications where action_id = %s", aid)


def test_each_job_sees_only_its_own_business_rows_even_without_a_filter(only):
    token = uuid.uuid4().hex
    ids = [enqueue("test.auto_peek", b, {"token": token}) for b in ("kirana", "wovenwhale", None, "kirana")]
    only(ids)
    with get_engine().connect() as c:
        assert J.run_batch(c, "w-rls", 10, 10)["done"] == 4
    got = sorted(RAN[token], key=str)
    assert got == sorted([("kirana", ["kirana"]), ("wovenwhale", ["wovenwhale"]), (None, []), ("kirana", ["kirana"])], key=str)
