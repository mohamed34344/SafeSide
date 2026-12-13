from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from ..config import get_settings
from ..db import fetch_all, fetch_one, tx
from ..deps import current_user, current_visitor, now, require_user
from ..security import AUTH_COOKIE, VISITOR_COOKIE, audit, hash_password, login_limiter, new_token, token_hash, verify_password
from .session import CONSENT_VERSION

router = APIRouter(prefix="/api", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)
    consent_save: bool


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)   # no format check on login: only registration validates
    password: str = Field(max_length=128)


def _issue(resp: Response, user_id: int, request: Request) -> None:
    s = get_settings()
    tok = new_token()
    with tx() as c:
        c.execute("INSERT INTO auth_sessions(token_hash, user_id, expires_at, ip, user_agent) VALUES (%s,%s,%s,%s,%s)",
                  (token_hash(tok), user_id, now() + timedelta(days=s.auth_session_days),
                   request.client.host if request.client else None, request.headers.get("user-agent", "")[:200]))
        c.execute("UPDATE users SET last_login_at = now() WHERE id = %s", (user_id,))
    resp.set_cookie(AUTH_COOKIE, tok, max_age=s.auth_session_days * 86400, httponly=True, samesite="lax",
                    secure=s.cookie_secure, path="/")


def me_public(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "role": u["role"], "display_name": u["display_name"],
            "age": u["age"], "sex": u["sex"]}


@router.post("/auth/register")
def register(body: RegisterIn, request: Request, response: Response, visitor=Depends(current_visitor)):
    if not body.consent_save:
        raise HTTPException(422, "إنشاء الحساب يعني حفظ بياناتك؛ يلزم موافقتك الصريحة")
    if fetch_one("SELECT 1 FROM users WHERE email = %s", (body.email,)):
        raise HTTPException(409, "هذا البريد مسجل بالفعل؛ سجّل الدخول بدلًا من ذلك")
    age = visitor["age"] if visitor else None
    if age is not None and age < 18 and not visitor["guardian_consent"]:
        raise HTTPException(422, "إنشاء حساب لمن هم دون 18 عامًا يتطلب موافقة ولي الأمر")
    with tx() as c:
        u = c.execute("""INSERT INTO users(email, password_hash, role, display_name, age, sex, guardian_consent)
                         VALUES (%s,%s,'user',%s,%s,%s,%s) RETURNING *""",
                      (body.email, hash_password(body.password), body.display_name, age,
                       visitor["sex"] if visitor else None, bool(visitor and visitor["guardian_consent"]))).fetchone()
        c.execute("INSERT INTO consents(user_id, kind, granted, text_version) VALUES (%s,'save_data',true,%s)", (u["id"], CONSENT_VERSION))
        if visitor:
            c.execute("UPDATE visitor_sessions SET user_id=%s WHERE id=%s", (u["id"], visitor["id"]))
    _issue(response, u["id"], request)
    return me_public(u)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, visitor=Depends(current_visitor)):
    ip = request.client.host if request.client else "?"
    if not login_limiter.allow(f"{ip}:{body.email.lower()}"):
        raise HTTPException(429, "محاولات كثيرة، حاول بعد 5 دقائق")
    u = fetch_one("SELECT * FROM users WHERE email = %s AND is_active", (body.email,))
    if not u or not verify_password(body.password, u["password_hash"]):
        raise HTTPException(401, "البريد أو كلمة المرور غير صحيحة")
    _issue(response, u["id"], request)
    if visitor:
        with tx() as c:
            c.execute("UPDATE visitor_sessions SET user_id=%s WHERE id=%s", (u["id"], visitor["id"]))
    if u["role"] in ("doctor", "admin"):
        audit(u, "login", "users", u["id"])
    return me_public(u)


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    tok = request.cookies.get(AUTH_COOKIE)
    if tok:
        with tx() as c:
            c.execute("DELETE FROM auth_sessions WHERE token_hash=%s", (token_hash(tok),))
    response.delete_cookie(AUTH_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"authenticated": bool(user), "user": me_public(user) if user else None}


# ---------------- personal record ----------------
@router.get("/account/assessments")
def my_assessments(user=Depends(require_user)):
    rows = fetch_all("""SELECT id, completed_at, shared_with_doctors, result->>'path' AS path,
                               result->'attention'->>'label_ar' AS attention, result->>'headline_ar' AS headline
                        FROM assessments WHERE user_id=%s AND persisted ORDER BY completed_at DESC NULLS LAST""", (user["id"],))
    return [{**r, "id": str(r["id"]), "completed_at": r["completed_at"].isoformat() if r["completed_at"] else None} for r in rows]


@router.patch("/account/assessments/{aid}/share")
def set_share(aid: str, share: bool, user=Depends(require_user)):
    with tx() as c:
        n = c.execute("UPDATE assessments SET shared_with_doctors=%s WHERE id=%s AND user_id=%s AND persisted",
                      (share, aid, user["id"])).rowcount
        c.execute("INSERT INTO consents(user_id, kind, granted, text_version) VALUES (%s,'share_with_doctors',%s,%s)",
                  (user["id"], share, CONSENT_VERSION))
    if not n:
        raise HTTPException(404, "غير موجود")
    return {"shared_with_doctors": share}


@router.delete("/account/assessments/{aid}")
def delete_assessment(aid: str, user=Depends(require_user)):
    with tx() as c:
        n = c.execute("DELETE FROM assessments WHERE id=%s AND user_id=%s", (aid, user["id"])).rowcount
    if not n:
        raise HTTPException(404, "غير موجود")
    return {"deleted": True}


@router.get("/account/export")
def export(user=Depends(require_user)):
    rows = fetch_all("SELECT id, created_at, completed_at, state, result FROM assessments WHERE user_id=%s", (user["id"],))
    consents = fetch_all("SELECT kind, granted, text_version, created_at FROM consents WHERE user_id=%s ORDER BY created_at", (user["id"],))
    return {"user": me_public(user), "assessments": rows, "consents": consents}


@router.delete("/account")
def delete_account(response: Response, user=Depends(require_user)):
    """Right to erasure: removes the account, every saved assessment, sessions and consents."""
    if user["role"] != "user":
        raise HTTPException(409, "حسابات الأطباء والمديرين تُدار من لوحة الإدارة")
    with tx() as c:
        c.execute("DELETE FROM visitor_sessions WHERE user_id=%s", (user["id"],))
        c.execute("DELETE FROM users WHERE id=%s", (user["id"],))
        audit({"id": None, "role": "system"}, "account_deleted_by_owner", "users", user["id"], conn=c)
    response.delete_cookie(AUTH_COOKIE, path="/")
    response.delete_cookie(VISITOR_COOKIE, path="/")
    return {"deleted": True}
