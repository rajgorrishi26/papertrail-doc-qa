"""PaperTrail backend entry point (M0 skeleton).

Wires the FastAPI application: settings, DB connection pool, routers.

Architecture rule (spec 02): routes stay thin — they validate input,
call a service, and shape the response. All SQL goes through
app.db.gateway.execute_query(); no business code writes SQL.
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.responses import error
from app.api.routes import auth, documents, health, queries, stats
from app.core.config import settings
from app.core.errors import AppError
from app.db.pool import close_pool, init_pool

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Startup/shutdown hook: the DB pool lives exactly as long as the app."""
    init_pool()          # open the connection pool once, share it with every request
    yield
    close_pool()         # close it cleanly when the container stops


app = FastAPI(
    title="PaperTrail",
    description="Multi-modal document ETL & citation-verified Q&A (Assignment 3)",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(queries.router)
app.include_router(stats.router)

# CORS — the BROWSER calls the API cross-origin: the frontend serves on
# localhost:3000 and talks to the API on localhost:8000, and without this
# middleware the browser's preflight fails and every response is blocked.
# Server-side calls (compose network, worker) are same-origin-ish and don't
# need it. Origins stay explicit — a public wildcard invites abuse.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Global exception handlers (spec 04 "Response envelope").
#
# WHY handlers instead of per-route try/except: routes stay ultra-thin —
# services raise typed AppError subclasses and the WHOLE app converts them
# to the one error envelope here. New endpoints get correct error handling
# for free. The generic Exception handler is the last-resort net: it keeps
# the client-facing shape stable while the full traceback goes to the LOGS,
# never into a response (stack traces leak implementation details attackers
# can mine — we log, we don't echo).
# ---------------------------------------------------------------------------


@app.exception_handler(AppError)
async def handle_app_error(request: Request, exc: AppError):
    """Expected failures (raise AppError subclass anywhere) → error envelope."""
    return error(exc.code, exc.message, exc.status_code, exc.details)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    """Request payload/query failures → 422 envelope, replacing FastAPI's
    default {"detail": [...]} shape.

    Each error is trimmed to the stable loc/msg/type triple: raw errors()
    entries can carry non-JSON-safe ctx values and a noisy "url" field.
    """
    return error(
        "validation_error",
        "The request failed validation.",
        422,
        details={
            "fields": [
                {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
                for e in exc.errors()
            ]
        },
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(request: Request, exc: StarletteHTTPException):
    """Framework-level HTTP errors (404 unknown path, 405 wrong method, …)
    → the envelope, replacing Starlette's default {"detail": ...} body.

    WHY registered on the STARLETTE exception: services raise AppError
    subclasses, but the framework itself raises plain HTTPException for
    rejections that happen BEFORE any route runs (unknown path, wrong
    method). FastAPI's own HTTPException subclasses Starlette's, so one
    handler here catches both. M1A's auth will raise AppError subclasses,
    but this stays as a safety net so no response can escape the envelope.
    """
    code = "not_found" if exc.status_code == 404 else "http_error"
    return error(code, str(exc.detail), exc.status_code)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    """Unexpected failures → generic 500 envelope; traceback only in logs."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return error(
        "internal_error",
        "Something went wrong on our side. Please try again later.",
        500,
    )

# Future routers (added by their feature commits, per the development workflow):
#   auth (M1A), queries (M3), stats (M6), eval (M6)
