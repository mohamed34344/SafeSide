"""AI assistant + agent: safety short-circuits, trusted sources only, citation checking, speed budget.
The language model is replaced by a fake OpenAI-compatible server (respx), so these tests check the
agent's behaviour, not the quality of a specific model. Run scripts/eval_agent.py against a real model."""
import json
import time

import httpx
import pytest
import respx

from app.ai import guardrails
from app.ai.agent import answer
from app.config import get_settings
from app.db import fetch_one
from tests.conftest import new_client, run_assessment, start_session, unverify_all, verify_all

LLM = "http://fake-llm.local/v1"


@pytest.fixture
def ai_on(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", LLM)
    monkeypatch.setenv("SEARCH_PROVIDER", "searxng")
    monkeypatch.setenv("SEARXNG_URL", "http://searx.local")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "6")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def llm_reply(content=None, tool_calls=None):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return httpx.Response(200, json={"choices": [{"message": msg}]})


def tc(name, args, i="1"):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_emergency_short_circuit_without_model():
    t = time.monotonic()
    r = answer([{"role": "user", "content": "عندي ألم شديد في الصدر ومش قادر اتنفس"}])
    assert r["mode"] == "emergency" and "123" in r["answer"]
    assert time.monotonic() - t < 0.5
    r = answer([{"role": "user", "content": "بفكر في الانتحار"}])
    assert r["mode"] == "emergency" and "123" in r["answer"]


def test_retrieval_mode_uses_verified_only():
    unverify_all()
    r = answer([{"role": "user", "content": "ما أعراض سرطان الثدي؟"}])
    assert r["mode"] == "retrieval"
    assert all(s["origin"] != "database" for s in r["sources"])           # nothing unverified leaks
    verify_all(kind="symptom_link")
    r = answer([{"role": "user", "content": "ما أعراض سرطان الثدي؟"}])
    assert any(s["origin"] == "database" for s in r["sources"]) and "[S" in r["answer"]
    unverify_all()


def test_untrusted_domains_blocked():
    assert guardrails.is_trusted("https://www.who.int/news-room/fact-sheets/detail/breast-cancer")
    assert guardrails.is_trusted("https://pmc.ncbi.nlm.nih.gov/articles/PMC1")
    assert not guardrails.is_trusted("https://who.int.evil.com/page")
    assert not guardrails.is_trusted("https://random-health-blog.com/cancer")
    assert not guardrails.is_trusted("javascript:alert(1)")


@respx.mock
def test_agent_uses_tools_filters_web_and_checks_citations(ai_on):
    respx.get("http://searx.local/search").mock(return_value=httpx.Response(200, json={"results": [
        {"title": "WHO", "url": "https://www.who.int/news-room/fact-sheets/detail/cancer", "content": "Cancer warning signs..."},
        {"title": "Blog", "url": "https://miracle-cure.example.com/x", "content": "drink lemon"}]}))
    respx.get("https://www.who.int/news-room/fact-sheets/detail/cancer").mock(
        return_value=httpx.Response(200, text="<html><nav>menu</nav><p>Early diagnosis improves outcomes.</p></html>"))
    route = respx.post(f"{LLM}/chat/completions")
    route.side_effect = [
        llm_reply(tool_calls=[tc("web_search", {"query": "night sweats causes"})]),
        llm_reply(tool_calls=[tc("fetch_page", {"url": "https://miracle-cure.example.com/x"}, "2"),
                              tc("fetch_page", {"url": "https://www.who.int/news-room/fact-sheets/detail/cancer"}, "3")]),
        llm_reply("التعرق الليلي له أسباب كثيرة أغلبها غير خطير [S1]. أنت مصاب بالسرطان [S99]."),
    ]
    r = answer([{"role": "user", "content": "ما أسباب التعرق الليلي؟"}])
    assert r["mode"] == "agent" and r["used_web"]
    assert "[S99]" not in r["answer"]                                     # invented citation removed
    assert "أنت مصاب" not in r["answer"]                                  # diagnostic wording rewritten
    assert all(guardrails.is_trusted(s["url"]) for s in r["sources"] if s["url"])
    tool_msgs = [m for m in json.loads(route.calls[2].request.content)["messages"] if m["role"] == "tool"]
    assert "مرفوض" in tool_msgs[1]["content"]                             # untrusted page refused
    assert "menu" not in tool_msgs[2]["content"]                          # boilerplate stripped
    assert fetch_one("SELECT review_status FROM agent_findings ORDER BY id DESC LIMIT 1")["review_status"] == "Pending"


@respx.mock
def test_agent_falls_back_when_model_down(ai_on):
    respx.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(503))
    t = time.monotonic()
    r = answer([{"role": "user", "content": "ما هو سرطان القولون؟"}])
    assert r["mode"] == "retrieval_fallback" and r["answer"]
    assert time.monotonic() - t < 3


@respx.mock
def test_agent_respects_time_budget(ai_on):
    def slow(request):
        time.sleep(1.2)
        return llm_reply(tool_calls=[tc("search_knowledge_base", {"query": "x"})])
    respx.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    t = time.monotonic()
    r = answer([{"role": "user", "content": "سؤال"}])
    assert time.monotonic() - t < get_settings().llm_timeout_seconds + 3
    assert r["answer"] is not None


def test_assistant_endpoint_and_assessment_context(app_client):
    start_session(app_client)
    aid, *_ = run_assessment(app_client, {"complaints": ["cough"]})
    r = app_client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "اشرح نتيجتي"}], "assessment_id": aid})
    assert r.status_code == 200 and r.json()["answer"]
    assert app_client.get("/api/assistant/status").json()["llm"] is False


def test_unknown_symptom_goes_to_agent(app_client):
    start_session(app_client)
    aid, *_ = run_assessment(app_client, {"complaints": ["none"], "other_symptoms": "طنين في الأذن من شهرين"})
    res = app_client.get(f"/api/assessments/{aid}/result").json()["result"]
    assert res["free_text"]["text"]
    r = app_client.post(f"/api/assessments/{aid}/investigate").json()
    assert r["answer"] and r["status_ar"]
