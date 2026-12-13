"""Load the reviewed-by-humans seed files (database/seeds/*.yaml) into PostgreSQL.

Idempotent. Rows that a doctor already Reviewed/Verified/Rejected are never
overwritten by a re-seed: only rows still Pending get refreshed text.
"""
from __future__ import annotations

from urllib.parse import urlparse

import yaml

from ..config import DATABASE_DIR
from ..db import jsonb, tx

SEEDS = DATABASE_DIR / "seeds"

ORG_NAMES = {
    "who.int": ("World Health Organization (WHO) fact sheet", "high"),
    "moh.gov.sa": ("Saudi Ministry of Health awareness platform", "high"),
    "gesund.bund.de": ("German Federal Ministry of Health portal (gesund.bund.de)", "high"),
    "clevelandclinicabudhabi.ae": ("Cleveland Clinic Abu Dhabi health library", "medium"),
    "mayoclinic.org": ("Mayo Clinic", "high"),
    "medicoverhospitals.in": ("Medicover Hospitals", "medium"),
    "nice.org.uk": ("NICE guideline", "high"),
    "nhs.uk": ("NHS", "high"),
    "cancer.gov": ("U.S. National Cancer Institute (PDQ)", "high"),
    "uspreventiveservicestaskforce.org": ("U.S. Preventive Services Task Force", "high"),
}


def load(name: str) -> dict:
    return yaml.safe_load((SEEDS / name).read_text(encoding="utf-8"))


def org_for(url: str | None) -> tuple[str, str]:
    host = urlparse(url or "").netloc.lower()
    for dom, val in ORG_NAMES.items():
        if host == dom or host.endswith("." + dom):
            return val
    return (host or "unknown source", "medium")


UPSERT_ORIGIN = """
INSERT INTO evidence_records(kind, text_en, text_ar, cancer_type_id, concept_code, evidence_type, source_name,
                             source_url, source_reliability, rule, origin_table, origin_id)
VALUES (%(kind)s, %(text_en)s, %(text_ar)s, %(cancer_type_id)s, %(concept_code)s, %(evidence_type)s, %(source_name)s,
        %(source_url)s, %(rel)s, %(rule)s, %(origin_table)s, %(origin_id)s)
ON CONFLICT (origin_table, origin_id, kind) WHERE origin_table IS NOT NULL DO UPDATE
  SET text_en = EXCLUDED.text_en, text_ar = EXCLUDED.text_ar, concept_code = EXCLUDED.concept_code,
      source_name = EXCLUDED.source_name, rule = EXCLUDED.rule, updated_at = now()
  WHERE evidence_records.review_status = 'Pending'
"""

UPSERT_RULE = """
INSERT INTO evidence_records(kind, text_en, text_ar, cancer_type_id, concept_code, evidence_type, source_name,
                             source_url, source_reliability, rule)
VALUES (%(kind)s, %(text_en)s, %(text_ar)s, %(cancer_type_id)s, %(concept_code)s, %(evidence_type)s, %(source_name)s,
        %(source_url)s, %(rel)s, %(rule)s)
ON CONFLICT (kind, (rule->>'id')) WHERE rule ? 'id' DO UPDATE
  SET text_en = EXCLUDED.text_en, text_ar = EXCLUDED.text_ar, rule = EXCLUDED.rule,
      cancer_type_id = EXCLUDED.cancer_type_id, source_url = EXCLUDED.source_url, updated_at = now()
  WHERE evidence_records.review_status = 'Pending'
"""


def seed_all() -> dict:
    concepts = load("concepts.yaml")
    rules = load("rules.yaml")
    cancers = load("cancers.yaml")
    tr = load("translations.yaml")
    fac = load("facilities.yaml")
    stats: dict[str, int] = {}

    with tx() as conn:
        # ---- cancer types: metadata for the 18 originals + seeded new types ----
        slug_to_id: dict[str, int] = {}
        for c in cancers["cancers"]:
            cid = c.get("id")
            if cid is None:
                nt = c["new_type"]
                row = conn.execute("SELECT id FROM cancer_types WHERE name_en = %s", (nt["name_en"],)).fetchone()
                cid = row["id"] if row else conn.execute(
                    "INSERT INTO cancer_types(name_en, name_ar) VALUES (%s,%s) RETURNING id",
                    (nt["name_en"], nt["name_ar"])).fetchone()["id"]
                origin = "safeside_seed"
            else:
                origin = "original_db"
            slug_to_id[c["slug"]] = cid
            conn.execute(
                """INSERT INTO cancer_type_meta(cancer_type_id, slug, anatomy_required, specialty_ar, is_blood_cancer, origin)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (cancer_type_id) DO UPDATE SET slug=EXCLUDED.slug, anatomy_required=EXCLUDED.anatomy_required,
                     specialty_ar=EXCLUDED.specialty_ar, is_blood_cancer=EXCLUDED.is_blood_cancer""",
                (cid, c["slug"], c.get("anatomy") or [], c.get("specialty"), bool(c.get("blood")), origin))
        stats["cancer_types"] = len(slug_to_id)

        # ---- translations of original rows ----
        n = 0
        for entity, key in (("symptoms", "symptoms"), ("risk_factors", "risk_factors"), ("source_symptoms", "source_symptoms")):
            for eid, text in tr[key].items():
                conn.execute("INSERT INTO translations VALUES (%s,%s,%s) ON CONFLICT (entity, entity_id) DO UPDATE SET text_ar=EXCLUDED.text_ar",
                             (entity, int(eid), text)); n += 1
        habit_meta: dict[int, list] = {}
        for eid, (text, cat, prevention) in tr["source_habits"].items():
            habit_meta[int(eid)] = [text, cat, prevention]
            conn.execute("INSERT INTO translations VALUES ('source_habits',%s,%s) ON CONFLICT (entity, entity_id) DO UPDATE SET text_ar=EXCLUDED.text_ar",
                         (int(eid), text)); n += 1
        stats["translations"] = n

        # ---- symptom concepts ----
        src_to_concept: dict[int, str] = {}
        for c in concepts["concepts"]:
            for sid in c.get("src") or []:
                src_to_concept.setdefault(sid, c["code"])
            conn.execute(
                """INSERT INTO symptom_concepts(code, name_ar, group_code, specificity, episodic, anatomy_required, modules,
                     db_symptom_ids, source_symptom_ids, synonyms, desc_ar, other_causes_ar, when_eval_ar, specialty_ar, tests_ar, self_care_ar)
                   VALUES (%(code)s,%(ar)s,%(group)s,%(specificity)s,%(episodic)s,%(anatomy)s,%(modules)s,%(db)s,%(src)s,%(synonyms)s,
                     %(desc)s,%(other)s,%(when)s,%(spec)s,%(tests)s,%(self)s)
                   ON CONFLICT (code) DO UPDATE SET name_ar=EXCLUDED.name_ar, group_code=EXCLUDED.group_code,
                     specificity=EXCLUDED.specificity, episodic=EXCLUDED.episodic, anatomy_required=EXCLUDED.anatomy_required,
                     modules=EXCLUDED.modules, db_symptom_ids=EXCLUDED.db_symptom_ids, source_symptom_ids=EXCLUDED.source_symptom_ids,
                     synonyms=EXCLUDED.synonyms, desc_ar=EXCLUDED.desc_ar, other_causes_ar=EXCLUDED.other_causes_ar,
                     when_eval_ar=EXCLUDED.when_eval_ar, specialty_ar=EXCLUDED.specialty_ar, tests_ar=EXCLUDED.tests_ar,
                     self_care_ar=EXCLUDED.self_care_ar
                   WHERE symptom_concepts.review_status = 'Pending'""",
                {"code": c["code"], "ar": c["ar"], "group": c["group"], "specificity": c["specificity"],
                 "episodic": bool(c.get("episodic")), "anatomy": c.get("anatomy"), "modules": c.get("modules") or [],
                 "db": c.get("db") or [], "src": c.get("src") or [], "synonyms": c.get("synonyms") or [],
                 "desc": c.get("desc"), "other": c.get("other_causes"), "when": c.get("when_eval"),
                 "spec": c.get("specialty"), "tests": c.get("tests"), "self": c.get("self_care")})
        stats["concepts"] = len(concepts["concepts"])

        # ---- evidence: symptom links from official pages (source_symptoms) ----
        rows = conn.execute("SELECT id, cancer_type_id, symptom, source_url, note FROM source_symptoms").fetchall()
        tr_ss = {int(k): v for k, v in tr["source_symptoms"].items()}
        for r in rows:
            name, rel = org_for(r["source_url"])
            conn.execute(UPSERT_ORIGIN, {
                "kind": "symptom_link", "text_en": r["symptom"], "text_ar": tr_ss.get(r["id"]),
                "cancer_type_id": r["cancer_type_id"], "concept_code": src_to_concept.get(r["id"]),
                "evidence_type": "official_health_org", "source_name": name, "source_url": r["source_url"],
                "rel": rel, "rule": None, "origin_table": "source_symptoms", "origin_id": r["id"]})
        stats["symptom_links"] = len(rows)

        # ---- evidence: risk factor links (source_habits) ----
        rows = conn.execute("SELECT id, cancer_type_id, habit, kind, source_url FROM source_habits").fetchall()
        for r in rows:
            name, rel = org_for(r["source_url"])
            meta = habit_meta.get(r["id"], [None, None, None])
            conn.execute(UPSERT_ORIGIN, {
                "kind": "risk_factor_link", "text_en": r["habit"], "text_ar": meta[0], "cancer_type_id": r["cancer_type_id"],
                "concept_code": None, "evidence_type": "official_health_org", "source_name": name,
                "source_url": r["source_url"], "rel": rel,
                "rule": jsonb({"category": meta[1], "prevention_ar": meta[2], "kind": r["kind"]}),
                "origin_table": "source_habits", "origin_id": r["id"]})
        stats["risk_factor_links"] = len(rows)

        # ---- evidence: case-report aggregates (context only) ----
        rows = conn.execute("""SELECT ca.cancer_type_id, cs.symptom_id, count(DISTINCT cs.case_id) AS n
                               FROM case_symptoms cs JOIN cases ca ON ca.id = cs.case_id
                               GROUP BY 1, 2 HAVING count(DISTINCT cs.case_id) >= 5""").fetchall()
        tr_s = {int(k): v for k, v in tr["symptoms"].items()}
        for r in rows:
            conn.execute(UPSERT_ORIGIN, {
                "kind": "case_report_aggregate",
                "text_en": f"symptom #{r['symptom_id']} reported in {r['n']} published case reports",
                "text_ar": f"ورد عرض «{tr_s.get(r['symptom_id'], r['symptom_id'])}» في {r['n']} تقرير حالة منشور",
                "cancer_type_id": r["cancer_type_id"], "concept_code": None, "evidence_type": "case_reports",
                "source_name": "PubMed Central case reports (keyword extraction, original DB)",
                "source_url": "https://pmc.ncbi.nlm.nih.gov/", "rel": "low",
                "rule": jsonb({"symptom_id": r["symptom_id"], "n_cases": r["n"]}),
                "origin_table": "case_symptoms_agg", "origin_id": r["cancer_type_id"] * 10000 + r["symptom_id"]})
        stats["case_report_aggregates"] = len(rows)

        # ---- evidence: red flags + guideline rules ----
        srcs = rules["sources"]
        for rf in rules["red_flags"]:
            s = srcs[rf["source"]]
            conn.execute(UPSERT_RULE, {
                "kind": "red_flag", "text_en": rf["id"], "text_ar": rf["symptom_ar"], "cancer_type_id": None,
                "concept_code": None, "evidence_type": s["type"], "source_name": s["name"], "source_url": s["url"],
                "rel": s["reliability"], "rule": jsonb(rf)})
        for gr in rules["guideline_rules"]:
            s = srcs["nice_ng12"]
            cancers_list = gr["cancer"] if isinstance(gr["cancer"], list) else ([gr["cancer"]] if gr["cancer"] else [])
            rule = dict(gr, cancer_ids=[slug_to_id[c] for c in cancers_list])
            conn.execute(UPSERT_RULE, {
                "kind": "guideline_rule", "text_en": f"NICE NG12 recommendation {gr['id'].split('_', 1)[1]}",
                "text_ar": gr["why_ar"], "cancer_type_id": rule["cancer_ids"][0] if rule["cancer_ids"] else None,
                "concept_code": None, "evidence_type": s["type"], "source_name": s["name"],
                "source_url": s["url"], "rel": s["reliability"], "rule": jsonb(rule)})
        stats["red_flags"] = len(rules["red_flags"])
        stats["guideline_rules"] = len(rules["guideline_rules"])
        oc = rules["official_source_channel"]
        conn.execute(UPSERT_RULE, {
            "kind": "guideline_rule", "text_en": "official-source channel (3-week persistence rule)",
            "text_ar": oc["rationale_ar"], "cancer_type_id": None, "concept_code": None,
            "evidence_type": "official_health_org", "source_name": oc["source_name"], "source_url": oc["source_url"],
            "rel": "high", "rule": jsonb({"id": "official_source_channel", **oc, "channel": True})})

        # ---- evidence: library sections ----
        n = 0
        for key in ("what_is_cancer", "how_cancer_develops"):
            sec = cancers["shared"][key]
            conn.execute(UPSERT_RULE, {"kind": "library_section", "text_en": key, "text_ar": sec["text"],
                                       "cancer_type_id": None, "concept_code": key, "evidence_type": "official_health_org",
                                       "source_name": org_for(sec["source"])[0], "source_url": sec["source"], "rel": "high",
                                       "rule": jsonb({"id": f"lib:shared:{key}", "section": key})}); n += 1
        conn.execute(UPSERT_RULE, {"kind": "library_section", "text_en": "age_groups", "text_ar": cancers["shared"]["disclaimer"],
                                   "cancer_type_id": None, "concept_code": "age_groups", "evidence_type": "expert_review",
                                   "source_name": "SafeSide editorial (general prevention advice)", "source_url": None, "rel": "medium",
                                   "rule": jsonb({"id": "lib:shared:age_groups", "section": "age_groups",
                                                  "groups": cancers["shared"]["age_groups"]})}); n += 1
        for c in cancers["cancers"]:
            cid = slug_to_id[c["slug"]]
            for sec in ("what_is", "how", "advanced"):
                src = (c.get("screening") or {}).get("sources", [None])[0]
                if sec == "what_is" or sec == "how":
                    src = cancers["shared"]["what_is_cancer"]["source"] if c["slug"] not in ("bone_sarcoma", "soft_tissue_sarcoma") else src
                conn.execute(UPSERT_RULE, {"kind": "library_section", "text_en": sec, "text_ar": c[sec], "cancer_type_id": cid,
                                           "concept_code": sec, "evidence_type": "official_health_org",
                                           "source_name": org_for(src)[0], "source_url": src, "rel": "high",
                                           "rule": jsonb({"id": f"lib:{c['slug']}:{sec}", "section": sec})}); n += 1
            scr = c["screening"]
            conn.execute(UPSERT_RULE, {"kind": "library_section", "text_en": "screening", "text_ar": scr.get("who"),
                                       "cancer_type_id": cid, "concept_code": "screening", "evidence_type": "clinical_guideline",
                                       "source_name": org_for(scr["sources"][0])[0], "source_url": scr["sources"][0], "rel": "high",
                                       "rule": jsonb({"id": f"lib:{c['slug']}:screening", "section": "screening", **scr})}); n += 1
        stats["library_sections"] = n

        # ---- Egypt facilities ----
        for f in fac["facilities"]:
            conn.execute(
                """INSERT INTO facilities(name_ar, name_en, kind, services, audience_ar, governorate, address_ar, phone, website,
                     source_url, last_checked, notes_ar)
                   SELECT %(name_ar)s,%(name_en)s,%(kind)s,%(services)s,%(audience_ar)s,%(governorate)s,%(address_ar)s,%(phone)s,
                     %(website)s,%(source_url)s,%(last_checked)s,%(notes_ar)s
                   WHERE NOT EXISTS (SELECT 1 FROM facilities WHERE name_ar = %(name_ar)s)""",
                {k: f.get(k) for k in ("name_ar", "name_en", "kind", "services", "audience_ar", "governorate", "address_ar",
                                       "phone", "website", "source_url", "last_checked", "notes_ar")})
        stats["facilities"] = len(fac["facilities"])

        conn.execute("INSERT INTO usage_events(kind, detail) VALUES ('seed', %s)", (str(stats),))
    return stats


def coverage_report() -> dict:
    """Which original source_symptoms rows are not mapped to any engine concept (for admins)."""
    concepts = load("concepts.yaml")["concepts"]
    mapped = {sid for c in concepts for sid in (c.get("src") or [])}
    with tx() as conn:
        rows = conn.execute("SELECT id, symptom FROM source_symptoms ORDER BY id").fetchall()
    return {"unmapped_source_symptoms": [r for r in rows if r["id"] not in mapped]}
