"""Doctor panel: review evidence, rules, concepts, agent findings; follow shared cases; add sources."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import fetch_all, fetch_one, jsonb, tx
from ..deps import require_role
from ..engine.kb import invalidate
from ..security import audit

router = APIRouter(prefix="/api/doctor", tags=["doctor"])
Doctor = Depends(require_role("doctor", "admin"))
Status = Literal["Pending", "Reviewed", "Verified", "Rejected"]
KINDS = ("symptom_link", "risk_factor_link", "guideline_rule", "red_flag", "case_report_aggregate", "library_section", "agent_finding")


class ReviewIn(BaseModel):
    to_status: Status
    note: str | None = Field(default=None, max_length=2000)


class BulkReviewIn(ReviewIn):
    ids: list[int] = Field(min_length=1, max_length=500)


class EvidenceIn(BaseModel):
    kind: Literal["symptom_link", "risk_factor_link", "library_section"]
    cancer_type_id: int | None = None
    text_ar: str = Field(min_length=3, max_length=4000)
    text_en: str | None = None
    concept_code: str | None = None
    evidence_type: str = "official_health_org"
    source_name: str = Field(min_length=2)
    source_url: str = Field(pattern=r"^https?://")
    published_date: str | None = None
    source_reliability: Literal["high", "medium", "low"] = "medium"


class EditIn(BaseModel):
    text_ar: str | None = None
    source_url: str | None = None
    source_name: str | None = None
    rule: dict | None = None


class NoteIn(BaseModel):
    note: str = Field(min_length=2, max_length=4000)


def _review(conn, ev: dict, user: dict, to: str, note: str | None) -> None:
    verified = to == "Verified"
    conn.execute("""UPDATE evidence_records SET review_status=%s, reviewer_id=%s, reviewer_name=%s,
                    approved_at = CASE WHEN %s THEN now() ELSE NULL END, updated_at=now() WHERE id=%s""",
                 (to, user["id"], user["display_name"] or user["email"], verified, ev["id"]))
    conn.execute("INSERT INTO evidence_reviews(evidence_id, reviewer_id, from_status, to_status, note) VALUES (%s,%s,%s,%s,%s)",
                 (ev["id"], user["id"], ev["review_status"], to, note))
    if note:
        conn.execute("INSERT INTO doctor_notes(doctor_id, evidence_id, note) VALUES (%s,%s,%s)", (user["id"], ev["id"], note))
    audit(user, f"evidence_{to.lower()}", "evidence_records", ev["id"], {"status": ev["review_status"]}, {"status": to}, conn=conn)


@router.get("/summary")
def summary(user=Doctor):
    rows = fetch_all("SELECT kind, review_status, count(*) AS n FROM evidence_records GROUP BY 1,2 ORDER BY 1,2")
    out: dict = {}
    for r in rows:
        out.setdefault(r["kind"], {})[r["review_status"]] = r["n"]
    shared = fetch_one("SELECT count(*) AS n FROM assessments WHERE shared_with_doctors")["n"]
    findings = fetch_one("SELECT count(*) AS n FROM agent_findings WHERE review_status='Pending'")["n"]
    concepts = fetch_one("SELECT count(*) FILTER (WHERE review_status='Verified') AS v, count(*) AS n FROM symptom_concepts")
    return {"evidence": out, "shared_cases": shared, "pending_agent_findings": findings, "concepts": concepts}


@router.get("/evidence")
def list_evidence(user=Doctor, status: Status | None = None, kind: str | None = None, cancer_type_id: int | None = None,
                  q: str | None = None, page: int = 1, page_size: int = 50):
    page_size = min(max(page_size, 1), 200)
    where, params = ["true"], []
    if status:
        where.append("e.review_status = %s"); params.append(status)
    if kind:
        if kind not in KINDS:
            raise HTTPException(422, "نوع غير معروف")
        where.append("e.kind = %s"); params.append(kind)
    if cancer_type_id:
        where.append("e.cancer_type_id = %s"); params.append(cancer_type_id)
    if q:
        where.append("(e.text_ar ILIKE %s OR e.text_en ILIKE %s OR e.source_name ILIKE %s)"); params += [f"%{q}%"] * 3
    sql_where = " AND ".join(where)
    total = fetch_one(f"SELECT count(*) AS n FROM evidence_records e WHERE {sql_where}", params)["n"]
    rows = fetch_all(f"""SELECT e.*, t.name_ar AS cancer_ar FROM evidence_records e LEFT JOIN cancer_types t ON t.id = e.cancer_type_id
                         WHERE {sql_where} ORDER BY e.kind, e.cancer_type_id NULLS FIRST, e.id LIMIT %s OFFSET %s""",
                     params + [page_size, (page - 1) * page_size])
    return {"total": total, "page": page, "items": rows}


@router.get("/evidence/{eid}")
def get_evidence(eid: int, user=Doctor):
    ev = fetch_one("SELECT * FROM evidence_records WHERE id=%s", (eid,))
    if not ev:
        raise HTTPException(404, "غير موجود")
    ev["history"] = fetch_all("""SELECT r.*, u.email AS reviewer FROM evidence_reviews r JOIN users u ON u.id = r.reviewer_id
                                 WHERE evidence_id=%s ORDER BY r.created_at""", (eid,))
    ev["notes"] = fetch_all("SELECT n.*, u.email AS doctor FROM doctor_notes n JOIN users u ON u.id=n.doctor_id WHERE evidence_id=%s ORDER BY n.created_at", (eid,))
    return ev


@router.post("/evidence/{eid}/review")
def review(eid: int, body: ReviewIn, user=Doctor):
    with tx() as c:
        ev = c.execute("SELECT * FROM evidence_records WHERE id=%s FOR UPDATE", (eid,)).fetchone()
        if not ev:
            raise HTTPException(404, "غير موجود")
        if body.to_status == "Rejected" and not body.note:
            raise HTTPException(422, "اذكر سبب الرفض في الملاحظة")
        _review(c, ev, user, body.to_status, body.note)
    invalidate()
    return {"id": eid, "review_status": body.to_status}


@router.post("/evidence/bulk-review")
def bulk_review(body: BulkReviewIn, user=Doctor):
    if body.to_status == "Rejected" and not body.note:
        raise HTTPException(422, "اذكر سبب الرفض في الملاحظة")
    with tx() as c:
        rows = c.execute("SELECT * FROM evidence_records WHERE id = ANY(%s) FOR UPDATE", (body.ids,)).fetchall()
        for ev in rows:
            _review(c, ev, user, body.to_status, body.note)
    invalidate()
    return {"updated": len(rows)}


@router.patch("/evidence/{eid}")
def edit(eid: int, body: EditIn, user=Doctor):
    """Editing content sends the record back to Pending (a changed claim must be re-verified)."""
    with tx() as c:
        ev = c.execute("SELECT * FROM evidence_records WHERE id=%s FOR UPDATE", (eid,)).fetchone()
        if not ev:
            raise HTTPException(404, "غير موجود")
        new = {k: v for k, v in body.model_dump().items() if v is not None}
        if "rule" in new and ev["kind"] in ("guideline_rule", "red_flag"):
            from ..engine.conditions import Facts, evaluate
            try:   # validate the condition language before saving
                evaluate(new["rule"]["when"], Facts(age=50, anatomy={}, concepts={}))
            except Exception as e:  # noqa: BLE001
                raise HTTPException(422, f"صيغة القاعدة غير صحيحة: {e}")
        c.execute("""UPDATE evidence_records SET text_ar=COALESCE(%s,text_ar), source_url=COALESCE(%s,source_url),
                     source_name=COALESCE(%s,source_name), rule=COALESCE(%s,rule), review_status='Pending',
                     reviewer_id=NULL, approved_at=NULL, updated_at=now() WHERE id=%s""",
                  (new.get("text_ar"), new.get("source_url"), new.get("source_name"),
                   jsonb(new["rule"]) if "rule" in new else None, eid))
        audit(user, "evidence_edited", "evidence_records", eid,
              {k: ev.get(k) for k in new}, new, conn=c)
    invalidate()
    return {"id": eid, "review_status": "Pending"}


@router.post("/evidence")
def add_evidence(body: EvidenceIn, user=Doctor):
    """Add a new source/claim. It starts Pending; a second review (or the same doctor) verifies it."""
    with tx() as c:
        row = c.execute("""INSERT INTO evidence_records(kind, text_ar, text_en, cancer_type_id, concept_code, evidence_type,
                             source_name, source_url, published_date, source_reliability, origin_table)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL) RETURNING id""",
                        (body.kind, body.text_ar, body.text_en, body.cancer_type_id, body.concept_code, body.evidence_type,
                         body.source_name, body.source_url, body.published_date, body.source_reliability)).fetchone()
        audit(user, "evidence_added", "evidence_records", row["id"], None, body.model_dump(), conn=c)
    invalidate()
    return {"id": row["id"], "review_status": "Pending"}


@router.post("/evidence/{eid}/notes")
def add_evidence_note(eid: int, body: NoteIn, user=Doctor):
    with tx() as c:
        c.execute("INSERT INTO doctor_notes(doctor_id, evidence_id, note) VALUES (%s,%s,%s)", (user["id"], eid, body.note))
    return {"ok": True}


# ---------------- symptom concepts (texts shown to users) ----------------
@router.get("/concepts")
def concepts(user=Doctor):
    return fetch_all("SELECT * FROM symptom_concepts ORDER BY group_code, code")


@router.post("/concepts/{code}/review")
def review_concept(code: str, body: ReviewIn, user=Doctor):
    with tx() as c:
        old = c.execute("SELECT review_status FROM symptom_concepts WHERE code=%s", (code,)).fetchone()
        if not old:
            raise HTTPException(404, "غير موجود")
        c.execute("UPDATE symptom_concepts SET review_status=%s, reviewer_id=%s, approved_at=CASE WHEN %s THEN now() END WHERE code=%s",
                  (body.to_status, user["id"], body.to_status == "Verified", code))
        audit(user, f"concept_{body.to_status.lower()}", "symptom_concepts", code, old, {"status": body.to_status}, conn=c)
    invalidate()
    return {"code": code, "review_status": body.to_status}


# ---------------- cases users chose to share ----------------
@router.get("/cases")
def shared_cases(user=Doctor):
    rows = fetch_all("""SELECT a.id, a.completed_at, a.result->>'path' AS path, a.result->'attention'->>'label_ar' AS attention,
                               a.state->'profile'->>'age' AS age, a.state->'profile'->>'sex' AS sex,
                               (SELECT count(*) FROM doctor_notes n WHERE n.assessment_id = a.id) AS n_notes
                        FROM assessments a WHERE a.shared_with_doctors AND a.persisted ORDER BY a.completed_at DESC""")
    return [{**r, "id": str(r["id"])} for r in rows]


@router.get("/cases/{aid}")
def shared_case(aid: str, user=Doctor):
    row = fetch_one("SELECT id, state, result, completed_at FROM assessments WHERE id::text=%s AND shared_with_doctors AND persisted", (aid,))
    if not row:
        raise HTTPException(404, "غير موجود أو لم يوافق صاحبه على المشاركة")
    audit(user, "case_viewed", "assessments", aid)
    row["notes"] = fetch_all("SELECT n.note, n.created_at, u.email AS doctor FROM doctor_notes n JOIN users u ON u.id=n.doctor_id "
                             "WHERE assessment_id=%s ORDER BY n.created_at", (row["id"],))
    row["id"] = str(row["id"])
    row["state"].get("profile", {}).pop("email", None)
    return row


@router.post("/cases/{aid}/notes")
def case_note(aid: str, body: NoteIn, user=Doctor):
    row = fetch_one("SELECT id FROM assessments WHERE id::text=%s AND shared_with_doctors", (aid,))
    if not row:
        raise HTTPException(404, "غير موجود")
    with tx() as c:
        c.execute("INSERT INTO doctor_notes(doctor_id, assessment_id, note) VALUES (%s,%s,%s)", (user["id"], row["id"], body.note))
        audit(user, "case_note", "assessments", aid, conn=c)
    return {"ok": True}


# ---------------- AI agent findings ----------------
@router.get("/agent-findings")
def findings(user=Doctor, status: Status = "Pending"):
    return fetch_all("SELECT * FROM agent_findings WHERE review_status=%s ORDER BY created_at DESC LIMIT 200", (status,))


@router.post("/agent-findings/{fid}/review")
def review_finding(fid: int, body: ReviewIn, user=Doctor):
    with tx() as c:
        f = c.execute("SELECT * FROM agent_findings WHERE id=%s FOR UPDATE", (fid,)).fetchone()
        if not f:
            raise HTTPException(404, "غير موجود")
        promoted = None
        if body.to_status == "Verified":     # promote to the evidence base so the assistant can use it
            first = next((s for s in f["sources"] if s.get("url")), {})
            promoted = c.execute("""INSERT INTO evidence_records(kind, text_ar, evidence_type, source_name, source_url, source_reliability,
                                      review_status, reviewer_id, reviewer_name, approved_at)
                                    VALUES ('agent_finding',%s,'ai_agent_web',%s,%s,'medium','Verified',%s,%s,now()) RETURNING id""",
                                 (f["answer_ar"], first.get("title", "web"), first.get("url"), user["id"],
                                  user["display_name"] or user["email"])).fetchone()["id"]
        c.execute("UPDATE agent_findings SET review_status=%s, promoted_evidence_id=%s WHERE id=%s", (body.to_status, promoted, fid))
        audit(user, f"agent_finding_{body.to_status.lower()}", "agent_findings", fid, conn=c)
    invalidate()
    return {"id": fid, "review_status": body.to_status, "promoted_evidence_id": promoted}
