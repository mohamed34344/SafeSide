"""Test setup: a dedicated PostgreSQL database (TEST_DATABASE_URL) rebuilt from scratch once per run:
migrations -> lossless import of the original SQLite file -> seeds."""
import os
import uuid

import pytest

os.environ.setdefault("TEST_DATABASE_URL", "postgresql://safeside:safeside_dev@localhost:5432/safeside_test")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["APP_ENV"] = "test"
os.environ["DEMO_MODE"] = "false"
os.environ["LLM_BASE_URL"] = ""
os.environ["SEARCH_PROVIDER"] = "none"
os.environ["SECRET_KEY"] = "test-secret-key-test-secret-key-0123456789"

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.engine.kb import invalidate  # noqa: E402
from app.security import assistant_limiter, login_limiter, session_limiter  # noqa: E402

H = {"x-safeside": "1"}


@pytest.fixture(scope="session", autouse=True)
def database():
    get_settings.cache_clear()
    with db.pool().connection() as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        c.commit()
    from app.services.importer import import_sqlite
    from app.services.seeder import seed_all
    db.migrate()
    report = import_sqlite()
    assert report["ok"], report
    seed_all()
    invalidate()
    yield report
    db.close_pool()


@pytest.fixture(autouse=True)
def _reset_limits():
    for lim in (login_limiter, session_limiter, assistant_limiter):
        lim.reset()
    invalidate()
    yield


@pytest.fixture
def app_client():
    from app.main import app
    with TestClient(app) as c:
        c.headers.update(H)
        yield c


def new_client():
    from app.main import app
    c = TestClient(app)
    c.headers.update(H)
    return c


def start_session(c, age=40, sex="male", guardian=False, email=None):
    r = c.post("/api/session/start", json={"email": email or f"v{uuid.uuid4().hex[:8]}@example.com", "age": age, "sex": sex,
                                           "accept_processing": True, "guardian_consent": guardian})
    assert r.status_code == 200, r.text
    return r.json()


def default_value(q):
    """A neutral answer for any question the script does not cover."""
    vals = [o["value"] for o in q["options"]]
    if q["id"] == "anatomy":
        return q.get("default", [])
    if q["kind"] == "multi":
        return ["none"] if "none" in vals else [vals[0]]
    if q["kind"] == "single":
        if q["id"].endswith(":cause"):
            return "no"
        for pref in ("never", "no", "same", "sometimes", "0", "1"):
            if pref in vals:
                return pref
        return vals[0]
    if q["kind"] == "number":
        return q.get("min") or 1
    return ""


def run_assessment(c, script: dict, max_steps=90):
    """Answer questions until done. Returns (final view, list of (qid, alerts) seen, asked ids)."""
    v = c.post("/api/assessments").json()
    aid = v["id"]
    asked, alerts = [], []
    for _ in range(max_steps):
        q = v.get("question")
        if not q:
            break
        val = script.get(q["id"], default_value(q))
        asked.append(q["id"])
        r = c.post(f"/api/assessments/{aid}/answer", json={"question_id": q["id"], "value": val})
        assert r.status_code == 200, (q["id"], val, r.text)
        v = r.json()
        if v["alerts"]:
            alerts.append((q["id"], v["alerts"], (v.get("question") or {}).get("id")))
    assert v["status"] == "completed", asked
    return aid, v, alerts, asked


def make_user(role="user", email=None, password="Very-strong-pass-123"):
    from app.security import hash_password
    email = email or f"{role}{uuid.uuid4().hex[:6]}@example.com"
    with db.tx() as c:
        c.execute("INSERT INTO users(email, password_hash, role, display_name) VALUES (%s,%s,%s,%s)",
                  (email, hash_password(password), role, f"Dr {role}"))
    return email, password


def login(c, email, password):
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def verify_all(kind=None, kinds=None):
    """Mark evidence Verified the same way a doctor would (through the API) — used to test the gated paths."""
    email, pw = make_user("doctor")
    c = new_client()
    login(c, email, pw)
    q = "SELECT id FROM evidence_records WHERE review_status <> 'Verified'"
    params = []
    if kind:
        q += " AND kind = %s"; params.append(kind)
    if kinds:
        q += " AND kind = ANY(%s)"; params.append(kinds)
    ids = [r["id"] for r in db.fetch_all(q, params)]
    for i in range(0, len(ids), 400):
        r = c.post("/api/doctor/evidence/bulk-review", json={"ids": ids[i:i + 400], "to_status": "Verified", "note": "test"})
        assert r.status_code == 200, r.text
    invalidate()
    return c


def unverify_all():
    with db.tx() as c:
        c.execute("UPDATE evidence_records SET review_status='Pending', reviewer_id=NULL, approved_at=NULL WHERE kind <> 'agent_finding'")
    invalidate()
