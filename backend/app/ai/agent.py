"""SafeSide AI assistant + research agent.

Pipeline for every message:
 1. deterministic emergency / self-harm check -> fixed safe reply, no model call
 2. retrieval from the platform database (usable evidence only) -> numbered sources [S1..]
 3. if an LLM is configured: tool-using agent loop (search_knowledge_base, web_search,
    fetch_page — web limited to TRUSTED_DOMAINS), bounded by AGENT_MAX_STEPS and a time budget
 4. citation check: only [S#] that exist survive; uncited answers get the retrieved sources attached
 5. output sanitiser (no diagnostic wording) + disclaimer
 6. anything learned from the web is stored as an agent_finding with status Pending for doctor review
Without an LLM the assistant still answers from the database (retrieval mode).
"""
from __future__ import annotations

import json
import logging
import re
import time

from ..config import get_settings
from ..db import fetch_all, jsonb, tx
from ..engine.kb import get_kb
from ..engine.questions import match_free_text, norm_ar
from . import llm
from .guardrails import DISCLAIMER, EMERGENCY_REPLY, SELF_HARM_REPLY, detect_emergency, is_trusted, sanitize_output
from .search import fetch_page, web_search

log = logging.getLogger("safeside.ai")

SYSTEM_PROMPT = """أنت "مساعد SafeSide"، مساعد توعية صحية باللغة العربية المبسطة داخل منصة للتقييم المبدئي والتوعية بالسرطان في مصر.
قواعد إلزامية:
1. لا تشخّص أبدًا. لا تقل "أنت مصاب" أو "أنت سليم" أو "تشخيصك". استخدم: "قد يستدعي التحقق"، "من الأسباب المحتملة".
2. اعتمد فقط على المصادر المرقمة [S1]، [S2]... المعطاة لك أو التي تحصل عليها من الأدوات، واذكر رقم المصدر بعد كل معلومة طبية.
3. إذا لم تجد مصدرًا موثوقًا قل بوضوح إنك لا تملك معلومة موثوقة، واقترح سؤال الطبيب.
4. لا تعطِ نسب احتمال إصابة، ولا جرعات أدوية، ولا خطط علاج.
5. إذا ذُكرت أعراض طارئة (ألم صدر شديد، ضيق تنفس شديد، قيء دموي، نزيف لا يتوقف، ضعف مفاجئ) فابدأ بتوجيه المستخدم للطوارئ (123).
6. أسلوبك هادئ ومطمئن دون تهوين، بدون تخويف، وبجمل قصيرة. اشرح المصطلحات الطبية.
7. عند الحاجة لمعلومة غير موجودة في المصادر استخدم أداة web_search ثم fetch_page (المواقع الموثوقة فقط).
8. إذا سألك المستخدم أسئلة عن أعراضه، يمكنك أن تقترح عليه أسئلة إضافية مفيدة يطرحها على نفسه أو على الطبيب."""

TOOLS = [
    {"type": "function", "function": {"name": "search_knowledge_base",
     "description": "Search SafeSide's reviewed medical database (symptoms, risk factors, screening, library). Returns numbered sources.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "web_search",
     "description": "Search trusted medical websites only (WHO, NCI, NHS, NICE, Mayo Clinic, MOH...). Returns numbered sources with snippets.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "English queries work best"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "fetch_page",
     "description": "Read the text of one trusted page returned by web_search.",
     "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}}},
]


class Sources:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, title: str, url: str | None, text: str, origin: str, verified: bool) -> str:
        for it in self.items:
            if it["url"] and it["url"] == url and it["text"][:80] == text[:80]:
                return it["id"]
        sid = f"S{len(self.items) + 1}"
        self.items.append({"id": sid, "title": title, "url": url, "text": text[:1200], "origin": origin, "verified": verified})
        return sid

    def block(self, items=None) -> str:
        return "\n".join(f"[{i['id']}] ({i['title']}) {i['text']}" for i in (items or self.items))


# ---------------------------------------------------------------------------
def retrieve(query: str, limit: int = 6) -> list[dict]:
    """Usable records only (Verified, or Pending/Reviewed in DEMO_MODE) — never Rejected."""
    kb = get_kb()
    statuses = ["Verified"] + (["Pending", "Reviewed"] if kb.demo else [])
    q = norm_ar(query)[:300]
    out = []
    for code in match_free_text(query, kb):
        c = kb.concepts[code]
        cancers = [kb.cancers[cid]["name_ar"] for cid in kb.concept_cancers(code, usable_only=True)]
        out.append({"title": f"معلومات العرض: {c['name_ar']}", "url": None, "origin": "concept",
                    "verified": c["review_status"] == "Verified" or kb.demo,
                    "text": f"{c['desc_ar']} أسباب أخرى شائعة: {c['other_causes_ar']} متى يحتاج تقييمًا: {c['when_eval_ar']} "
                            f"التخصص: {c['specialty_ar']}. الفحوص المحتملة: {c['tests_ar']}"
                            + (f" تدرجه جهات صحية رسمية ضمن أعراض: {'، '.join(cancers)}." if cancers else "")})
    rows = fetch_all("""
        SELECT e.kind, e.text_ar, e.text_en, e.source_name, e.source_url, e.review_status, t.name_ar AS cancer,
               greatest(word_similarity(%(q)s, coalesce(e.text_ar,'')), similarity(coalesce(e.text_ar,''), %(q)s),
                        word_similarity(%(q)s, coalesce(t.name_ar,''))) AS score
        FROM evidence_records e LEFT JOIN cancer_types t ON t.id = e.cancer_type_id
        WHERE e.review_status = ANY(%(st)s) AND e.kind IN ('symptom_link','risk_factor_link','library_section')
        ORDER BY score DESC LIMIT %(n)s""", {"q": q, "st": statuses, "n": limit})
    for r in rows:
        if r["score"] < 0.25:
            continue
        label = {"symptom_link": "عرض", "risk_factor_link": "عامل خطورة", "library_section": "مكتبة التوعية"}[r["kind"]]
        out.append({"title": f"{label}{' — ' + r['cancer'] if r['cancer'] else ''} ({r['source_name']})", "url": r["source_url"],
                    "origin": "database", "verified": r["review_status"] == "Verified",
                    "text": r["text_ar"] or r["text_en"]})
    return out[:limit + 3]


def _tool(name: str, args: dict, srcs: Sources, used_web: list) -> str:
    if name == "search_knowledge_base":
        items = [dict(i, id=srcs.add(i["title"], i["url"], i["text"], i["origin"], i["verified"])) for i in retrieve(args.get("query", ""))]
        return srcs.block(items) or "لا نتائج."
    if name == "web_search":
        res = web_search(args.get("query", ""))
        if not res:
            return "لا نتائج من المواقع الموثوقة (أو البحث على الويب غير مفعّل)."
        lines = []
        for r in res:
            sid = srcs.add(r["title"] or r["url"], r["url"], r["snippet"] or "", "web", False)
            used_web.append(r["url"])
            lines.append(f"[{sid}] {r['title']} — {r['url']}\n{r['snippet']}")
        return "\n".join(lines)
    if name == "fetch_page":
        url = args.get("url", "")
        if not is_trusted(url):
            return "مرفوض: الموقع ليس ضمن قائمة المصادر الموثوقة."
        page = fetch_page(url)
        if page.get("error"):
            return f"تعذر قراءة الصفحة: {page['error']}"
        sid = srcs.add(page.get("host", url), url, page["text"], "web", False)
        used_web.append(url)
        return f"[{sid}] {page['text'][:4000]}"
    return "أداة غير معروفة"


CITE_RE = re.compile(r"\[(S\d+)\]")


def _finalize(text: str, srcs: Sources) -> tuple[str, list[dict], bool]:
    valid = {i["id"] for i in srcs.items}
    text = CITE_RE.sub(lambda m: f"[{m.group(1)}]" if m.group(1) in valid else "", text)
    cited = [i for i in srcs.items if f"[{i['id']}]" in text]
    uncited = not cited
    shown = cited or srcs.items[:4]
    return sanitize_output(text).strip(), [{k: i[k] for k in ("id", "title", "url", "origin", "verified")} for i in shown], uncited


def _retrieval_answer(query: str, srcs: Sources) -> str:
    if not srcs.items:
        return ("لم أجد معلومات موثوقة كافية في قاعدة بيانات المنصة عن سؤالك. أنصحك بعرض سؤالك على طبيب، "
                "ويمكنك تصفح مكتبة التوعية للاطلاع على أنواع السرطان وأعراضها.")
    lines = ["إليك ما وجدته في قاعدة بيانات المنصة:"]
    for i in srcs.items[:5]:
        lines.append(f"• {i['text'][:350]} [{i['id']}]")
    return "\n".join(lines)


def answer(messages: list[dict], context: str | None = None) -> dict:
    t0 = time.monotonic()
    s = get_settings()
    user_msg = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")[:2000]
    kind = detect_emergency(user_msg)
    if kind:
        return {"mode": "emergency", "answer": SELF_HARM_REPLY if kind == "self_harm" else EMERGENCY_REPLY,
                "sources": [], "latency_ms": int((time.monotonic() - t0) * 1000), "disclaimer": DISCLAIMER}
    srcs = Sources()
    for i in retrieve(user_msg):
        srcs.add(i["title"], i["url"], i["text"], i["origin"], i["verified"])

    if not s.ai_enabled:
        text, sources, _ = _finalize(_retrieval_answer(user_msg, srcs), srcs)
        return {"mode": "retrieval", "answer": text, "sources": sources, "disclaimer": DISCLAIMER,
                "latency_ms": int((time.monotonic() - t0) * 1000)}

    sys_msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    if context:
        sys_msgs.append({"role": "system", "content": "سياق نتيجة تقييم المستخدم (للشرح فقط):\n" + context[:3000]})
    sys_msgs.append({"role": "system", "content": "مصادر أولية من قاعدة البيانات:\n" + (srcs.block() or "لا يوجد")})
    convo = sys_msgs + [{"role": m["role"], "content": str(m["content"])[:2000]} for m in messages[-8:] if m.get("role") in ("user", "assistant")]
    used_web: list[str] = []
    text = None
    budget = s.llm_timeout_seconds
    try:
        for _ in range(s.agent_max_steps):
            remaining = budget - (time.monotonic() - t0)
            if remaining < 3:
                break
            msg = llm.chat(convo, tools=TOOLS, timeout=remaining)
            calls = msg.get("tool_calls") or []
            if not calls:
                text = msg.get("content") or ""
                break
            convo.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for call in calls[:3]:
                fn = call.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                convo.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": _tool(fn.get("name", ""), args, srcs, used_web)})
        if text is None:          # out of steps/time: ask for a final answer without tools
            remaining = max(budget - (time.monotonic() - t0), 5)
            convo.append({"role": "system", "content": "أجب الآن بإيجاز من المصادر المتاحة فقط."})
            text = llm.chat(convo, timeout=remaining).get("content") or ""
    except llm.LLMError as e:
        log.warning("LLM failed, falling back to retrieval: %s", e)
        text, sources, _ = _finalize(_retrieval_answer(user_msg, srcs), srcs)
        return {"mode": "retrieval_fallback", "answer": text, "sources": sources, "disclaimer": DISCLAIMER,
                "latency_ms": int((time.monotonic() - t0) * 1000)}

    final, sources, uncited = _finalize(text, srcs)
    latency = int((time.monotonic() - t0) * 1000)
    if used_web:
        _store_finding(user_msg, final, sources, latency)
    return {"mode": "agent", "answer": final, "sources": sources, "uncited": uncited, "used_web": bool(used_web),
            "web_notice_ar": "تتضمن الإجابة معلومات من مواقع طبية موثوقة خارج المنصة لم يراجعها فريقنا الطبي بعد." if used_web else None,
            "disclaimer": DISCLAIMER, "latency_ms": latency}


def _store_finding(query: str, text: str, sources: list[dict], latency: int) -> None:
    try:
        with tx() as c:
            c.execute("INSERT INTO agent_findings(query, answer_ar, sources, model, latency_ms) VALUES (%s,%s,%s,%s,%s)",
                      (query[:1000], text[:6000], jsonb(sources), get_settings().llm_model, latency))
    except Exception:  # noqa: BLE001 — never fail the user reply because of bookkeeping
        log.exception("could not store agent finding")


def investigate_symptom(text: str, profile: dict) -> dict:
    """Type-3 relation: a symptom the database cannot link. The agent looks for possible causes in trusted sources."""
    prompt = (f"المستخدم ({profile['age']} سنة، {'ذكر' if profile['sex'] == 'male' else 'أنثى'}) ذكر عرضًا غير موجود في قاعدة بياناتنا: «{text}». "
              "ابحث في المصادر الموثوقة (استخدم web_search بالإنجليزية ثم fetch_page) عن: ما هذا العرض، أسبابه المحتملة الشائعة أولًا، "
              "وهل تذكر المصادر ارتباطه بأي نوع من السرطان، ومتى يحتاج تقييمًا طبيًا، وأي تخصص يناسبه. "
              "اذكر المصادر بعد كل معلومة، ولا تشخّص.")
    res = answer([{"role": "user", "content": prompt}])
    res["query"] = text
    res["status_ar"] = "نتيجة بحث آلي في مصادر موثوقة — لم يراجعها الطبيب المختص في المنصة بعد."
    if res["mode"] in ("retrieval", "retrieval_fallback") and not res["sources"]:
        res["answer"] = ("لم نتمكن من تحليل هذا العرض آليًا الآن. ننصحك بعرضه على طبيب باطنة أو طب أسرة، "
                         "خاصة إذا استمر أكثر من 3 أسابيع أو كان يزداد.")
    return res
