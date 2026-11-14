"""API, authentication, authorisation and database-permission tests."""
import os

import psycopg
import pytest

from conftest import DEMO_PASSWORD, requires_db

pytestmark = requires_db
OWNER_URL = os.environ.get("TEST_OWNER_URL", "postgresql://postgres:localdev@localhost:54330/postgres")


def test_health_is_public(client_for):
    r = client_for(None).get("/api/health")
    assert r.status_code == 200 and r.json()["database"] == "ok"


@pytest.mark.parametrize("path", ["/api/meta", "/api/overview", "/api/ops/sales", "/api/ops/inventory", "/api/memory",
                                  "/api/predictions", "/api/predictions/summary", "/api/decisions/reviews", "/api/admin/audit"])
def test_protected_endpoints_require_session(client_for, path):
    r = client_for(None).get(path)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthenticated"


def test_bad_password_rejected(client_for):
    r = client_for(None).post("/api/auth/login", json={"email": "asha.rao@demo.secondseat.app", "password": "wrong-password"})
    assert r.status_code == 401


def test_forged_token_rejected(client_for):
    import jwt
    c = client_for(None)
    c.cookies.set("ss_session", jwt.encode({"sub": "00000000-0000-0000-0000-000000000000", "role": "executive", "exp": 9999999999},
                                           "guess-" + "y" * 40, algorithm="HS256"))
    assert c.get("/api/auth/me").status_code == 401


def test_session_cookie_is_httponly(app):
    from fastapi.testclient import TestClient
    r = TestClient(app).post("/api/auth/login", json={"email": "guest.viewer@demo.secondseat.app", "password": DEMO_PASSWORD})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc


def test_viewer_is_read_only(client_for):
    c = client_for("viewer")
    assert c.get("/api/overview").status_code == 200
    assert c.post("/api/decisions/review", json={"proposal": "Can we accept 50 units of anything?"}).status_code == 403
    assert c.post("/api/assistant/chat", json={"message": "hello"}).status_code == 403
    assert c.post("/api/scenarios/run", json={"kind": "delivery_commitment", "inputs": {"days": 5}}).status_code == 403
    assert c.get("/api/admin/audit").status_code == 403


def test_analyst_cannot_create_reviews_but_can_chat(client_for):
    c = client_for("analyst")
    assert c.post("/api/decisions/review", json={"proposal": "Can we accept 50 units?"}).status_code == 403
    r = c.post("/api/assistant/chat", json={"message": "Which supplier is least reliable?"})
    assert r.status_code == 200 and r.json()["tool_calls"]


def test_only_executive_reads_admin(client_for):
    assert client_for("manager").get("/api/admin/audit").status_code == 403
    assert client_for("executive").get("/api/admin/audit").status_code == 200


def test_conversations_are_private(client_for):
    a = client_for("analyst").post("/api/assistant/chat", json={"message": "What are the top risks?"}).json()
    other = client_for("manager")
    assert other.get(f"/api/assistant/conversations/{a['conversation_id']}").status_code == 404
    assert other.post("/api/assistant/chat", json={"message": "hi", "conversation_id": a["conversation_id"]}).status_code == 404


def test_validation_errors_are_structured(client_for):
    r = client_for("manager").post("/api/decisions/review", json={"proposal": "x"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_scenarios_never_touch_ledger_or_memory(client_for):
    q = "select (select count(*) from ss.predictions), (select count(*) from ss.prediction_evaluations), (select count(*) from ss.memory_items)"
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        before = db.execute(q).fetchone()
        pid = db.execute("select id from ss.products where sku='SKU-SHR-LIN-001'").fetchone()[0]
    c = client_for("analyst")
    r = c.post("/api/scenarios/run", json={"kind": "order_quantity", "inputs": {"product_id": pid, "quantity": 200, "ship_within_days": 10}})
    assert r.status_code == 200 and r.json()["hypothetical"] is True
    r = c.post("/api/scenarios/run", json={"kind": "promotion", "inputs": {"category": None, "discount_pct": 25, "days": 7}})
    assert r.status_code == 200
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        after = db.execute(q).fetchone()
    assert before == after


@pytest.mark.parametrize("sql", [
    "update ss.predictions set predicted_value = 0",
    "delete from ss.prediction_evaluations",
    "delete from ss.audit_events",
    "update ss.decisions set outcome_status = 'positive'",
    "delete from ss.memory_items",
    "insert into ss.memory_items(id, kind, occurred_at, department, title, description, source_table, source_id) values ('x','event',now(),'x','x','x','x','x')",
])
def test_api_role_cannot_rewrite_history(sql):
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute(sql)


def test_review_analysis_is_frozen(client_for):
    c = client_for("manager")
    r = c.post("/api/decisions/review", json={"proposal": "Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt within 10 days?"})
    assert r.status_code == 200
    rid = r.json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        with pytest.raises(psycopg.Error):
            db.execute("update ss.decision_reviews set recommendation = 'proceed' where id = %s", (rid,))
    f = c.post(f"/api/decisions/reviews/{rid}/final", json={"final_decision": "modified", "note": "Partial acceptance"})
    assert f.status_code == 200 and f.json()["final_decision"] == "modified"
    assert c.post(f"/api/decisions/reviews/{rid}/final", json={"final_decision": "accepted"}).status_code == 409


def test_supabase_client_roles_have_no_access():
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        for role in ("anon", "authenticated"):
            db.execute(f"set role {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("select * from ss.orders limit 1")
            db.execute("reset role")


def test_rls_enabled_on_every_table():
    with psycopg.connect(OWNER_URL) as db:
        missing = db.execute("select tablename from pg_tables where schemaname='ss' and not rowsecurity").fetchall()
    assert missing == []


def test_login_rate_limit():
    from secondseat.auth import RateLimiter
    from secondseat.errors import ApiError
    rl = RateLimiter()
    for _ in range(10):
        rl.check("k", 10)
    with pytest.raises(ApiError):
        rl.check("k", 10)


@pytest.mark.parametrize("path", ["/api/ops/sales?days=30", "/api/ops/fulfilment?days=90", "/api/ops/sales?days=180"])
def test_days_query_param_accepted(client_for, path):
    assert client_for("viewer").get(path).status_code == 200


def test_days_query_param_rejected(client_for):
    r = client_for("viewer").get("/api/ops/sales?days=31")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_new_tables_closed_to_supabase_client_roles():
    with psycopg.connect(OWNER_URL, autocommit=True) as db:
        for role in ("anon", "authenticated"):
            db.execute(f"set role {role}")
            for t in ("alerts", "alert_events", "memory_notes", "decision_review_notes"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    db.execute(f"select 1 from ss.{t} limit 1")
            db.execute("reset role")


def test_single_tenant_boundary_ignores_client_supplied_org(client_for):
    # One deployment serves one organisation; the API never accepts a tenant selector from the client.
    c = client_for("viewer")
    base = c.get("/api/overview").json()
    spoofed = c.get("/api/overview", params={"org_id": "999", "tenant": "other"}, headers={"X-Org-Id": "999"}).json()
    assert spoofed["kpis"] == base["kpis"]
    import re
    from secondseat.main import app
    params = {p for r in app.routes for p in re.findall(r"{(\w+)}", getattr(r, "path", ""))}
    assert not {"org_id", "tenant_id", "organisation_id"} & params


def test_viewer_cannot_write_notes_or_alerts(client_for):
    v = client_for("viewer")
    assert v.post("/api/memory/notes", json={"category": "fact", "title": "abc", "body": "x"}).status_code == 403
    assert v.post("/api/alerts/scan").status_code == 403
    assert v.post("/api/scenarios/compare", json={"kind": "promotion", "variants": [{"inputs": {}}, {"inputs": {}}]}).status_code == 403


def test_internal_errors_do_not_leak_details(client_for, monkeypatch):
    from secondseat.services import ops

    def boom(*a, **k):
        raise RuntimeError("password=hunter2 at db host secret-host")
    monkeypatch.setattr(ops, "risks", boom)
    from fastapi.testclient import TestClient
    from secondseat.main import app
    c = TestClient(app, raise_server_exceptions=False)
    from conftest import DEMO_PASSWORD, USERS
    c.post("/api/auth/login", json={"email": USERS["viewer"], "password": DEMO_PASSWORD})
    r = c.get("/api/ops/risks")
    assert r.status_code == 500 and "hunter2" not in r.text and "secret-host" not in r.text
    assert r.json()["error"]["code"] == "internal_error"


def test_duplicate_check_does_not_reveal_restricted_notes(client_for):
    import uuid
    title, body = f"Board-only note {uuid.uuid4().hex[:8]}", "Confidential pricing direction for next quarter."
    ex = client_for("executive").post("/api/memory/notes", json={"category": "fact", "epistemic_status": "stated", "confidence": 0.5,
                                                                "title": title, "body": body, "min_role": "executive"})
    assert ex.status_code == 200, ex.text
    r = client_for("analyst").post("/api/memory/notes", json={"category": "fact", "epistemic_status": "stated", "confidence": 0.5,
                                                              "title": title, "body": body})
    assert r.status_code == 409
    assert "note:" not in r.text, "the id of a note above the caller's role must not leak"


def test_scenario_inputs_are_size_capped(client_for):
    r = client_for("analyst").post("/api/scenarios/run", json={"kind": "delivery_commitment", "inputs": {"days": 3, "pad": "x" * 3000}})
    assert r.status_code == 422
