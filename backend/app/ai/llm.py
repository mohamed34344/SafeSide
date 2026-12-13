"""Client for any OpenAI-compatible chat endpoint (Ollama, vLLM, LM Studio, Groq, OpenRouter...).
Recommended open-weight models with good Arabic: Qwen2.5/Qwen3 Instruct (14B+), Llama-3.3-70B, Command-R7B-Arabic."""
from __future__ import annotations

import time

import httpx

from ..config import get_settings


class LLMError(RuntimeError):
    pass


def chat(messages: list[dict], tools: list[dict] | None = None, timeout: float | None = None,
         temperature: float = 0.2) -> dict:
    s = get_settings()
    if not s.llm_base_url:
        raise LLMError("LLM not configured")
    payload = {"model": s.llm_model, "messages": messages, "temperature": temperature, "max_tokens": 900}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    headers = {"Authorization": f"Bearer {s.llm_api_key}"} if s.llm_api_key else {}
    url = s.llm_base_url.rstrip("/") + "/chat/completions"
    last = None
    for attempt in range(2):                            # one retry for transient errors
        try:
            r = httpx.post(url, json=payload, headers=headers, timeout=timeout or s.llm_timeout_seconds)
            if r.status_code >= 500 and attempt == 0:
                time.sleep(0.5)
                continue
            r.raise_for_status()
            return r.json()["choices"][0]["message"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            last = e
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500:
                break
    raise LLMError(str(last))
