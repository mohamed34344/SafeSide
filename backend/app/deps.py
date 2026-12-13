from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request

from .db import fetch_one
from .security import AUTH_COOKIE, VISITOR_COOKIE, token_hash


def current_user(request: Request) -> dict | None:
    tok = request.cookies.get(AUTH_COOKIE)
    if not tok:
        return None
    row = fetch_one("""SELECT u.* FROM auth_sessions s JOIN users u ON u.id = s.user_id
                       WHERE s.token_hash = %s AND s.expires_at > now() AND u.is_active""", (token_hash(tok),))
    return row


def require_user(user: dict | None = Depends(current_user)) -> dict:
    if not user:
        raise HTTPException(401, "يجب تسجيل الدخول")
    return user


def require_role(*roles: str):
    def dep(user: dict = Depends(require_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "ليست لديك صلاحية لهذه الصفحة")
        return user
    return dep


def current_visitor(request: Request) -> dict | None:
    tok = request.cookies.get(VISITOR_COOKIE)
    if not tok:
        return None
    return fetch_one("SELECT * FROM visitor_sessions WHERE token_hash = %s AND expires_at > now()", (token_hash(tok),))


def require_visitor(v: dict | None = Depends(current_visitor)) -> dict:
    if not v:
        raise HTTPException(401, "انتهت الجلسة أو لم تبدأ بعد. ابدأ من صفحة الدخول.")
    return v


def now() -> datetime:
    return datetime.now(timezone.utc)
