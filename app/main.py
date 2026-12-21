"""FastAPI application: startup, health endpoints, error pages, routers."""

import logging
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import db
from app.routers import projects, requirements, runs, sprints, tests, traceability
from app.security import add_security_headers
from app.web import BASE_DIR, render

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("tracker")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at startup (before `yield`) and once at shutdown (after)."""
    if db.is_configured():
        try:
            db.ensure_schema()
            log.info("database schema is ready")
        except psycopg.Error:
            # Do not crash: /readyz retries, and the platform sends no traffic
            # until it succeeds.
            log.exception("could not prepare the database schema at startup")
    else:
        log.info("DATABASE_URL is not set; running without a database")
    yield


app = FastAPI(
    title="Requirements, Sprint and Test Tracker",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
# Runs around every request, including static files and error pages.
app.middleware("http")(add_security_headers)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


# --- Health endpoints (used by the platform probes) --------------------------
# Plain `def` (not `async def`): FastAPI runs them in a worker thread, so the
# blocking database call in /readyz cannot freeze the event loop.


@app.get("/healthz", response_class=PlainTextResponse)
def healthz() -> str:
    """Liveness: the process is up. Never checks external dependencies."""
    return "ok"


@app.get("/readyz")
def readyz() -> PlainTextResponse:
    """Readiness: 200 only when the app can serve traffic.

    Until DATABASE_URL is set we answer 200 so the first deploy (before the
    Postgres component is linked) can become ready.
    """
    if not db.is_configured():
        return PlainTextResponse("ok (no database configured)")
    if db.ping():
        return PlainTextResponse("ok")
    return PlainTextResponse("database unreachable", status_code=503)


# --- Error pages -------------------------------------------------------------


@app.exception_handler(StarletteHTTPException)
def http_error(request: Request, exc: StarletteHTTPException) -> HTMLResponse:
    """404 / 400 raised by the routes become a readable HTML page."""
    return render(
        request, "error.html", status_code=exc.status_code,
        status=exc.status_code, message=exc.detail,
    )


@app.exception_handler(db.DatabaseNotConfigured)
def database_not_configured(request: Request, exc: db.DatabaseNotConfigured) -> HTMLResponse:
    return render(
        request, "error.html", status_code=503,
        status=503, message="No database is configured yet (DATABASE_URL is not set).",
    )


@app.exception_handler(psycopg.OperationalError)
def database_unreachable(request: Request, exc: psycopg.OperationalError) -> HTMLResponse:
    log.error("database error: %s", exc)
    return render(
        request, "error.html", status_code=503,
        status=503, message="The database is not reachable right now. Please try again.",
    )


# --- Pages -------------------------------------------------------------------

app.include_router(projects.router)
app.include_router(requirements.router)
app.include_router(tests.router)
app.include_router(sprints.router)
app.include_router(runs.router)
app.include_router(traceability.router)
