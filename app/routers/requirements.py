"""Requirements and acceptance criteria (FR-05, FR-06, FR-08)."""

from fastapi import APIRouter, Form, Request

from app import db, derive, status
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


def like_pattern(text: str) -> str:
    """Turn search text into an ILIKE pattern that matches it literally.

    % and _ are wildcards in LIKE, so they are escaped; the text itself is
    still passed to Postgres as a parameter, never pasted into the SQL.
    """
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("/projects/{project_id}/requirements")
def requirement_list(
    request: Request,
    project_id: int,
    epic_id: str = "",
    state: str = "",
    q: str = "",
):
    """All requirements of a project, with filters (FR-07).

    Epic and text are filtered in SQL. Status is derived, not stored, so it is
    filtered in Python after `derive.requirement_statuses` has worked it out.
    Requirements of archived epics are left out.
    """
    q = q.strip()[:200]
    chosen_epic = int(epic_id) if epic_id.isdigit() else None
    chosen_state = state if state in status.REQUIREMENT_FILTERS else ""
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        epics = conn.execute(
            "SELECT id, title FROM epics WHERE project_id = %s AND archived_at IS NULL "
            "ORDER BY priority, lower(title)",
            (project_id,),
        ).fetchall()
        requirements = conn.execute(
            """
            SELECT r.*, e.title AS epic_title, e.priority AS epic_priority,
                   (SELECT count(*) FROM test_case_requirements tr
                     WHERE tr.requirement_id = r.id) AS test_count
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %(project)s AND e.archived_at IS NULL
              AND (%(epic)s::bigint IS NULL OR e.id = %(epic)s::bigint)
              AND (%(q)s = '' OR r.title ILIKE %(pattern)s OR r.description ILIKE %(pattern)s)
            ORDER BY e.priority, lower(e.title), r.id
            """,
            {"project": project_id, "epic": chosen_epic, "q": q, "pattern": like_pattern(q)},
        ).fetchall()
        statuses = derive.requirement_statuses(conn, [r["id"] for r in requirements])
    if chosen_state:
        requirements = [r for r in requirements if statuses[r["id"]]["key"] == chosen_state]
    return render(
        request, "requirements.html", project=project, requirements=requirements,
        statuses=statuses, epics=epics, state_choices=status.REQUIREMENT_FILTERS,
        chosen_epic=chosen_epic, chosen_state=chosen_state, q=q,
        filtered=bool(chosen_epic or chosen_state or q),
    )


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
