"""PostgreSQL access: one connection pool, small helpers, and the migration runner."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import DATABASE_DIR, get_settings

log = logging.getLogger("safeside.db")
_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        s = get_settings()
        _pool = ConnectionPool(
            s.database_url, min_size=s.db_pool_min, max_size=s.db_pool_max,
            kwargs={"row_factory": dict_row, "connect_timeout": 10},
            timeout=15, open=True, name="safeside",
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def tx() -> Iterator[Any]:
    """A connection inside one transaction (commit on success, rollback on error)."""
    with pool().connection() as conn:
        with conn.transaction():
            yield conn


def fetch_all(sql: str, params: Any = None) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


def fetch_one(sql: str, params: Any = None) -> dict | None:
    with pool().connection() as conn:
        return conn.execute(sql, params).fetchone()


def execute(sql: str, params: Any = None) -> None:
    with tx() as conn:
        conn.execute(sql, params)


def jsonb(value: Any) -> Jsonb:
    return Jsonb(value)


def migrate() -> list[str]:
    """Apply database/migrations/*.sql in order, once each. Returns versions applied now."""
    applied: list[str] = []
    files = sorted((DATABASE_DIR / "migrations").glob("*.sql"))
    with pool().connection() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        conn.commit()
        done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        for f in files:
            if f.stem in done:
                continue
            log.info("applying migration %s", f.name)
            with conn.transaction():
                conn.execute(f.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (f.stem,))
            applied.append(f.stem)
    return applied
