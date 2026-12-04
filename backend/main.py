"""FastAPI backend. Owner: M5.

Run from the repo root (venv active):  uvicorn backend.main:app --reload --port 8000
Dev viewer: http://localhost:8000/viewer · API docs (dev only): http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse

from backend import db, metrics, tracing
from backend.config import ROOT, settings
from backend.routes import bases, battle, evaluation, profile, upload, village
from backend.security import SECURITY_HEADERS

log = logging.getLogger("warmind")
JSON_BODY_LIMIT = 1_000_000  # 1 MB is far more than any real BaseLayout
UPLOAD_BODY_LIMIT = 8_000_000  # screenshots (upload routes start with /api/upload)


def _warm_up() -> None:
    """Load LangGraph and create the Gemini/Langfuse clients once at startup, so the first battle
    doesn't pay ~15 s of one-time setup. Errors here are harmless: the first request retries."""
    try:
        if os.environ.get("GEMINI_API_KEY"):
            import agents.battle_graph  # noqa: F401  (LangGraph import ~5 s)
            from backend.llm import _get_client
            _get_client()
        if tracing.enabled():
            tracing._get()
    except Exception as e:
        log.warning("warm-up skipped: %s", type(e).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    if settings.coc_fake:
        log.warning("COC_FAKE=1: player profiles come from data/fixtures, not the real API")
    asyncio.create_task(asyncio.to_thread(_warm_up))  # in the background: startup stays instant
    yield
    tracing.flush()  # send any buffered Langfuse traces before shutdown


dev = settings.env == "dev"
app = FastAPI(title="WarMind API", lifespan=lifespan,
              docs_url="/docs" if dev else None, redoc_url=None, openapi_url="/openapi.json" if dev else None)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "PATCH"], allow_headers=["Content-Type", "X-API-Key"])


@app.middleware("http")
async def guard(request: Request, call_next):
    """Reject oversized bodies before they are read, and add security headers to every response."""
    if request.method in ("POST", "PUT", "PATCH"):
        limit = UPLOAD_BODY_LIMIT if request.url.path.startswith("/api/upload") else JSON_BODY_LIMIT
        length = request.headers.get("content-length")
        if length is None:
            if request.headers.get("transfer-encoding"):  # chunked body of unknown size
                return JSONResponse({"detail": "Content-Length required"}, status_code=411)
        elif not length.isdigit() or int(length) > limit:
            return JSONResponse({"detail": "request body too large"}, status_code=413)
    started = time.monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    if route is not None and request.url.path.startswith("/api/"):  # time real endpoints (route template, not raw URL)
        metrics.record(f"{request.method} {route.path}", time.monotonic() - started)
    response.headers.update(SECURITY_HEADERS)
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Don't echo the submitted input back (it can be huge or contain script); just say what's wrong.
    errors = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()[:20]]
    return JSONResponse({"detail": errors}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # Full stack trace goes to the server log only; the client never sees internals.
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "internal server error"}, status_code=500)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/viewer")


@app.get("/viewer", include_in_schema=False)
def viewer():
    return FileResponse(ROOT / "frontend" / "dev_viewer.html")


app.include_router(bases.router)
app.include_router(profile.router)
app.include_router(battle.router)
app.include_router(village.router)
app.include_router(upload.router)
app.include_router(evaluation.router)

