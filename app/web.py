"""Small helpers shared by all page routes."""

import hashlib
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app import status

BASE_DIR = Path(__file__).parent

# Jinja2 escapes every value in .html templates by default, so text typed by
# users cannot inject HTML or scripts into a page.
templates = Jinja2Templates(directory=BASE_DIR / "templates")

PRIORITIES = {1: "High", 2: "Medium", 3: "Low"}
templates.env.globals["PRIORITIES"] = PRIORITIES
templates.env.globals["test_label"] = status.test_label



def static_version() -> str:
    """Short fingerprint of the files in app/static.

    Templates add it to static file addresses (style.css?v=...). When a file
    changes, the fingerprint changes, so the address is new and neither the
    browser nor the platform's edge cache can serve the old copy.
    """
    digest = hashlib.sha256()
    for path in sorted((BASE_DIR / "static").iterdir()):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


# Computed once at startup: the files cannot change while the container runs.
templates.env.globals["static_version"] = static_version()

TITLE_MAX = 200
TEXT_MAX = 5000


def render(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    """Render a template with the given variables."""
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    """Redirect after a successful POST (303 makes the browser issue a GET).

    This is the Post/Redirect/Get pattern: refreshing the page afterwards does
    not submit the form a second time.
    """
    return RedirectResponse(url, status_code=303)


def required(value: str, field: str, max_length: int = TITLE_MAX) -> str:
    """Trim a required form field; reject it when empty or too long."""
    value = value.strip()
    if not value:
        raise HTTPException(status_code=400, detail=f"{field} is required.")
    if len(value) > max_length:
        raise HTTPException(status_code=400, detail=f"{field} is too long (max {max_length}).")
    return value


def optional(value: str, field: str, max_length: int = TEXT_MAX) -> str:
    """Trim an optional form field; reject it when too long."""
    value = value.strip()
    if len(value) > max_length:
        raise HTTPException(status_code=400, detail=f"{field} is too long (max {max_length}).")
    return value


def priority(value: int) -> int:
    """Accept only the three known epic priorities."""
    if value not in PRIORITIES:
        raise HTTPException(status_code=400, detail="Priority must be 1, 2 or 3.")
    return value


# One fixed lookup query per kind of record (table names are never built from
# user input).
_LOOKUPS = {
    "Project": "SELECT * FROM projects WHERE id = %s",
    "Epic": """
        SELECT e.*, p.name AS project_name
        FROM epics e JOIN projects p ON p.id = e.project_id
        WHERE e.id = %s""",
    "Requirement": """
        SELECT r.*, e.title AS epic_title, e.project_id, p.name AS project_name
        FROM requirements r
        JOIN epics e ON e.id = r.epic_id
        JOIN projects p ON p.id = e.project_id
        WHERE r.id = %s""",
    "Test case": """
        SELECT t.*, p.name AS project_name
        FROM test_cases t JOIN projects p ON p.id = t.project_id
        WHERE t.id = %s""",
    "Step": "SELECT * FROM test_steps WHERE id = %s",
    "Sprint": """
        SELECT s.*, p.name AS project_name
        FROM sprints s JOIN projects p ON p.id = s.project_id
        WHERE s.id = %s""",
    "Run": """
        SELECT r.*, t.title AS test_title, t.preconditions, t.project_id,
               p.name AS project_name, s.name AS sprint_name
        FROM test_runs r
        JOIN test_cases t ON t.id = r.test_case_id
        JOIN projects p ON p.id = t.project_id
        LEFT JOIN sprints s ON s.id = r.sprint_id
        WHERE r.id = %s""",
    "Acceptance criterion": "SELECT * FROM acceptance_criteria WHERE id = %s",
}


def get_or_404(conn, kind: str, item_id: int) -> dict:
    """Load one record by id, or answer 404 when it does not exist."""
    row = conn.execute(_LOOKUPS[kind], (item_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{kind} {item_id} was not found.")
    return row
