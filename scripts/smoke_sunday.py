"""Read-only smoke test of a running Sunday deployment (local or hosted). Changes nothing.

    SMOKE_EMAIL=owner@example.com SMOKE_PASSWORD=... python scripts/smoke_sunday.py https://<web-or-api-origin> [--business ID]

Checks: API health, worker health (queue, heartbeat), speech provider health (no secrets), sign-in, business list,
summary, analytics, ask (deterministic or LLM), notifications, operations, memories, and that an unknown business is 404.
Point it at the Vercel web origin to also exercise the /api rewrite. Exit 1 if any check fails.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import httpx


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--business")
    a = ap.parse_args(argv)
    email, pw = os.environ.get("SMOKE_EMAIL"), os.environ.get("SMOKE_PASSWORD")
    c = httpx.Client(base_url=a.base.rstrip("/"), timeout=90, follow_redirects=False)
    fails = 0

    def check(label, fn):
        nonlocal fails
        t0 = time.perf_counter()
        try:
            detail = fn()
            print(f"ok    {label:34} {int((time.perf_counter() - t0) * 1000):>6} ms  {detail or ''}")
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL  {label:34} {e}")

    def get(path, status=200):
        r = c.get(path)
        assert r.status_code == status, f"{path} → {r.status_code} {r.text[:200]}"
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else None

    check("API health", lambda: get("/api/health").get("status", ""))
    check("worker health", lambda: (lambda w: f"mode={w['mode']} queued={w['queue']['queued']} dead={w['queue']['dead']} "
                                             f"heartbeat_age_s={w['last_heartbeat_age_s']}")(get("/api/sunday/health/worker")))
    if not email or not pw:
        print("SMOKE_EMAIL / SMOKE_PASSWORD not set: signed-in checks skipped")
        return 1 if fails else 0

    def login():
        r = c.post("/api/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, f"login → {r.status_code}"
        return "signed in"
    check("sign in", login)
    check("speech provider health", lambda: (lambda h: f"provider={h.get('provider')} ready={h.get('ready')} "
                                                      f"verified_live={h.get('verified_live')}")(get("/api/sunday/live/provider/health")))
    biz = {"id": a.business}

    def businesses():
        items = get("/api/sunday/businesses")["items"]
        assert items, "no businesses for this account"
        biz["id"] = biz["id"] or items[0]["id"]
        return ", ".join(f"{b['id']}({'demo' if b['demo_data'] else 'live'})" for b in items)
    check("businesses", businesses)
    b = f"/api/sunday/b/{biz['id']}"
    check("summary", lambda: list(get(f"{b}/summary"))[:4])
    check("analytics (7 days)", lambda: get(f"{b}/analytics?days=7")["data_label"])
    check("ask", lambda: (lambda r: f"intent={r['intent']} method={r['method']}")(
        c.post(f"{b}/ask", json={"question": "what needs my attention today"}).raise_for_status().json()))
    check("notifications", lambda: f"unread={get(f'{b}/notifications?unread=1')['unread_count']}")
    check("operations", lambda: f"open={len(get(f'{b}/operations')['items'])}")
    check("memories", lambda: f"{len(get(f'{b}/memories?limit=5')['items'])} shown")
    check("unknown business is 404", lambda: get("/api/sunday/b/zz_not_a_business/summary", status=404) and "")
    print("\nAll checks passed." if not fails else f"\n{fails} check(s) failed.")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
