"""Sunday LLM provider layer: each implemented provider against mocked HTTP (success, 401, 429, timeout, 5xx, bad JSON),
bounded retries, fallback chain, per-task models, grounding validation and that no key ever appears in status or errors.
No real network call is made: every provider gets an httpx.MockTransport client."""
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from secondseat.sunday import llm as L

SECRET = "sk-test-SECRET-0123456789"
OK_BODIES = {
    "local": {"choices": [{"message": {"role": "assistant", "content": "hello"}}]},
    "openai_compatible": {"choices": [{"message": {"role": "assistant", "content": "hello"}}]},
    "xai": {"choices": [{"message": {"role": "assistant", "content": "hello"}}]},
    "gemini": {"candidates": [{"content": {"role": "model", "parts": [{"text": "hel"}, {"text": "lo"}]}}]},
    "anthropic": {"id": "msg_1", "type": "message", "role": "assistant", "content": [{"type": "text", "text": "hello"}], "stop_reason": "end_turn"},
}
BASES = {"local": "http://127.0.0.1:11434/v1", "openai_compatible": "https://llm.example.test/v1", "xai": None, "gemini": None, "anthropic": None}


def mk(name, handler, retries=1, key=SECRET):
    seen = []

    def h(req):
        seen.append(req)
        return handler(req)
    p = L.HTTPProvider(name, "model-x", key, BASES[name], timeout=2, max_tokens=100, max_retries=retries, backoff_s=0,
                       client=httpx.Client(transport=httpx.MockTransport(h)))
    return p, seen


@pytest.fixture(autouse=True)
def _reset():
    L.reset_usage()
    yield


@pytest.mark.parametrize("name", list(OK_BODIES))
def test_success_request_shape(name):
    p, seen = mk(name, lambda r: httpx.Response(200, json=OK_BODIES[name]))
    assert p.complete("SYS", "USER") == "hello" and p.method == "llm:model-x"
    req = seen[0]
    body = json.loads(req.content)
    if name in ("local", "openai_compatible", "xai"):
        assert str(req.url).endswith("/chat/completions")
        assert req.headers["authorization"] == f"Bearer {SECRET}"
        assert body["model"] == "model-x" and body["messages"][0] == {"role": "system", "content": "SYS"} and body["max_tokens"] == 100
        if name == "xai":
            assert str(req.url) == "https://api.x.ai/v1/chat/completions"
    elif name == "gemini":
        assert str(req.url) == "https://generativelanguage.googleapis.com/v1beta/models/model-x:generateContent"
        assert req.headers["x-goog-api-key"] == SECRET and "key=" not in str(req.url)
        assert body["systemInstruction"]["parts"][0]["text"] == "SYS" and body["contents"][0]["parts"][0]["text"] == "USER"
        assert body["generationConfig"]["maxOutputTokens"] == 100
    else:
        assert str(req.url) == "https://api.anthropic.com/v1/messages"
        assert req.headers["x-api-key"] == SECRET and req.headers["anthropic-version"] == L.ANTHROPIC_VERSION
        assert body["system"] == "SYS" and body["messages"] == [{"role": "user", "content": "USER"}] and body["max_tokens"] == 100
    st = L.llm_status(SimpleNamespace())
    assert st["calls"] == 1 and st["successes"] == 1 and st["failures"] == 0


def test_local_without_key_sends_no_authorization():
    p, seen = mk("local", lambda r: httpx.Response(200, json=OK_BODIES["local"]), key=None)
    p.complete("s", "u")
    assert "authorization" not in seen[0].headers


@pytest.mark.parametrize("name", list(OK_BODIES))
def test_401_fails_at_once_without_retry_and_without_the_key(name):
    p, seen = mk(name, lambda r: httpx.Response(401, json={"error": {"message": f"bad key {SECRET}"}}), retries=2)
    with pytest.raises(L.LLMError) as e:
        p.complete("s", "u")
    assert e.value.kind == "auth" and len(seen) == 1 and SECRET not in str(e.value) and SECRET not in repr(p)


@pytest.mark.parametrize("name", list(OK_BODIES))
def test_429_is_retried_a_bounded_number_of_times(name):
    p, seen = mk(name, lambda r: httpx.Response(429, json={}), retries=1)
    with pytest.raises(L.LLMError) as e:
        p.complete("s", "u")
    assert e.value.kind == "rate_limited" and len(seen) == 2
    assert L.llm_status(SimpleNamespace())["failures_by_kind"] == {"rate_limited": 2}


@pytest.mark.parametrize("name", list(OK_BODIES))
def test_timeout_then_success(name):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(200, json=OK_BODIES[name])
    p, seen = mk(name, h, retries=1)
    assert p.complete("s", "u") == "hello" and calls["n"] == 2


@pytest.mark.parametrize("name", list(OK_BODIES))
def test_timeout_exhausts_retries(name):
    def h(req):
        raise httpx.ConnectTimeout("slow", request=req)
    p, _ = mk(name, h, retries=0)
    with pytest.raises(L.LLMError) as e:
        p.complete("s", "u")
    assert e.value.kind == "timeout"


@pytest.mark.parametrize("name", list(OK_BODIES))
@pytest.mark.parametrize("resp", [httpx.Response(200, content=b"<html>not json"), httpx.Response(200, json={"unexpected": True}),
                                  httpx.Response(200, json={"choices": []}), httpx.Response(200, json=[1, 2])])
def test_bad_json_is_a_bad_response_and_not_retried(name, resp):
    p, seen = mk(name, lambda r: resp, retries=2)
    with pytest.raises(L.LLMError) as e:
        p.complete("s", "u")
    assert e.value.kind == "bad_response" and len(seen) == 1


def test_5xx_retried_then_http_error():
    p, seen = mk("openai_compatible", lambda r: httpx.Response(503), retries=2)
    with pytest.raises(L.LLMError) as e:
        p.complete("s", "u")
    assert e.value.kind == "http" and e.value.status == 503 and len(seen) == 3
    p, seen = mk("openai_compatible", lambda r: httpx.Response(400), retries=2)
    with pytest.raises(L.LLMError):
        p.complete("s", "u")
    assert len(seen) == 1


def test_chain_falls_back_and_reports_the_answering_model():
    a, _ = mk("anthropic", lambda r: httpx.Response(401))
    g = L.HTTPProvider("gemini", "gem-fast", SECRET, None, backoff_s=0,
                       client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK_BODIES["gemini"]))))
    ch = L.ChainProvider([a, g])
    assert ch.complete("s", "u") == "hello" and ch.method == "llm:gem-fast"
    lines, method = L.rewrite_summary(["The price stays at ₹1,899. (Ananya)"], L.ChainProvider([a]))
    assert method == L.RULE_METHOD and lines == ["The price stays at ₹1,899. (Ananya)"]


def S(**kw):
    base = dict(llm_provider="auto", local_llm_base_url=None, local_llm_model="llama3.1:8b", llm_timeout_s=20.0,
                xai_api_key=None, xai_model="grok-x", gemini_api_key=None, gemini_model="gemini-x")
    base.update(kw)
    return SimpleNamespace(**base)


def test_configuration_and_per_task_models():
    assert L.provider_for("reasoning", S()) is None
    assert L.provider_for("reasoning", S(sunday_llm_provider="none")) is None
    assert L.provider_for("reasoning", S(sunday_llm_provider="openai_compatible", sunday_llm_model="m")) is None  # no key/base
    assert L.provider_for("reasoning", S(sunday_llm_provider="anthropic", sunday_llm_api_key=SECRET)) is None  # no model named
    s = S(sunday_llm_provider="openai_compatible", sunday_llm_api_key=SECRET, sunday_llm_base_url="https://x.test/v1",
          sunday_llm_model="big", sunday_llm_fast_model="small", sunday_llm_fallback_provider="xai", sunday_llm_fallback_model="grok-mini",
          xai_api_key=SECRET)
    assert L.model_for("reasoning", s) == "big"
    assert {L.model_for(t, s) for t in ("summary", "extraction", "classification")} == {"small"}
    ch = L.provider_for("summary", s)
    assert [(p.name, p.model) for p in ch.providers] == [("openai_compatible", "small"), ("xai", "grok-mini")]
    # xai/gemini reuse the parent app's keys and models when no Sunday-specific value is set
    g = L.provider_for("reasoning", S(sunday_llm_provider="gemini", gemini_api_key=SECRET))
    assert [(p.name, p.model) for p in g.providers] == [("gemini", "gemini-x")]
    with pytest.raises(ValueError):
        L.model_for("poetry", s)
    st = L.llm_status(s)
    dumped = json.dumps(st)
    assert SECRET not in dumped and "x.test" not in dumped
    assert st["provider"] == "openai_compatible" and st["configured"] and st["models"]["reasoning"] == "big" and st["models"]["summary"] == "small"
    assert st["fallback"] == {"provider": "xai", "configured": True, "model": "grok-mini"}
    assert L.llm_status(S())["configured"] is False


def test_legacy_summary_provider_is_kept():
    assert L.get_provider(S()) is None
    p = L.get_provider(S(local_llm_base_url="http://127.0.0.1:11434/v1", local_llm_model="m", llm_timeout_s=1))
    assert p.method == "llm:m" and p.name == "local"
    assert L.get_provider(S(llm_provider="none", local_llm_base_url="http://127.0.0.1:11434/v1")) is None
    assert L.get_provider(S(sunday_llm_provider="none", local_llm_base_url="http://127.0.0.1:11434/v1")) is None  # explicit off wins


class Out(BaseModel):
    answer: str
    figures: list[float] = []


def test_structured_output_validation():
    facts = {"revenue": "₹1,899.50", "orders": 12}
    assert L.validate_structured('{"answer": "Revenue was ₹1,899.50 from 12 orders"}', Out, facts).answer.startswith("Revenue")
    assert L.validate_structured('```json\n{"answer": "12 orders", "figures": [12]}\n```', Out, facts) is not None
    assert L.validate_structured('{"answer": "Revenue was ₹2,400"}', Out, facts) is None          # fabricated number
    assert L.validate_structured('{"answer": "ok", "figures": [13]}', Out, facts) is None         # fabricated figure
    assert L.validate_structured("not json at all", Out, facts) is None
    assert L.validate_structured('{"text": "wrong schema"}', Out, facts) is None
    assert L.validate_structured(None, Out, facts) is None
    assert L.llm_status(S())["rejected_replies"] == 5


def test_grounding_normalises_numbers():
    assert L.grounded("₹1,899 and 12.50%", {"a": 1899, "b": "12.5"})
    assert not L.grounded("₹1,900", {"a": 1899})
    assert L.grounded("no numbers here", {})
