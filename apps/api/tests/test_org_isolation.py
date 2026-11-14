"""Physical multi-organisation isolation: one deployment, one database per organisation.

The second organisation (``wovenwhale``) is enabled by DATABASE_URL_WOVENWHALE. Tests that need its data skip
unless that database is reachable and seeded with app users; the default-configuration tests always run.
"""
import os
import time

import jwt
import pytest

from conftest import DEMO_PASSWORD, USERS, requires_db

pytestmark = requires_db

WW_URL = os.environ.get("DATABASE_URL_WOVENWHALE", "postgresql://ss_api:localdev@localhost:54330/wovenwhale")
WW_USERS = {"executive": "ceo@wovenwhale.demo.secondseat.app", "manager": "ops@wovenwhale.demo.secondseat.app",
            "analyst": "analyst@wovenwhale.demo.secondseat.app", "viewer": "viewer@wovenwhale.demo.secondseat.app"}


def _ww_ready() -> bool:
    try:
        import psycopg
        with psycopg.connect(WW_URL, connect_timeout=3) as c:
            return c.execute("select count(*) from ss.app_users where email like '%@wovenwhale.demo.secondseat.app'").fetchone()[0] >= 4 \
                and c.execute("select count(*) from ss.orders").fetchone()[0] > 0
    except Exception:
        return False


def _ww_reachable() -> bool:
    try:
        import psycopg
        with psycopg.connect(WW_URL, connect_timeout=3) as c:
            return c.execute("select 1 from ss.org_settings limit 1") is not None
    except Exception:
        return False


requires_ww = pytest.mark.skipif(not _ww_ready(), reason="wovenwhale database not reachable or not seeded yet")
requires_ww_db = pytest.mark.skipif(not _ww_reachable(), reason="wovenwhale database not reachable")


@pytest.fixture()
def settings():
    from secondseat.config import get_settings
    return get_settings()


@pytest.fixture()
def ww_on(settings, monkeypatch):
    monkeypatch.setattr(settings, "database_url_wovenwhale", WW_URL)
    yield


@pytest.fixture()
def ww_off(settings, monkeypatch):
    monkeypatch.setattr(settings, "database_url_wovenwhale", None)
    yield


def _login(app, org: str | None, role: str):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    body = {"email": (WW_USERS if org == "wovenwhale" else USERS)[role], "password": DEMO_PASSWORD}
    if org:
        body["org"] = org
    r = c.post("/api/auth/login", json=body)
    assert r.status_code == 200, r.text
    return c


def _claims(c) -> dict:
    return jwt.decode(c.cookies.get("ss_session"), options={"verify_signature": False})


# ───────────────────────── default configuration (env var unset) ─────────────────────────

def test_registry_has_only_default_org_without_env(app, ww_off):
    from secondseat import orgs
    from fastapi.testclient import TestClient
    assert list(orgs.available()) == ["saanjh"]
    c = TestClient(app)
    pub = c.get("/api/auth/orgs").json()
    assert pub["default"] == "saanjh" and [o["key"] for o in pub["orgs"]] == ["saanjh"]
    r = c.post("/api/auth/login", json={"email": WW_USERS["analyst"], "password": DEMO_PASSWORD, "org": "wovenwhale"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_org"
    assert c.get("/api/auth/demo-accounts", params={"org": "wovenwhale"}).status_code == 404


def test_default_login_and_meta_unchanged(app, ww_off):
    c = _login(app, None, "viewer")
    assert _claims(c)["org"] == "saanjh"
    m = c.get("/api/meta").json()
    assert m["org"]["key"] == "saanjh" and len(m["orgs"]) == 1 and m["orgs"][0]["name"] == m["org"]["name"]
    assert c.get("/api/auth/me").json()["org"] == "saanjh"


def test_unknown_or_malformed_org_rejected_without_detail(app, ww_off):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    for org in ("nope", "../postgres", "SAANJH", "wovenwhale"):
        r = c.post("/api/auth/login", json={"email": USERS["viewer"], "password": DEMO_PASSWORD, "org": org})
        assert r.status_code == 404 and r.json()["error"] == {"code": "unknown_org", "message": "Unknown organisation."}
        assert c.get("/api/auth/demo-accounts", params={"org": org}).status_code == 404


def test_token_without_org_claim_means_default_org(app, settings, ww_off):
    """Sessions issued before multi-org (no `org` claim) keep working on the default organisation."""
    c = _login(app, None, "viewer")
    cl = _claims(c)
    legacy = jwt.encode({k: v for k, v in cl.items() if k != "org"}, settings.jwt_secret, algorithm="HS256")
    from fastapi.testclient import TestClient
    c2 = TestClient(app)
    c2.cookies.set("ss_session", legacy)
    me = c2.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["org"] == "saanjh"


def test_edited_or_forged_org_claim_fails_signature(app, ww_on):
    c = _login(app, None, "viewer")
    token = c.cookies.get("ss_session")
    cl = _claims(c)
    from fastapi.testclient import TestClient
    # Re-signed with a guessed secret.
    forged = jwt.encode({**cl, "org": "wovenwhale"}, "guess-" + "z" * 40, algorithm="HS256")
    # Payload edited in place, original signature kept.
    import base64
    import json
    head, _, sig = token.split(".")
    body = base64.urlsafe_b64encode(json.dumps({**cl, "org": "wovenwhale"}).encode()).decode().rstrip("=")
    for bad in (forged, f"{head}.{body}.{sig}"):
        x = TestClient(app)
        x.cookies.set("ss_session", bad)
        assert x.get("/api/auth/me").status_code == 401
        assert x.get("/api/overview").status_code == 401


def test_signed_claim_for_unconfigured_org_is_rejected(app, settings, ww_off):
    c = _login(app, None, "viewer")
    tok = jwt.encode({**_claims(c), "org": "wovenwhale"}, settings.jwt_secret, algorithm="HS256")
    from fastapi.testclient import TestClient
    x = TestClient(app)
    x.cookies.set("ss_session", tok)
    assert x.get("/api/auth/me").status_code == 401
    assert x.get("/api/health").status_code == 200, "a stale cookie never breaks public routes"


def test_client_supplied_org_is_ignored_on_authenticated_routes(app, ww_on):
    c = _login(app, None, "viewer")
    base = c.get("/api/meta").json()["org"]
    for kw in ({"params": {"org": "wovenwhale"}}, {"headers": {"X-Org": "wovenwhale", "X-Org-Id": "wovenwhale"}}):
        assert c.get("/api/meta", **kw).json()["org"] == base
        assert c.get("/api/overview", **kw).json()["kpis"] == c.get("/api/overview").json()["kpis"]


def test_rate_limit_keys_are_per_org_and_user():
    from secondseat.auth import user_key
    assert user_key({"id": "u1", "org": "wovenwhale"}) != user_key({"id": "u1", "org": "saanjh"})
    assert user_key({"id": "u1"}) == "saanjh:u1"


@requires_ww_db
def test_cache_scope_separates_databases(ww_on):
    from secondseat.db import connect, org_scope
    with connect("saanjh") as a, connect("wovenwhale") as b:
        assert org_scope(a) == "saanjh" and org_scope(b) == "wovenwhale"


# ───────────────────────── two organisations (needs the seeded wovenwhale database) ─────────────────────────

@requires_ww
def test_login_per_org_and_meta(app, ww_on):
    s, w = _login(app, None, "viewer"), _login(app, "wovenwhale", "viewer")
    assert _claims(w)["org"] == "wovenwhale" and _claims(s)["org"] == "saanjh"
    ms, mw = s.get("/api/meta").json(), w.get("/api/meta").json()
    assert ms["org"]["key"] == "saanjh" and mw["org"]["key"] == "wovenwhale"
    assert ms["org"]["name"] != mw["org"]["name"]
    assert {o["key"] for o in mw["orgs"]} == {"saanjh", "wovenwhale"}
    # A Saanjh account does not exist in the WovenWhale database and vice versa.
    from fastapi.testclient import TestClient
    x = TestClient(app)
    assert x.post("/api/auth/login", json={"email": USERS["viewer"], "password": DEMO_PASSWORD, "org": "wovenwhale"}).status_code == 401
    assert x.post("/api/auth/login", json={"email": WW_USERS["viewer"], "password": DEMO_PASSWORD}).status_code == 401


@requires_ww
def test_demo_accounts_per_org(app, ww_on):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    ww = c.get("/api/auth/demo-accounts", params={"org": "wovenwhale"}).json()
    sa = c.get("/api/auth/demo-accounts").json()
    assert {a["email"] for a in ww} >= set(WW_USERS.values())
    assert not {a["email"] for a in ww} & {a["email"] for a in sa}


@requires_ww
def test_org_a_token_never_reads_org_b(app, ww_on):
    s, w = _login(app, None, "analyst"), _login(app, "wovenwhale", "analyst")
    assert s.get("/api/overview").json()["kpis"] != w.get("/api/overview").json()["kpis"]
    cid = s.post("/api/assistant/chat", json={"message": "Which supplier is least reliable?"}).json()["conversation_id"]
    assert s.get(f"/api/assistant/conversations/{cid}").status_code == 200
    assert w.get(f"/api/assistant/conversations/{cid}").status_code == 404
    assert w.post("/api/assistant/chat", json={"message": "hi", "conversation_id": cid}).status_code == 404
    # A correctly signed token naming the other org with this org's user id: the user does not exist there.
    from secondseat.config import get_settings
    tok = jwt.encode({**_claims(s), "org": "wovenwhale"}, get_settings().jwt_secret, algorithm="HS256")
    from fastapi.testclient import TestClient
    x = TestClient(app)
    x.cookies.set("ss_session", tok)
    assert x.get("/api/auth/me").status_code == 401


@requires_ww
def test_in_process_caches_are_keyed_by_org(app, ww_on):
    from secondseat.services import ops
    s, w = _login(app, None, "viewer"), _login(app, "wovenwhale", "viewer")
    a = s.get("/api/ops/sales", params={"days": 30}).json()
    b = w.get("/api/ops/sales", params={"days": 30}).json()
    a2 = s.get("/api/ops/sales", params={"days": 30}).json()
    assert a["totals"] != b["totals"] and a2 == a
    scopes = {k[0] for k in ops._CACHE}
    assert {"saanjh", "wovenwhale"} <= scopes


@requires_ww
def test_audit_events_stay_in_the_orgs_own_database(app, ww_on):
    import psycopg
    marker = f"probe-{int(time.time() * 1000)}@nowhere.example"
    from fastapi.testclient import TestClient
    TestClient(app).post("/api/auth/login", json={"email": marker, "password": "x", "org": "wovenwhale"})
    with psycopg.connect(WW_URL) as ww, psycopg.connect(os.environ["DATABASE_URL"]) as sa:
        q = "select count(*) from ss.audit_events where actor = %s"
        assert ww.execute(q, (marker,)).fetchone()[0] == 1
        assert sa.execute(q, (marker,)).fetchone()[0] == 0


@requires_ww
def test_scheduled_scan_covers_every_org(app, ww_on, settings, monkeypatch):
    monkeypatch.setattr(settings, "alert_scan_token", "t" * 32)
    from fastapi.testclient import TestClient
    r = TestClient(app).post("/api/internal/alerts/scan", headers={"x-scan-token": "t" * 32})
    assert r.status_code == 200
    body = r.json()
    assert set(body["orgs"]) == {"saanjh", "wovenwhale"} and all("error" not in v for v in body["orgs"].values())
    assert "detected" in body, "the default org's result stays at the top level for existing schedulers"
