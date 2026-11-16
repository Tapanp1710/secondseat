"""Postgres-backed job queue for Sunday (no Redis): docs/sunday/OPERATIONS_ENGINE.md.

* `enqueue` inserts a row in sd.jobs inside the caller's transaction (no commit). A dedupe key is unique while the job is
  queued or running; keys are always prefixed with the business id, so business A's key can never block business B.
* `claim` takes due jobs with `FOR UPDATE SKIP LOCKED` (many workers never take the same job) and leases them
  (locked_by / locked_at). A lease older than the lock timeout is recovered by `recover_stuck` (back to queued, or dead
  when its attempts are used up).
* `run_job` runs the handler and marks the job done in the SAME transaction, guarded by the lease: if the lease was lost
  (another worker recovered it) the handler's work is rolled back instead of being committed twice.
* Failures retry with exponential backoff; after `max_attempts` the job is dead-lettered. Errors are stored sanitised.
* Handlers receive (conn, business_id, payload). The per-business context is set explicitly for the transaction
  (`sunday.business_id`) and handlers scope every query by the business_id they are given; a payload id that does not
  belong to that business is simply not found.
* `schedule_due` claims periodic slots (sd.scheduler_slots, conditional upsert) and enqueues the periodic jobs; a slot is
  claimed once, whatever the number of instances or restarts.
"""
from __future__ import annotations

import json
import logging
import random
import re
import socket
import os
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar

log = logging.getLogger("secondseat.sunday.jobs")

IST = timezone(timedelta(hours=5, minutes=30))
BACKOFF_BASE_S = 30
BACKOFF_CAP_S = 3600
Handler = Callable[[Connection, "str | None", dict], "dict | None"]
HANDLERS: dict[str, Handler] = {}


class JobError(Exception):
    """A handler failure with a message that is safe to store."""


class PermanentJobError(JobError):
    """A failure that retrying cannot fix: the job is dead-lettered at once."""


def handler(kind: str):
    if not re.fullmatch(r"[a-z][a-z0-9_.]{2,63}", kind):
        raise ValueError(f"bad job kind {kind!r}")

    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn
    return deco


def worker_id(prefix: str = "w") -> str:
    return f"{prefix}:{socket.gethostname()[:40]}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


def _key(business_id: str | None, dedupe_key: str | None) -> str | None:
    if dedupe_key is None:
        return None
    return f"{business_id or '_global'}:{dedupe_key}"[:300]


# ───────────── enqueue ─────────────

def enqueue(conn: Connection, kind: str, business_id: str | None, payload: dict | None = None, *, dedupe_key: str | None = None,
            delay_s: float = 0, max_attempts: int = 5, once: bool = False) -> int | None:
    """Queue a job (no commit). With a dedupe key, an existing queued/running job with the same key is returned instead of a new
    one; with `once=True` any earlier job with that key (even finished) also suppresses it. Returns the job id."""
    if kind not in HANDLERS:
        raise ValueError(f"no handler for job kind {kind!r}")
    k = _key(business_id, dedupe_key)
    if k is not None:
        cond = "true" if once else "status in ('queued', 'running')"
        prior = scalar(conn, f"select id from sd.jobs where dedupe_key = :k and {cond} order by id desc limit 1", k=k)
        if prior:
            return prior
    jid = conn.execute(text("""insert into sd.jobs(business_id, kind, payload, dedupe_key, run_after, max_attempts)
                               values (:b, :k, cast(:p as jsonb), :d, now() + make_interval(secs => :s), :m)
                               on conflict (dedupe_key) where dedupe_key is not null and status in ('queued', 'running') do nothing
                               returning id"""),
                       {"b": business_id, "k": kind, "p": json.dumps(payload or {}, default=str), "d": k, "s": float(max(0, delay_s)),
                        "m": max_attempts}).scalar()
    if jid is None:  # a concurrent enqueue with the same key won
        jid = scalar(conn, "select id from sd.jobs where dedupe_key = :k and status in ('queued', 'running')", k=k)
    return jid


def enqueue_after_event(conn: Connection, business_id: str, event: str, ref_id, *, commit: bool = False) -> list[int]:
    """Hook for the request paths. Call it in the same transaction as the event (before commit), or pass commit=True after.
    Never raises: a queue problem must not break a sale or a confirmation (it is logged; the periodic sweeps catch up).

    events: decision_created, decision_confirmed, conversation_ended, meeting_analysed, order_created."""
    plan = {
        "decision_confirmed": [("memory.extract_decision", {"decision_id": ref_id})],
        "decision_created": [],
        "conversation_ended": [("memory.extract_conversation", {"conversation_id": str(ref_id)})],
        "meeting_analysed": [("memory.extract_meeting", {"conversation_id": str(ref_id)})],
        "order_created": [("memory.extract_order", {"order_id": ref_id})],
    }
    if event not in plan:
        log.warning('"unknown sunday event %s"', event)
        return []
    out: list[int] = []
    try:
        with conn.begin_nested():
            for kind, payload in plan[event]:
                out.append(enqueue(conn, kind, business_id, payload, dedupe_key=f"{kind}:{ref_id}", once=True))
            # a short debounce: many events in a burst produce one proactive scan
            out.append(enqueue(conn, "proactive.scan", business_id, {"trigger": event, "ref": str(ref_id)},
                               dedupe_key="proactive.scan", delay_s=5))
        if commit:
            conn.commit()
    except Exception:
        log.exception('"enqueue_after_event failed event=%s"', event)
    return [j for j in out if j]


# ───────────── claim / run ─────────────

def recover_stuck(conn: Connection, lock_timeout_min: int) -> int:
    """Leases older than the timeout belong to a dead worker: requeue (or dead-letter). Commits."""
    n = conn.execute(text("""update sd.jobs set status = case when attempts >= max_attempts then 'dead' else 'queued' end,
                             locked_by = null, locked_at = null, run_after = now(), updated_at = now(),
                             finished_at = case when attempts >= max_attempts then now() else null end,
                             last_error = 'lease expired: the worker stopped before finishing'
                             where status = 'running' and locked_at < now() - make_interval(mins => :m)"""),
                     {"m": lock_timeout_min}).rowcount
    conn.commit()
    return n


def claim(conn: Connection, wid: str, limit: int = 5) -> list[dict]:
    """Lease up to `limit` due jobs. Commits."""
    got = rows(conn, """with c as (select id from sd.jobs where status = 'queued' and run_after <= now()
                                   order by run_after, id for update skip locked limit :n)
                        update sd.jobs j set status = 'running', attempts = j.attempts + 1, locked_by = :w, locked_at = now(), updated_at = now()
                        from c where j.id = c.id
                        returning j.id, j.business_id, j.kind, j.payload, j.attempts, j.max_attempts""", n=limit, w=wid)
    conn.commit()
    return sorted(got, key=lambda j: j["id"])


_SECRETISH = [(re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.I), "<url>"), (re.compile(r"(password|token|secret|key)\s*[=:]\s*\S+", re.I), r"\1=<redacted>"),
              (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*"), "<jwt>"), (re.compile(r"\s+"), " ")]


def sanitise(e: BaseException) -> str:
    msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
    for rx, rep in _SECRETISH:
        msg = rx.sub(rep, msg)
    return msg.strip()[:300]


def backoff_s(attempts: int) -> float:
    base = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(0, attempts - 1)))
    return base * (0.9 + 0.2 * random.random())


def set_business_context(conn: Connection, business_id: str | None) -> None:
    """Pin the transaction to one business (or to none for a global job). Handlers must still scope every query by it."""
    conn.execute(text("select set_config('sunday.business_id', :b, true)"), {"b": business_id or ""})
    if business_id is not None and not scalar(conn, "select 1 from sd.businesses where id = :b", b=business_id):
        raise PermanentJobError("unknown business")


def run_job(conn: Connection, job: dict, wid: str) -> str:
    """Run one leased job. Returns its new status."""
    fn = HANDLERS.get(job["kind"])
    try:
        if fn is None:
            raise PermanentJobError(f"no handler registered for {job['kind']}")
        set_business_context(conn, job["business_id"])
        result = fn(conn, job["business_id"], dict(job["payload"] or {}))
        n = conn.execute(text("""update sd.jobs set status = 'done', locked_by = null, locked_at = null, finished_at = now(), updated_at = now(),
                                 last_error = null where id = :i and status = 'running' and locked_by = :w"""), {"i": job["id"], "w": wid}).rowcount
        if n != 1:  # the lease was recovered by someone else: do not commit this run's work twice
            conn.rollback()
            log.warning('"job %s lost its lease; work rolled back"', job["id"])
            return "lost"
        conn.commit()
        if result:
            log.info('{"event":"job.done","id":%d,"kind":"%s"}', job["id"], job["kind"])
        return "done"
    except Exception as e:  # noqa: BLE001 - every failure is recorded on the job
        conn.rollback()
        err = sanitise(e)
        dead = isinstance(e, PermanentJobError) or job["attempts"] >= job["max_attempts"]
        status = "dead" if dead else "queued"
        conn.execute(text("""update sd.jobs set status = :s, locked_by = null, locked_at = null, last_error = :e, updated_at = now(),
                             run_after = case when :s = 'queued' then now() + make_interval(secs => :d) else run_after end,
                             finished_at = case when :s = 'dead' then now() else null end
                             where id = :i and status = 'running' and locked_by = :w"""),
                     {"s": status, "e": err, "d": backoff_s(job["attempts"]), "i": job["id"], "w": wid})
        conn.commit()
        if not isinstance(e, JobError):
            log.exception('"job %s (%s) failed"', job["id"], job["kind"])
        return status


def heartbeat(conn: Connection, wid: str, mode: str, done: int = 0, failed: int = 0) -> None:
    conn.execute(text("""insert into sd.worker_heartbeats(worker_id, mode, jobs_done, jobs_failed) values (:w, :m, :d, :f)
                         on conflict (worker_id) do update set last_beat = now(), mode = excluded.mode,
                         jobs_done = sd.worker_heartbeats.jobs_done + excluded.jobs_done,
                         jobs_failed = sd.worker_heartbeats.jobs_failed + excluded.jobs_failed"""),
                 {"w": wid, "m": mode, "d": done, "f": failed})
    conn.commit()


def run_batch(conn: Connection, wid: str, limit: int = 5, lock_timeout_min: int = 10) -> dict:
    recovered = recover_stuck(conn, lock_timeout_min)
    out = {"recovered": recovered, "done": 0, "retry": 0, "dead": 0, "lost": 0}
    for job in claim(conn, wid, limit):
        s = run_job(conn, job, wid)
        out[{"done": "done", "queued": "retry", "dead": "dead", "lost": "lost"}[s]] += 1
    return out


# ───────────── scheduler ─────────────

def _slots(now: datetime, s) -> list[tuple[str, str, str | None, dict]]:
    """(schedule name, slot, job kind, payload) due at `now`."""
    out = []
    every = max(1, int(s.sunday_scan_interval_min))
    m = int(now.timestamp() // 60) // every * every
    out.append(("proactive.scan_all", datetime.fromtimestamp(m * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M"), "proactive.scan_all", {}))
    every = max(1, int(s.sunday_memory_sweep_min))
    m = int(now.timestamp() // 60) // every * every
    out.append(("memory.sweep", datetime.fromtimestamp(m * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M"), "memory.sweep", {}))
    m = int(now.timestamp() // 60) // 5 * 5
    out.append(("actions.sweep", datetime.fromtimestamp(m * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M"), "actions.sweep", {}))
    local = now.astimezone(IST)
    if local.hour >= int(s.sunday_daily_report_hour_ist):
        out.append(("report.daily_all", local.date().isoformat(), "report.daily_all", {"date": local.date().isoformat()}))
    return out


def schedule_due(conn: Connection, claimer: str, now: datetime | None = None, settings=None) -> list[str]:
    """Claim every due periodic slot exactly once and enqueue its job, atomically. Commits. Returns the claimed slots."""
    from ..config import get_settings
    s = settings or get_settings()
    now = now or datetime.now(timezone.utc)
    claimed = []
    for name, slot, kind, payload in _slots(now, s):
        got = scalar(conn, """insert into sd.scheduler_slots(name, slot, claimed_by) values (:n, :s, :w)
                              on conflict (name) do update set slot = excluded.slot, claimed_by = excluded.claimed_by, claimed_at = now()
                              where sd.scheduler_slots.slot < excluded.slot returning name""", n=name, s=slot, w=claimer)
        if got:
            enqueue(conn, kind, None, payload, dedupe_key=f"sched:{name}:{slot}", once=True)
            claimed.append(f"{name}@{slot}")
        conn.commit()
    return claimed


# ───────────── health ─────────────

def health(conn: Connection) -> dict:
    """Queue depth and liveness only: no business data, no ids, no errors."""
    from ..config import get_settings
    q = one(conn, """select count(*) filter (where status = 'queued')::int queued,
                            count(*) filter (where status = 'queued' and run_after <= now())::int due,
                            count(*) filter (where status = 'running')::int running,
                            count(*) filter (where status = 'dead')::int dead
                     from sd.jobs""")
    hb = one(conn, """select extract(epoch from now() - max(last_beat))::float age,
                             count(*) filter (where last_beat > now() - interval '5 minutes')::int alive from sd.worker_heartbeats""")
    return {"mode": get_settings().sunday_worker_mode, "queue": q,
            "last_heartbeat_age_s": round(hb["age"], 1) if hb and hb["age"] is not None else None,
            "workers_alive": hb["alive"] if hb else 0}


# ───────────── handlers ─────────────

def _memory(fn_name: str, id_field: str):
    def run(conn: Connection, business_id: str | None, payload: dict):
        if business_id is None:
            raise PermanentJobError("memory extraction needs a business")
        try:
            from . import memory_engine  # built separately; imported lazily so the queue works without it
        except ImportError as e:
            raise JobError(f"memory engine not available ({e.name or 'memory_engine'})") from None
        fn = getattr(memory_engine, fn_name, None)
        if fn is None:
            raise JobError(f"memory engine has no {fn_name}")
        ref = payload.get(id_field)
        if ref is None:
            raise PermanentJobError(f"payload needs {id_field}")
        return {"extracted": fn(conn, business_id, ref)}
    return run


for _kind, _fn, _field in (("memory.extract_conversation", "extract_from_conversation", "conversation_id"),
                           ("memory.extract_decision", "extract_from_decision", "decision_id"),
                           ("memory.extract_meeting", "extract_from_meeting", "conversation_id"),
                           ("memory.extract_order", "extract_from_order", "order_id")):
    handler(_kind)(_memory(_fn, _field))


@handler("memory.sweep")
def _memory_sweep(conn: Connection, business_id: str | None, payload: dict):
    """Global: catch up on extraction for recent events that were never queued (each key runs once), then expire stale memory."""
    n = 0
    for r in rows(conn, """select business_id, id::text ref, 'conversation' k from sd.conversations
                           where status = 'ended' and ended_at > now() - interval '2 days'
                           union all select business_id, id::text, 'decision' from sd.decisions
                           where status = 'confirmed' and decided_at > now() - interval '2 days'
                           union all select business_id, id::text, 'order' from sd.orders where created_at > now() - interval '2 days'
                           limit 2000"""):
        kind = f"memory.extract_{r['k']}"
        field = {"conversation": "conversation_id", "decision": "decision_id", "order": "order_id"}[r["k"]]
        ref = r["ref"] if r["k"] == "conversation" else int(r["ref"])
        if enqueue(conn, kind, r["business_id"], {field: ref}, dedupe_key=f"{kind}:{ref}", once=True):
            n += 1
    try:
        from . import memory_engine
        expired = memory_engine.expire_stale(conn, None)
    except ImportError:
        expired = None
    return {"considered": n, "expired": expired}


@handler("proactive.scan_all")
def _scan_all(conn: Connection, business_id: str | None, payload: dict):
    for b in rows(conn, "select id from sd.businesses order by id"):
        enqueue(conn, "proactive.scan", b["id"], {"trigger": "schedule"}, dedupe_key="proactive.scan")
    return {"ok": True}


@handler("proactive.scan")
def _scan(conn: Connection, business_id: str | None, payload: dict):
    if business_id is None:
        raise PermanentJobError("scan needs a business")
    from . import proactive
    return proactive.scan(conn, business_id)


@handler("report.daily_all")
def _daily_all(conn: Connection, business_id: str | None, payload: dict):
    d = payload.get("date") or datetime.now(IST).date().isoformat()
    for b in rows(conn, "select id from sd.businesses order by id"):
        enqueue(conn, "report.daily", b["id"], {"date": d}, dedupe_key=f"report.daily:{d}", once=True)
    return {"ok": True}


@handler("report.daily")
def _daily(conn: Connection, business_id: str | None, payload: dict):
    if business_id is None:
        raise PermanentJobError("report needs a business")
    from . import actions
    return actions.scheduled_daily_report(conn, business_id, payload.get("date"))


@handler("actions.sweep")
def _actions_sweep(conn: Connection, business_id: str | None, payload: dict):
    """Global: expire stale proposals; queue execution of approved actions that are due (reminders) or were interrupted."""
    from . import actions
    expired = actions.expire_stale(conn)
    for a in rows(conn, """select business_id, id from sd.actions where (status = 'approved' and (due_at is null or due_at <= now()))
                           or (status = 'executing' and updated_at < now() - interval '2 minutes') order by id limit 500"""):
        enqueue(conn, "action.execute", a["business_id"], {"action_id": a["id"]}, dedupe_key=f"action.execute:{a['id']}")
    return {"expired": expired}


@handler("action.execute")
def _execute(conn: Connection, business_id: str | None, payload: dict):
    if business_id is None:
        raise PermanentJobError("action needs a business")
    from . import actions
    aid = payload.get("action_id")
    if not isinstance(aid, int):
        raise PermanentJobError("payload needs an integer action_id")
    conn.commit()  # actions.run manages its own transactions (it records failures separately)
    set_business_context(conn, business_id)
    from ..errors import ApiError
    try:
        return actions.run(conn, business_id, aid)
    except ApiError:  # not an action of THIS business (or gone): never looked up anywhere else
        raise PermanentJobError("action not found for this business") from None
