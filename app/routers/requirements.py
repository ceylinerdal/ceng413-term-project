"""Requirements and acceptance criteria (FR-05, FR-06, FR-08)."""

from fastapi import APIRouter, Form, Request

from app import db, derive
from app.web import TEXT_MAX, get_or_404, optional, redirect, render, required

router = APIRouter()


@router.post("/epics/{epic_id}/requirements")
def create_requirement(epic_id: int, title: str = Form(), description: str = Form("")):
    """FR-05: create a requirement under an epic."""
    title = required(title, "Requirement title")
    description = optional(description, "Description")
    with db.connect() as conn:
        get_or_404(conn, "Epic", epic_id)
        row = conn.execute(
            "INSERT INTO requirements (epic_id, title, description) VALUES (%s, %s, %s) RETURNING id",
            (epic_id, title, description),
        ).fetchone()
    return redirect(f"/requirements/{row['id']}")


@router.get("/projects/{project_id}/requirements")
def requirement_list(request: Request, project_id: int):
    """All requirements of a project (epics that are archived are left out)."""
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        requirements = conn.execute(
            """
            SELECT r.*, e.title AS epic_title, e.priority AS epic_priority,
                   (SELECT count(*) FROM test_case_requirements tr
                     WHERE tr.requirement_id = r.id) AS test_count
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s AND e.archived_at IS NULL
            ORDER BY e.priority, lower(e.title), r.id
            """,
            (project_id,),
        ).fetchall()
        statuses = derive.requirement_statuses(conn, [r["id"] for r in requirements])
    return render(request, "requirements.html", project=project,
                  requirements=requirements, statuses=statuses)


@router.get("/requirements/{requirement_id}")
def requirement_page(request: Request, requirement_id: int):
    """Requirement page: acceptance criteria and linked test cases (FR-08)."""
    with db.connect() as conn:
        requirement = get_or_404(conn, "Requirement", requirement_id)
        criteria = conn.execute(
            "SELECT * FROM acceptance_criteria WHERE requirement_id = %s ORDER BY position, id",
            (requirement_id,),
        ).fetchall()
        test_cases = conn.execute(
            """
            SELECT t.*,
                   (SELECT count(*) FROM test_steps s WHERE s.test_case_id = t.id) AS step_count
            FROM test_cases t
            JOIN test_case_requirements tr ON tr.test_case_id = t.id
            WHERE tr.requirement_id = %s
            ORDER BY t.id
            """,
            (requirement_id,),
        ).fetchall()
        info = derive.requirement_statuses(conn, [requirement_id])[requirement_id]
    return render(request, "requirement.html", requirement=requirement,
                  criteria=criteria, test_cases=test_cases, info=info)


@router.post("/requirements/{requirement_id}/edit")
def edit_requirement(requirement_id: int, title: str = Form(), description: str = Form("")):
    """FR-06: edit a requirement."""
    title = required(title, "Requirement title")
    description = optional(description, "Description")
    with db.connect() as conn:
        get_or_404(conn, "Requirement", requirement_id)
        conn.execute(
            "UPDATE requirements SET title = %s, description = %s WHERE id = %s",
            (title, description, requirement_id),
        )
    return redirect(f"/requirements/{requirement_id}")


@router.post("/requirements/{requirement_id}/criteria")
def add_criterion(requirement_id: int, text: str = Form()):
    """FR-06: add an acceptance criterion at the end of the list."""
    text = required(text, "Acceptance criterion", TEXT_MAX)
    with db.connect() as conn:
        get_or_404(conn, "Requirement", requirement_id)
        conn.execute(
            """
            INSERT INTO acceptance_criteria (requirement_id, position, text)
            VALUES (%s,
                    (SELECT coalesce(max(position), 0) + 1
                       FROM acceptance_criteria WHERE requirement_id = %s),
                    %s)
            """,
            (requirement_id, requirement_id, text),
        )
    return redirect(f"/requirements/{requirement_id}")


@router.post("/criteria/{criterion_id}/delete")
def delete_criterion(criterion_id: int):
    """FR-06: remove an acceptance criterion."""
    with db.connect() as conn:
        criterion = get_or_404(conn, "Acceptance criterion", criterion_id)
        conn.execute("DELETE FROM acceptance_criteria WHERE id = %s", (criterion_id,))
    return redirect(f"/requirements/{criterion['requirement_id']}")
