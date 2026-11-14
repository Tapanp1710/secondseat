"""LLM orchestration with a fake provider: tool calls are validated/authorised and traced,
and any provider failure falls back to the deterministic planner. No network, no keys."""
import json

import pytest

from conftest import requires_db

pytestmark = requires_db


class FakeLLM:
    name, model = "fake", "fake-1"

    def __init__(self, script):
        self.script, self.calls = list(script), []

    def chat(self, messages, tools, timeout):
        self.calls.append({"messages": messages, "tools": [t["function"]["name"] for t in tools or []]})
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def _tool_call(name, args, i="c1"):
    return {"content": "", "tool_calls": [{"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


@pytest.fixture(autouse=True)
def _reset_llm_state():
    from secondseat.assistant import orchestrator, providers
    providers._BREAKER.clear(); orchestrator._CACHE.clear()
    yield
    providers._BREAKER.clear(); orchestrator._CACHE.clear()


@pytest.fixture()
def patch_llm(monkeypatch):
    from secondseat.assistant import orchestrator

    def use(fake):
        chain = fake if isinstance(fake, list) else [fake]
        monkeypatch.setattr(orchestrator, "provider_chain", lambda: chain)
        return fake
    return use


def test_llm_tool_round_trip(client_for, patch_llm):
    fake = patch_llm(FakeLLM([_tool_call("get_supplier_status", {"supplier": "Kaveri Weaves"}),
                              {"content": "Kaveri Weaves is the least reliable supplier (grounded)."}]))
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "Who is late?"}).json()
    assert r["provider"] == "fake:fake-1"
    assert [t["tool"] for t in r["tool_calls"]] == ["get_supplier_status"]
    assert r["evidence"], "tool evidence must be returned with the reply"
    tool_msg = fake.calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and "Kaveri" in tool_msg["content"]
    assert "SIMULATED" in fake.calls[0]["messages"][0]["content"]


def test_llm_cannot_use_tools_above_role(client_for, patch_llm):
    fake = patch_llm(FakeLLM([_tool_call("create_decision_review", {"proposal": "Accept 500 units of anything"}),
                              {"content": "done"}]))
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "approve it"}).json()
    assert "create_decision_review" not in fake.calls[0]["tools"]          # not offered
    assert "requires the manager role" in r["tool_calls"][0]["summary"]    # and refused if requested anyway


def test_llm_invalid_arguments_are_rejected(client_for, patch_llm):
    patch_llm(FakeLLM([_tool_call("get_business_metrics", {"days": 9999}), {"content": "ok"}]))
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "metrics"}).json()
    assert r["tool_calls"][0]["summary"] == "invalid arguments"


def test_llm_unknown_tool_is_refused(client_for, patch_llm):
    patch_llm(FakeLLM([_tool_call("run_sql", {"sql": "delete from ss.predictions"}), {"content": "ok"}]))
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "x"}).json()
    assert "unknown tool" in r["tool_calls"][0]["summary"]


def test_provider_failure_falls_back(client_for, patch_llm):
    patch_llm(FakeLLM([TimeoutError("slow")]))
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "Which supplier is least reliable?"}).json()
    assert r["provider"] == "deterministic"
    assert r["tool_calls"][0]["tool"] == "llm" and "deterministic planner" in r["tool_calls"][0]["summary"]
    assert any(t["tool"] == "get_supplier_status" for t in r["tool_calls"])


def test_failed_provider_cools_off_and_is_not_retried(client_for, patch_llm):
    fake = patch_llm(FakeLLM([RuntimeError("503")]))
    c = client_for("analyst")
    c.post("/api/assistant/chat", json={"message": "Which supplier is least reliable?"})
    r = c.post("/api/assistant/chat", json={"message": "Which supplier is least reliable now?"}).json()
    assert len(fake.calls) == 1, "a provider that just failed must not be called again during its cool-off"
    assert any("cooling off" in t["summary"] for t in r["tool_calls"]) and r["provider"] == "deterministic"


def test_identical_llm_question_is_served_from_cache(client_for, patch_llm):
    fake = patch_llm(FakeLLM([{"content": "Grounded answer."}]))
    c = client_for("analyst")
    a = c.post("/api/assistant/chat", json={"message": "How is revenue trending?"}).json()
    b = c.post("/api/assistant/chat", json={"message": "how is  revenue trending?"}).json()
    assert len(fake.calls) == 1 and b["reply"] == a["reply"] and b["tool_calls"][0]["tool"] == "cache"


def test_why_did_we_question_recalls_recorded_decision(client_for):
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "Why did we hold the 200-unit wholesale enquiry for the hero shirt?"}).json()
    assert any(t["tool"] == "recall_decisions" for t in r["tool_calls"])
    assert any(e["table"] == "decisions" for e in r["evidence"]), "the answer must cite the decision record"
    assert "Recorded rationale" in r["reply"]


def test_what_if_demand_shock_is_hypothetical(client_for):
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "What if demand for the Indigo Slub Linen Shirt increases by 20% and Kaveri is 10 days late?"}).json()
    assert r["tool_calls"][0]["tool"] == "simulate_demand_supply_shock"
    assert r["reply"].startswith("Hypothetical")


def test_alerts_question_uses_alert_tool(client_for):
    r = client_for("analyst").post("/api/assistant/chat", json={"message": "Any early warning alerts I should look at?"}).json()
    assert any(t["tool"] == "get_alerts" for t in r["tool_calls"]) and "active alerts" in r["reply"]
