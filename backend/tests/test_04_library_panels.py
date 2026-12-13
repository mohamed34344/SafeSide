"""Library (uniform template for every type), doctor panel and admin panel."""
from app.db import fetch_one
from tests.conftest import login, make_user, new_client, run_assessment, start_session, unverify_all


def test_every_type_has_the_same_template(app_client):
    types = app_client.get("/api/library/cancers").json()
    assert len(types) == 19
    keys = None
    for t in types:
        page = app_client.get(f"/api/library/cancers/{t['slug']}").json()
        k = set(page)
        keys = keys or k
        assert k == keys, t["slug"]
        assert len(page["section_titles_ar"]) == 9
        assert page["what_is"]["text_ar"] and page["screening"] and page["sources"]
        assert page["what_is"]["general"]["text_ar"]               # benign vs malignant, solid vs blood


def test_library_open_to_all_and_badges(app_client):
    page = app_client.get("/api/library/cancers/prostate").json()
    assert page["anatomy_note_ar"]                                   # visible to everyone, with a note
    assert page["symptoms"] and page["symptoms"][0]["label_ar"]      # unverified content is labelled
    br = app_client.get("/api/library/cancers/breast").json()
    tiers = [s["tier"] for s in br["symptoms"]]
    assert tiers == sorted(tiers)                                    # strongest evidence first
    assert br["symptoms"][0]["other_causes_ar"] and br["symptoms"][0]["when_eval_ar"]
    for g in br["risk_factors"]:
        assert g["title_ar"] in ("عوامل وراثية", "عوامل مرتبطة بنمط الحياة", "عوامل بيئية", "حالات مرضية مرتبطة بالخطورة", "عوامل لا يمكن التحكم فيها")
    assert br["prevention"] and set(br["age_groups"]["groups"]) == {"18-27", "28-41", "42+"}


def test_screening_not_claimed_where_none(app_client):
    pan = app_client.get("/api/library/cancers/pancreas").json()
    assert pan["screening"]["available"] is False and pan["screening"]["diagnostic_instead"]


def test_references_and_facilities(app_client):
    refs = app_client.get("/api/library/references").json()
    assert refs["case_report_sources"] == 6713 and refs["references"]
    fac = app_client.get("/api/facilities").json()
    assert fac and all(f["source_url"] for f in fac)


def test_doctor_review_flow_and_audit():
    c = new_client()
    e, p = make_user("doctor")
    login(c, e, p)
    items = c.get("/api/doctor/evidence", params={"status": "Pending", "kind": "symptom_link"}).json()["items"]
    eid = items[0]["id"]
    assert c.post(f"/api/doctor/evidence/{eid}/review", json={"to_status": "Rejected"}).status_code == 422   # reason needed
    assert c.post(f"/api/doctor/evidence/{eid}/review", json={"to_status": "Verified", "note": "ok"}).status_code == 200
    ev = c.get(f"/api/doctor/evidence/{eid}").json()
    assert ev["review_status"] == "Verified" and ev["reviewer_id"] and ev["approved_at"] and ev["history"]
    # editing a verified claim sends it back to Pending
    assert c.patch(f"/api/doctor/evidence/{eid}", json={"text_ar": "نص معدل"}).json()["review_status"] == "Pending"
    assert fetch_one("SELECT count(*) AS n FROM audit_log WHERE entity='evidence_records' AND entity_id=%s", (str(eid),))["n"] >= 2
    # invalid rule syntax is refused
    rid = fetch_one("SELECT id FROM evidence_records WHERE kind='guideline_rule' LIMIT 1")["id"]
    assert c.patch(f"/api/doctor/evidence/{rid}", json={"rule": {"id": "x", "when": {"bogus": 1}}}).status_code == 422
    # add a new reference
    r = c.post("/api/doctor/evidence", json={"kind": "symptom_link", "cancer_type_id": 1, "text_ar": "عرض جديد للاختبار",
                                              "source_name": "WHO", "source_url": "https://www.who.int/x"})
    assert r.json()["review_status"] == "Pending"
    assert c.get("/api/doctor/summary").status_code == 200
    unverify_all()


def test_doctor_sees_only_shared_cases():
    u = new_client()
    start_session(u)
    aid, *_ = run_assessment(u, {"complaints": ["cough"]})
    u.post("/api/auth/register", json={"email": "shares@example.com", "password": "Long-enough-123", "consent_save": True})
    u.post(f"/api/assessments/{aid}/save", json={"consent": True, "share_with_doctors": False})
    d = new_client()
    e, p = make_user("doctor")
    login(d, e, p)
    assert aid not in [x["id"] for x in d.get("/api/doctor/cases").json()]
    assert d.get(f"/api/doctor/cases/{aid}").status_code == 404
    u.patch(f"/api/account/assessments/{aid}/share", params={"share": True})
    assert aid in [x["id"] for x in d.get("/api/doctor/cases").json()]
    case = d.get(f"/api/doctor/cases/{aid}").json()
    assert "email" not in str(case["state"]["profile"])
    assert d.post(f"/api/doctor/cases/{aid}/notes", json={"note": "يرجى مراجعة طبيب صدر"}).status_code == 200


def test_admin_panel():
    a = new_client()
    e, p = make_user("admin")
    login(a, e, p)
    r = a.post("/api/admin/doctors", json={"email": "drnew@example.com", "password": "Doctor-pass-1234", "display_name": "د. اختبار",
                                           "medical_license": "EG-12345"})
    assert r.status_code == 200
    d = new_client()
    login(d, "drnew@example.com", "Doctor-pass-1234")
    assert d.get("/api/doctor/summary").status_code == 200
    assert d.get("/api/admin/stats").status_code == 403
    assert a.post("/api/admin/cancer-types", json={"name_en": "Oral cancer", "name_ar": "سرطان الفم", "slug": "oral"}).status_code == 200
    assert any(t["slug"] == "oral" for t in a.get("/api/library/cancers").json())
    assert a.post("/api/admin/sources", json={"title": "Test source", "url": "https://pmc.ncbi.nlm.nih.gov/x"}).status_code == 200
    assert a.patch("/api/admin/concepts/cough", json={"synonyms": ["كحة", "سعال", "كحه ناشفة"]}).json()["review_status"] == "Pending"
    st = a.get("/api/admin/stats").json()
    assert "totals" in st and st["totals"]["evidence_total"] > 0
    assert a.get("/api/admin/audit").json()
    assert a.get("/api/admin/import-report").json()["tables"]["cases"]["identical"]
    uid = fetch_one("SELECT id FROM users WHERE email='drnew@example.com'")["id"]
    assert a.patch(f"/api/admin/users/{uid}", json={"is_active": False}).status_code == 200
    assert d.get("/api/doctor/summary").status_code == 401          # sessions revoked
