"""SafeSide API entry point."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import close_pool, fetch_one, migrate, tx
from .routers import admin, assessment, assistant, auth, doctor, library, session

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("safeside")

_stop = threading.Event()


def purge_expired() -> dict:
    """Delete expired temporary sessions and every unsaved answer attached to them (privacy by default)."""
    with tx() as c:
        n_v = c.execute("DELETE FROM visitor_sessions WHERE expires_at < now()").rowcount
        n_a = c.execute("DELETE FROM assessments WHERE NOT persisted AND visitor_session_id IS NULL").rowcount
        n_s = c.execute("DELETE FROM auth_sessions WHERE expires_at < now()").rowcount
    return {"visitor_sessions": n_v, "orphan_assessments": n_a, "auth_sessions": n_s}


def _purge_loop(interval: int) -> None:
    while not _stop.wait(interval):
        try:
            res = purge_expired()
            if any(res.values()):
                log.info("purged %s", res)
        except Exception:  # noqa: BLE001 — the loop must survive transient DB errors
            log.exception("purge failed; will retry")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    migrate()
    if s.demo_mode:
        log.warning("DEMO_MODE is ON: unverified evidence is used and labelled 'not yet verified'. Never enable in production.")
    t = threading.Thread(target=_purge_loop, args=(s.purge_interval_seconds,), daemon=True, name="purge")
    if s.app_env != "test":
        t.start()
    yield
    _stop.set()
    close_pool()


app = FastAPI(title="SafeSide API", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def csrf_and_headers(request: Request, call_next):
    # Cookies are SameSite=Lax; state-changing API calls must also carry a custom header,
    # which a cross-site form or image cannot add (CSRF defence in depth).
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/") \
            and request.headers.get("x-safeside") != "1":
        return JSONResponse({"detail": "طلب غير صالح"}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else resp.headers.get("Cache-Control", "")
    return resp


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        field = ".".join(str(x) for x in e["loc"][1:])
        msgs.append(f"{field}: {e['msg']}")
    return JSONResponse({"detail": "بيانات غير صحيحة — " + "؛ ".join(msgs)}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "حدث خطأ غير متوقع. حاول مرة أخرى."}, status_code=500)


@app.get("/api/health")
def health():
    fetch_one("SELECT 1 AS ok")
    s = get_settings()
    return {"status": "ok", "demo_mode": s.demo_mode, "ai": s.ai_enabled}


for r in (session.router, assessment.router, auth.router, library.router, assistant.router, doctor.router, admin.router):
    app.include_router(r)
