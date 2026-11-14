"""Provider-independent LLM adapter.

xAI (Grok) and Google Gemini both expose OpenAI-compatible chat-completions with
function calling, so one client covers both. Keys stay on the server.
"""
from dataclasses import dataclass

import httpx

from ..config import get_settings


@dataclass
class LLMProvider:
    name: str
    model: str
    base_url: str
    api_key: str

    def chat(self, messages: list[dict], tools: list[dict] | None, timeout: float) -> dict:
        body: dict = {"model": self.model, "messages": messages, "temperature": 0.2}
        if self.name == "gemini":
            body["reasoning_effort"] = "low"  # keeps latency acceptable for voice
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        r = httpx.post(f"{self.base_url}/chat/completions", json=body, timeout=timeout,
                       headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]


# Circuit breaker: after a provider fails it is skipped for a cool-off period, so an
# overloaded or quota-exhausted API is not hammered (and never retried in a loop).
_BREAKER: dict[str, float] = {}
COOL_OFF_S = {"rate_limited": 900.0, "default": 120.0}


def provider_available(p: "LLMProvider") -> bool:
    import time
    return _BREAKER.get(f"{p.name}:{p.model}", 0.0) <= time.monotonic()


def record_failure(p: "LLMProvider", exc: Exception) -> None:
    import time
    status = getattr(getattr(exc, "response", None), "status_code", None)
    kind = "rate_limited" if status in (402, 429) else "default"
    _BREAKER[f"{p.name}:{p.model}"] = time.monotonic() + COOL_OFF_S[kind]


def record_success(p: "LLMProvider") -> None:
    _BREAKER.pop(f"{p.name}:{p.model}", None)


def breaker_state() -> dict:
    import time
    now = time.monotonic()
    return {k: round(v - now) for k, v in _BREAKER.items() if v > now}


def get_secondary_llm(primary: "LLMProvider | None") -> "LLMProvider | None":
    """The other already-configured provider (no new keys, no extra cost) for fallback."""
    s = get_settings()
    if s.llm_provider.lower() == "none":
        return None
    cands = []
    if s.gemini_api_key:
        cands.append(LLMProvider("gemini", s.gemini_model, "https://generativelanguage.googleapis.com/v1beta/openai", s.gemini_api_key))
    if s.xai_api_key:
        cands.append(LLMProvider("xai", s.xai_model, "https://api.x.ai/v1", s.xai_api_key))
    for c in cands:
        if not primary or c.name != primary.name:
            return c
    return None


def get_local_llm() -> "LLMProvider | None":
    """A self-hosted model behind an OpenAI-compatible API. Free to call; only used when configured."""
    s = get_settings()
    if s.llm_provider.lower() == "none" or not s.local_llm_base_url:
        return None
    return LLMProvider("local", s.local_llm_model, s.local_llm_base_url.rstrip("/"), "local")


def provider_chain() -> list["LLMProvider"]:
    """Configured primary → already-configured secondary → local model. The deterministic planner follows."""
    primary = get_llm()
    out: list[LLMProvider] = []
    for p in (primary, get_secondary_llm(primary), get_local_llm()):
        if p and all(p.name != q.name for q in out):
            out.append(p)
    return out


def get_llm() -> LLMProvider | None:
    s = get_settings()
    choice = s.llm_provider.lower()
    if choice == "local":
        return get_local_llm()
    if choice in ("auto", "xai") and s.xai_api_key:
        return LLMProvider("xai", s.xai_model, "https://api.x.ai/v1", s.xai_api_key)
    if choice in ("auto", "gemini") and s.gemini_api_key:
        return LLMProvider("gemini", s.gemini_model, "https://generativelanguage.googleapis.com/v1beta/openai", s.gemini_api_key)
    return None


def llm_info() -> dict:
    chain = provider_chain()
    p = chain[0] if chain else None
    return {"provider": p.name if p else "deterministic", "model": p.model if p else "rule-based planner", "configured": p is not None,
            "chain": [f"{c.name}:{c.model}" for c in chain] + ["deterministic"], "cooling_off": breaker_state()}
