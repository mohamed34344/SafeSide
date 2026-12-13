"""Admin panel: users, doctors, cancer types, symptoms, sources, facilities, statistics, audit log."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field

from ..db import fetch_all, fetch_one, tx
from ..deps import require_role
from ..engine.kb import invalidate
from ..security import audit, hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])
Admin = Depends(require_role("admin"))


class DoctorIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12)
    display_name: str = Field(min_length=2, max_length=80)
    medical_license: str = Field(min_length=2, max_length=80)


class UserPatch(BaseModel):
    role: Literal["user", "doctor", "admin"] | None = None
    is_active: bool | None = None


class CancerTypeIn(BaseModel):
    name_en: str = Field(min_length=2)
    name_ar: str = Field(min_length=2)
    slug: str = Field(pattern=r"^[a-z0-9_]+$")
    anatomy_required: list[Literal["uterus", "cervix", "ovaries", "prostate", "testes"]] = []
    specialty_ar: str | None = None
    is_blood_cancer: bool = False


class SymptomIn(BaseModel):
    name: str = Field(min_length=2)
    name_ar: str = Field(min_length=2)


class SourceIn(BaseModel):
    pmc_id: str | None = None
    title: str = Field(min_length=3)
    url: str = Field(pattern=r"^https?://")


class ConceptPatch(BaseModel):
    name_ar: str | None = None
    active: bool | None = None
    synonyms: list[str] | None = None
    db_symptom_ids: list[int] | None = None
    source_symptom_ids: list[int] | None = None
    desc_ar: str | None = None
    other_causes_ar: str | None = None
    when_eval_ar: str | None = None
    specialty_ar: str | None = None
    tests_ar: str | None = None


class FacilityPatch(BaseModel):
    phone: str | None = None
    address_ar: str | None = None
    website: str | None = None
    source_url: str | None = None
    last_checked: str | None = None
    review_status: Literal["Pending", "Reviewed", "Verified", "Rejected"] | None = None


@router.get("/users")
def users(user=Admin, role: str | None = None, q: str | None = None):
    where, params = ["true"], []
    if role:
        where.append("role=%s"); params.append(role)
    if q:
        where.append("email ILIKE %s"); params.append(f"%{q}%")
    return fetch_all(f"""SELECT id, email, role, display_name, age, sex, is_active, created_at, last_login_at, medical_license,
                                (SELECT count(*) FROM assessments a WHERE a.user_id = users.id) AS n_assessments
                         FROM users WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT 500""", params)


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, user=Admin):
    if uid == user["id"] and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(409, "لا يمكنك إزالة صلاحية المدير عن نفسك")
    with tx() as c:
        old = c.execute("SELECT role, is_active FROM users WHERE id=%s", (uid,)).fetchone()
        if not old:
            raise HTTPException(404, "غير موجود")
        c.execute("UPDATE users SET role=COALESCE(%s,role), is_active=COALESCE(%s,is_active) WHERE id=%s", (body.role, body.is_active, uid))
        if body.is_active is False:
            c.execute("DELETE FROM auth_sessions WHERE user_id=%s", (uid,))
        audit(user, "user_updated", "users", uid, old, body.model_dump(exclude_none=True), conn=c)
    return {"ok": True}


@router.post("/doctors")
def create_doctor(body: DoctorIn, user=Admin):
    if fetch_one("SELECT 1 FROM users WHERE email=%s", (body.email,)):
        raise HTTPException(409, "البريد مسجل بالفعل")
    with tx() as c:
        row = c.execute("""INSERT INTO users(email, password_hash, role, display_name, medical_license)
                           VALUES (%s,%s,'doctor',%s,%s) RETURNING id""",
                        (body.email, hash_password(body.password), body.display_name, body.medical_license)).fetchone()
        audit(user, "doctor_created", "users", row["id"], None, {"email": body.email, "license": body.medical_license}, conn=c)
    return {"id": row["id"]}


@router.get("/cancer-types")
def cancer_types(user=Admin):
    return fetch_all("SELECT * FROM type_overview o JOIN cancer_type_meta m ON m.cancer_type_id=o.id ORDER BY o.id")


@router.post("/cancer-types")
def add_cancer_type(body: CancerTypeIn, user=Admin):
    with tx() as c:
        cid = c.execute("INSERT INTO cancer_types(name_en, name_ar) VALUES (%s,%s) RETURNING id", (body.name_en, body.name_ar)).fetchone()["id"]
        c.execute("""INSERT INTO cancer_type_meta(cancer_type_id, slug, anatomy_required, specialty_ar, is_blood_cancer, origin)
                     VALUES (%s,%s,%s,%s,%s,'admin')""", (cid, body.slug, body.anatomy_required, body.specialty_ar, body.is_blood_cancer))
        audit(user, "cancer_type_added", "cancer_types", cid, None, body.model_dump(), conn=c)
    invalidate()
    return {"id": cid}


@router.get("/symptoms")
def symptoms(user=Admin):
    return {"original": fetch_all("""SELECT s.id, s.name, t.text_ar FROM symptoms s
                                     LEFT JOIN translations t ON t.entity='symptoms' AND t.entity_id=s.id ORDER BY s.id"""),
            "concepts": fetch_all("SELECT * FROM symptom_concepts ORDER BY group_code, code")}


@router.post("/symptoms")
def add_symptom(body: SymptomIn, user=Admin):
    with tx() as c:
        sid = c.execute("INSERT INTO symptoms(name) VALUES (%s) RETURNING id", (body.name,)).fetchone()["id"]
        c.execute("INSERT INTO translations VALUES ('symptoms',%s,%s)", (sid, body.name_ar))
        audit(user, "symptom_added", "symptoms", sid, None, body.model_dump(), conn=c)
    return {"id": sid}


@router.patch("/concepts/{code}")
def patch_concept(code: str, body: ConceptPatch, user=Admin):
    data = body.model_dump(exclude_none=True)
    if not data:
        raise HTTPException(422, "لا توجد تغييرات")
    sets = ", ".join(f"{k}=%s" for k in data)
    with tx() as c:
        old = c.execute("SELECT * FROM symptom_concepts WHERE code=%s", (code,)).fetchone()
        if not old:
            raise HTTPException(404, "غير موجود")
        c.execute(f"UPDATE symptom_concepts SET {sets}, review_status='Pending', approved_at=NULL WHERE code=%s", list(data.values()) + [code])
        audit(user, "concept_updated", "symptom_concepts", code, {k: old[k] for k in data}, data, conn=c)
    invalidate()
    return {"ok": True, "review_status": "Pending"}


@router.get("/sources")
def sources(user=Admin, q: str | None = None, page: int = 1):
    params, where = [], "true"
    if q:
        where = "(title ILIKE %s OR pmc_id ILIKE %s)"; params = [f"%{q}%", f"%{q}%"]
    total = fetch_one(f"SELECT count(*) AS n FROM sources WHERE {where}", params)["n"]
    rows = fetch_all(f"SELECT * FROM sources WHERE {where} ORDER BY id DESC LIMIT 50 OFFSET %s", params + [(page - 1) * 50])
    return {"total": total, "items": rows}


@router.post("/sources")
def add_source(body: SourceIn, user=Admin):
    with tx() as c:
        sid = c.execute("INSERT INTO sources(pmc_id, title, url) VALUES (%s,%s,%s) RETURNING id", (body.pmc_id, body.title, body.url)).fetchone()["id"]
        audit(user, "source_added", "sources", sid, None, body.model_dump(), conn=c)
    return {"id": sid}


@router.get("/facilities")
def facilities(user=Admin):
    return fetch_all("SELECT * FROM facilities ORDER BY id")


@router.patch("/facilities/{fid}")
def patch_facility(fid: int, body: FacilityPatch, user=Admin):
    data = body.model_dump(exclude_none=True)
    if not data:
        raise HTTPException(422, "لا توجد تغييرات")
    with tx() as c:
        old = c.execute("SELECT * FROM facilities WHERE id=%s", (fid,)).fetchone()
        if not old:
            raise HTTPException(404, "غير موجود")
        c.execute(f"UPDATE facilities SET {', '.join(f'{k}=%s' for k in data)} WHERE id=%s", list(data.values()) + [fid])
        audit(user, "facility_updated", "facilities", fid, {k: str(old[k]) for k in data}, data, conn=c)
    return {"ok": True}


@router.get("/pending")
def pending(user=Admin):
    return fetch_all("""SELECT kind, count(*) AS n FROM evidence_records WHERE review_status IN ('Pending','Reviewed')
                        GROUP BY 1 ORDER BY 2 DESC""")


@router.get("/stats")
def stats(user=Admin):
    ev = {r["kind"]: r["n"] for r in fetch_all(
        "SELECT kind, count(*) AS n FROM usage_events WHERE created_at > now() - interval '30 days' GROUP BY 1")}
    paths = {r["detail"]: r["n"] for r in fetch_all(
        "SELECT detail, count(*) AS n FROM usage_events WHERE kind='assessment_completed' GROUP BY 1")}
    lat = fetch_all("""SELECT split_part(detail, ':', 1) AS mode,
                              avg(NULLIF(regexp_replace(split_part(detail, ':', 2), '[^0-9]', '', 'g'), '')::int) AS avg_ms, count(*) AS n
                       FROM usage_events WHERE kind='assistant_query' GROUP BY 1""")
    db = fetch_one("""SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM users WHERE role='doctor') AS doctors,
                             (SELECT count(*) FROM assessments WHERE persisted) AS saved_assessments,
                             (SELECT count(*) FROM visitor_sessions) AS live_sessions,
                             (SELECT count(*) FROM evidence_records WHERE review_status='Verified') AS verified_evidence,
                             (SELECT count(*) FROM evidence_records) AS evidence_total""")
    return {"last_30_days": ev, "results_by_path": paths, "assistant_latency": lat, "totals": db}


@router.get("/audit")
def audit_log(user=Admin, limit: int = 200):
    return fetch_all("""SELECT a.*, u.email AS actor_email FROM audit_log a LEFT JOIN users u ON u.id=a.actor_id
                        ORDER BY a.created_at DESC LIMIT %s""", (min(limit, 1000),))


@router.get("/contact")
def contact_messages(user=Admin):
    return fetch_all("SELECT * FROM contact_messages ORDER BY created_at DESC LIMIT 200")


@router.get("/import-report")
def import_report(user=Admin):
    from ..services.importer import verify
    return verify(strict=False)
