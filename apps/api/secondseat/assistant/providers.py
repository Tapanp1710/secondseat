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


def get_llm() -> LLMProvider | None:
    s = get_settings()
    choice = s.llm_provider.lower()
    if choice in ("auto", "xai") and s.xai_api_key:
        return LLMProvider("xai", s.xai_model, "https://api.x.ai/v1", s.xai_api_key)
    if choice in ("auto", "gemini") and s.gemini_api_key:
        return LLMProvider("gemini", s.gemini_model, "https://generativelanguage.googleapis.com/v1beta/openai", s.gemini_api_key)
    return None


def llm_info() -> dict:
    p = get_llm()
    return {"provider": p.name if p else "deterministic", "model": p.model if p else "rule-based planner", "configured": p is not None}
