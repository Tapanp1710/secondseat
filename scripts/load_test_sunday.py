"""Concurrent load test of a LOCAL Sunday API (refuses non-local hosts). Measures latency and throughput per operation.

    python scripts/load_test_sunday.py http://127.0.0.1:8010 --users 20 --seconds 60

Each virtual user signs in (demo accounts) and loops over a weighted mix modelled on a busy counter:
  utterance (typed, re-analysed like live speech)  45%   ask (reasoning)   10%
  summary / decisions list / products               30%   analytics          5%
  notifications                                     10%
Every 6 utterances form one negotiation; its pending decision is confirmed (stock + revenue write path).
Prints p50/p95/max per operation, requests/s, errors. Synthetic accounts and data only; writes demo orders.
"""
from __future__ import annotations

import argparse
import os
import random
import statistics
import sys
import threading
import time
import uuid
from collections import defaultdict
from urllib.parse import urlparse

import httpx

USERS = [("ravi.kirana@demo.sunday.app", "kirana"), ("founder@demo.sunday.app", "kirana")]
SCRIPT = [("customer", "Give me 1 kg potatoes"), ("shopkeeper", "60 rupees"), ("customer", "50?"),
          ("shopkeeper", "55"), ("customer", "Okay"), ("shopkeeper", "Agreed")]


def run(base: str, users: int, seconds: float, password: str) -> int:
    lat: dict[str, list[float]] = defaultdict(list)
    errs: dict[str, int] = defaultdict(int)
    lock = threading.Lock()
    stop = time.monotonic() + seconds

    throttled: dict[str, int] = defaultdict(int)

    def rec(op, t0, ok):
        if ok == 429:  # the API's own per-user limit (intended); not an error, not a latency sample
            with lock:
                throttled[op] += 1
            return
        with lock:
            lat[op].append((time.perf_counter() - t0) * 1000)
            if not ok:
                errs[op] += 1

    def worker(i: int):
        email, biz = USERS[i % len(USERS)]
        c = httpx.Client(base_url=base, timeout=60)
        try:
            r = c.post("/api/auth/login", json={"email": email, "password": password})
        except httpx.HTTPError:
            with lock:
                errs["login"] += 1
            return
        if r.status_code != 200:
            with lock:
                errs["login"] += 1
            return
        b = f"/api/sunday/b/{biz}"
        rnd = random.Random(i)
        conv, step = None, 0
        while time.monotonic() < stop:
            x = rnd.random()
            t0 = time.perf_counter()
            try:
                if x < 0.45:
                    if conv is None:
                        conv = c.post(f"{b}/conversations", json={"kind": "counter", "consent": True}).json()["id"]
                        step = 0
                    role, text = SCRIPT[step]
                    sc = c.post(f"{b}/conversations/{conv}/utterances",
                                json={"text": text, "speaker_role": role, "client_key": uuid.uuid4().hex}).status_code
                    rec("utterance", t0, 429 if sc == 429 else sc == 200)
                    if sc == 429:
                        time.sleep(0.5)
                        continue
                    step += 1
                    if step == len(SCRIPT):
                        full = c.get(f"{b}/conversations/{conv}").json()
                        d = next((d for d in full.get("decisions", []) if d["status"] == "pending"), None)
                        if d:
                            t1 = time.perf_counter()
                            r = c.post(f"{b}/decisions/{d['id']}/confirm", json={"idempotency_key": uuid.uuid4().hex,
                                                                                 "expected_version": d["version"]})
                            rec("confirm", t1, r.status_code in (200, 409))  # 409 = insufficient stock/stale: correct refusal
                        c.post(f"{b}/conversations/{conv}/end")
                        conv = None
                elif x < 0.55:
                    rec("ask", t0, c.post(f"{b}/ask", json={"question": rnd.choice(
                        ["what needs my attention today", "what should I reorder", "why did sales decline this week"])}).status_code in (200, 429))
                elif x < 0.85:
                    path = rnd.choice(["/summary", "/decisions?status=open", "/products"])
                    rec("read:" + path.split("?")[0].strip("/"), t0, c.get(b + path).status_code == 200)
                elif x < 0.90:
                    rec("analytics", t0, c.get(f"{b}/analytics?days=7").status_code == 200)
                else:
                    rec("notifications", t0, c.get(f"{b}/notifications?unread=1").status_code == 200)
            except httpx.HTTPError:
                rec("transport", t0, False)

    t_start = time.monotonic()
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(users)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    wall = time.monotonic() - t_start
    total = sum(len(v) for v in lat.values())
    print(f"users={users} seconds={wall:.0f} requests={total} rps={total / wall:.1f} errors={sum(errs.values())} "
          f"throttled_by_api_limits={sum(throttled.values())}")
    print(f"{'operation':24} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8} {'errors':>7}")
    for op in sorted(lat):
        v = sorted(lat[op])
        p95 = v[min(len(v) - 1, int(len(v) * 0.95))]
        print(f"{op:24} {len(v):>6} {statistics.median(v):>8.0f} {p95:>8.0f} {v[-1]:>8.0f} {errs[op]:>7}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--seconds", type=float, default=30)
    a = ap.parse_args(argv)
    if urlparse(a.base).hostname not in ("127.0.0.1", "localhost", "::1"):
        print("Refusing: load tests run only against a local API.", file=sys.stderr)
        return 2
    pw = os.environ.get("DEMO_USER_PASSWORD")
    if not pw:
        print("Set DEMO_USER_PASSWORD (the local demo password).", file=sys.stderr)
        return 2
    return run(a.base.rstrip("/"), a.users, a.seconds, pw)


if __name__ == "__main__":
    raise SystemExit(main())
