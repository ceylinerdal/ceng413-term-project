"""Projects and epics (FR-01 .. FR-04)."""

from fastapi import APIRouter, Form, Request

from app import db, demo, derive
from app.web import get_or_404, optional, priority, redirect, render, required

router = APIRouter()


# --- Projects ----------------------------------------------------------------


@router.get("/")
def home(request: Request, show_archived: bool = False):
    """Project list. Archived projects are hidden unless asked for."""
    if not db.is_configured():
        return render(request, "home.html", database_configured=False,
                      projects=[], show_archived=False, can_load_demo=False)
    with db.connect() as conn:
        can_load_demo = demo.is_empty(conn)
        projects = conn.execute(
            """
            SELECT p.*,
                   (SELECT count(*) FROM epics e
                     WHERE e.project_id = p.id AND e.archived_at IS NULL) AS epic_count
            FROM projects p
            WHERE %s OR p.archived_at IS NULL
            ORDER BY (p.archived_at IS NOT NULL), lower(p.name)
            """,
            (show_archived,),
        ).fetchall()
    return render(request, "home.html", database_configured=True,
                  projects=projects, show_archived=show_archived,
                  can_load_demo=can_load_demo)


@router.post("/demo")
def load_demo():
    """Fill an EMPTY database with sample data, then open its sprint board."""
    with db.connect() as conn:
        sprint_id = demo.load(conn)
    return redirect(f"/sprints/{sprint_id}/board" if sprint_id else "/")


@router.post("/projects")
def create_project(name: str = Form(), description: str = Form("")):
    """FR-01: create a project."""
    name = required(name, "Project name")
    description = optional(description, "Description")
    with db.connect() as conn:
        row = conn.execute(
            "INSERT INTO projects (name, description) VALUES (%s, %s) RETURNING id",
            (name, description),
        ).fetchone()
    return redirect(f"/projects/{row['id']}")


@router.get("/projects/{project_id}")
def project_page(request: Request, project_id: int, show_archived: bool = False):
    """Project page: its epics, ordered by priority (FR-04)."""
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        epics = conn.execute(
            """
            SELECT e.*,
                   (SELECT count(*) FROM requirements r WHERE r.epic_id = e.id)
                       AS requirement_count
            FROM epics e
            WHERE e.project_id = %s AND (%s OR e.archived_at IS NULL)
            ORDER BY (e.archived_at IS NOT NULL), e.priority, lower(e.title)
            """,
            (project_id, show_archived),
        ).fetchall()
    return render(request, "project.html", project=project, epics=epics,
                  show_archived=show_archived)


@router.post("/projects/{project_id}/edit")
def edit_project(project_id: int, name: str = Form(), description: str = Form("")):
    """FR-02: edit a project."""
    name = required(name, "Project name")
    description = optional(description, "Description")
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        conn.execute(
            "UPDATE projects SET name = %s, description = %s WHERE id = %s",
            (name, description, project_id),
        )
    return redirect(f"/projects/{project_id}")


@router.post("/projects/{project_id}/archive")
def archive_project(project_id: int):
    """FR-02: archive a project (kept in the database, hidden from the list)."""
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        conn.execute(
            "UPDATE projects SET archived_at = now() WHERE id = %s AND archived_at IS NULL",
            (project_id,),
        )
    return redirect("/")


@router.post("/projects/{project_id}/unarchive")
def unarchive_project(project_id: int):
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        conn.execute("UPDATE projects SET archived_at = NULL WHERE id = %s", (project_id,))
    return redirect(f"/projects/{project_id}")


# --- Epics -------------------------------------------------------------------


@router.post("/projects/{project_id}/epics")
def create_epic(
    project_id: int,
    title: str = Form(),
    description: str = Form(""),
    priority_value: int = Form(2, alias="priority"),
):
    """FR-03: create an epic with a priority."""
    title = required(title, "Epic title")
    description = optional(description, "Description")
    priority_value = priority(priority_value)
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        row = conn.execute(
            """INSERT INTO epics (project_id, title, description, priority)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (project_id, title, description, priority_value),
        ).fetchone()
    return redirect(f"/epics/{row['id']}")


@router.get("/epics/{epic_id}")
def epic_page(request: Request, epic_id: int):
    """Epic page: its requirements."""
    with db.connect() as conn:
        epic = get_or_404(conn, "Epic", epic_id)
        requirements = conn.execute(
            """
            SELECT r.*,
                   (SELECT count(*) FROM acceptance_criteria a
                     WHERE a.requirement_id = r.id) AS criteria_count,
                   (SELECT count(*) FROM test_case_requirements tr
                     WHERE tr.requirement_id = r.id) AS test_count
            FROM requirements r
            WHERE r.epic_id = %s
            ORDER BY r.id
            """,
            (epic_id,),
        ).fetchall()
        statuses = derive.requirement_statuses(conn, [r["id"] for r in requirements])
    return render(request, "epic.html", epic=epic, requirements=requirements, statuses=statuses)


@router.post("/epics/{epic_id}/edit")
def edit_epic(
    epic_id: int,
    title: str = Form(),
    description: str = Form(""),
    priority_value: int = Form(2, alias="priority"),
):
    """FR-03: edit an epic and its priority."""
    title = required(title, "Epic title")
    description = optional(description, "Description")
    priority_value = priority(priority_value)
    with db.connect() as conn:
        get_or_404(conn, "Epic", epic_id)
        conn.execute(
            "UPDATE epics SET title = %s, description = %s, priority = %s WHERE id = %s",
            (title, description, priority_value, epic_id),
        )
    return redirect(f"/epics/{epic_id}")


@router.post("/epics/{epic_id}/archive")
def archive_epic(epic_id: int):
    """FR-04: archive an epic."""
    with db.connect() as conn:
        epic = get_or_404(conn, "Epic", epic_id)
        conn.execute(
            "UPDATE epics SET archived_at = now() WHERE id = %s AND archived_at IS NULL",
            (epic_id,),
        )
    return redirect(f"/projects/{epic['project_id']}")


@router.post("/epics/{epic_id}/unarchive")
def unarchive_epic(epic_id: int):
    with db.connect() as conn:
        get_or_404(conn, "Epic", epic_id)
        conn.execute("UPDATE epics SET archived_at = NULL WHERE id = %s", (epic_id,))
    return redirect(f"/epics/{epic_id}")
