"""Sunday job queue, worker and scheduler (migration 0026, secondseat/sunday/jobs.py + worker.py): concurrent claims run each
job once, retries back off and dead-letter, expired leases are recovered (and a lost lease never commits twice), periodic
slots are claimed once across restarts and instances, the cron endpoint is token-gated, and a job for business A never
reaches business B."""
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

import psycopg
import pytest
from sqlalchemy import text

from test_sunday_api import ANANYA, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402

RUNS: dict[str, list] = {}
LOCK = threading.Lock()


def _record(tag, value):
    with LOCK:
        RUNS.setdefault(tag, []).append(value)


@J.handler("test.count")
def _count(conn, b, p):
    _record(p["token"], p["n"])
    time.sleep(0.005)
    return {"ok": True}


@J.handler("test.fail")
def _fail(conn, b, p):
    raise J.JobError("boom password=hunter2 at postgresql://u:secret@db/x")


@J.handler("test.crash")
def _crash(conn, b, p):
    raise RuntimeError("unexpected\nsecond line with token=abc")


@J.handler("test.permanent")
def _perm(conn, b, p):
    raise J.PermanentJobError("cannot ever work")


@J.handler("test.ctx")
def _ctx(conn, b, p):
    _record(p["token"], (b, conn.execute(text("select current_setting('sunday.business_id', true)")).scalar()))


@J.handler("test.write")
def _write(conn, b, p):
    conn.execute(text("insert into sd.scheduler_slots(name, slot) values (:n, 'x')"), {"n": p["name"]})


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def job(jid):
    r = owner("""select status, attempts, run_after, last_error, locked_by, finished_at, extract(epoch from run_after - updated_at)
                 from sd.jobs where id = %s""", jid)[0]
    return dict(zip(("status", "attempts", "run_after", "last_error", "locked_by", "finished_at", "delay"), r))


def enqueue(kind, b=None, payload=None, **kw):
    with get_engine().connect() as c:
        jid = J.enqueue(c, kind, b, payload or {}, **kw)
        c.commit()
    return jid


def claim_specific(jid, wid):
    """Lease exactly this job (as claim() would) so a test is not affected by other queued jobs."""
    with get_engine().connect() as c:
        r = c.execute(text("""update sd.jobs set status = 'running', attempts = attempts + 1, locked_by = :w, locked_at = now()
                              where id = :i and status = 'queued' returning id, business_id, kind, payload, attempts, max_attempts"""),
                      {"w": wid, "i": jid}).first()
        c.commit()
    return dict(r._mapping)


def run_specific(jid, wid="test-worker"):
    j = claim_specific(jid, wid)
    with get_engine().connect() as c:
        return J.run_job(c, j, wid)


@pytest.fixture(autouse=True)
def _quiet_queue():
    """Park everything already queued (from other tests) far in the future so these tests only see their own jobs."""
    owner("update sd.jobs set run_after = now() + interval '10 years' where status = 'queued' and kind not like 'test.%%'")
    yield
    owner("update sd.jobs set run_after = now() where status = 'queued' and run_after > now() + interval '5 years'")


# ───────────── claim / run ─────────────

def test_concurrent_claim_runs_each_job_exactly_once():
    token = uuid.uuid4().hex
    ids = [enqueue("test.count", "kirana", {"token": token, "n": i}) for i in range(40)]
    errors = []

    def worker(i):
        wid = f"t{i}:{token[:6]}"
        try:
            with get_engine().connect() as c:
                for _ in range(100):
                    res = J.run_batch(c, wid, 3, 10)
                    if res["done"] + res["retry"] + res["dead"] == 0:
                        break
        except Exception as e:  # pragma: no cover
            errors.append(e)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errors
    assert sorted(RUNS[token]) == list(range(40)), "every job ran exactly once"
    st = owner("select status, count(*) from sd.jobs where id = any(%s) group by 1", ids)
    assert st == [("done", 40)]
    assert len({r[0] for r in owner("select attempts from sd.jobs where id = any(%s)", ids)}) == 1


def test_dedupe_key_returns_the_open_job_and_is_per_business():
    key = "dedupe-" + uuid.uuid4().hex
    a = enqueue("test.count", "kirana", {"token": key, "n": 1}, dedupe_key=key)
    assert enqueue("test.count", "kirana", {"token": key, "n": 2}, dedupe_key=key) == a
    b = enqueue("test.count", "wovenwhale", {"token": key, "n": 3}, dedupe_key=key)
    assert b != a, "the same key in another business is a different job"
    run_specific(a)
    c = enqueue("test.count", "kirana", {"token": key, "n": 4}, dedupe_key=key)
    assert c != a, "after the job finished the key can be used again"
    assert enqueue("test.count", "kirana", {"token": key, "n": 5}, dedupe_key=key + "-once", once=True) == \
        enqueue("test.count", "kirana", {"token": key, "n": 6}, dedupe_key=key + "-once", once=True)
    with pytest.raises(ValueError):
        enqueue("no.such.kind", "kirana")


def test_retry_backs_off_exponentially_then_dead_letters_with_a_sanitised_error():
    jid = enqueue("test.fail", "kirana", {}, max_attempts=3)
    assert run_specific(jid) == "queued"
    j1 = job(jid)
    assert j1["status"] == "queued" and j1["attempts"] == 1 and 25 <= j1["delay"] <= 35
    assert "hunter2" not in j1["last_error"] and "secret" not in j1["last_error"] and "boom" in j1["last_error"]
    owner("update sd.jobs set run_after = now() where id = %s", jid)
    assert run_specific(jid) == "queued"
    j2 = job(jid)
    assert j2["attempts"] == 2 and 50 <= j2["delay"] <= 70, "the delay doubles"
    owner("update sd.jobs set run_after = now() where id = %s", jid)
    assert run_specific(jid) == "dead"
    j3 = job(jid)
    assert j3["status"] == "dead" and j3["attempts"] == 3 and j3["finished_at"] is not None and j3["locked_by"] is None


def test_unexpected_exception_is_stored_without_secrets_and_permanent_errors_dead_letter_at_once():
    jid = enqueue("test.crash", "kirana")
    run_specific(jid)
    e = job(jid)["last_error"]
    assert e.startswith("RuntimeError") and "abc" not in e and "\n" not in e
    pid = enqueue("test.permanent", "kirana", max_attempts=5)
    assert run_specific(pid) == "dead" and job(pid)["attempts"] == 1


def test_stuck_lease_is_recovered_and_dead_lettered_when_attempts_are_used():
    a = enqueue("test.count", "kirana", {"token": "stuck", "n": 1})
    b = enqueue("test.count", "kirana", {"token": "stuck", "n": 2}, max_attempts=1)
    claim_specific(a, "dead-worker")
    claim_specific(b, "dead-worker")
    owner("update sd.jobs set locked_at = now() - interval '30 minutes' where id = any(%s)", [a, b])
    with get_engine().connect() as c:
        assert J.recover_stuck(c, 10) >= 2
    assert job(a)["status"] == "queued" and job(a)["locked_by"] is None
    assert job(b)["status"] == "dead"
    # a fresh lease is not touched
    d = enqueue("test.count", "kirana", {"token": "stuck", "n": 3})
    claim_specific(d, "live-worker")
    with get_engine().connect() as c:
        J.recover_stuck(c, 10)
    assert job(d)["status"] == "running"
    owner("update sd.jobs set status = 'done', locked_at = null, locked_by = null where id = %s", d)


def test_a_lost_lease_rolls_the_work_back_instead_of_committing_twice():
    name = "test-lost-" + uuid.uuid4().hex[:10]
    jid = enqueue("test.write", "kirana", {"name": name})
    j = claim_specific(jid, "w1")
    owner("update sd.jobs set locked_by = 'w2' where id = %s", jid)  # recovered and re-leased by another worker meanwhile
    with get_engine().connect() as c:
        assert J.run_job(c, j, "w1") == "lost"
    assert not owner("select 1 from sd.scheduler_slots where name = %s", name)
    assert job(jid)["status"] == "running" and job(jid)["locked_by"] == "w2"
    owner("update sd.jobs set status = 'done', locked_at = null, locked_by = null where id = %s", jid)


# ───────────── business context ─────────────

def test_handler_runs_pinned_to_its_business():
    token = uuid.uuid4().hex
    for b in ("kirana", "wovenwhale", None):
        run_specific(enqueue("test.ctx", b, {"token": token}))
    assert sorted(RUNS[token], key=str) == sorted([("kirana", "kirana"), ("wovenwhale", "wovenwhale"), (None, "")], key=str)


def test_a_job_for_business_a_cannot_touch_business_b():
    W = login(__import__("secondseat.main", fromlist=["app"]).app, ANANYA)
    pid = W.get("/api/sunday/b/wovenwhale/products").json()["items"][0]["id"]
    r = W.post("/api/sunday/b/wovenwhale/operations", json={"kind": "purchase_order_draft", "idempotency_key": k(),
                                                            "lines": [{"product_id": pid, "qty_milli": 1000}]})
    assert r.status_code == 200, r.text
    aid = r.json()["action"]["id"]
    owner("update sd.actions set status = 'approved' where id = %s", aid)  # as if approved, waiting for execution
    before = owner("select status, version, result from sd.actions where id = %s", aid)
    pos = owner("select count(*) from sd.purchase_orders where business_id = 'wovenwhale'")
    jid = enqueue("action.execute", "kirana", {"action_id": aid})  # business A's job naming business B's action
    assert run_specific(jid) == "dead"
    assert "not found" in job(jid)["last_error"]
    assert owner("select status, version, result from sd.actions where id = %s", aid) == before
    assert owner("select count(*) from sd.purchase_orders where business_id = 'wovenwhale'") == pos
    owner("update sd.actions set status = 'cancelled' where id = %s", aid)


def test_memory_handlers_call_the_engine_and_fail_clearly_without_it(monkeypatch):
    import secondseat.sunday.memory_engine as ME
    seen = []
    monkeypatch.setattr(ME, "extract_from_order", lambda conn, b, oid: seen.append((b, oid)) or 2)
    jid = enqueue("memory.extract_order", "kirana", {"order_id": 123456789})
    assert run_specific(jid) == "done" and seen == [("kirana", 123456789)]
    monkeypatch.setitem(sys.modules, "secondseat.sunday.memory_engine", None)
    import secondseat.sunday as pkg
    monkeypatch.delattr(pkg, "memory_engine", raising=False)
    jid = enqueue("memory.extract_decision", "kirana", {"decision_id": 1})
    assert run_specific(jid) == "queued"
    assert "memory engine not available" in job(jid)["last_error"]
    owner("update sd.jobs set status = 'dead', run_after = now() where id = %s", jid)


def test_enqueue_after_event_queues_extraction_once_and_never_raises():
    with get_engine().connect() as c:
        J.set_business_context(c, "kirana")  # the request path is scoped by core.member() (row-level security, 0029)
        oid = c.execute(text("select max(id) from sd.orders where business_id = 'kirana'")).scalar()
        # a reference no other test (and no earlier run on this persistent database) uses: an earlier run's job for the same
        # ref is dead-lettered at the end, and a dead job does not suppress its key, so a repeated ref was queued again
        ref = oid + 10_000_000 + uuid.uuid4().int % 1_000_000_000
        ids = J.enqueue_after_event(c, "kirana", "order_created", ref)
        c.commit()
        again = J.enqueue_after_event(c, "kirana", "order_created", ref, commit=True)
        assert J.enqueue_after_event(c, "kirana", "no_such_event", ref) == []
    kinds = dict(owner("select kind, count(*) from sd.jobs where business_id = 'kirana' and dedupe_key like %s group by 1",
                       f"kirana:memory.extract_order:{ref}"))
    assert kinds == {"memory.extract_order": 1}
    assert ids[0] == again[0], "the same event does not queue extraction twice"
    assert owner("select count(*) from sd.jobs where dedupe_key = 'kirana:proactive.scan' and status in ('queued', 'running')")[0][0] == 1
    owner("update sd.jobs set status = 'dead', run_after = now() where dedupe_key like %s and status = 'queued'",
          f"kirana:memory.extract_order:{ref}")


# ───────────── scheduler ─────────────

def _reset_slots():
    owner("delete from sd.scheduler_slots where name in ('proactive.scan_all', 'memory.sweep', 'actions.sweep', 'report.daily_all')")


def test_scheduler_claims_each_slot_once_across_restarts():
    _reset_slots()
    now = datetime.now(timezone.utc)
    with get_engine().connect() as c:
        first = J.schedule_due(c, "instance-1", now)
        assert {s.split("@")[0] for s in first} >= {"proactive.scan_all", "memory.sweep", "actions.sweep"}
        assert J.schedule_due(c, "instance-1", now) == []
    with get_engine().connect() as c:  # a restarted process (new worker id) sees the slot already taken
        assert J.schedule_due(c, "instance-1-restarted", now) == []
    for s in first:
        name, slot = s.split("@")
        assert owner("select count(*) from sd.jobs where dedupe_key = %s", f"_global:sched:{name}:{slot}")[0][0] == 1


def test_scheduler_with_concurrent_instances_never_double_schedules():
    _reset_slots()
    now = datetime.now(timezone.utc)
    got, errs = [], []

    def inst(i):
        try:
            with get_engine().connect() as c:
                got.extend(J.schedule_due(c, f"instance-{i}", now))
        except Exception as e:  # pragma: no cover
            errs.append(e)
    ts = [threading.Thread(target=inst, args=(i,)) for i in range(5)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    assert not errs
    assert len(got) == len(set(got)) and len(got) >= 3
    for s in got:
        name, slot = s.split("@")
        assert owner("select count(*) from sd.jobs where dedupe_key = %s", f"_global:sched:{name}:{slot}")[0][0] == 1


def test_daily_report_slot_waits_for_the_configured_ist_hour():
    from secondseat.config import get_settings
    s = get_settings().model_copy(update={"sunday_daily_report_hour_ist": 21})
    early = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)  # 15:30 IST
    late = datetime(2026, 11, 16, 16, 0, tzinfo=timezone.utc)   # 21:30 IST
    assert "report.daily_all" not in {x[0] for x in J._slots(early, s)}
    assert ("report.daily_all", "2026-11-16") in {(x[0], x[1]) for x in J._slots(late, s)}


# ───────────── worker ─────────────

def test_worker_run_once_heartbeats_and_stops_gracefully(monkeypatch):
    from secondseat.sunday import worker as Wk
    token = uuid.uuid4().hex
    enqueue("test.count", "kirana", {"token": token, "n": 1})
    w = Wk.Worker(mode="external", poll_s=0.2, batch=50, schedule=False)
    t = threading.Thread(target=w.loop)
    t.start()
    deadline = time.time() + 20
    while time.time() < deadline and token not in RUNS:
        time.sleep(0.1)
    w.stop()
    t.join(10)
    assert not t.is_alive(), "stop() ends the loop"
    assert RUNS[token] == [1]
    assert owner("select mode from sd.worker_heartbeats where worker_id = %s", w.id) == [("external",)]
    # SIGTERM / SIGINT are wired to the same graceful stop
    handlers = {}
    monkeypatch.setattr(Wk.signal, "signal", lambda sig, fn: handlers.__setitem__(sig, fn))
    monkeypatch.setattr(Wk.Worker, "loop", lambda self: handlers[Wk.signal.SIGTERM](Wk.signal.SIGTERM, None) or setattr(self, "_stopped", self.stop_event.is_set()))
    assert Wk.main() == 0
    assert Wk.signal.SIGTERM in handlers and Wk.signal.SIGINT in handlers


def test_inline_worker_respects_mode(monkeypatch):
    from secondseat.config import get_settings
    from secondseat.sunday import worker as Wk
    monkeypatch.setattr(get_settings(), "sunday_worker_mode", "off")
    stop = Wk.start_inline()
    assert not any(t.name == "sunday-worker" for t in threading.enumerate())
    stop()
    monkeypatch.setattr(get_settings(), "sunday_worker_mode", "inline")
    monkeypatch.setattr(get_settings(), "sunday_worker_poll_s", 0.2)
    stop = Wk.start_inline()
    assert any(t.name == "sunday-worker" for t in threading.enumerate())
    stop()
    time.sleep(0.1)
    assert not any(t.name == "sunday-worker" and t.is_alive() for t in threading.enumerate())


# ───────────── HTTP: health and cron trigger ─────────────

def test_worker_health_needs_no_auth_and_exposes_no_business_data(app):
    from fastapi.testclient import TestClient
    r = TestClient(app).get("/api/sunday/health/worker")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"mode", "queue", "last_heartbeat_age_s", "workers_alive"}
    assert set(body["queue"]) == {"queued", "due", "running", "dead"}
    for leak in ("kirana", "wovenwhale", "Potatoes", "error"):
        assert leak not in r.text


def test_cron_endpoint_is_disabled_without_a_token_and_checks_it_in_constant_time(app, monkeypatch):
    from fastapi.testclient import TestClient
    import hmac
    from secondseat.config import Settings, get_settings
    c = TestClient(app)
    monkeypatch.setattr(get_settings(), "sunday_cron_token", None)
    assert c.post("/api/sunday/internal/scheduled", headers={"X-Sunday-Cron-Token": "x" * 30}).status_code == 404
    token = "cron-" + uuid.uuid4().hex
    monkeypatch.setattr(get_settings(), "sunday_cron_token", token)
    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(hmac, "compare_digest", lambda a, b: calls.append(1) or real(a, b))
    assert c.post("/api/sunday/internal/scheduled").status_code == 401
    r = c.post("/api/sunday/internal/scheduled", headers={"X-Sunday-Cron-Token": token[:-1] + "Z"})
    assert r.status_code == 401 and token not in r.text
    assert len(calls) == 2, "every check uses hmac.compare_digest"
    _reset_slots()
    r = c.post("/api/sunday/internal/scheduled", headers={"X-Sunday-Cron-Token": token})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"scheduled", "done", "retry", "dead", "recovered"}
    assert {s.split("@")[0] for s in body["scheduled"]} >= {"proactive.scan_all", "actions.sweep"}
    assert "kirana" not in r.text
    # a member's session cookie is not a scheduler token
    K = login(app, RAVI)
    assert K.post("/api/sunday/internal/scheduled").status_code == 401
    with pytest.raises(Exception):
        Settings(SUNDAY_CRON_TOKEN="too-short")


def test_memory_job_runs_the_real_engine_with_the_slug_and_commits(app):
    """Against the real secondseat.sunday.memory_engine (it never commits): the job transaction commits its writes."""
    K = login(app, RAVI)
    p = K.get("/api/sunday/b/kirana/products").json()["items"][0]["id"]
    o = K.post("/api/sunday/b/kirana/orders", json={"items": [{"product_id": p, "qty_milli": 1000}], "idempotency_key": k(),
                                                    "customer_name": "Meena (jobs test)"})
    assert o.status_code == 200, o.text
    oid = o.json()["id"]
    jid = enqueue("memory.extract_order", "kirana", {"order_id": oid}, dedupe_key=f"memory.extract_order:{oid}", once=True)
    assert run_specific(jid) == "done", job(jid)["last_error"]
    mem = owner("""select business_id, kind from sd.memories where source_type = 'order' and source_id = %s""", str(oid))
    assert mem and {m[0] for m in mem} == {"kirana"} and "transaction" in {m[1] for m in mem}
    # the same order for the other business's job finds nothing (scoped by the slug) and writes nothing
    before = owner("select count(*) from sd.memories where business_id = 'wovenwhale'")[0][0]
    jid2 = enqueue("memory.extract_order", "wovenwhale", {"order_id": oid})
    assert run_specific(jid2) == "done"
    assert owner("select count(*) from sd.memories where business_id = 'wovenwhale'")[0][0] == before
