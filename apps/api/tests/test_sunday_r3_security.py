"""Round-3 security re-audit (docs/sunday/FINAL_SECURITY_REVIEW.md, "Round 3"). Synthetic sensitive values only: the
transcript lines, passwords, tokens and keys below are invented for these tests.

Covers what the earlier suites did not: logout invalidating the session server-side, JWT algorithm/claim handling, session
fixation, cookie flags, per-account login throttling that a spoofed X-Forwarded-For cannot bypass, cross-site (CSRF)
refusal of state-changing requests, log-line injection through the request path, security headers, request-body limits over
a REAL socket (owner decision 4: the client can read the 413), foreign ids in operation bodies, path parameters that look
like traversal, and secrets in provider/health responses."""
import json
import logging
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from conftest import DEMO_PASSWORD
from test_sunday_api import ANANYA, FOUNDER, OWNER_URL, RAVI, k, login, seeded

pytestmark = [seeded]

from secondseat.auth import COOKIE  # noqa: E402
from secondseat.config import get_settings  # noqa: E402

TRANSCRIPT = "Synthetic line: teen kilo chawal saat sau rupaye final, card number 4111 1111 1111 1111"
FAKE_PASSWORD = "Synthetic-Pa55word-not-real"
FAKE_KEY = "sk-synthetic-0123456789abcdefSECRET"
FAKE_SARVAM = "sarvam-synthetic-key-0123456789abcdef"


def owner_sql(q, *a):
    with psycopg.connect(OWNER_URL) as o:
        cur = o.execute(q, a)
        return cur.fetchall() if cur.description else None


def snapshot():
    with psycopg.connect(OWNER_URL) as o:
        tables = [r[0] for r in o.execute("select table_name from information_schema.tables where table_schema = 'sd' "
                                          "and table_type = 'BASE TABLE' and table_name not in ('jobs', 'worker_heartbeats', "
                                          "'scheduler_slots') order by 1")]
        return {t: o.execute(f"select count(*), md5(coalesce(string_agg(x::text, '|' order by x::text), '')) from sd.{t} x").fetchone()
                for t in tables}


def _err(r):
    return r.json()["error"]


# ───────────── 1. sessions: logout, JWT handling, fixation, cookie flags ─────────────

def test_logout_invalidates_the_token_server_side(app):
    c = login(app, RAVI)
    token = c.cookies.get(COOKIE)
    assert c.get("/api/sunday/businesses").status_code == 200
    assert c.post("/api/auth/logout").status_code == 200
    stolen = TestClient(app)
    stolen.cookies.set(COOKIE, token)  # a copy of the cookie taken before logout
    r = stolen.get("/api/sunday/businesses")
    assert r.status_code == 401 and _err(r)["code"] == "unauthenticated"
    assert stolen.get("/api/auth/me").status_code == 401
    # a fresh sign-in still works and is unaffected
    assert login(app, RAVI).get("/api/sunday/businesses").status_code == 200


def test_logout_without_or_with_a_bad_cookie_is_harmless(app):
    assert TestClient(app).post("/api/auth/logout").status_code == 200
    c = TestClient(app)
    c.cookies.set(COOKIE, "not-a-jwt")
    assert c.post("/api/auth/logout").status_code == 200


def _claims(uid):
    now = datetime.now(timezone.utc)
    return {"sub": uid, "role": "viewer", "iat": now, "exp": now + timedelta(hours=1), "jti": uuid.uuid4().hex}


def _uid(email):
    return owner_sql("select id::text from ss.app_users where email = %s", email)[0][0]


@pytest.mark.parametrize("case", ["alg_none", "hs512_same_secret", "no_exp", "expired", "no_jti", "bad_jti"])
def test_only_well_formed_hs256_tokens_with_the_server_secret_are_accepted(app, case):
    secret = get_settings().jwt_secret
    c = _claims(_uid(RAVI))
    if case == "alg_none":
        tok = jwt.encode(c, None, algorithm="none")
    elif case == "hs512_same_secret":
        tok = jwt.encode(c, secret, algorithm="HS512")
    else:
        if case == "no_exp":
            c.pop("exp")
        elif case == "expired":
            c["exp"] = datetime.now(timezone.utc) - timedelta(seconds=5)
        elif case == "no_jti":
            c.pop("jti")
        elif case == "bad_jti":
            c["jti"] = "'; drop table ss.app_users; --"
        tok = jwt.encode(c, secret, algorithm="HS256")
    t = TestClient(app)
    t.cookies.set(COOKIE, tok)
    r = t.get("/api/sunday/businesses")
    assert r.status_code == 401 and _err(r)["code"] == "unauthenticated", (case, r.status_code, r.text)
    # control: the same claims, well formed, are accepted
    good = TestClient(app)
    good.cookies.set(COOKIE, jwt.encode(_claims(_uid(RAVI)), secret, algorithm="HS256"))
    assert good.get("/api/sunday/businesses").status_code == 200


def test_the_role_claim_in_the_token_is_never_trusted(app):
    """A token is only an identity: the role comes from the database on each request."""
    c = login(app, RAVI)
    me = c.get("/api/auth/me").json()["user"]
    forged = jwt.encode({**_claims(_uid(RAVI)), "role": "executive"}, get_settings().jwt_secret, algorithm="HS256")
    t = TestClient(app)
    t.cookies.set(COOKIE, forged)
    assert t.get("/api/auth/me").json()["user"]["role"] == me["role"]


def test_sign_in_always_issues_a_new_session_id_no_fixation(app):
    planted = jwt.encode(_claims(_uid(RAVI)), "attacker-does-not-know-the-secret-" + "z" * 20, algorithm="HS256")
    c = TestClient(app)
    c.cookies.set(COOKIE, planted)
    r = c.post("/api/auth/login", json={"email": RAVI, "password": DEMO_PASSWORD})
    assert r.status_code == 200
    first = r.cookies.get(COOKIE)  # the cookie the server set in this response
    assert first and first != planted
    c2 = login(app, RAVI)
    jti1 = jwt.decode(first, get_settings().jwt_secret, algorithms=["HS256"])["jti"]
    jti2 = jwt.decode(c2.cookies.get(COOKIE), get_settings().jwt_secret, algorithms=["HS256"])["jti"]
    assert jti1 != jti2


def test_session_and_logout_cookie_flags(app, monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    r = TestClient(app).post("/api/auth/login", json={"email": RAVI, "password": DEMO_PASSWORD})
    sc = r.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/", f"max-age={get_settings().session_hours * 3600}"):
        assert flag in sc, (flag, sc)
    assert "domain=" not in sc  # host-only cookie
    out = TestClient(app).post("/api/auth/logout").headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/", "max-age=0"):
        assert flag in out, (flag, out)


# ───────────── 2. login throttling cannot be bypassed with X-Forwarded-For ─────────────

def test_failed_logins_are_throttled_per_account_even_with_a_rotating_forwarded_for(app, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_account_failures_per_minute", 5)
    c = TestClient(app)
    codes = []
    for i in range(7):
        r = c.post("/api/auth/login", json={"email": RAVI, "password": FAKE_PASSWORD},
                   headers={"x-forwarded-for": f"203.0.113.{i + 1}"})
        codes.append(r.status_code)
        assert FAKE_PASSWORD not in r.text
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429], codes
    # the throttle is per account: another account is unaffected
    assert c.post("/api/auth/login", json={"email": ANANYA, "password": DEMO_PASSWORD},
                  headers={"x-forwarded-for": "203.0.113.99"}).status_code == 200
    # case and surrounding spaces do not open a second bucket
    r = c.post("/api/auth/login", json={"email": RAVI.upper(), "password": FAKE_PASSWORD}, headers={"x-forwarded-for": "203.0.113.50"})
    assert r.status_code == 429


def test_successful_logins_do_not_count_against_the_account(app, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_account_failures_per_minute", 3)
    for _ in range(6):
        assert TestClient(app).post("/api/auth/login", json={"email": FOUNDER, "password": DEMO_PASSWORD}).status_code == 200


# ───────────── 3. CSRF: cross-site state-changing requests are refused ─────────────

def test_cross_site_state_changing_requests_are_refused_without_effect(app):
    c = login(app, RAVI)
    pid = c.get("/api/sunday/b/kirana/products").json()["items"][0]["id"]
    before = snapshot()
    for method, path, body in (("POST", "/api/sunday/b/kirana/orders", {"items": [{"product_id": pid, "qty_milli": 1000}], "idempotency_key": k()}),
                               ("PATCH", f"/api/sunday/b/kirana/products/{pid}", {"low_stock_milli": 7}),
                               ("POST", "/api/sunday/b/kirana/notifications/read-all", None),
                               ("POST", "/api/auth/logout", None)):
        r = c.request(method, path, json=body, headers={"sec-fetch-site": "cross-site", "origin": "https://evil.example"})
        assert r.status_code == 403 and _err(r)["code"] == "cross_site_request", (method, path, r.status_code, r.text)
    assert snapshot() == before
    assert c.get("/api/sunday/businesses").status_code == 200  # the cross-site logout did not end the session
    # same-origin (the Next.js rewrite) and non-browser clients are unaffected; cross-site READS are not blocked here
    r = c.post("/api/sunday/b/kirana/notifications/read-all", headers={"sec-fetch-site": "same-origin"})
    assert r.status_code == 200
    assert c.post("/api/sunday/b/kirana/notifications/read-all").status_code == 200
    assert c.get("/api/sunday/b/kirana/summary", headers={"sec-fetch-site": "cross-site"}).status_code == 200


def test_cross_site_login_is_refused(app):
    r = TestClient(app).post("/api/auth/login", json={"email": RAVI, "password": DEMO_PASSWORD}, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and "set-cookie" not in r.headers


# ───────────── 4. logging: the request line cannot be forged through the path ─────────────

def test_request_log_line_is_valid_json_even_for_a_hostile_path(app, caplog):
    caplog.set_level(logging.INFO, logger="secondseat")
    hostile = '/api/sunday/b/x%22,%22status%22:200,%22admin%22:true%7D%0A%7B%22forged%22:%22line'
    r = TestClient(app).get(hostile)
    assert r.status_code in (401, 404)
    lines = [rec.getMessage() for rec in caplog.records if rec.name == "secondseat" and '"rid"' in rec.getMessage()]
    assert lines, "no request log line"
    line = lines[-1]
    assert "\n" not in line
    parsed = json.loads(line)
    assert parsed["path"].startswith("/api/sunday/b/x\",\"status\"") and "admin" not in parsed and "forged" not in parsed
    assert parsed["status"] == r.status_code


def test_request_log_line_omits_the_query_string(app, caplog):
    caplog.set_level(logging.INFO, logger="secondseat")
    c = login(app, RAVI)
    c.get("/api/sunday/b/kirana/memory", params={"q": TRANSCRIPT})
    blob = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "chawal" not in blob and "4111" not in blob


# ───────────── 5. security headers ─────────────

def test_api_responses_carry_security_headers(app):
    r = TestClient(app).get("/api/sunday/businesses")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["cache-control"] == "no-store"
    assert "default-src 'none'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["content-type"].startswith("application/json")


# ───────────── 6. request-body limits over a real socket (owner decision 4) ─────────────

@pytest.fixture(scope="module")
def server(app):
    import uvicorn
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="warning", access_log=False))
    t = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    assert srv.started
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    t.join(10)
    sock.close()


def _signed_in(base, email):
    c = httpx.Client(base_url=base, timeout=60)
    assert c.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 200
    return c


def test_oversized_json_413_is_readable_by_a_real_client(server):
    body = json.dumps({"question": "x" * (2 * 1024 * 1024)}).encode()
    for _ in range(6):  # a connection reset is intermittent: repeat
        with httpx.Client(base_url=server, timeout=30) as c:
            r = c.post("/api/sunday/b/kirana/ask", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 413
        assert r.json() == {"error": {"code": "request_too_large", "message": "The request body is larger than 1048576 bytes."}}


def test_chunked_oversized_json_413_is_readable_by_a_real_client(server):
    def gen():
        for _ in range(40):
            yield b"x" * 65536
    with httpx.Client(base_url=server, timeout=30) as c:
        r = c.post("/api/sunday/b/kirana/ask", content=gen(), headers={"content-type": "application/json"})
    assert r.status_code == 413 and _err(r)["code"] == "request_too_large"


def test_upload_limits_over_a_real_socket(server, monkeypatch):
    """Under 25 MiB is accepted whole (not truncated); above it the route's own 413; above the 32 MiB transport cap, 413 from
    the middleware. All are JSON with the API error shape and readable by the client."""
    from secondseat.sunday import live as L
    got = []
    monkeypatch.setattr(L, "upload", lambda conn, m, cid_, data: got.append((len(data), data[:4], data[-4:])) or {"bytes": len(data)})
    c = _signed_in(server, FOUNDER)
    cid = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()["id"]
    url = f"/api/sunday/b/wovenwhale/conversations/{cid}/upload"
    hdr = {"content-type": "application/octet-stream"}
    n = 20 * 1024 * 1024
    payload = b"HEAD" + b"\0" * (n - 8) + b"TAIL"
    r = c.post(url, content=payload, headers=hdr)
    assert r.status_code == 200 and r.json() == {"bytes": n} and got == [(n, b"HEAD", b"TAIL")]
    for size, code in ((26 * 1024 * 1024, "too_large"), (33 * 1024 * 1024, "request_too_large")):
        r = c.post(url, content=b"\0" * size, headers=hdr)
        assert r.status_code == 413 and _err(r)["code"] == code, (size, r.status_code)
    assert len(got) == 1
    c.close()


def test_early_refusals_on_the_upload_route_are_readable_by_a_real_client(server):
    """Refused before the body is read (no session, not a member): the client still gets the JSON answer, not a reset."""
    body = b"\0" * (8 * 1024 * 1024)
    hdr = {"content-type": "application/octet-stream"}
    for _ in range(3):
        with httpx.Client(base_url=server, timeout=30) as c:
            r = c.post(f"/api/sunday/b/kirana/conversations/{uuid.uuid4()}/upload", content=body, headers=hdr)
        assert r.status_code == 401 and _err(r)["code"] == "unauthenticated"
    c = _signed_in(server, ANANYA)  # wovenwhale member, not kirana
    r = c.post(f"/api/sunday/b/kirana/conversations/{uuid.uuid4()}/upload", content=body, headers=hdr)
    assert r.status_code == 404 and _err(r)["code"] == "not_found"
    c.close()


def test_nothing_from_an_upload_is_written_to_disk(app, monkeypatch, tmp_path):
    """Uploads are read into memory only: no temp file is created while one is accepted and processed."""
    import builtins
    import tempfile
    opened = []
    real_open = builtins.open

    def spy_open(file, mode="r", *a, **kw):
        if any(m in str(mode) for m in "wax+"):
            opened.append(str(file))
        return real_open(file, mode, *a, **kw)
    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", lambda *a, **kw: opened.append("NamedTemporaryFile"))
    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", lambda *a, **kw: opened.append("SpooledTemporaryFile"))
    monkeypatch.setattr(tempfile, "mkstemp", lambda *a, **kw: opened.append("mkstemp"))
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
    c = login(app, FOUNDER)
    cid = c.post("/api/sunday/b/wovenwhale/conversations", json={"kind": "meeting", "consent": True}).json()["id"]
    r = c.post(f"/api/sunday/b/wovenwhale/conversations/{cid}/upload", content=buf.getvalue(), headers={"content-type": "audio/wav"})
    assert r.status_code in (200, 409, 422, 503), r.text  # whatever the (absent) speech provider says
    assert opened == [], opened


# ───────────── 7. tenant isolation: foreign ids in operation bodies, odd path parameters ─────────────

@pytest.mark.parametrize("body", [
    lambda w: {"kind": "purchase_order_draft", "lines": [{"product_id": w["pid"], "qty_milli": 1000}]},
    lambda w: {"kind": "supplier_message_draft", "lines": [{"product_id": w["pid"], "qty_milli": 1000}]},
    lambda w: {"kind": "purchase_order_draft", "lines": [{"product_id": w["own_pid"], "qty_milli": 1000}], "supplier_id": w["sid"]},
    lambda w: {"kind": "inventory_adjustment", "product_id": w["pid"], "delta_milli": 1000, "reason": "synthetic count"},
], ids=["po_foreign_product", "supplier_msg_foreign_product", "po_foreign_supplier", "adjust_foreign_product"])
def test_foreign_ids_in_operation_bodies_are_refused_without_effect(app, body):
    c = login(app, RAVI)
    w_pid = owner_sql("select id from sd.products where business_id = 'wovenwhale' order by id limit 1")[0][0]
    own = owner_sql("select id from sd.products where business_id = 'kirana' order by id limit 1")[0][0]
    sup = owner_sql("select id from sd.suppliers where business_id = 'wovenwhale' order by id limit 1")
    if sup is None or not sup:
        sup = owner_sql("""insert into sd.suppliers(business_id, name) values ('wovenwhale', 'Synthetic supplier r3') returning id""")
    w = {"pid": w_pid, "own_pid": own, "sid": sup[0][0]}
    before = snapshot()
    r = c.post("/api/sunday/b/kirana/operations", json={**body(w), "idempotency_key": k()})
    assert r.status_code in (404, 422), (r.status_code, r.text)
    assert snapshot() == before
    names = [x[0] for x in owner_sql("select name from sd.products where business_id = 'wovenwhale'")]
    assert not any(n in r.text for n in names)


@pytest.mark.parametrize("biz", ["..", "..%2F..%2Fapi%2Fhealth", "kirana%00", "kirana'--", "%2e%2e"])
def test_traversal_like_business_ids_are_plain_404_and_nul_is_422(app, biz):
    c = login(app, RAVI)
    r = c.get(f"/api/sunday/b/{biz}/summary")
    # a NUL character cannot be stored or compared in Postgres text: 422 (it was an unhandled 500 before round 3)
    assert r.status_code == (422 if "%00" in biz else 404), (biz, r.status_code, r.text)
    assert "Traceback" not in r.text and "sql" not in r.text.lower()


def test_a_nul_character_in_a_body_or_query_is_422_not_500(app):
    c = login(app, RAVI)
    cid = c.post("/api/sunday/b/kirana/conversations", json={"kind": "counter", "consent": True}).json()["id"]
    before = owner_sql("select count(*) from sd.utterances where conversation_id = %s", cid)[0][0]
    r = c.post(f"/api/sunday/b/kirana/conversations/{cid}/utterances",
               json={"text": "do kilo\u0000 chawal", "speaker_role": "customer", "client_key": k()})
    assert r.status_code == 422 and _err(r)["code"] == "invalid_request", (r.status_code, r.text)
    assert "chawal" not in r.text
    assert owner_sql("select count(*) from sd.utterances where conversation_id = %s", cid)[0][0] == before
    r = c.get("/api/sunday/b/kirana/products", params={"q": "ri\x00ce"})
    assert r.status_code == 422, (r.status_code, r.text)


@pytest.mark.parametrize("path", ["/api/sunday/b/kirana/conversations/not-a-uuid", "/api/sunday/b/kirana/conversations/x'%20or%201=1--",
                                  "/api/sunday/b/kirana/decisions/99999999999999999999999"])
def test_malformed_ids_never_produce_a_500_or_sql_text(app, path):
    r = login(app, RAVI).get(path)
    assert r.status_code in (404, 422), (path, r.status_code, r.text)
    low = r.text.lower()
    assert "traceback" not in low and "select " not in low and "psycopg" not in low and "sqlalchemy" not in low


# ───────────── 8. secrets never appear in responses ─────────────

def test_provider_status_and_health_routes_never_return_keys(app, monkeypatch):
    s = get_settings()
    for attr, val in (("sunday_llm_api_key", FAKE_KEY), ("sarvam_api_key", FAKE_SARVAM), ("xai_api_key", FAKE_KEY),
                      ("sunday_cron_token", "synthetic-cron-token-0123456789")):
        monkeypatch.setattr(s, attr, val)
    c = login(app, RAVI)
    for path in ("/api/sunday/intel/llm", "/api/sunday/live/provider", "/api/sunday/live/provider/health", "/api/health",
                 "/api/sunday/health/worker", "/api/sunday/b/kirana/live/usage", "/api/auth/me"):
        r = c.get(path)
        assert r.status_code == 200, (path, r.status_code)
        for secret in (FAKE_KEY, FAKE_SARVAM, "synthetic-cron-token", get_settings().jwt_secret, "password", "localdev"):
            assert secret not in r.text, (path, secret[:10])


def test_cron_endpoint_refuses_a_wrong_token_without_echoing_it(app, monkeypatch):
    monkeypatch.setattr(get_settings(), "sunday_cron_token", "synthetic-cron-token-0123456789")
    r = TestClient(app).post("/api/sunday/internal/scheduled", headers={"x-sunday-cron-token": "synthetic-WRONG-token-xyz"})
    assert r.status_code == 401 and "synthetic" not in r.text
