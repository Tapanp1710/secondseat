"""SecondSeat API entrypoint."""
import json
import logging
import re
from contextlib import asynccontextmanager
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .config import get_settings
from .request_safety import BodySizeLimit, install_safe_logging, log_unhandled
from .routers.api import router
from .routers.workspace import router as workspace_router
from .routers.team import router as team_router
from .routers.live import router as live_router
from .routers.sunday import router as sunday_router
from .routers.meetings import router as meetings_router

logging.basicConfig(level=logging.INFO, format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)s}')
log = logging.getLogger("secondseat")
install_safe_logging()  # logged exceptions: type, SQLSTATE and frames only, never their text (transcripts, SQL parameters, URLs)

settings = get_settings()
_fatal, _warnings = settings.production_problems()
for _w in _warnings:
    log.warning("%s", json.dumps({"event": "production_config_warning", "detail": _w}))
if _fatal:  # never serve production with insecure session cookies or wildcard / plain-http origins
    raise RuntimeError("unsafe production configuration: " + "; ".join(_fatal))


@asynccontextmanager
async def lifespan(_app):
    warm_cache()
    from .live.service import warm_provider
    warm_provider()  # no-op unless LIVE_STT_PROVIDER names a local model
    stop = start_alert_loop()
    from .sunday.worker import start_inline
    stop_sunday_worker = start_inline()  # SUNDAY_WORKER_MODE=inline (default) runs the Sunday job worker in-process
    yield
    stop_sunday_worker()
    stop()


app = FastAPI(lifespan=lifespan, title="SecondSeat API", version=__version__,
              docs_url=None if settings.is_production else "/api/docs", redoc_url=None, openapi_url=None if settings.is_production else "/api/openapi.json")

# innermost of the three: an oversized body is refused before routing/handlers, and the 413 still gets CORS and the
# request-id/security headers of the outer layers
app.add_middleware(BodySizeLimit, default_limit=settings.max_request_bytes)
if settings.hosts:  # Host header allow-list (ALLOWED_HOSTS): another Host gets 400 before routing
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.hosts)
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


_RID = re.compile(r"[A-Za-z0-9._-]{1,64}")
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# The API only ever returns JSON; the interactive docs (development only) need their own scripts and styles.
_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


@app.middleware("http")
async def observe(request: Request, call_next):
    rid = request.headers.get("x-request-id") or ""
    if not _RID.fullmatch(rid):  # written into the JSON log line and echoed back: never a client-chosen quote or field
        rid = uuid.uuid4().hex[:16]
    t0 = time.perf_counter()
    if request.method in _UNSAFE and request.headers.get("sec-fetch-site") == "cross-site":
        # CSRF, second line behind the SameSite=Lax session cookie: a browser marks a request another site made it send.
        # The web apps call the API same-origin (Next.js rewrite); servers and scripts (the cron) send no such header.
        response = JSONResponse({"error": {"code": "cross_site_request", "message": "Cross-site requests are not accepted."}},
                                status_code=403)
    else:
        try:
            response = await call_next(request)
        except Exception as e:  # logged without the exception's text (it can hold transcripts, SQL parameters, credentials)
            log_unhandled(log, e, rid, request.method, request.scope)
            response = JSONResponse({"error": {"code": "internal_error", "message": "Something went wrong.", "request_id": rid}}, status_code=500)
    ms = (time.perf_counter() - t0) * 1000
    response.headers["x-request-id"] = rid
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["referrer-policy"] = "strict-origin-when-cross-origin"
    response.headers["x-frame-options"] = "DENY"
    response.headers["cache-control"] = "no-store"
    if not request.url.path.startswith(("/api/docs", "/api/openapi.json")):
        response.headers.setdefault("content-security-policy", _CSP)
    if request.url.path != "/api/health":
        # json.dumps: the path is percent-DECODED, so a client could otherwise put quotes or a newline in it and forge
        # fields or whole lines. Never the query string (search terms are data).
        log.info("%s", json.dumps({"rid": rid, "method": request.method, "path": request.url.path[:300],
                                   "status": response.status_code, "ms": round(ms)}))
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        body = exc.detail
    else:
        body = {"code": {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error"), "message": str(exc.detail)}
    return JSONResponse({"error": body}, status_code=exc.status_code)


@app.exception_handler(DataError)
async def data_error(request: Request, exc: DataError):
    """A value the database cannot store (e.g. a NUL character in a path, query or body string, which the driver refuses
    before sending) is the client's input, not a server fault: 422 instead of a 500. The value is never echoed or logged."""
    if getattr(exc.orig, "sqlstate", None) is None:  # refused by the driver itself, before reaching Postgres
        log.info("%s", json.dumps({"event": "invalid_value", "method": request.method,
                                   "route": getattr(request.scope.get("route"), "path", "<unmatched>")}))
        return JSONResponse({"error": {"code": "invalid_request", "message": "The request contains a value that cannot be stored."}},
                            status_code=422)
    raise exc


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errs = [{"loc": ".".join(str(x) for x in e["loc"]), "msg": e["msg"]} for e in exc.errors()[:5]]
    return JSONResponse({"error": {"code": "invalid_request", "message": "Request validation failed.", "details": errs}}, status_code=422)


app.include_router(router)
app.include_router(workspace_router)
app.include_router(team_router)
app.include_router(live_router)  # before meetings_router: /api/meetings/live/* must not match /{session_id}
app.include_router(meetings_router)
app.include_router(sunday_router)
from .routers.sunday_voice import router as sunday_voice_router; app.include_router(sunday_voice_router)  # noqa: E402,E702
from .routers.sunday_memory import router as sunday_memory_router; app.include_router(sunday_memory_router)  # noqa: E402,E702
from .routers.sunday_intel import router as sunday_intel_router  # noqa: E402  (Sunday analytics + ask)
app.include_router(sunday_intel_router)
from .routers.sunday_ops import router as sunday_ops_router; app.include_router(sunday_ops_router)  # noqa: E402,E702


def start_alert_loop():
    """Re-scan early warnings every ALERT_SCAN_INTERVAL_S while this process is running. On hosts that
    sleep when idle (Render free) this only runs while awake; the external scheduler covers the rest."""
    import threading
    interval = settings.alert_scan_interval_s
    stop = threading.Event()
    if interval <= 0:
        return stop.set

    def loop():
        from .db import get_engine
        from .services import alerts
        while not stop.wait(interval):
            try:
                with get_engine().connect() as conn:
                    res = alerts.scan(conn, actor="scheduler:in-process")
                    conn.commit()
                log.info('{"event":"alerts.scan","new":%d,"cleared":%d,"skipped":%s}', res["new"], res["cleared"],
                         "true" if res.get("skipped") else "false")
            except Exception:  # never let the loop die; next tick retries
                log.exception('"scheduled alert scan failed"')

    threading.Thread(target=loop, name="alert-scan", daemon=True).start()
    return stop.set


def warm_cache() -> None:
    """Pre-compute the cached operational aggregates in the background so the first
    dashboard load after a (cold) start is fast. Failures are logged, never fatal."""
    import threading

    def run():
        try:
            from datetime import timedelta
            from .db import get_engine
            from .services import ops
            with get_engine().connect() as conn:
                a = ops.sim(conn)["sim_as_of"]
                ops.risks(conn)
                ops.daily_series(conn, a - timedelta(days=89), a)
                ops.sales_window(conn, a - timedelta(days=29), a)
                ops.sales_window(conn, a - timedelta(days=59), a - timedelta(days=30))
                for d in (30,):
                    ops.sales(conn, d)
            log.info('"cache warmed"')
        except Exception:
            log.exception('"cache warm-up failed"')

    threading.Thread(target=run, daemon=True).start()
