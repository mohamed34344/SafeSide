"""The original database must arrive in PostgreSQL without losing a single record."""
import sqlite3

from app.db import fetch_all, fetch_one
from app.services.importer import ORIGINAL_SQLITE, TABLES, import_sqlite, verify


def test_every_table_identical(database):
    for table, r in database["tables"].items():
        assert r["identical"], (table, r)
        assert r["sqlite_rows"] == r["postgres_rows"]


def test_original_views_still_work():
    src = sqlite3.connect(ORIGINAL_SQLITE)
    s = sorted(src.execute("SELECT cancer_type, symptom, origin, detail FROM final_symptoms").fetchall())
    p = sorted(tuple(r.values()) for r in fetch_all("SELECT cancer_type, symptom, origin, detail FROM final_symptoms"))
    assert s == p
    assert fetch_one("SELECT value FROM settings WHERE key='min_cases'")["value"] == "50"


def test_reimport_is_idempotent_and_keeps_counts():
    before = {t: fetch_one(f"SELECT count(*) AS n FROM {t}")["n"] for t in TABLES}
    rep = import_sqlite()
    assert rep.get("skipped") == "already imported"
    after = {t: fetch_one(f"SELECT count(*) AS n FROM {t}")["n"] for t in TABLES}
    assert before == after


def test_relations_enforced():
    fks = {r["conname"] for r in fetch_all("SELECT conname FROM pg_constraint WHERE contype='f'")}
    assert {"fk_cases_type", "fk_cases_source", "fk_cs_case", "fk_cs_symptom", "fk_crf_case", "fk_crf_rf"} <= fks


def test_verify_report_ok():
    assert verify(strict=False)["ok"]


def test_seeded_type_added_not_replacing_original():
    assert fetch_one("SELECT count(*) AS n FROM cancer_types WHERE id <= 18")["n"] == 18
    assert fetch_one("SELECT origin FROM cancer_type_meta m JOIN cancer_types t ON t.id=m.cancer_type_id WHERE t.name_en='Testicular cancer'")["origin"] == "safeside_seed"
