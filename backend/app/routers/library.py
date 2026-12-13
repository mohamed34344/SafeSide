"""Cancer Awareness & Prevention library — one uniform 9-section template for every type,
built from the same database the assessment uses."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field

from ..db import fetch_all, fetch_one, tx
from ..engine.conditions import concepts_in
from ..engine.kb import get_kb
from ..services.facilities import all_facilities

router = APIRouter(prefix="/api", tags=["library"])

CATEGORY_AR = {"genetic": "عوامل وراثية", "lifestyle": "عوامل مرتبطة بنمط الحياة", "environmental": "عوامل بيئية",
               "medical": "حالات مرضية مرتبطة بالخطورة", "non_modifiable": "عوامل لا يمكن التحكم فيها"}
ANATOMY_AR = {"prostate": "البروستاتا", "testes": "الخصيتين", "uterus": "الرحم", "cervix": "عنق الرحم", "ovaries": "المبايض"}
SECTION_TITLES = ["ما هو هذا السرطان؟", "كيف يحدث؟", "الأعراض المميزة", "عوامل الخطورة والأسباب", "كيف يمكن الوقاية؟",
                  "الوقاية حسب المرحلة العمرية", "الفحص المبكر", "ماذا يحدث في الحالات المتقدمة؟", "المصادر الطبية"]


def _badge(status: str, kb) -> dict:
    return {"review_status": status, "verified": status == "Verified",
            "label_ar": None if status == "Verified" else "لم تُعتمد بعد من المراجع الطبي للمنصة"}


@router.get("/library/cancers")
def list_cancers():
    rows = fetch_all("""SELECT t.id, t.name_ar, t.name_en, m.slug, m.anatomy_required, m.is_blood_cancer,
                               (SELECT count(*) FROM cases c WHERE c.cancer_type_id = t.id) AS n_cases,
                               (SELECT count(*) FROM source_symptoms s WHERE s.cancer_type_id = t.id) AS n_symptoms
                        FROM cancer_types t JOIN cancer_type_meta m ON m.cancer_type_id = t.id ORDER BY t.id""")
    for r in rows:
        r["anatomy_note_ar"] = ("يخص من لديهم: " + "، ".join(ANATOMY_AR[a] for a in r["anatomy_required"])) if r["anatomy_required"] else None
    return rows


@router.get("/library/shared")
def shared():
    rows = fetch_all("SELECT concept_code, text_ar, source_url, review_status, rule FROM evidence_records "
                     "WHERE kind='library_section' AND cancer_type_id IS NULL")
    kb = get_kb()
    return {r["concept_code"]: {"text_ar": r["text_ar"], "source_url": r["source_url"], "groups": (r["rule"] or {}).get("groups"),
                                **_badge(r["review_status"], kb)} for r in rows}


@router.get("/library/cancers/{slug}")
def cancer_page(slug: str):
    kb = get_kb()
    cid = kb.slug_to_id.get(slug)
    if not cid:
        raise HTTPException(404, "النوع غير موجود")
    cancer = kb.cancers[cid]
    sec = {r["concept_code"]: r for r in fetch_all(
        "SELECT concept_code, text_ar, source_url, source_name, review_status, rule FROM evidence_records "
        "WHERE kind='library_section' AND cancer_type_id=%s AND review_status <> 'Rejected'", (cid,))}
    sh = shared()
    sources: dict[str, str] = {}

    def src(url, name=None):
        if url:
            sources.setdefault(url, name or url)

    def text_section(key):
        r = sec.get(key)
        if not r:
            return {"text_ar": None, **_badge("Pending", kb), "missing": True}
        src(r["source_url"], r["source_name"])
        return {"text_ar": r["text_ar"], "source_url": r["source_url"], **_badge(r["review_status"], kb)}

    # ---- symptoms ordered by strength of evidence ----
    guideline_concepts = {c for r in kb.rules if cid in (r.get("cancer_ids") or []) for c in concepts_in(r["when"])}
    symptoms = []
    seen: set[str] = set()
    for code in kb.concepts:
        evs = kb.links.get(code, {}).get(cid)
        if not evs:
            continue
        meta = kb.concepts[code]
        cc = kb.case_counts.get((cid, code), {})
        tier = 1 if code in guideline_concepts else 2
        for e in evs:
            src(e["source_url"], e["source_name"])
        symptoms.append({
            "concept": code, "tier": tier,
            "tier_ar": "ارتباط قوي في الإرشادات السريرية" if tier == 1 else "مدرج لدى جهة صحية رسمية",
            "names_ar": [e["text_ar"] or e["text_en"] for e in evs], "name_ar": meta["name_ar"],
            "description_ar": meta["desc_ar"], "how_common_ar": _how_common(cc.get("n", 0)), "n_case_reports": cc.get("n", 0),
            "other_causes_ar": meta["other_causes_ar"], "when_eval_ar": meta["when_eval_ar"],
            **_badge(min((e["review_status"] for e in evs), key=lambda s: s != "Verified"), kb),
            "content_review_status": meta["review_status"]})
        seen.add(code)
    # symptoms that appear only in case reports (original view qualified_symptoms)
    name_to_id = {r["name"]: r["id"] for r in fetch_all("SELECT id, name FROM symptoms")}
    for r in fetch_all("SELECT symptom, n_cases FROM qualified_symptoms WHERE cancer_type = %s", (cancer["name_en"],)):
        sid = name_to_id.get(r["symptom"])
        code = next((c for c, m in kb.concepts.items() if sid in m["db_symptom_ids"]), None)
        if code and code not in seen:
            meta = kb.concepts[code]
            symptoms.append({"concept": code, "tier": 3, "tier_ar": "ظهر بكثرة في تقارير الحالات المنشورة",
                             "names_ar": [meta["name_ar"]], "name_ar": meta["name_ar"], "description_ar": meta["desc_ar"],
                             "how_common_ar": _how_common(r["n_cases"]), "n_case_reports": r["n_cases"],
                             "other_causes_ar": meta["other_causes_ar"], "when_eval_ar": meta["when_eval_ar"],
                             **_badge("Pending", kb), "content_review_status": meta["review_status"]})
            seen.add(code)
    symptoms.sort(key=lambda s: (s["tier"], -s["n_case_reports"]))

    # ---- risk factors & prevention ----
    groups: dict[str, list] = {}
    prevention = []
    for h in kb.habits.get(cid, []):
        rule = h.get("rule") or {}
        cat = rule.get("category") or ("lifestyle" if rule.get("kind") == "habit" else "medical")
        src(h["source_url"], h["source_name"])
        item = {"text_ar": h["text_ar"] or h["text_en"], **_badge(h["review_status"], kb)}
        groups.setdefault(cat, []).append(item)
        if rule.get("prevention_ar"):
            prevention.append({"risk_ar": item["text_ar"], "action_ar": rule["prevention_ar"], **_badge(h["review_status"], kb)})
    risk = [{"category": k, "title_ar": CATEGORY_AR[k], "items": groups[k]} for k in CATEGORY_AR if k in groups]

    scr = sec.get("screening")
    screening = None
    if scr:
        src(scr["source_url"], scr["source_name"])
        screening = {**{k: v for k, v in (scr["rule"] or {}).items() if k not in ("id", "section", "sources")},
                     "source_url": scr["source_url"], **_badge(scr["review_status"], kb)}
    age = sh.get("age_groups", {})
    for k in ("what_is_cancer", "how_cancer_develops"):
        src(sh.get(k, {}).get("source_url"))

    return {
        "id": cid, "slug": slug, "name_ar": cancer["name_ar"], "name_en": cancer["name_en"],
        "anatomy_note_ar": ("المعلومات الخاصة بالتشخيص تخص من لديهم: " + "، ".join(ANATOMY_AR[a] for a in cancer["anatomy_required"]) +
                            " — والمكتبة متاحة للجميع للتوعية.") if cancer["anatomy_required"] else None,
        "is_blood_cancer": cancer["is_blood_cancer"],
        "section_titles_ar": SECTION_TITLES,
        "what_is": {**text_section("what_is"), "general": sh.get("what_is_cancer")},
        "how": {**text_section("how"), "general": sh.get("how_cancer_develops")},
        "symptoms": symptoms,
        "risk_factors": risk,
        "risk_note_ar": "وجود عامل خطورة لا يعني حتمية الإصابة، وغيابه لا يعني الحماية الكاملة؛ هذه ارتباطات وليست أسبابًا مؤكدة إلا حيث تنص المصادر.",
        "prevention": prevention,
        "age_groups": {"groups": age.get("groups"), "disclaimer_ar": age.get("text_ar"),
                       "screening_start_ar": (screening or {}).get("start")},
        "screening": screening,
        "advanced": text_section("advanced"),
        "sources": [{"url": u, "name": n} for u, n in sources.items()],
    }


def _how_common(n: int) -> str:
    if n >= 100:
        return "من أكثر الأعراض تكرارًا في تقارير الحالات المنشورة عن هذا النوع"
    if n >= 30:
        return "يتكرر كثيرًا في تقارير الحالات المنشورة"
    if n >= 5:
        return "ورد في عدد من تقارير الحالات المنشورة"
    return "لا تتوفر بيانات كافية عن مدى شيوعه في قاعدة بياناتنا"


@router.get("/library/references")
def references():
    rows = fetch_all("""SELECT source_name, source_url, evidence_type, source_reliability, count(*) AS n_records,
                               count(*) FILTER (WHERE review_status='Verified') AS n_verified
                        FROM evidence_records WHERE source_url IS NOT NULL AND review_status <> 'Rejected'
                        GROUP BY 1,2,3,4 ORDER BY evidence_type, source_name""")
    n_pmc = fetch_one("SELECT count(*) AS n FROM sources")["n"]
    return {"references": rows, "case_report_sources": n_pmc,
            "case_report_note_ar": f"إضافة إلى {n_pmc} تقرير حالة منشور في PubMed Central (مستخرجة آليًا بالكلمات المفتاحية في قاعدة البيانات الأصلية)."}


@router.get("/library/case-sources/{cancer_slug}")
def case_sources(cancer_slug: str, limit: int = 50):
    kb = get_kb()
    cid = kb.slug_to_id.get(cancer_slug)
    if not cid:
        raise HTTPException(404, "النوع غير موجود")
    return fetch_all("""SELECT s.pmc_id, s.title, s.url FROM cases c JOIN sources s ON s.id = c.source_id
                        WHERE c.cancer_type_id = %s ORDER BY s.id DESC LIMIT %s""", (cid, min(limit, 200)))


@router.get("/facilities")
def facilities():
    return all_facilities()


class ContactIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    email: EmailStr | None = None
    message: str = Field(min_length=5, max_length=2000)


@router.post("/contact")
def contact(body: ContactIn):
    with tx() as c:
        c.execute("INSERT INTO contact_messages(name, email, message) VALUES (%s,%s,%s)", (body.name, body.email, body.message))
    return {"ok": True}
