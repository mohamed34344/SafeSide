from ..db import fetch_one, tx
from ..security import hash_password


def ensure_admin(email: str, password: str) -> str:
    if len(password) < 12:
        raise ValueError("ADMIN_PASSWORD must be at least 12 characters")
    row = fetch_one("SELECT id FROM users WHERE email = %s", (email,))
    if row:
        return "exists"
    with tx() as c:
        c.execute("INSERT INTO users(email, password_hash, role, display_name) VALUES (%s,%s,'admin','Administrator')",
                  (email, hash_password(password)))
    return "created"
