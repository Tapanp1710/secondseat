"""Postgres-backed job queue for Sunday (no Redis): docs/sunday/OPERATIONS_ENGINE.md.

* `enqueue` inserts a row in sd.jobs inside the caller's transaction (no commit). A dedupe key is unique while the job is
  queued or running; keys are always prefixed with the business id, so business A's key can never block business B.
* `claim` takes due jobs with `FOR UPDATE SKIP LOCKED` (many workers never take the same job) and leases them
  (locked_by / locked_at). A lease older than the lock timeout is recovered by `recover_stuck` (back to queued, or dead
  when its attempts are used up). A batch is leased together but run one by one, so `run_batch` renews each job's lease
  (`renew_lease`, conditional on id + locked_by + status) right before running it and skips a job whose lease is gone.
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

import contextvars
import json
import logging
import random
import re
import socket
import os
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import acting_for, business_ids, clear_business, one, rows, scalar, set_business
from .faults import fault

log = logging.getLogger("secondseat.sunday.jobs")

IST = ZoneInfo("Asia/Kolkata")  # no DST: the same instants as UTC+05:30
REPORT_BACKFILL_DAYS = 3  # yesterday and the two days before it
BACKOFF_BASE_S = 30
BACKOFF_CAP_S = 3600
Handler = Callable[[Connection, "str | None", dict], "dict | None"]
HANDLERS: dict[str, Handler] = {}
# the job a handler is running for ({id, kind, attempts, max_attempts}); handlers that must know whether this is their last
# attempt (the daily report records its dead letter on the action) read it
CURRENT_JOB: contextvars.ContextVar[dict | None] = contextvars.ContextVar("sunday_current_job", default=None)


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

def _ref_key(kind: str, ref_id, version=None) -> str:
    """The once-key of an extraction job: per object, and per version where an object has versions (a meeting's analysis
    generation). A decision closes once (confirmed / rejected / stale are final), so its key needs no version."""
    return f"{kind}:{ref_id}" if version is None else f"{kind}:{ref_id}:g{version}"


def enqueue(conn: Connection, kind: str, business_id: str | None, payload: dict | None = None, *, dedupe_key: str | None = None,
            delay_s: float = 0, max_attempts: int = 5, once: bool = False) -> int | None:
    """Queue a job (no commit). With a dedupe key, an existing queued/running job with the same key is returned instead of a new
    one; with `once=True` any earlier queued, running or done job with that key also suppresses it (a dead job does not:
    the work can be queued again). Returns the job id (None if nothing was queued)."""
    if kind not in HANDLERS:
        raise ValueError(f"no handler for job kind {kind!r}")
    fault("enqueue", kind)
    k = _key(business_id, dedupe_key)
    if k is not None:
        cond = "status <> 'dead'" if once else "status in ('queued', 'running')"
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


def enqueue_after_event(conn: Connection, business_id: str, event: str, ref_id, *, commit: bool = False, version=None) -> list[int]:
    """Hook for the request paths. Call it in the same transaction as the event (before commit), or pass commit=True after.
    Never raises: a queue problem must not break a sale or a confirmation (it is logged; the periodic sweeps catch up).
    `version` is part of the once-key (a meeting's analysis generation): a re-analysis is extracted again.

    events: decision_created, decision_confirmed, decision_closed (rejected or stale), conversation_ended, meeting_analysed,
    order_created."""
    plan = {
        "decision_confirmed": [("memory.extract_decision", {"decision_id": ref_id})],
        "decision_closed": [("memory.extract_decision", {"decision_id": ref_id})],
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
                out.append(enqueue(conn, kind, business_id, payload, dedupe_key=_ref_key(kind, ref_id, version), once=True))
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
    fault("claim")
    conn.commit()
    return sorted(got, key=lambda j: j["id"])


# also the quoted forms of a dict/JSON repr ({'password': 'x'}, "api_key": "x"), bearer tokens and sk-style API keys
_SECRETISH = [(re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.I), "<url>"),
              (re.compile(r"(password|token|secret|key)['\"]?\s*[=:]\s*(?:'[^']*'|\"[^\"]*\"|\S+)", re.I), r"\1=<redacted>"),
              (re.compile(r"\bbearer\s+\S+", re.I), "Bearer <redacted>"), (re.compile(r"\bsk-[\w-]{8,}"), "<api-key>"),
              (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*"), "<jwt>"), (re.compile(r"\s+"), " ")]


def _is_db_error(e: BaseException) -> bool:
    from sqlalchemy.exc import DBAPIError
    import psycopg
    return isinstance(e, (DBAPIError, psycopg.Error)) or isinstance(getattr(e, "orig", None), psycopg.Error)


def sanitise(e: BaseException) -> str:
    # A database error's own message can quote the offending value (Postgres: invalid input syntax ... "<transcript>"),
    # which hide_parameters does not cover: store only its type and SQLSTATE.
    if _is_db_error(e):
        from ..request_safety import safe_summary
        return safe_summary(e)[:300]
    msg = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"
    for rx, rep in _SECRETISH:
        msg = rx.sub(rep, msg)
    return msg.strip()[:300]


def backoff_s(attempts: int) -> float:
    base = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(0, attempts - 1)))
    return base * (0.9 + 0.2 * random.random())


def set_business_context(conn: Connection, business_id: str | None) -> None:
    """Pin the connection to one business (or to none for a global job): database row-level security then shows only that
    business's rows (migration 0029). Handlers must still scope every query by it."""
    set_business(conn, business_id)
    if business_id is not None and not scalar(conn, "select 1 from sd.businesses where id = :b", b=business_id):
        raise PermanentJobError("unknown business")


def run_job(conn: Connection, job: dict, wid: str) -> str:
    """Run one leased job. Returns its new status. The connection is scoped to the job's business while it runs and is
    unscoped again afterwards (the next claim is a system query)."""
    try:
        return _run_job(conn, job, wid)
    finally:
        try:
            clear_business(conn)
        except Exception:  # pragma: no cover - the next transaction starts unscoped anyway
            conn.info.pop("sunday.business_id", None)


def _run_job(conn: Connection, job: dict, wid: str) -> str:
    fn = HANDLERS.get(job["kind"])
    try:
        if fn is None:
            raise PermanentJobError(f"no handler registered for {job['kind']}")
        set_business_context(conn, job["business_id"])
        tok = CURRENT_JOB.set({k: job.get(k) for k in ("id", "kind", "attempts", "max_attempts")})
        try:
            fault("handler_start")
            result = fn(conn, job["business_id"], dict(job["payload"] or {}))
            fault("after_commit")  # the handler's own commits (actions.run) are durable; the job is not yet marked done
        finally:
            CURRENT_JOB.reset(tok)
        n = conn.execute(text("""update sd.jobs set status = 'done', locked_by = null, locked_at = null, finished_at = now(), updated_at = now(),
                                 last_error = null where id = :i and status = 'running' and locked_by = :w"""), {"i": job["id"], "w": wid}).rowcount
        if n != 1:  # the lease was recovered by someone else: do not commit this run's work twice
            conn.rollback()
            log.warning('"job %s lost its lease; work rolled back"', job["id"])
            return "lost"
        tok = CURRENT_JOB.set({k: job.get(k) for k in ("id", "kind", "attempts", "max_attempts")})
        try:
            fault("mark_done")
        finally:
            CURRENT_JOB.reset(tok)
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
            # the redacted message plus the stack frames only: log.exception would print the raw exception text (and any
            # chained cause), i.e. exactly the credentials sanitise() keeps out of last_error
            import traceback
            log.error('"job %s (%s) failed: %s\n%s"', job["id"], job["kind"], err.replace('"', "'"),
                      "".join(traceback.format_tb(e.__traceback__)).rstrip())
        return status


def heartbeat(conn: Connection, wid: str, mode: str, done: int = 0, failed: int = 0) -> None:
    conn.execute(text("""insert into sd.worker_heartbeats(worker_id, mode, jobs_done, jobs_failed) values (:w, :m, :d, :f)
                         on conflict (worker_id) do update set last_beat = now(), mode = excluded.mode,
                         jobs_done = sd.worker_heartbeats.jobs_done + excluded.jobs_done,
                         jobs_failed = sd.worker_heartbeats.jobs_failed + excluded.jobs_failed"""),
                 {"w": wid, "m": mode, "d": done, "f": failed})
    conn.commit()


def renew_lease(conn: Connection, job: dict, wid: str) -> bool:
    """Refresh the lease of a job this worker leased, right before running it. False (and nothing changes) when the lease was
    lost meanwhile: recovered by `recover_stuck` and possibly claimed by another worker. Commits."""
    n = conn.execute(text("""update sd.jobs set locked_at = now(), updated_at = now()
                             where id = :i and locked_by = :w and status = 'running'"""), {"i": job["id"], "w": wid}).rowcount
    conn.commit()
    return n == 1


def run_batch(conn: Connection, wid: str, limit: int = 5, lock_timeout_min: int = 10) -> dict:
    recovered = recover_stuck(conn, lock_timeout_min)
    out = {"recovered": recovered, "done": 0, "retry": 0, "dead": 0, "lost": 0}
    for job in claim(conn, wid, limit):
        # the batch shares one locked_at; earlier jobs may have run long enough for this lease to expire and be recovered
        if not renew_lease(conn, job, wid):
            log.warning('"job %s lost its lease before it ran; skipped"', job["id"])
            out["lost"] += 1
            continue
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
    days = getattr(s, "sunday_transcript_retention_days", None)
    if days:  # transcript retention (SUNDAY_TRANSCRIPT_RETENTION_DAYS): once per UTC hour
        out.append(("transcripts.retention", now.strftime("%Y-%m-%dT%H"), "transcripts.redact_all", {"days": int(days)}))
    local = now.astimezone(IST)
    if local.hour >= int(s.sunday_daily_report_hour_ist):
        # the slot is the IST run day; the report is for the previous COMPLETE IST day, plus a bounded backfill of the days
        # before it (an instance asleep at the report hour, or a dead run, still gets those days reported, once)
        run_day = local.date()
        days = [(run_day - timedelta(days=i)).isoformat() for i in range(1, REPORT_BACKFILL_DAYS + 1)]
        out.append(("report.daily_all", run_day.isoformat(), "report.daily_all", {"date": days[0], "dates": days}))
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
    """Global: catch up on extraction for recent events that were never queued (each key runs once; a dead job's key may be
    queued again), then expire stale memory. Covers ended conversations, decided decisions (confirmed, rejected or stale),
    orders, and the latest analysis generation of recently analysed meetings."""
    n = 0
    for b in business_ids(conn):
        with acting_for(conn, b):  # business rows are visible one business at a time (row-level security, 0029)
            refs = rows(conn, """select id::text ref, 'conversation' k from sd.conversations
                                 where business_id = :b and status = 'ended' and ended_at > now() - interval '2 days'
                                 union all select d.id::text, 'decision' from sd.decisions d
                                 where d.business_id = :b and d.status in ('confirmed', 'rejected', 'stale')
                                   and (d.decided_at > now() - interval '2 days' or exists (
                                        select 1 from sd.decision_events e where e.business_id = d.business_id and e.decision_id = d.id
                                        and e.action in ('confirmed', 'rejected', 'stale') and e.at > now() - interval '2 days'))
                                 union all select id::text, 'order' from sd.orders where business_id = :b and created_at > now() - interval '2 days'
                                 limit 2000""", b=b)
            meetings = rows(conn, """select conversation_id::text ref, max(generation) gen from sd.meeting_outputs where business_id = :b
                                     group by conversation_id having max(created_at) > now() - interval '2 days' limit 500""", b=b)
        refs = [{**r, "gen": None} for r in refs] + [{"ref": r["ref"], "k": "meeting", "gen": r["gen"]} for r in meetings]
        for r in refs:
            kind = f"memory.extract_{r['k']}"
            field = {"conversation": "conversation_id", "meeting": "conversation_id", "decision": "decision_id", "order": "order_id"}[r["k"]]
            ref = r["ref"] if r["k"] in ("conversation", "meeting") else int(r["ref"])
            if enqueue(conn, kind, b, {field: ref}, dedupe_key=_ref_key(kind, ref, r["gen"]), once=True):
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
    """Queue each business's report for every listed COMPLETE IST day (default: yesterday; today or later is never reported).
    Idempotent per business and day: the once-key (only a dead job may be queued again) and scheduled_daily_report's own
    check for an existing scheduled report of that day."""
    today = datetime.now(IST).date()
    dates = payload.get("dates") or [payload.get("date") or (today - timedelta(days=1)).isoformat()]
    days = []
    for d in list(dates)[:REPORT_BACKFILL_DAYS]:
        try:
            day = datetime.strptime(str(d), "%Y-%m-%d").date()
        except ValueError:
            raise PermanentJobError("dates must be YYYY-MM-DD") from None
        if day < today:
            days.append(day.isoformat())
    for b in rows(conn, "select id from sd.businesses order by id"):
        for d in days:
            enqueue(conn, "report.daily", b["id"], {"date": d}, dedupe_key=f"report.daily:{d}", once=True)
    return {"ok": True, "dates": days}


@handler("report.daily")
def _daily(conn: Connection, business_id: str | None, payload: dict):
    """One business's report for one COMPLETE IST day. The day comes only from the payload (never from the clock), so a retry
    after midnight reports the same window. A failed build raises JobError: the queue retries it with backoff up to the job's
    max_attempts, then dead-letters it (recorded on the report action too); see actions.scheduled_daily_report."""
    if business_id is None:
        raise PermanentJobError("report needs a business")
    try:
        day = datetime.strptime(str(payload.get("date")), "%Y-%m-%d").date()
    except ValueError:
        raise PermanentJobError("payload needs date YYYY-MM-DD") from None
    if day >= datetime.now(IST).date():
        raise PermanentJobError("only a complete IST day is reported")
    from . import actions
    cur = CURRENT_JOB.get() or {}
    return actions.scheduled_daily_report(conn, business_id, day.isoformat(), attempt=cur.get("attempts"),
                                          max_attempts=cur.get("max_attempts"))


@handler("actions.sweep")
def _actions_sweep(conn: Connection, business_id: str | None, payload: dict):
    """Global: expire stale proposals; queue execution of approved actions that are due (reminders) or were interrupted."""
    from . import actions
    expired = actions.expire_stale(conn)
    for b in business_ids(conn):
        with acting_for(conn, b):
            due = rows(conn, """select id from sd.actions where business_id = :b and ((status = 'approved' and (due_at is null or due_at <= now()))
                                or (status = 'executing' and updated_at < now() - interval '2 minutes')) order by id limit 500""", b=b)
        for a in due:
            enqueue(conn, "action.execute", b, {"action_id": a["id"]}, dedupe_key=f"action.execute:{a['id']}")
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
    except actions.TransientExecError as e:
        # a dropped connection / failover / serialisation failure: the action stays `executing` and this job retries it with
        # backoff (the effect is keyed by the action, so a retry never applies twice). On the job's last attempt the action is
        # recorded as failed, so the sweep does not requeue it for ever.
        cur = CURRENT_JOB.get() or {}
        if cur.get("attempts") is not None and cur.get("attempts") >= (cur.get("max_attempts") or 0):
            actions.mark_failed(conn, business_id, aid, f"{e} (gave up after {cur['attempts']} attempts)")
        raise JobError(str(e)) from None


@handler("transcripts.redact_all")
def _redact_all(conn: Connection, business_id: str | None, payload: dict):
    """Transcript retention (SUNDAY_TRANSCRIPT_RETENTION_DAYS): for each business in turn, replace the text of utterances older
    than N days in ended conversations with "[redacted after N days]" through sd.redact_transcripts() (migration 0029: the
    only path that may change an utterance). Amounts, decisions, orders and the stock ledger are kept. Audio is never stored."""
    days = payload.get("days")
    if not isinstance(days, int) or not 1 <= days <= 36500:
        raise PermanentJobError("payload needs days between 1 and 36500")
    from .privacy import redact_decision_quotes_after_retention
    out: dict[str, int] = {}
    quotes: dict[str, int] = {}
    for b in business_ids(conn):
        with acting_for(conn, b):
            out[b] = int(scalar(conn, "select sd.redact_transcripts(:b, :d)", b=b, d=days) or 0)
            # the decision cards' evidence quotes of those utterances go too (amounts and status untouched)
            quotes[b] = redact_decision_quotes_after_retention(conn, b)
    return {"redacted": out, "decision_quotes": quotes}
