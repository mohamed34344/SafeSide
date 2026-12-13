from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..ai.agent import answer
from ..config import get_settings
from ..db import fetch_one, tx
from ..deps import current_user, current_visitor
from ..security import assistant_limiter

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class Msg(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class ChatIn(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=20)
    assessment_id: str | None = None


@router.get("/status")
def status():
    s = get_settings()
    return {"llm": s.ai_enabled, "model": s.llm_model if s.ai_enabled else None,
            "web_search": s.search_provider not in ("", "none"), "demo_mode": s.demo_mode}


@router.post("/chat")
def chat(body: ChatIn, request: Request, visitor=Depends(current_visitor), user=Depends(current_user)):
    key = (visitor and str(visitor["id"])) or (user and f"u{user['id']}") or (request.client.host if request.client else "?")
    if not assistant_limiter.allow(key):
        raise HTTPException(429, "رسائل كثيرة خلال وقت قصير، انتظر دقيقة")
    context = None
    if body.assessment_id:
        row = fetch_one("SELECT visitor_session_id, user_id, result FROM assessments WHERE id::text = %s", (body.assessment_id,))
        if row and row["result"] and ((visitor and row["visitor_session_id"] == visitor["id"]) or (user and row["user_id"] == user["id"])):
            r = row["result"]
            context = (f"مستوى الاهتمام: {r['attention']['label_ar']}. الخلاصة: {r['headline_ar']}. الأعراض: "
                       + "، ".join(f"{s['name_ar']} ({s['category']})" for s in r["symptoms"])
                       + ". الأنواع التي تستدعي التحقق: " + "، ".join(t["name_ar"] for t in r["cancer_evidence"]["types"]))
    res = answer([m.model_dump() for m in body.messages], context)
    with tx() as c:   # anonymous metrics only (no message content)
        c.execute("INSERT INTO usage_events(kind, detail) VALUES ('assistant_query', %s)", (f"{res['mode']}:{res['latency_ms']}ms",))
    return res
