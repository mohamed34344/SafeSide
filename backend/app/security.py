"""Passwords, opaque session tokens, audit log, simple rate limiting."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .config import get_settings
from .db import jsonb, tx

_ph = PasswordHasher()

VISITOR_COOKIE = "ss_visitor"
AUTH_COOKIE = "ss_auth"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Tokens are stored only as HMAC-SHA256 (a DB leak does not expose live sessions)."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def audit(actor: dict | None, action: str, entity: str, entity_id, before=None, after=None, conn=None) -> None:
    sql = ("INSERT INTO audit_log(actor_id, actor_role, action, entity, entity_id, before, after) "
           "VALUES (%s,%s,%s,%s,%s,%s,%s)")
    params = (actor["id"] if actor else None, actor["role"] if actor else None, action, entity,
              None if entity_id is None else str(entity_id),
              jsonb(before) if before is not None else None, jsonb(after) if after is not None else None)
    if conn is not None:
        conn.execute(sql, params)
    else:
        with tx() as c:
            c.execute(sql, params)


class RateLimiter:
    """In-process sliding window. Fine for one instance; use Redis when running several replicas."""

    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


login_limiter = RateLimiter(10, 300)
session_limiter = RateLimiter(30, 300)
assistant_limiter = RateLimiter(20, 60)
