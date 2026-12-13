"""One command to prepare a database: migrations -> lossless import -> seeds -> admin account.

    python -m scripts.setup_db            # safe to run repeatedly
    python -m scripts.setup_db --replace  # wipe the ORIGINAL tables and re-import from SQLite
"""
import argparse
import json
import logging
import sys

from app.config import DATABASE_DIR, get_settings
from app.db import close_pool, migrate
from app.services.importer import ImportVerificationError, import_sqlite
from app.services.seeder import coverage_report, seed_all
from app.services.users import ensure_admin


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print("migrations applied:", migrate() or "none (up to date)")
    try:
        report = import_sqlite(replace=args.replace)
    except ImportVerificationError as e:
        print("IMPORT VERIFICATION FAILED — nothing was committed.\n", e, file=sys.stderr)
        return 2
    (DATABASE_DIR / "import_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("import:", "OK" if report.get("ok") else "DIFFERENCES", report.get("skipped", ""))
    for t, r in report["tables"].items():
        print(f"  {t:28s} sqlite={r['sqlite_rows']:>6} postgres={r['postgres_rows']:>6} identical={r['identical']}")
    print("seed:", seed_all())
    cov = coverage_report()["unmapped_source_symptoms"]
    print(f"source_symptoms not mapped to an engine concept: {len(cov)}", [r["id"] for r in cov])
    s = get_settings()
    if s.admin_email and s.admin_password:
        print("admin:", ensure_admin(s.admin_email, s.admin_password))
    close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
