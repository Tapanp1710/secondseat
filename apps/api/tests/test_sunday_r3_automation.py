"""Round 3, workstream G: automation and daily reports under injected failures at EVERY lifecycle stage.

Faults come from `secondseat.sunday.faults` (armed in-process with `F.arm`, or for a whole worker process through
SUNDAY_FAULT_INJECT). Stages: enqueue, claim, handler_start, mid_write, commit, after_commit, mark_done, notification.
Modes: raise (a code defect whose message carries a fake credential), transient (a dropped database connection), exit
(the worker process dies on the spot). Real worker processes (`python -m secondseat.sunday.worker --once`) are killed at
`after_commit`, `mid_write` and `mark_done`, and a clean process then recovers the work.

Every test proves the same thing: a successful retry never duplicates reports, notifications, purchase orders or actions,
nothing leaks a secret into the database or the logs, and stale proposals cannot be approved without revalidation."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg
import pytest

from test_sunday_api import OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.db import get_engine  # noqa: E402
from secondseat.sunday import actions as _A  # noqa: E402
from secondseat.sunday import faults as F  # noqa: E402
from secondseat.sunday import jobs as J  # noqa: E402
from secondseat.sunday import proactive as _P  # noqa: E402
from conftest import scoped  # noqa: E402

A = scoped(_A)
P = scoped(_P)
KB = "/api/sunday/b/kirana"
API_DIR = Path(__file__).resolve().parents[1]
SECRETS = ("hunter2-fault", "sk-fault-0123456789abcdef", "user:pw@internal")


def owner(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


@pytest.fixture(autouse=True)
def _no_faults_left():
    F.disarm()
    yield
    F.disarm()


@pytest.fixture()
def only():
    """Park every queued job far in the future; a test un-parks its own with `due(ids)`. Restored afterwards."""
    owner("update sd.jobs set run_after = now() + interval '20 years' where status = 'queued' and run_after < now() + interval '15 years'")

    def due(ids):
        owner("update sd.jobs set run_after = now() where id = any(%s) and status = 'queued'", [i for i in ids if i])
    yield due
    owner("update sd.jobs set run_after = now() where status = 'queued' and run_after > now() + interval '15 years'")


@pytest.fixture(scope="module")
def K(app):
    return login(app, RAVI)


@pytest.fixture()
def fresh_alerts():
    owner("update sd.notifications set created_at = created_at - interval '400 days' where kind in ('low_stock', 'price_anomaly')")
    owner("update sd.actions set status = 'cancelled', updated_at = now() - interval '400 days' where status in ('proposed', 'approved') "
          "and detector in ('low_stock', 'price_anomaly')")
    owner("update sd.actions set updated_at = now() - interval '400 days' where detector in ('low_stock', 'price_anomaly')")
    owner("delete from sd.alert_settings")
    yield
    owner("delete from sd.alert_settings")


def product(name):
    return owner("select id, stock_milli, price_paise from sd.products where business_id = 'kirana' and name = %s", name)[0]


def request(c, **body):
    r = c.post(f"{KB}/operations", json={"idempotency_key": k(), **body})
    assert r.status_code == 200, r.text
    return r.json()["action"]


def approve(c, a, key=None):
    return c.post(f"{KB}/operations/{a['id']}/approve", json={"expected_version": a["version"], "idempotency_key": key or k(),
                                                              "expected_payload_hash": a["payload_hash"]})


def job(jid):
    r = owner("select status, attempts, last_error, locked_by from sd.jobs where id = %s", jid)[0]
    return dict(zip(("status", "attempts", "last_error", "locked_by"), r))


def run_batch(wid="r3-w", n=10):
    with get_engine().connect() as c:
        return J.run_batch(c, wid, n, 10)


def action(aid):
    r = owner("select status, verified, error from sd.actions where id = %s", aid)[0]
    return dict(zip(("status", "verified", "error"), r))


def counts(aid):
    return {"purchase_orders": owner("select count(*) from sd.purchase_orders where action_id = %s", aid)[0][0],
            "po_lines": owner("select count(*) from sd.purchase_order_lines l join sd.purchase_orders o on o.id = l.purchase_order_id "
                              "where o.action_id = %s", aid)[0][0],
            "notifications": owner("select count(*) from sd.notifications where action_id = %s", aid)[0][0],
            "reports": owner("select count(*) from sd.reports where action_id = %s", aid)[0][0],
            "executed_events": owner("select count(*) from sd.action_events where action_id = %s and event = 'executed'", aid)[0][0]}


def no_secret(*texts):
    blob = json.dumps(texts, default=str)
    for s in SECRETS:
        assert s not in blob, f"secret {s!r} leaked: {blob[:500]}"


def approved_and_queued(K, kind="purchase_order_draft", **body):
    """An owner request approved through the real route whose inline execution is interrupted by a dropped connection: the
    approval stands, nothing executed, and the execution is handed to the worker as an `action.execute` job."""
    if kind == "purchase_order_draft" and "lines" not in body:
        body["lines"] = [{"product_id": product("Ginger")[0], "qty_milli": 3000}]
    a = request(K, kind=kind, **body)
    F.arm("commit", "transient")  # the inline run() inside POST /approve
    r = approve(K, a)
    F.disarm()
    assert r.status_code == 200, r.text
    assert r.json()["action"]["status"] == "executing", r.json()["action"]
    jid = owner("select id from sd.jobs where dedupe_key = %s and status = 'queued'", f"kirana:action.execute:{a['id']}")[0][0]
    c = counts(a["id"])
    assert c["purchase_orders"] == 0 and c["notifications"] == 0 and c["executed_events"] == 0
    return a, jid


# ───────────── the fault switch itself ─────────────

def test_fault_spec_parsing_kind_filter_and_production_is_inert(monkeypatch):
    assert [f["stage"] for f in F._parse("claim:raise,mid_write:exit:2:action.execute,bogus:raise,commit:nope")] == ["claim", "mid_write"]
    assert F._parse("mid_write:exit:2:action.execute")[0] == {"stage": "mid_write", "mode": "exit", "left": 2, "kind": "action.execute"}
    F.arm("enqueue", "raise", kind="report.daily")
    F.fault("enqueue", "proactive.scan")  # another kind: not fired
    with pytest.raises(F.InjectedFault):
        F.fault("enqueue", "report.daily")
    F.fault("enqueue", "report.daily")  # fired once only
    F.disarm()
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SUNDAY_FAULT_INJECT", "claim:raise:5")
    F.fault("claim")  # production ignores the environment switch
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SUNDAY_FAULT_INJECT", "claim:raise:1")
    with pytest.raises(F.InjectedFault):
        F.fault("claim")


# ───────────── every stage, in-process: a purchase-order execution job ─────────────

# (stage, mode) -> the action's final status after the retry. A `raise` inside the executor's own transaction is a code
# defect: the effect is rolled back and the action is recorded `failed` (verified=false) — terminal, never half-applied. A
# transient fault there, and any fault outside it, is retried and executes exactly once.
STAGE_MATRIX = [
    ("claim", "raise", "executed"), ("claim", "transient", "executed"),
    ("handler_start", "raise", "executed"), ("handler_start", "transient", "executed"),
    ("mid_write", "raise", "failed"), ("mid_write", "transient", "executed"),
    ("commit", "raise", "failed"), ("commit", "transient", "executed"),
    ("after_commit", "raise", "executed"), ("after_commit", "transient", "executed"),
    ("mark_done", "raise", "executed"), ("mark_done", "transient", "executed"),
]


@pytest.mark.parametrize("stage,mode,final", STAGE_MATRIX, ids=[f"{s}-{m}" for s, m, _ in STAGE_MATRIX])
def test_po_execution_job_fault_at_every_stage_never_duplicates(K, only, stage, mode, final):
    a, jid = approved_and_queued(K)
    only([jid])
    F.arm(stage, mode, kind=None if stage == "claim" else "action.execute")
    try:
        run_batch()
    except Exception as e:  # a claim fault escapes run_batch, as it would escape one worker iteration
        assert stage == "claim", e
    F.disarm()
    first = job(jid)
    no_secret(first, action(a["id"]), owner("select detail from sd.action_events where action_id = %s", a["id"]))
    if stage in ("claim",):
        assert first["status"] == "queued" and first["attempts"] == 0  # the claim rolled back: nothing leased
    elif (stage, mode) in (("mid_write", "raise"), ("commit", "raise")):
        assert first["status"] == "done"  # the job finished; the action recorded the defect
    else:
        assert first["status"] == "queued" and first["last_error"], first  # retried with backoff
    # retries until settled (as the worker would)
    for _ in range(3):
        owner("update sd.jobs set run_after = now() where id = %s and status = 'queued'", jid)
        run_batch()
    assert job(jid)["status"] == "done"
    st = action(a["id"])
    c = counts(a["id"])
    assert st["status"] == final, (st, c)
    if final == "executed":
        assert st["verified"] is True and c["purchase_orders"] == 1 and c["po_lines"] == 1 and c["executed_events"] == 1
    else:
        assert st["verified"] is False and c["purchase_orders"] == 0 and c["executed_events"] == 0
        assert st["error"] == "InjectedFault: execution error"  # sanitised: no message text, no secret
    # one more execution attempt after the fact changes nothing
    with get_engine().connect() as cx:
        A.run(cx, "kirana", a["id"])
    assert counts(a["id"]) == c
    assert not owner("select 1 from sd.inventory_movements where ref = %s", f"action:{a['id']}"), "a PO draft never moves stock"


def test_transient_failure_on_every_attempt_is_bounded_and_terminal(K, only):
    a, jid = approved_and_queued(K)
    owner("update sd.jobs set max_attempts = 3 where id = %s", jid)
    only([jid])
    F.arm("commit", "transient", times=99, kind="action.execute")
    for _ in range(5):
        owner("update sd.jobs set run_after = now() where id = %s and status = 'queued'", jid)
        run_batch()
    F.disarm()
    j = job(jid)
    assert j["status"] == "dead" and j["attempts"] == 3, j
    st = action(a["id"])
    assert st["status"] == "failed" and st["verified"] is False and "gave up after 3 attempts" in st["error"]
    assert counts(a["id"])["purchase_orders"] == 0
    no_secret(j, st)
    # the actions sweep never requeues a failed action (no unbounded retries through the back door)
    with get_engine().connect() as cx:
        J.set_business_context(cx, None)
        J._actions_sweep(cx, None, {})
        cx.commit()
    assert not owner("select 1 from sd.jobs where dedupe_key = %s and status = 'queued'", f"kirana:action.execute:{a['id']}")


# ───────────── notification creation ─────────────

def test_reminder_notification_fault_is_retried_and_notifies_once(K, only):
    a, jid = approved_and_queued(K, kind="reminder", text=f"r3 notification fault {k()[:6]}")
    only([jid])
    F.arm("notification", "transient", kind="action.execute")
    run_batch()
    assert job(jid)["status"] == "queued" and counts(a["id"])["notifications"] == 0
    owner("update sd.jobs set run_after = now() where id = %s", jid)
    run_batch()
    run_batch()
    assert action(a["id"])["status"] == "executed" and counts(a["id"])["notifications"] == 1


def test_scan_notification_fault_rolls_back_the_whole_scan_and_the_retry_writes_once(only, fresh_alerts):
    pid, s0, _ = product("Paneer")
    try:
        owner("update sd.products set stock_milli = 0 where id = %s", pid)
        n0 = owner("select count(*) from sd.notifications where business_id = 'kirana' and dedupe_key = %s", f"low_stock:{pid}")[0][0]
        with get_engine().connect() as c:
            jid = J.enqueue(c, "proactive.scan", "kirana", {"trigger": "r3"}, dedupe_key=f"r3-scan-{k()[:8]}")
            c.commit()
        only([jid])
        F.arm("notification", "raise", kind="proactive.scan")
        run_batch()
        F.disarm()
        j = job(jid)
        assert j["status"] == "queued" and "InjectedFault" in j["last_error"]
        no_secret(j)
        # nothing of the failed scan survived: no notification, no proposal
        assert owner("select count(*) from sd.notifications where business_id = 'kirana' and dedupe_key = %s", f"low_stock:{pid}")[0][0] == n0
        assert not owner("select 1 from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")
        for _ in range(2):
            owner("update sd.jobs set run_after = now() where id = %s and status = 'queued'", jid)
            run_batch()
        assert job(jid)["status"] == "done"
        assert owner("select count(*) from sd.notifications where business_id = 'kirana' and dedupe_key = %s", f"low_stock:{pid}")[0][0] == n0 + 1
        assert owner("select count(*) from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")[0][0] == 1
    finally:
        owner("update sd.products set stock_milli = %s where id = %s", s0, pid)
        owner("update sd.actions set status = 'cancelled' where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")


# ───────────── enqueue ─────────────

def test_enqueue_fault_never_breaks_the_event_and_the_sweep_queues_the_work_once(only):
    oid = owner("select id from sd.orders where business_id = 'kirana' and status = 'completed' order by id desc limit 1")[0][0]
    key = f"r3-{k()[:8]}"
    F.arm("enqueue", "raise", kind="memory.extract_order")
    with get_engine().connect() as c:
        J.set_business_context(c, "kirana")
        c.execute(J.text("select 1"))
        out = J.enqueue_after_event(c, "kirana", "order_created", f"{oid}{key}")  # never raises (its savepoint rolls back)
        still = c.execute(J.text("select 1")).scalar()  # the event's own transaction is intact
        c.commit()
    F.disarm()
    assert not owner("select 1 from sd.jobs where dedupe_key = %s", f"kirana:memory.extract_order:{oid}{key}")
    assert out == [] and still == 1
    # the same work queued again (what memory.sweep does) is queued exactly once, however often it is attempted
    with get_engine().connect() as c:
        ids = {J.enqueue(c, "memory.extract_order", "kirana", {"order_id": oid}, dedupe_key=f"memory.extract_order:{oid}{key}", once=True)
               for _ in range(3)}
        c.commit()
    assert len(ids) == 1
    assert owner("select count(*) from sd.jobs where dedupe_key = %s", f"kirana:memory.extract_order:{oid}{key}")[0][0] == 1
    owner("update sd.jobs set status = 'dead' where dedupe_key = %s", f"kirana:memory.extract_order:{oid}{key}")


def test_enqueue_fault_while_scheduling_leaves_the_slot_unclaimed_for_the_next_tick():
    from types import SimpleNamespace
    s = SimpleNamespace(sunday_scan_interval_min=15, sunday_memory_sweep_min=60, sunday_daily_report_hour_ist=7)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    owner("delete from sd.scheduler_slots where name in ('proactive.scan_all', 'memory.sweep', 'actions.sweep', 'report.daily_all')")
    before = dict(owner("select name, slot from sd.scheduler_slots"))
    F.arm("enqueue", "raise", kind="proactive.scan_all")
    with get_engine().connect() as c:
        J.set_business_context(c, None)
        try:
            claimed = J.schedule_due(c, "r3-sched", now=now, settings=s)
        except F.InjectedFault:
            c.rollback()
            claimed = None
    F.disarm()
    slot = datetime.fromtimestamp(int(now.timestamp() // 60) // 15 * 15 * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M")
    after = dict(owner("select name, slot from sd.scheduler_slots"))
    assert claimed is None and after.get("proactive.scan_all") == before.get("proactive.scan_all"), "slot not claimed without its job"
    with get_engine().connect() as c:
        J.set_business_context(c, None)
        again = J.schedule_due(c, "r3-sched", now=now, settings=s)
    assert f"proactive.scan_all@{slot}" in again
    assert owner("select count(*) from sd.jobs where dedupe_key = %s", f"_global:sched:proactive.scan_all:{slot}")[0][0] == 1


# ───────────── real worker processes ─────────────

def worker_proc(fault_spec=None, timeout=120):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "SUNDAY_WORKER_MODE": "external", "APP_ENV": "test"}
    env.pop("SUNDAY_FAULT_INJECT", None)
    if fault_spec:
        env["SUNDAY_FAULT_INJECT"] = fault_spec
    p = subprocess.run([sys.executable, "-m", "secondseat.sunday.worker", "--once", "--no-schedule", "--batch", "1"], cwd=str(API_DIR),
                       env=env, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout + p.stderr


def expire_lease(jid):
    owner("update sd.jobs set locked_at = now() - interval '2 hours' where id = %s and status = 'running'", jid)


@pytest.fixture()
def day(request):
    n = int(hashlib.sha256(request.node.name.encode()).hexdigest(), 16) % 3000
    d = (date(2012, 1, 1) + timedelta(days=n)).isoformat()
    owner("update sd.actions set status = 'cancelled', updated_at = now() where source = 'schedule' and kind = 'daily_report' "
          "and payload->>'date' = %s and status <> 'cancelled'", d)
    owner("update sd.jobs set status = 'dead', locked_by = null, locked_at = null where kind = 'report.daily' and payload->>'date' = %s "
          "and status <> 'dead'", d)
    return d


def test_worker_process_killed_after_commit_before_ack_recovers_with_one_report(only, day):
    with get_engine().connect() as c:
        jid = J.enqueue(c, "report.daily", "kirana", {"date": day}, dedupe_key=f"report.daily:{day}", once=True)
        c.commit()
    only([jid])
    code, log = worker_proc("after_commit:exit:1:report.daily")
    assert code == F.FAULT_EXIT_CODE, log[-2000:]
    j = job(jid)
    assert j["status"] == "running" and j["locked_by"], "the process died before marking the job done"
    acts = owner("""select id, status from sd.actions where business_id = 'kirana' and source = 'schedule' and kind = 'daily_report'
                    and payload->>'date' = %s and status <> 'cancelled'""", day)
    assert len(acts) == 1 and acts[0][1] == "executed", acts
    aid = acts[0][0]
    assert counts(aid)["reports"] == 1
    # a clean worker process recovers the expired lease and finishes the job: no second report, no second action
    expire_lease(jid)
    code, log = worker_proc()
    assert code == 0, log[-2000:]
    assert job(jid)["status"] == "done"
    assert owner("""select count(*) from sd.actions where business_id = 'kirana' and source = 'schedule' and kind = 'daily_report'
                    and payload->>'date' = %s and status <> 'cancelled'""", day)[0][0] == 1
    c = counts(aid)
    assert c["reports"] == 1 and c["executed_events"] == 1
    assert owner("select report_date::text from sd.reports where action_id = %s", aid) == [(day,)], "the ORIGINAL IST day"


def test_worker_process_killed_mid_write_recovers_with_one_purchase_order(K, only):
    a, jid = approved_and_queued(K)
    only([jid])
    code, log = worker_proc("mid_write:exit:1:action.execute")
    assert code == F.FAULT_EXIT_CODE, log[-2000:]
    assert counts(a["id"])["purchase_orders"] == 0, "the half-written PO died with the process's transaction"
    assert action(a["id"])["status"] == "executing" and job(jid)["status"] == "running"
    expire_lease(jid)
    code, log = worker_proc()
    assert code == 0, log[-2000:]
    assert job(jid)["status"] == "done"
    c = counts(a["id"])
    assert action(a["id"])["status"] == "executed" and c["purchase_orders"] == 1 and c["po_lines"] == 1 and c["executed_events"] == 1


def test_worker_process_killed_at_mark_done_reruns_the_job_without_duplicates(K, only):
    a, jid = approved_and_queued(K, kind="reminder", text=f"r3 mark-done kill {k()[:6]}")
    only([jid])
    code, log = worker_proc("mark_done:exit:1:action.execute")
    assert code == F.FAULT_EXIT_CODE, log[-2000:]
    assert action(a["id"])["status"] == "executed" and counts(a["id"])["notifications"] == 1
    assert job(jid)["status"] == "running"
    expire_lease(jid)
    assert worker_proc()[0] == 0
    assert job(jid)["status"] == "done" and counts(a["id"])["notifications"] == 1 and counts(a["id"])["executed_events"] == 1


def test_worker_process_failure_logs_and_stores_no_secret(only):
    """A failed worker iteration and a failed job, in a real worker process: neither the log nor the job row carries the
    credential in the exception text (the iteration log now writes jobs.sanitise() + stack frames itself instead of relying
    on the process-wide log redaction alone)."""
    with get_engine().connect() as c:
        jid = J.enqueue(c, "proactive.scan", "kirana", {"trigger": "r3"}, dedupe_key=f"r3-leak-{k()[:8]}")
        c.commit()
    only([jid])
    code, log = worker_proc("claim:raise")
    assert code == 0 and "iteration failed" in log, log[-2000:]
    no_secret(log)
    assert job(jid)["status"] == "queued" and job(jid)["attempts"] == 0, "the claim rolled back"
    code, log = worker_proc("handler_start:raise:1:proactive.scan")
    assert code == 0
    no_secret(log, job(jid))
    assert "InjectedFault" in job(jid)["last_error"]
    owner("update sd.jobs set status = 'dead' where id = %s", jid)


def test_daily_report_transient_on_every_attempt_is_dead_lettered_and_recorded(only, day):
    with get_engine().connect() as c:
        jid = J.enqueue(c, "report.daily", "kirana", {"date": day}, dedupe_key=f"report.daily:{day}", once=True, max_attempts=2)
        c.commit()
    only([jid])
    F.arm("commit", "transient", times=99, kind="report.daily")
    for _ in range(3):
        owner("update sd.jobs set run_after = now() where id = %s and status = 'queued'", jid)
        run_batch()
    F.disarm()
    j = job(jid)
    assert j["status"] == "dead" and j["attempts"] == 2
    acts = owner("""select id, status, error from sd.actions where business_id = 'kirana' and source = 'schedule' and kind = 'daily_report'
                    and payload->>'date' = %s and status <> 'cancelled'""", day)
    assert len(acts) == 1 and acts[0][1] == "failed" and counts(acts[0][0])["reports"] == 0
    no_secret(j, acts)
    # a later trigger for the same day (the backfill) retries in place and makes exactly one report
    with get_engine().connect() as c:
        jid2 = J.enqueue(c, "report.daily", "kirana", {"date": day}, dedupe_key=f"report.daily:{day}", once=True)
        c.commit()
    only([jid2])
    run_batch()
    assert owner("select status from sd.actions where id = %s", acts[0][0])[0][0] == "executed"
    assert counts(acts[0][0])["reports"] == 1
    assert owner("""select count(*) from sd.reports where business_id = 'kirana' and report_date = %s""", day)[0][0] >= 1


# ───────────── stale proposals are revalidated at approval ─────────────

def _scan():
    with get_engine().connect() as c:
        P.scan(c, "kirana")
        c.commit()


def _expired_with_reason(aid):
    ev = owner("select event, detail from sd.action_events where action_id = %s order by id", aid)
    assert ev[-1][0] == "expired" and ev[-1][1].get("stale") is True and ev[-1][1].get("reason"), ev
    assert action(aid)["status"] == "expired"


def test_low_stock_po_restocked_before_any_scan_is_stale_at_approval(K, fresh_alerts):
    """Regression: the low-stock proposal was only expired by the NEXT scan; approving it in between executed a PO on stale
    data. Approval now re-runs the detector's condition."""
    pid, s0, _ = product("Paneer")
    try:
        owner("update sd.products set stock_milli = 0 where id = %s", pid)
        _scan()
        aid = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")[0][0]
        a = K.get(f"{KB}/operations/{aid}").json()
        owner("update sd.products set stock_milli = 500000 where id = %s", pid)  # restocked; no scan has run since
        r = approve(K, a)
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale", r.text
        _expired_with_reason(aid)
        assert counts(aid)["purchase_orders"] == 0
        assert approve(K, a).status_code == 409  # and it stays closed
    finally:
        owner("update sd.products set stock_milli = %s where id = %s", s0, pid)


def test_low_stock_po_whose_price_changed_is_stale_and_an_unchanged_one_executes(K, fresh_alerts):
    pid, s0, price0 = product("Paneer")
    try:
        owner("update sd.products set stock_milli = 0 where id = %s", pid)
        _scan()
        aid = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")[0][0]
        a = K.get(f"{KB}/operations/{aid}").json()
        owner("update sd.products set price_paise = price_paise + 500 where id = %s", pid)
        r = approve(K, a)
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
        _expired_with_reason(aid)
        owner("update sd.products set price_paise = %s where id = %s", price0, pid)
        # a fresh proposal on unchanged data is approved and executed exactly once
        owner("update sd.actions set updated_at = now() - interval '400 days' where id = %s", aid)
        _scan()
        b = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"low_stock:{pid}")[0][0]
        bb = K.get(f"{KB}/operations/{b}").json()
        r = approve(K, bb)
        assert r.status_code == 200 and r.json()["action"]["status"] == "executed", r.text
        assert counts(b)["purchase_orders"] == 1
    finally:
        owner("update sd.products set stock_milli = %s, price_paise = %s where id = %s", s0, price0, pid)


def test_user_po_request_whose_list_price_changed_is_stale(K):
    pid, _s, price0 = product("Ginger")
    a = request(K, kind="purchase_order_draft", lines=[{"product_id": pid, "qty_milli": 2000}])
    try:
        owner("update sd.products set price_paise = price_paise + 100 where id = %s", pid)
        r = approve(K, a)
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
        _expired_with_reason(a["id"])
        assert counts(a["id"])["purchase_orders"] == 0
    finally:
        owner("update sd.products set price_paise = %s where id = %s", price0, pid)


def test_price_flag_whose_decision_price_was_corrected_is_stale(K, fresh_alerts):
    p = product("Basmati rice")[0]
    cid = owner("""insert into sd.conversations(business_id, kind, consent, started_by) values ('kirana', 'counter', true,
                   (select id from ss.app_users where email = %s)) returning id""", RAVI)[0][0]
    did = owner("""insert into sd.decisions(business_id, conversation_id, kind, product_id, qty_milli, unit_price_paise, total_paise, confidence,
                   question) values ('kirana', %s, 'record_sale', %s, 1000, 6000, 6000, 0.9, 'q?') returning id""", cid, p)[0][0]
    try:
        _scan()
        aid = owner("select id from sd.actions where dedupe_key = %s and status = 'proposed'", f"price:decision:{did}")[0][0]
        a = K.get(f"{KB}/operations/{aid}").json()
        owner("update sd.decisions set unit_price_paise = 7000, total_paise = 7000 where id = %s", did)  # corrected, still anomalous
        r = approve(K, a)
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
        _expired_with_reason(aid)
        assert counts(aid)["notifications"] == 0
    finally:
        owner("update sd.decisions set status = 'rejected' where id = %s", did)


def test_expired_proposal_is_409_expired_and_never_executes(K):
    a = request(K, kind="daily_report")
    owner("update sd.actions set expires_at = now() - interval '1 minute' where id = %s", a["id"])
    r = approve(K, a)
    assert r.status_code == 409 and r.json()["error"]["code"] == "expired"
    assert action(a["id"])["status"] == "expired" and counts(a["id"])["reports"] == 0
