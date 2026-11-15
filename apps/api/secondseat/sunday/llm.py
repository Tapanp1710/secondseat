"""Optional LLM adapter for Sunday meeting summaries. None by default.

Used ONLY to rewrite the summary bullets; decisions, action items, owners and deadlines always come from the rule-based
extractor. The only provider is an OpenAI-compatible endpoint the operator runs themselves (LOCAL_LLM_BASE_URL, e.g. Ollama),
so there is no paid API call. Disabled when LLM_PROVIDER=none. Any failure or implausible reply falls back to the
rule-based summary, and the result's `method` says which one produced the text.
"""
from __future__ import annotations

import json
import re
import urllib.request

RULE_METHOD = "rule-based-v2"
_NUM = re.compile(r"\d[\d,\.]*")


class LocalProvider:
    def __init__(self, base_url: str, model: str, timeout: float = 20.0):
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout
        self.method = f"llm:{model}"

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({"model": self.model, "temperature": 0, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
        req = urllib.request.Request(self.base_url + "/chat/completions", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 - operator-configured endpoint
            return json.loads(r.read().decode())["choices"][0]["message"]["content"]


def get_provider(settings=None):
    """The configured provider, or None (the default)."""
    if settings is None:
        from ..config import get_settings
        settings = get_settings()
    if (settings.llm_provider or "").lower() == "none" or not settings.local_llm_base_url:
        return None
    return LocalProvider(settings.local_llm_base_url, settings.local_llm_model, settings.llm_timeout_s)


def _valid(lines, source: str) -> bool:
    if not 1 <= len(lines) <= 6 or any(not 3 <= len(x) <= 400 for x in lines):
        return False
    src = {n.strip(".,") for n in _NUM.findall(source)}
    return all(n.strip(".,") in src for x in lines for n in _NUM.findall(x))  # no number that is not in the source


def rewrite_summary(items: list[str], provider=None) -> tuple[list[str], str]:
    """Return (summary lines, method). With no provider, or on any failure, the rule-based lines and RULE_METHOD."""
    if provider is None:
        provider = get_provider()
    if provider is None or not items:
        return items, RULE_METHOD
    try:
        out = provider.complete(
            "Rewrite these meeting summary bullets so they read clearly. Keep every fact, number and the speaker in brackets. "
            "Add nothing new. Reply with one bullet per line, no numbering.", "\n".join(items))
        lines = [re.sub(r"^[-*•\s]+", "", l).strip() for l in out.splitlines() if l.strip()]
        if _valid(lines, " ".join(items)):
            return lines, provider.method
    except Exception:  # network, timeout, bad JSON: never break analysis
        pass
    return items, RULE_METHOD
