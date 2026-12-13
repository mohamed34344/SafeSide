"""Lossless import of the original SQLite database into PostgreSQL.

Every original table is copied row-for-row with its original ids, then verified:
row counts AND a content fingerprint (SHA-256 over all rows, sorted) must match.
Any mismatch raises ImportVerificationError and the transaction is rolled back.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from ..config import DATABASE_DIR
from ..db import tx

ORIGINAL_SQLITE = DATABASE_DIR / "original" / "cancer_db.sqlite"

# FK-safe order; columns exactly as in the original schema
TABLES: dict[str, list[str]] = {
    "cancer_types": ["id", "name_en", "name_ar"],
    "sources": ["id", "pmc_id", "title", "url"],
    "symptoms": ["id", "name"],
    "risk_factors": ["id", "name", "kind"],
    "cases": ["id", "cancer_type_id", "source_id", "case_label", "age", "sex", "nationality", "notes",
              "asymptomatic_at_presentation", "method"],
    "case_symptoms": ["case_id", "symptom_id", "evidence"],
    "case_risk_factors": ["case_id", "risk_factor_id", "present", "evidence"],
    "source_symptoms": ["id", "cancer_type_id", "symptom", "source_url", "note", "source_note"],
    "source_habits": ["id", "cancer_type_id", "habit", "kind", "source_url", "note"],
    "settings": ["key", "value", "note"],
    "readme": ["topic", "text"],
}
SERIAL_TABLES = ["cancer_types", "symptoms", "sources", "source_symptoms", "source_habits"]


class ImportVerificationError(RuntimeError):
    pass


def _fingerprint(rows) -> str:
    h = hashlib.sha256()
    for r in sorted(json.dumps(list(r), ensure_ascii=False, default=str) for r in rows):
        h.update(r.encode())
    return h.hexdigest()


def import_sqlite(path: Path = ORIGINAL_SQLITE, replace: bool = False) -> dict:
    """Copy the original database. Returns a verification report per table."""
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    report: dict = {"source": str(path.name), "tables": {}}
    with tx() as conn:
        existing = conn.execute("SELECT count(*) AS n FROM cancer_types").fetchone()["n"]
        # only the ORIGINAL ids count as "already imported" (seeded types such as testis are added later)
        if existing and not replace:
            original_ids = [r[0] for r in src.execute("SELECT id FROM cancer_types")]
            have = conn.execute("SELECT count(*) AS n FROM cancer_types WHERE id = ANY(%s)", (original_ids,)).fetchone()["n"]
            if have == len(original_ids):
                report["skipped"] = "already imported"
                # non-strict: rows added later by admins/doctors are expected differences
                return verify(path, report, strict=False)
        if replace:
            conn.execute("TRUNCATE " + ", ".join(reversed(list(TABLES))) + " CASCADE")
        for table, cols in TABLES.items():
            rows = src.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
            with conn.cursor().copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
                for r in rows:
                    cp.write_row(r)
        for t in SERIAL_TABLES:
            conn.execute(f"SELECT setval('{t}_id_seq', GREATEST((SELECT max(id) FROM {t}), 1000))")
        # verify inside the same transaction: a failure rolls everything back
        _verify_with(conn, src, report)
    return report


def _verify_with(conn, src, report: dict, strict: bool = True) -> dict:
    ok = True
    for table, cols in TABLES.items():
        s_rows = src.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
        id_filter = ""
        if table == "cancer_types":   # rows added by SafeSide (e.g. testis) are not part of the original
            id_filter = f" WHERE id IN ({','.join(str(r[0]) for r in s_rows)})"
        p_rows = [tuple(r.values()) for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}{id_filter}").fetchall()]
        same = len(s_rows) == len(p_rows) and _fingerprint(s_rows) == _fingerprint(p_rows)
        ok &= same
        report["tables"][table] = {"sqlite_rows": len(s_rows), "postgres_rows": len(p_rows), "identical": same}
    # the original views must give the same answers
    for view, key in (("final_symptoms", "cancer_type, symptom, origin"), ("final_habits", "cancer_type, habit, origin"),
                      ("type_overview", "id")):
        s_n = src.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
        flt = ""
        if view == "type_overview":
            flt = " WHERE id IN (" + ",".join(str(r[0]) for r in src.execute("SELECT id FROM cancer_types")) + ")"
        p_n = conn.execute(f"SELECT count(*) AS n FROM {view}{flt}").fetchone()["n"]
        same = s_n == p_n
        ok &= same
        report["tables"][f"view:{view}"] = {"sqlite_rows": s_n, "postgres_rows": p_n, "identical": same}
    report["ok"] = ok
    if not ok and strict:
        raise ImportVerificationError(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def verify(path: Path = ORIGINAL_SQLITE, report: dict | None = None, strict: bool = True) -> dict:
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    report = report or {"source": str(path.name), "tables": {}}
    with tx() as conn:
        return _verify_with(conn, src, report, strict)
