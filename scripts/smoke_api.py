"""Smoke-test every SecondSeat API route.

In-process against a database:  DATABASE_URL=... DEMO_USER_PASSWORD=... python scripts/smoke_api.py
Against a deployed site:        SMOKE_BASE_URL=https://secondseat-web.vercel.app DEMO_USER_PASSWORD=... python scripts/smoke_api.py
(The deployed run goes through the Vercel /api rewrite, so it checks frontend→API→database end to end.)
Writes a little app data (one decision review, one scenario, one conversation, and alert rows on first detection) — never ledger rows.
"""
import logging
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "api"))
os.environ.setdefault("JWT_SECRET", "smoke-" + "s" * 40)
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("LLM_PROVIDER", "none")
logging.disable(logging.CRITICAL)
pw = os.environ["DEMO_USER_PASSWORD"]
if os.environ.get("SMOKE_BASE_URL"):
    import httpx
    c = httpx.Client(base_url=os.environ["SMOKE_BASE_URL"].rstrip("/"), timeout=90, follow_redirects=False)
else:
    from fastapi.testclient import TestClient  # noqa: E402
    from secondseat.main import app  # noqa: E402
    c = TestClient(app)
results = []


def check(name, method, path, expect=200, **kw):
    t = time.perf_counter()
    r = getattr(c, method)(path, **kw)
    ms = (time.perf_counter() - t) * 1000
    ok = r.status_code == expect
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {r.status_code} {ms:6.0f}ms {name}")
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else None


check("health", "get", "/api/health")
check("overview unauthenticated -> 401", "get", "/api/overview", 401)
check("bad login -> 401", "post", "/api/auth/login", 401, json={"email": "asha.rao@demo.secondseat.app", "password": "nope-nope"})
check("login executive", "post", "/api/auth/login", json={"email": "asha.rao@demo.secondseat.app", "password": pw})
check("me", "get", "/api/auth/me")
m = check("meta", "get", "/api/meta")
o = check("overview", "get", "/api/overview")
for p in ("/api/ops/sales?days=30", "/api/ops/inventory", "/api/ops/suppliers", "/api/ops/fulfilment?days=30", "/api/ops/risks",
          "/api/memory?q=Kaveri", "/api/memory/commitments?status=open", "/api/memory/decisions", "/api/memory/facets",
          "/api/predictions/summary", "/api/predictions?limit=5", "/api/predictions/verify", "/api/decisions/reviews",
          "/api/scenarios", "/api/admin/audit?limit=5", "/api/admin/tool-calls?limit=5",
          "/api/alerts", "/api/alerts?status=all&min_severity=low", "/api/decisions/follow-ups",
          "/api/assistant/conversations", "/api/predictions?domain=revenue"):
    d = check(p, "get", p)
inv = check("inventory search hero", "get", "/api/ops/inventory?q=SKU-SHR-LIN-001")
pid = inv["items"][0]["product_id"]
check("inventory detail", "get", f"/api/ops/inventory/{pid}")
check("supplier detail", "get", "/api/ops/suppliers/1")
mem = check("memory list", "get", "/api/memory?limit=1")
check("memory detail", "get", f"/api/memory/{mem['items'][0]['id']}")
pr = check("prediction list", "get", "/api/predictions?status=evaluated&limit=1")
check("prediction detail", "get", f"/api/predictions/{pr['items'][0]['id']}")
rv = check("decision review", "post", "/api/decisions/review",
           json={"proposal": "Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?"})
check("review detail", "get", f"/api/decisions/reviews/{rv['id']}")
check("scenario", "post", "/api/scenarios/run", json={"kind": "delivery_commitment", "inputs": {"days": 4}})
ch = check("assistant chat", "post", "/api/assistant/chat", json={"message": "Which supplier repeatedly delayed deliveries?", "channel": "voice"})
check("conversation", "get", f"/api/assistant/conversations/{ch['conversation_id']}")
check("voice transcribe -> 501 fallback", "post", "/api/voice/transcribe", 501, files={"audio": ("a.webm", b"x", "audio/webm")})
check("voice speak -> 501 fallback", "post", "/api/voice/speak", 501, json={"text": "hi"})
check("invalid input -> 422", "post", "/api/decisions/review", 422, json={"proposal": "x"})
check("logout", "post", "/api/auth/logout")
print(f"\nverdict={rv['verdict']} | ledger={o and m and 'ok'} | {sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
