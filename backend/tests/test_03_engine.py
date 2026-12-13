"""Adaptive question graph, red-flag timing, paths A–D, evidence links and the Verified gate."""
import pytest

from app.engine.evaluate import scan_forbidden
from tests.conftest import new_client, run_assessment, start_session, unverify_all, verify_all


# ---------------------------------------------------------------- branching
def first_after(c, answers: list[tuple[str, object]]):
    v = c.post("/api/assessments").json()
    for qid, val in answers:
        assert v["question"]["id"] == qid, (v["question"]["id"], qid)
        v = c.post(f"/api/assessments/{v['id']}/answer", json={"question_id": qid, "value": val}).json()
    return v


def test_questions_branch_on_answers():
    a, b = new_client(), new_client()
    start_session(a, sex="male")
    start_session(b, sex="male")
    common = [("anatomy", ["prostate", "testes"]), ("breast_check", "no")]
    va = first_after(a, common + [("complaints", ["cough"]), ("other_symptoms", "")])
    vb = first_after(b, common + [("complaints", ["hemoptysis"]), ("other_symptoms", "")])
    assert va["question"]["id"] == "sx:cough:duration"
    # a red-flag symptom gets its danger questions FIRST
    assert vb["question"]["id"] == "sx:hemoptysis:m:amount"


def test_breast_question_asked_to_men_too():
    c = new_client()
    start_session(c, sex="male")
    v = first_after(c, [("anatomy", ["prostate", "testes"])])
    assert v["question"]["id"] == "breast_check"


def test_anatomy_filters_questions():
    m, f = new_client(), new_client()
    start_session(m, sex="male")
    start_session(f, sex="female")
    vm = first_after(m, [("anatomy", ["prostate", "testes"]), ("breast_check", "no")])
    vf = first_after(f, [("anatomy", ["uterus", "cervix", "ovaries"]), ("breast_check", "no")])
    male_opts = {o["value"] for o in vm["question"]["options"]}
    female_opts = {o["value"] for o in vf["question"]["options"]}
    assert "testicular_lump" in male_opts and "postmenopausal_bleeding" not in male_opts
    assert "postmenopausal_bleeding" in female_opts and "testicular_lump" not in female_opts
    # anatomy is editable: after hysterectomy, uterine questions disappear
    h = new_client()
    start_session(h, sex="female")
    vh = first_after(h, [("anatomy", ["ovaries"]), ("breast_check", "no")])
    assert "postmenopausal_bleeding" not in {o["value"] for o in vh["question"]["options"]}


def test_red_flag_alert_comes_before_next_question():
    c = new_client()
    start_session(c, age=50)
    _, _, alerts, _ = run_assessment(c, {"complaints": ["hematemesis"], "sx:hematemesis:m:with": ["faint", "black_stool"]})
    trig = [a for q, al, nxt in alerts for a in al if a["level"] == "emergency"]
    assert trig, alerts
    q, al, nxt = next((x for x in alerts if any(a["level"] == "emergency" for a in x[1])))
    assert q == "sx:hematemesis:m:with" and nxt is not None          # assessment continues after the alert
    assert "123" in trig[0]["message_ar"] and trig[0]["symptom_ar"]   # names the exact symptom


def test_minimum_depth_for_non_urgent_but_not_fixed():
    c = new_client()
    start_session(c, age=30)
    _, v, _, asked = run_assessment(c, {"complaints": ["none"]})
    assert len(asked) >= 15
    c2 = new_client()
    start_session(c2, age=60)
    _, _, _, asked2 = run_assessment(c2, {"complaints": ["dysphagia", "weight_loss", "abdominal_pain"]})
    assert len(asked2) > len(asked)                                     # depth grows with the answers


def test_back_prunes_the_branch():
    c = new_client()
    start_session(c, sex="male")
    v = first_after(c, [("anatomy", ["prostate", "testes"]), ("breast_check", "no"), ("complaints", ["cough"]), ("other_symptoms", "")])
    aid = v["id"]
    assert v["question"]["id"] == "sx:cough:duration"
    v = c.post(f"/api/assessments/{aid}/back").json()
    v = c.post(f"/api/assessments/{aid}/back").json()
    assert v["question"]["id"] == "complaints"
    v = c.post(f"/api/assessments/{aid}/answer", json={"question_id": "complaints", "value": ["headache"]}).json()
    v = c.post(f"/api/assessments/{aid}/answer", json={"question_id": "other_symptoms", "value": ""}).json()
    assert v["question"]["id"].startswith("sx:headache:")


def test_invalid_answers_rejected():
    c = new_client()
    start_session(c)
    v = c.post("/api/assessments").json()
    aid = v["id"]
    assert c.post(f"/api/assessments/{aid}/answer", json={"question_id": "anatomy", "value": ["spleen"]}).status_code == 422
    assert c.post(f"/api/assessments/{aid}/answer", json={"question_id": "sx:cough:duration", "value": "3"}).status_code == 422
    assert c.post(f"/api/assessments/{aid}/answer", json={"question_id": "anatomy", "value": ["none", "prostate"]}).status_code == 422


def test_free_text_synonyms_are_understood():
    c = new_client()
    start_session(c)
    v = first_after(c, [("anatomy", ["prostate", "testes"]), ("breast_check", "no"), ("complaints", ["none"])])
    v = c.post(f"/api/assessments/{v['id']}/answer", json={"question_id": "other_symptoms", "value": "عندي ترجيع دم من امبارح"}).json()
    assert v["question"]["id"].startswith("sx:hematemesis:")


# ---------------------------------------------------------------- paths & gate
@pytest.fixture
def verified():
    c = verify_all()
    yield c
    unverify_all()


def result_for(age, sex, script):
    c = new_client()
    start_session(c, age=age, sex=sex)
    aid, *_ = run_assessment(c, script)
    r = c.get(f"/api/assessments/{aid}/result").json()
    assert not scan_forbidden(r["result"])
    return r


M = {"anatomy": ["prostate", "testes"], "breast_check": "no"}
F = {"anatomy": ["uterus", "cervix", "ovaries"], "breast_check": "no"}


def test_path_A(verified):
    r = result_for(45, "male", {**M, "complaints": ["cough"], "sx:cough:duration": "3", "sx:cough:cause": "yes", "sx:cough:trend": "better",
                                 "sx:cough:severity": "1"})
    assert r["result"]["path"] == "A"
    assert "ضمان" in r["result"]["headline_ar"]                    # explicitly not a guarantee
    assert r["result"]["groups"]["lifestyle"] == ["cough"]


def test_path_B(verified):
    r = result_for(34, "female", {**F, "complaints": ["fatigue"], "sx:fatigue:duration": "45", "sx:fatigue:severity": "2"})
    res = r["result"]
    assert res["path"] == "B" and not res["cancer_evidence"]["types"]
    assert res["specialties_ar"] and any("صورة دم" in t for t in res["tests_ar"])


def test_path_C_with_reasons(verified):
    r = result_for(60, "male", {**M, "complaints": ["dysphagia"], "sx:dysphagia:duration": "45", "sx:dysphagia:trend": "worse"})
    res = r["result"]
    assert res["path"] == "C"
    slugs = {t["slug"] for t in res["cancer_evidence"]["types"]}
    assert {"esophagus", "stomach"} <= slugs
    for t in res["cancer_evidence"]["types"]:
        assert t["reasons"] and t["why_listed_ar"] and t["tests_ar"] and t["specialty_ar"]
        assert all(rs["source_url"] for rs in t["reasons"])
    assert "ليس تشخيص" in res["headline_ar"]


def test_path_D(verified):
    r = result_for(50, "male", {**M, "complaints": ["chest_pain"], "sx:chest_pain:m:features": ["sudden_persistent", "spreading"]})
    assert r["result"]["path"] == "D" and r["result"]["attention"]["level"] == "emergency"
    assert any(f["kind"] == "emergency" for f in r["facilities"])


def test_several_cancers_each_explained(verified):
    r = result_for(62, "male", {**M, "complaints": ["weight_loss", "appetite_loss"], "sx:weight_loss:duration": "135",
                                 "sx:weight_loss:m:kg_lost": 8, "sx:weight_loss:m:current_kg": 70, "sx:appetite_loss:duration": "135"})
    types = r["result"]["cancer_evidence"]["types"]
    assert len(types) >= 2 and all(t["why_listed_ar"] for t in types)


def test_case_reports_alone_never_trigger_C(verified):
    # night sweats: case reports exist for lymphoma, but alone (short, explained) it is not a reason
    r = result_for(40, "male", {**M, "complaints": ["night_sweats"], "sx:night_sweats:duration": "14", "sx:night_sweats:cause": "yes"})
    assert r["result"]["path"] in ("A", "B")


def test_unverified_evidence_is_not_used():
    unverify_all()
    r = result_for(60, "male", {**M, "complaints": ["dysphagia"], "sx:dysphagia:duration": "45", "sx:dysphagia:trend": "worse"})
    assert r["result"]["path"] == "B" and not r["result"]["cancer_evidence"]["types"]


def test_rejected_rule_is_removed(verified):
    from app.db import fetch_one
    rid = fetch_one("SELECT id FROM evidence_records WHERE kind='guideline_rule' AND rule->>'id'='ng12_1.4.1a'")["id"]
    r = verified.post(f"/api/doctor/evidence/{rid}/review", json={"to_status": "Rejected", "note": "test rejection"})
    assert r.status_code == 200
    res = result_for(40, "female", {**F, "breast_check": "yes", "breast_which": ["breast_lump"], "complaints": ["none"],
                                    "sx:breast_lump:duration": "14"})["result"]
    assert all(rs.get("rule_id") != "ng12_1.4.1a" for t in res["cancer_evidence"]["types"] for rs in t["reasons"])


def test_result_has_all_required_sections(verified):
    r = result_for(55, "female", {**F, "complaints": ["postmenopausal_bleeding"], "menopause": "yes",
                                   "sx:postmenopausal_bleeding:duration": "14", "family_history": ["1"]})
    res = r["result"]
    assert res["symptoms"]                                  # 1 symptoms
    assert "family_ar" in res["history"]                    # 2 medical history
    assert res["attention"]["label_ar"]                     # 3 attention level
    assert "has_association" in res["cancer_evidence"]      # 4 evidence
    assert res["cancer_evidence"]["types"]                  # 5 types
    assert res["cancer_evidence"]["types"][0]["why_listed_ar"]   # 6 why listed
    assert res["symptoms"][0]["other_causes_ar"]            # 7 other causes
    assert res["tests_ar"]                                  # 8 tests
    assert res["specialties_ar"]                            # 9 specialty
    assert "facilities" in r                                # 10 where in Egypt
    assert "%" not in str(res["cancer_evidence"])           # no probability percentages


def test_minor_rules_and_note(verified):
    r = new_client()
    start_session(r, age=15, sex="male", guardian=True)
    aid, *_ = run_assessment(r, {**M, "complaints": ["bone_pain"], "sx:bone_pain:duration": "14"})
    res = r.get(f"/api/assessments/{aid}/result").json()
    assert res["result"]["minor"] and res["result"]["minor_note_ar"]
    assert any("57357" in (f["name_en"] or "") for f in res["facilities"])
