"""Provider chain with an optional local model, conversation continuity, saving an answer to
memory, and the revenue / carrier early-warning rules."""
import pytest

from conftest import requires_db
from test_llm_orchestration import FakeLLM, _tool_call


# ───────────────────────── provider chain (no network) ─────────────────────────

@pytest.fixture()
def settings(monkeypatch):
    from secondseat import config
    from secondseat.assistant import providers

    def make(**env):
        for k in ("LLM_PROVIDER", "XAI_API_KEY", "GEMINI_API_KEY", "LOCAL_LLM_BASE_URL", "LOCAL_LLM_MODEL"):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        config.get_settings.cache_clear()
        return providers
    yield make
    config.get_settings.cache_clear()


def test_chain_order_primary_secondary_local(settings):
    p = settings(LLM_PROVIDER="auto", XAI_API_KEY="k1", GEMINI_API_KEY="k2", LOCAL_LLM_BASE_URL="http://localhost:11434/v1/")
    assert [c.name for c in p.provider_chain()] == ["xai", "gemini", "local"]
    local = p.provider_chain()[-1]
    assert local.base_url == "http://localhost:11434/v1" and local.model == "llama3.1:8b"


def test_local_only_and_none(settings):
    p = settings(LLM_PROVIDER="local", LOCAL_LLM_BASE_URL="http://127.0.0.1:11434/v1", LOCAL_LLM_MODEL="qwen2.5:7b")
    assert [(c.name, c.model) for c in p.provider_chain()] == [("local", "qwen2.5:7b")]
    assert p.llm_info()["chain"] == ["local:qwen2.5:7b", "deterministic"]
    p = settings(LLM_PROVIDER="none", LOCAL_LLM_BASE_URL="http://127.0.0.1:11434/v1", GEMINI_API_KEY="k")
    assert p.provider_chain() == [] and p.llm_info()["provider"] == "deterministic"
    p = settings(LLM_PROVIDER="auto")
    assert p.provider_chain() == [], "nothing is called unless it was configured"


@requires_db
def test_failing_primary_falls_through_to_local_model(client_for, monkeypatch):
    from secondseat.assistant import orchestrator, providers
    providers._BREAKER.clear(); orchestrator._CACHE.clear()
    primary = FakeLLM([RuntimeError("quota")]); primary.name = "gemini"
    local = FakeLLM([_tool_call("get_supplier_status", {"supplier": "Kaveri Weaves"}), {"content": "Local answer, grounded."}])
    local.name, local.model = "local", "llama3.1:8b"
    monkeypatch.setattr(orchestrator, "provider_chain", lambda: [primary, local])
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "Which supplier is late?"}).json()
    assert r["provider"] == "local:llama3.1:8b"
    assert "trying next provider" in r["tool_calls"][0]["summary"]
    providers._BREAKER.clear(); orchestrator._CACHE.clear()


# ───────────────────────── conversation continuity ─────────────────────────

@requires_db
def test_conversations_are_listed_resumable_and_private(client_for):
    a, b = client_for("analyst"), client_for("manager")
    r = a.post("/api/assistant/chat", json={"message": "How is Kaveri Weaves doing?"}).json()
    cid = r["conversation_id"]
    a.post("/api/assistant/chat", json={"message": "And its open purchase orders?", "conversation_id": cid})
    mine = a.get("/api/assistant/conversations").json()["items"]
    top = next(x for x in mine if x["id"] == str(cid))
    assert top["messages"] == 4 and top["title"].startswith("How is Kaveri")
    assert all(x["id"] != str(cid) for x in b.get("/api/assistant/conversations").json()["items"]), "never another user's"
    assert b.get(f"/api/assistant/conversations/{cid}").status_code == 404
    msgs = a.get(f"/api/assistant/conversations/{cid}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


@requires_db
def test_answer_can_be_remembered_as_inferred_note_linked_to_its_conversation(client_for):
    import uuid
    a = client_for("analyst")
    r = a.post("/api/assistant/chat", json={"message": "Which supplier is least reliable?"}).json()
    body = {"category": "fact", "epistemic_status": "inferred", "confidence": 0.6,
            "title": f"Assistant answer {uuid.uuid4().hex[:6]}", "body": r["reply"][:3900], "conversation_id": str(r["conversation_id"])}
    n = a.post("/api/memory/notes", json=body)
    assert n.status_code == 200, n.text
    item = n.json()["item"]
    assert item["epistemic_status"] == "inferred"
    import os
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        src = db.execute("select source, source_id from ss.memory_notes where id = %s",
                         (item["id"].split(":", 1)[1],)).fetchone()
    assert src == ("conversation", str(r["conversation_id"]))
    # Someone else's conversation id is refused (no linking notes to private chats).
    other = client_for("manager").post("/api/assistant/chat", json={"message": "hello"}).json()["conversation_id"]
    bad = a.post("/api/memory/notes", json={**body, "title": body["title"] + " x", "conversation_id": str(other)})
    assert bad.status_code == 404


# ───────────────────────── early-warning rules (pure) ─────────────────────────

def test_revenue_drop_rule():
    from secondseat.services.alerts import revenue_drop_signal
    assert revenue_drop_signal(100_000, [100_000, 105_000, 95_000, 100_000]) is None
    assert revenue_drop_signal(90_000, [100_000, 102_000, 98_000, 100_000]) is None, "a 10% dip is not an alert"
    s = revenue_drop_signal(60_000, [100_000, 102_000, 98_000, 100_000])
    assert s and s["severity"] == "high" and s["basis"] == "observed" and "not been established" in s["description"]
    assert revenue_drop_signal(80_000, [100_000, 140_000, 60_000, 100_000]) is None, "noisy weeks need a bigger drop"
    assert revenue_drop_signal(0, [0, 0, 0, 0]) is None


def test_carrier_late_rule():
    from secondseat.services.alerts import carrier_late_signal
    assert carrier_late_signal("X", 20, 15, 200, 10) is None, "too few recent deliveries"
    assert carrier_late_signal("X", 300, 45, 1200, 160) is None, "15% vs 13%: no material rise"
    s = carrier_late_signal("X", 300, 120, 1200, 150)
    assert s and s["domain"] == "fulfilment" and s["severity"] == "high" and s["dedup_key"] == "carrier:X:late"
    assert s["evidence"] and s["recommended_response"] and s["impact"]
