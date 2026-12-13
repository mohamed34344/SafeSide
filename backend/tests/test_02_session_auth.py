"""Login screen, sessions, accounts — and 'nothing is stored without consent'."""
from datetime import datetime, timedelta, timezone

from app.db import fetch_one, tx
from tests.conftest import login, make_user, new_client, run_assessment, start_session


def test_age_limit_and_consent(app_client):
    base = {"email": "a@example.com", "sex": "male", "accept_processing": True}
    assert app_client.post("/api/session/start", json={**base, "age": 12}).status_code == 422
    assert app_client.post("/api/session/start", json={**base, "age": 16}).status_code == 422          # guardian missing
    assert app_client.post("/api/session/start", json={**base, "age": 16, "guardian_consent": True}).status_code == 200
    assert app_client.post("/api/session/start", json={**base, "age": 30, "accept_processing": False}).status_code == 422
    assert app_client.post("/api/session/start", json={**base, "age": 30, "email": "not-an-email"}).status_code == 422


def test_session_cookie_is_httponly_and_email_masked(app_client):
    r = app_client.post("/api/session/start", json={"email": "someone@example.com", "age": 30, "sex": "female", "accept_processing": True})
    assert "httponly" in r.headers["set-cookie"].lower()
    me = app_client.get("/api/session").json()
    assert me["active"] and me["email_masked"].startswith("so***@")
    assert "someone@example.com" not in r.text


def test_csrf_header_required(app_client):
    c = new_client()
    c.headers.pop("x-safeside")
    assert c.post("/api/session/start", json={}).status_code == 403


def test_register_login_logout(app_client):
    start_session(app_client)
    r = app_client.post("/api/auth/register", json={"email": "newuser@example.com", "password": "short", "consent_save": True})
    assert r.status_code == 422
    r = app_client.post("/api/auth/register", json={"email": "newuser@example.com", "password": "Long-enough-123", "consent_save": False})
    assert r.status_code == 422
    r = app_client.post("/api/auth/register", json={"email": "newuser@example.com", "password": "Long-enough-123", "consent_save": True})
    assert r.status_code == 200 and r.json()["role"] == "user"
    assert app_client.get("/api/auth/me").json()["authenticated"]
    app_client.post("/api/auth/logout")
    assert not app_client.get("/api/auth/me").json()["authenticated"]
    assert app_client.post("/api/auth/login", json={"email": "newuser@example.com", "password": "wrong-password"}).status_code == 401
    login(app_client, "newuser@example.com", "Long-enough-123")
    # passwords are stored hashed
    assert fetch_one("SELECT password_hash FROM users WHERE email='newuser@example.com'")["password_hash"].startswith("$argon2")


def test_login_rate_limited(app_client):
    codes = [app_client.post("/api/auth/login", json={"email": "x@example.com", "password": "nope-nope"}).status_code for _ in range(12)]
    assert 429 in codes


def test_not_saved_without_consent(app_client):
    start_session(app_client, age=35)
    aid, v, _, _ = run_assessment(app_client, {"complaints": ["cough"]})
    row = fetch_one("SELECT persisted, user_id, visitor_session_id FROM assessments WHERE id=%s", (aid,))
    assert row["persisted"] is False and row["user_id"] is None
    # saving needs an account...
    assert app_client.post(f"/api/assessments/{aid}/save", json={"consent": True}).status_code == 401
    # ...and explicit consent
    app_client.post("/api/auth/register", json={"email": "saver@example.com", "password": "Long-enough-123", "consent_save": True})
    assert app_client.post(f"/api/assessments/{aid}/save", json={"consent": False}).status_code == 422
    r = app_client.post(f"/api/assessments/{aid}/save", json={"consent": True, "share_with_doctors": False})
    assert r.status_code == 200
    row = fetch_one("SELECT persisted, user_id, visitor_session_id FROM assessments WHERE id=%s", (aid,))
    assert row["persisted"] and row["visitor_session_id"] is None
    assert fetch_one("SELECT count(*) AS n FROM consents c JOIN users u ON u.id=c.user_id WHERE u.email='saver@example.com' AND kind='save_data'")["n"] >= 1


def test_decline_deletes_everything_now(app_client):
    v = start_session(app_client, email="declines@example.com")
    aid, *_ = run_assessment(app_client, {"complaints": ["headache"]})
    r = app_client.post(f"/api/assessments/{aid}/discard")
    assert r.status_code == 200
    assert fetch_one("SELECT 1 FROM assessments WHERE id=%s", (aid,)) is None
    assert fetch_one("SELECT 1 FROM visitor_sessions WHERE email='declines@example.com'") is None
    assert not app_client.get("/api/session").json()["active"]


def test_expired_sessions_are_purged(app_client):
    from app.main import purge_expired
    start_session(app_client, email="expires@example.com")
    aid, *_ = run_assessment(app_client, {"complaints": ["cough"]})
    with tx() as c:
        c.execute("UPDATE visitor_sessions SET expires_at=%s WHERE email='expires@example.com'",
                  (datetime.now(timezone.utc) - timedelta(minutes=1),))
    res = purge_expired()
    assert res["visitor_sessions"] >= 1
    assert fetch_one("SELECT 1 FROM assessments WHERE id=%s", (aid,)) is None
    assert fetch_one("SELECT 1 FROM visitor_sessions WHERE email='expires@example.com'") is None


def test_minor_with_guardian_consent_can_save():
    c = new_client()
    start_session(c, age=15, guardian=True)
    aid, *_ = run_assessment(c, {"complaints": ["none"]})
    c.post("/api/auth/register", json={"email": "teen@example.com", "password": "Long-enough-123", "consent_save": True})
    assert c.post(f"/api/assessments/{aid}/save", json={"consent": True}).status_code == 200


def test_other_people_cannot_read_an_assessment():
    a, b = new_client(), new_client()
    start_session(a)
    start_session(b)
    aid, *_ = run_assessment(a, {"complaints": ["cough"]})
    assert b.get(f"/api/assessments/{aid}/result").status_code == 404
    assert a.get(f"/api/assessments/{aid}/result").status_code == 200


def test_right_to_erasure(app_client):
    start_session(app_client)
    aid, *_ = run_assessment(app_client, {"complaints": ["cough"]})
    app_client.post("/api/auth/register", json={"email": "erase@example.com", "password": "Long-enough-123", "consent_save": True})
    app_client.post(f"/api/assessments/{aid}/save", json={"consent": True})
    assert len(app_client.get("/api/account/assessments").json()) == 1
    assert app_client.get("/api/account/export").status_code == 200
    assert app_client.delete("/api/account").status_code == 200
    assert fetch_one("SELECT 1 FROM users WHERE email='erase@example.com'") is None
    assert fetch_one("SELECT 1 FROM assessments WHERE id=%s", (aid,)) is None


def test_doctor_role_required():
    c = new_client()
    e, p = make_user("user")
    login(c, e, p)
    assert c.get("/api/doctor/evidence").status_code == 403
    assert c.get("/api/admin/users").status_code == 403
