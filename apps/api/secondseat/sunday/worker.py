"""Sunday job worker. Two ways to run it (SUNDAY_WORKER_MODE):

* inline (default): a daemon thread inside the API process (`start_inline()` from the app lifespan). On a host that sleeps
  when idle (Render free) it runs only while the instance is awake; the GitHub Actions cron calls
  POST /api/sunday/internal/scheduled to wake it and run a bounded batch.
* external: `python -m secondseat.sunday.worker` as a separate process (SIGTERM/SIGINT finish the current job and exit).
* off: nothing runs in-process (the cron endpoint still works).

Every loop iteration: recover expired leases, claim due scheduler slots, run up to SUNDAY_WORKER_BATCH jobs, heartbeat.
Several workers (inline and external, several instances) can run at once: claims use SKIP LOCKED and scheduler slots are
claimed with a conditional upsert, so nothing runs twice.
"""
from __future__ import annotations

import logging
import signal
import sys
import threading
import time

from . import jobs

log = logging.getLogger("secondseat.sunday.worker")


class Worker:
    def __init__(self, engine=None, *, mode: str = "inline", poll_s: float | None = None, batch: int | None = None,
                 lock_timeout_min: int | None = None, schedule: bool = True):
        from ..config import get_settings
        from ..db import get_engine
        s = get_settings()
        self.engine = engine or get_engine()
        self.mode = mode
        self.poll_s = poll_s if poll_s is not None else s.sunday_worker_poll_s
        self.batch = batch or s.sunday_worker_batch
        self.lock_timeout_min = lock_timeout_min or s.sunday_job_lock_timeout_min
        self.schedule = schedule
        self.id = jobs.worker_id(mode)
        self.stop_event = threading.Event()
        self._last_schedule = 0.0

    def run_once(self) -> dict:
        with self.engine.connect() as conn:
            claimed = []
            if self.schedule and time.monotonic() - self._last_schedule >= 30:
                claimed = jobs.schedule_due(conn, self.id)
                self._last_schedule = time.monotonic()
            res = jobs.run_batch(conn, self.id, self.batch, self.lock_timeout_min)
            jobs.heartbeat(conn, self.id, self.mode, res["done"], res["retry"] + res["dead"])
        return {**res, "scheduled": claimed}

    def loop(self, max_iterations: int | None = None) -> None:
        log.info('{"event":"sunday.worker.start","worker":"%s","mode":"%s"}', self.id, self.mode)
        n = 0
        while not self.stop_event.is_set():
            busy = False
            try:
                res = self.run_once()
                busy = (res["done"] + res["retry"] + res["dead"]) >= self.batch
            except Exception as e:  # never let the loop die (e.g. the database is restarting); retry next tick
                # the redacted message and the stack frames only: log.exception would print the raw exception text (and its
                # chained causes), which can carry a connection string or a credential
                import traceback
                log.error('"sunday worker iteration failed: %s"\n%s', jobs.sanitise(e).replace('"', "'"),
                          "".join(traceback.format_tb(e.__traceback__)).rstrip())
            n += 1
            if max_iterations is not None and n >= max_iterations:
                break
            if not busy:
                self.stop_event.wait(self.poll_s)
        log.info('{"event":"sunday.worker.stop","worker":"%s"}', self.id)

    def stop(self) -> None:
        self.stop_event.set()


def start_inline():
    """Start the in-process worker if SUNDAY_WORKER_MODE=inline. Returns a stop function (always callable)."""
    from ..config import get_settings
    if get_settings().sunday_worker_mode != "inline":
        return lambda: None
    w = Worker(mode="inline")
    t = threading.Thread(target=w.loop, name="sunday-worker", daemon=True)
    t.start()

    def stop():
        w.stop()
        t.join(timeout=10)
    return stop


def run_cron_batch(conn, max_jobs: int = 20, budget_s: float = 20.0) -> dict:
    """For POST /api/sunday/internal/scheduled: claim due slots, then run a bounded batch within a time budget."""
    from ..config import get_settings
    s = get_settings()
    wid = jobs.worker_id("cron")
    claimed = jobs.schedule_due(conn, wid)
    t0 = time.monotonic()
    total = {"recovered": 0, "done": 0, "retry": 0, "dead": 0, "lost": 0}
    ran = 0
    while ran < max_jobs and time.monotonic() - t0 < budget_s:
        res = jobs.run_batch(conn, wid, min(5, max_jobs - ran), s.sunday_job_lock_timeout_min)
        n = res["done"] + res["retry"] + res["dead"] + res["lost"]
        for k in total:
            total[k] += res[k]
        ran += n
        if n == 0:
            break
    jobs.heartbeat(conn, wid, "cron", total["done"], total["retry"] + total["dead"])
    return {"scheduled": claimed, **total}


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m secondseat.sunday.worker")
    ap.add_argument("--once", action="store_true", help="run one iteration (recover, schedule, one batch, heartbeat) and exit")
    ap.add_argument("--no-schedule", action="store_true", help="do not claim scheduler slots (run queued jobs only)")
    ap.add_argument("--batch", type=int, default=None, help="jobs per iteration (default SUNDAY_WORKER_BATCH)")
    args = ap.parse_args(argv or [])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    w = Worker(mode="external", batch=args.batch, schedule=not args.no_schedule)

    def _term(signum, _frame):
        log.info('"signal %s: finishing the current job, then stopping"', signum)
        w.stop()
    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)
    if args.once:
        w.loop(max_iterations=1)
    else:
        w.loop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
