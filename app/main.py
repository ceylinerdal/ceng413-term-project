"""FastAPI application: health endpoints and page routes."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
log = logging.getLogger("tracker")

BASE_DIR = Path(__file__).parent

app = FastAPI(title="Requirements, Sprint and Test Tracker", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


# --- Health endpoints (used by the platform probes) --------------------------
# Plain `def` (not `async def`): FastAPI runs them in a worker thread, so the
# blocking database ping in /readyz cannot freeze the event loop.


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


# --- Pages -------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "home.html", {"database_configured": db.is_configured()}
    )
