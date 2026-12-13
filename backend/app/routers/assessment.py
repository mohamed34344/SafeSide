from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ..db import fetch_one, jsonb, tx
from ..deps import current_user, current_visitor, now, require_user
from ..engine.evaluate import build_result, new_alerts, red_flags, scan_forbidden
from ..engine.kb import get_kb
from ..engine.questions import AnswerError, find_question, next_question, normalize_answer, prune
from ..security import VISITOR_COOKIE
from ..services.facilities import facilities_for
from .session import CONSENT_VERSION

router = APIRouter(prefix="/api/assessments", tags=["assessment"])


class AnswerIn(BaseModel):
    question_id: str
    value: Any = None


class SaveIn(BaseModel):
    consent: bool
    share_with_doctors: bool = False


def _load(aid: str, visitor: dict | None, user: dict | None) -> dict:
    try:
        uuid.UUID(aid)
    except ValueError:
        raise HTTPException(404, "التقييم غير موجود")
    row = fetch_one("SELECT * FROM assessments WHERE id = %s", (aid,))
    if not row:
        raise HTTPException(404, "التقييم غير موجود")
    owner_ok = (visitor and row["visitor_session_id"] == visitor["id"]) or (user and row["user_id"] == user["id"])
    if not owner_ok:
        raise HTTPException(404, "التقييم غير موجود")
    return row


def _save_state(aid, state, status="in_progress", result=None):
    with tx() as c:
        c.execute("""UPDATE assessments SET state=%s, status=%s, result=COALESCE(%s, result), updated_at=now(),
                     completed_at = CASE WHEN %s = 'completed' THEN now() ELSE completed_at END WHERE id=%s""",
                  (jsonb(state), status, jsonb(result) if result else None, status, aid))


def _view(row: dict, state: dict, alerts: list[dict] | None = None) -> dict:
    kb = get_kb()
    q, answered, remaining = next_question(state, kb)
    done = q is None
    out = {"id": str(row["id"]), "status": "completed" if done else "in_progress",
           "progress": {"answered": answered, "remaining": remaining,
                        "percent": 100 if done else round(100 * answered / max(answered + remaining, 1))},
           "alerts": alerts or [], "active_alerts": red_flags(state, kb), "can_back": bool(state.get("history"))}
    if q:
        pub = q.public()
        if q.id == "anatomy":
            pub["default"] = [k for k, v in state["profile"]["anatomy"].items() if v and k != "breast"]
        pub["previous"] = state["answers"].get(q.id)
        out["question"] = pub
    return out


@router.post("")
def create(visitor: dict | None = Depends(current_visitor)):
    if not visitor:
        raise HTTPException(401, "ابدأ من صفحة الدخول أولًا")
    aid = uuid.uuid4()
    state = {"profile": {"age": visitor["age"], "sex": visitor["sex"], "anatomy": visitor["anatomy"]},
             "answers": {}, "history": [], "alerts_shown": []}
    with tx() as c:
        row = c.execute("INSERT INTO assessments(id, visitor_session_id, state) VALUES (%s,%s,%s) RETURNING *",
                        (aid, visitor["id"], jsonb(state))).fetchone()
    return _view(row, state)


@router.get("/{aid}")
def get(aid: str, visitor=Depends(current_visitor), user=Depends(current_user)):
    row = _load(aid, visitor, user)
    return _view(row, row["state"])


@router.post("/{aid}/answer")
def answer(aid: str, body: AnswerIn, visitor=Depends(current_visitor), user=Depends(current_user)):
    row = _load(aid, visitor, user)
    if row["status"] == "completed":
        raise HTTPException(409, "اكتمل هذا التقييم")
    state, kb = row["state"], get_kb()
    q = find_question(state, kb, body.question_id)
    if not q:
        raise HTTPException(422, "هذا السؤال غير متاح في هذه المرحلة")
    try:
        value = normalize_answer(q, body.value)
    except AnswerError as e:
        raise HTTPException(422, str(e))
    changed = q.id in state["answers"] and state["answers"][q.id] != value
    state["answers"][q.id] = value
    if q.id not in state["history"]:
        state["history"].append(q.id)
    if q.id == "anatomy":
        state["profile"]["anatomy"] = {"breast": True, **{k: True for k in value}}
    if changed or q.id == "anatomy":
        prune(state, kb)
    alerts = new_alerts(state, kb)                       # shown BEFORE the next question
    nq, _, _ = next_question(state, kb)
    if nq is None:
        result = build_result(state, kb)
        if scan_forbidden(result):                       # defensive: never ship diagnostic wording
            raise HTTPException(500, "خطأ في صياغة النتيجة")
        _save_state(aid, state, "completed", result)
        with tx() as c:
            c.execute("INSERT INTO usage_events(kind, detail) VALUES ('assessment_completed', %s)", (result["path"],))
    else:
        _save_state(aid, state)
    return _view(row, state, alerts)


@router.post("/{aid}/back")
def back(aid: str, visitor=Depends(current_visitor), user=Depends(current_user)):
    row = _load(aid, visitor, user)
    if row["status"] == "completed":
        raise HTTPException(409, "اكتمل هذا التقييم")
    state, kb = row["state"], get_kb()
    if state["history"]:
        last = state["history"].pop()
        state["answers"].pop(last, None)
        prune(state, kb)
    _save_state(aid, state)
    return _view(row, state)


@router.get("/{aid}/result")
def result(aid: str, visitor=Depends(current_visitor), user=Depends(current_user)):
    row = _load(aid, visitor, user)
    if row["status"] != "completed" or not row["result"]:
        raise HTTPException(409, "لم يكتمل التقييم بعد")
    res = row["result"]
    return {"id": str(row["id"]), "result": res, "facilities": facilities_for(res, row["state"]["profile"]),
            "persisted": row["persisted"], "shared_with_doctors": row["shared_with_doctors"],
            "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None}


@router.post("/{aid}/save")
def save(aid: str, body: SaveIn, visitor=Depends(current_visitor), user=Depends(require_user)):
    """Persist only after explicit consent from a logged-in user."""
    row = _load(aid, visitor, user)
    if not body.consent:
        raise HTTPException(422, "الحفظ يتطلب موافقتك الصريحة")
    if row["status"] != "completed":
        raise HTTPException(409, "أكمل التقييم أولًا")
    if row["state"]["profile"]["age"] < 18 and not (user["guardian_consent"] or (visitor and visitor["guardian_consent"])):
        raise HTTPException(422, "حفظ بيانات من هم دون 18 عامًا يتطلب موافقة ولي الأمر")
    with tx() as c:
        c.execute("""UPDATE assessments SET persisted=true, user_id=%s, visitor_session_id=NULL,
                     shared_with_doctors=%s, updated_at=now() WHERE id=%s""", (user["id"], body.share_with_doctors, aid))
        c.execute("INSERT INTO consents(user_id, kind, granted, text_version) VALUES (%s,'save_data',true,%s)", (user["id"], CONSENT_VERSION))
        c.execute("INSERT INTO consents(user_id, kind, granted, text_version) VALUES (%s,'share_with_doctors',%s,%s)",
                  (user["id"], body.share_with_doctors, CONSENT_VERSION))
    return {"persisted": True, "shared_with_doctors": body.share_with_doctors}


@router.post("/{aid}/discard")
def discard(aid: str, response: Response, visitor=Depends(current_visitor), user=Depends(current_user)):
    """The user declined saving: delete the answers and the temporary session now (not at expiry)."""
    row = _load(aid, visitor, user)
    with tx() as c:
        if row["persisted"]:
            raise HTTPException(409, "هذا التقييم محفوظ في حسابك؛ احذفه من صفحة حسابك")
        c.execute("DELETE FROM assessments WHERE id=%s", (aid,))
        if visitor:
            c.execute("DELETE FROM visitor_sessions WHERE id=%s", (visitor["id"],))
    response.delete_cookie(VISITOR_COOKIE, path="/")
    return {"deleted": True}


@router.post("/{aid}/investigate")
def investigate(aid: str, visitor=Depends(current_visitor), user=Depends(current_user)):
    """Symptoms written in free text that the database cannot link -> the AI agent (trusted sources only)."""
    from ..ai.agent import investigate_symptom
    row = _load(aid, visitor, user)
    res = row["result"] or {}
    ft = (res.get("free_text") or {}).get("text")
    if not ft:
        raise HTTPException(409, "لا توجد أعراض إضافية مكتوبة للتحليل")
    return investigate_symptom(ft, row["state"]["profile"])
