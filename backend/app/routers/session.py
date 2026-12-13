"""Entry screen: e-mail + age + sex -> a temporary visitor session (no permanent storage)."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from ..config import get_settings
from ..db import fetch_one, jsonb, tx
from ..deps import current_user, current_visitor, now, require_visitor
from ..security import VISITOR_COOKIE, new_token, session_limiter, token_hash

router = APIRouter(prefix="/api/session", tags=["session"])
CONSENT_VERSION = "2026-12-v1"


class StartIn(BaseModel):
    email: EmailStr
    age: int = Field(ge=0, le=120)
    sex: str = Field(pattern="^(male|female)$")
    accept_processing: bool
    guardian_consent: bool = False


def default_anatomy(sex: str) -> dict:
    an = {"breast": True}
    if sex == "female":
        an.update(uterus=True, cervix=True, ovaries=True)
    else:
        an.update(prostate=True, testes=True)
    return an


def _set_cookie(resp: Response, token: str, minutes: int) -> None:
    resp.set_cookie(VISITOR_COOKIE, token, max_age=minutes * 60, httponly=True, samesite="lax",
                    secure=get_settings().cookie_secure, path="/")


def create_visitor(email, age, sex, guardian_consent, user_id=None) -> tuple[str, dict]:
    s = get_settings()
    token = new_token()
    vid = uuid.uuid4()
    with tx() as c:
        row = c.execute(
            """INSERT INTO visitor_sessions(id, token_hash, email, age, sex, anatomy, guardian_consent, user_id, expires_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (vid, token_hash(token), email, age, sex, jsonb(default_anatomy(sex)), guardian_consent, user_id,
             now() + timedelta(minutes=s.visitor_session_minutes))).fetchone()
        c.execute("INSERT INTO consents(visitor_session_id, user_id, kind, granted, text_version) VALUES (%s,%s,'session_processing',true,%s)",
                  (vid, user_id, CONSENT_VERSION))
        if age < 18:
            c.execute("INSERT INTO consents(visitor_session_id, user_id, kind, granted, text_version) VALUES (%s,%s,'guardian',%s,%s)",
                      (vid, user_id, guardian_consent, CONSENT_VERSION))
        c.execute("INSERT INTO usage_events(kind) VALUES ('session_started')")
    return token, row


@router.post("/start")
def start(body: StartIn, request: Request, response: Response, user: dict | None = Depends(current_user)):
    if not session_limiter.allow(request.client.host if request.client else "?"):
        raise HTTPException(429, "محاولات كثيرة، حاول بعد قليل")
    if body.age <= 12:
        raise HTTPException(422, "استخدام SafeSide متاح لمن هم أكبر من 12 عامًا.")
    if not body.accept_processing:
        raise HTTPException(422, "يجب الموافقة على استخدام بياناتك داخل هذه الجلسة فقط لإتمام التقييم.")
    if body.age < 18 and not body.guardian_consent:
        raise HTTPException(422, "لمن هم دون 18 عامًا: يلزم موافقة ولي الأمر قبل استخدام التقييم (قانون حماية البيانات الشخصية المصري 151 لسنة 2020).")
    token, row = create_visitor(body.email, body.age, body.sex, body.guardian_consent, user["id"] if user else None)
    _set_cookie(response, token, get_settings().visitor_session_minutes)
    return public(row)


@router.get("")
def me(v: dict | None = Depends(current_visitor)):
    return {"active": bool(v), **(public(v) if v else {})}


@router.delete("")
def end(response: Response, v: dict = Depends(require_visitor)):
    """User declined saving / wants everything gone now: delete the session and every unsaved answer."""
    with tx() as c:
        c.execute("DELETE FROM visitor_sessions WHERE id = %s", (v["id"],))
    response.delete_cookie(VISITOR_COOKIE, path="/")
    return {"deleted": True}


def public(v: dict) -> dict:
    email = v.get("email") or ""
    masked = (email[:2] + "***@" + email.split("@")[-1]) if "@" in email else None
    return {"id": str(v["id"]), "email_masked": masked, "age": v["age"], "sex": v["sex"], "anatomy": v["anatomy"],
            "minor": v["age"] < 18, "expires_at": v["expires_at"].isoformat()}


def visitor_by_id(vid) -> dict | None:
    return fetch_one("SELECT * FROM visitor_sessions WHERE id = %s", (vid,))
