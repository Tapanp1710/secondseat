"""Fault injection for the automation lifecycle (tests and drills only; inert in production).

Every stage of a background job's life calls `fault(stage)`. Nothing happens unless a fault is armed, either in-process
(`arm(...)`, used by tests) or for a whole worker process through the environment variable SUNDAY_FAULT_INJECT. The
environment form is ignored when APP_ENV=production.

    SUNDAY_FAULT_INJECT="<stage>:<mode>[:<times>[:<job kind>]][,...]"

stages  enqueue | claim | handler_start | mid_write | commit | after_commit | mark_done | notification
modes   raise      a RuntimeError (a code defect) whose message carries a fake credential, to prove it is never stored or logged
        transient  a sqlalchemy OperationalError (a dropped connection / failover): the work must be retried, not failed
        exit       os._exit(FAULT_EXIT_CODE): the process dies on the spot (no cleanup, no rollback but the server's own)
times   how many times it fires in this process (default 1)
kind    only while a job of that kind runs (or is being enqueued), e.g. action.execute

Where each stage is (tests: tests/test_sunday_r3_automation.py):
  enqueue        jobs.enqueue, before the insert
  claim          jobs.claim, after leasing the rows, before the claim commits
  handler_start  jobs._run_job, right before the handler is called
  mid_write      actions.run, after the executor wrote its effect, before verification and commit
  commit         actions.run, right before the effect and the `executed` status commit
  after_commit   jobs._run_job, after the handler returned (its own commits done), before the job is marked done
  mark_done      jobs._run_job, after the `done` update, before it commits
  notification   proactive.notify and actions._notify_for, before the notification insert
"""
from __future__ import annotations

import os
import threading

STAGES = ("enqueue", "claim", "handler_start", "mid_write", "commit", "after_commit", "mark_done", "notification")
MODES = ("raise", "transient", "exit")
FAULT_EXIT_CODE = 75
# fake credentials, assembled so that no source line (which a traceback prints) contains them verbatim
FAKE_SECRET = "password=" + "hunter2-fault token=" + "sk-fault-" + "0123456789abcdef"
FAKE_URL = "https://" + "user:pw" + "@internal.invalid/x"

_LOCK = threading.Lock()
_ARMED: list[dict] = []
_ENV_LOADED: str | None = None


class InjectedFault(RuntimeError):
    """A `raise` fault: behaves like an unexpected code defect."""


def _parse(spec: str) -> list[dict]:
    out = []
    for part in (spec or "").split(","):
        bits = [b.strip() for b in part.strip().split(":")]
        if len(bits) < 2 or bits[0] not in STAGES or bits[1] not in MODES:
            continue
        times = int(bits[2]) if len(bits) > 2 and bits[2].isdigit() else 1
        out.append({"stage": bits[0], "mode": bits[1], "left": times, "kind": bits[3] if len(bits) > 3 and bits[3] else None})
    return out


def _load_env() -> None:
    global _ENV_LOADED
    spec = os.environ.get("SUNDAY_FAULT_INJECT", "")
    if spec == _ENV_LOADED:
        return
    _ENV_LOADED = spec
    if os.environ.get("APP_ENV", "").lower() == "production":
        return
    _ARMED.extend(_parse(spec))


def arm(stage: str, mode: str = "raise", times: int = 1, kind: str | None = None) -> None:
    if stage not in STAGES or mode not in MODES:
        raise ValueError("unknown fault")
    with _LOCK:
        _ARMED.append({"stage": stage, "mode": mode, "left": times, "kind": kind})


def disarm() -> None:
    with _LOCK:
        _ARMED.clear()


def _current_kind() -> str | None:
    from .jobs import CURRENT_JOB
    cur = CURRENT_JOB.get() or {}
    return cur.get("kind")


def fault(stage: str, kind: str | None = None) -> None:
    """Fire the armed fault for `stage`, if any. Costs one list scan when nothing is armed."""
    with _LOCK:
        _load_env()
        if not _ARMED:
            return
        k = kind or _current_kind()
        hit = next((f for f in _ARMED if f["stage"] == stage and f["left"] > 0 and (f["kind"] is None or f["kind"] == k)), None)
        if hit is None:
            return
        hit["left"] -= 1
        mode = hit["mode"]
    if mode == "exit":
        os._exit(FAULT_EXIT_CODE)
    if mode == "transient":
        from sqlalchemy.exc import OperationalError
        raise OperationalError(f"injected transient fault at {stage}", {"secret": FAKE_SECRET},
                               ConnectionError(f"server closed the connection unexpectedly ({FAKE_SECRET})"))
    raise InjectedFault(f"injected fault at {stage}: {FAKE_SECRET} {FAKE_URL}")
