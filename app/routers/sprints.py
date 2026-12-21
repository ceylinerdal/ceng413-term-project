"""Sprints (FR-14 .. FR-17)."""

from datetime import date

from fastapi import APIRouter, Form, HTTPException, Request

from app import db, derive, status
from app.web import get_or_404, optional, redirect, render, required

router = APIRouter()


def parse_date(value: str, field: str) -> date | None:
    """Turn the text of an <input type="date"> into a date; empty means none."""
    value = value.strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        # "from None": the user sees our message, not the parser's traceback.
        raise HTTPException(status_code=400, detail=f"{field} is not a valid date.") from None


def sprint_dates(start_date: str, end_date: str) -> tuple[date | None, date | None]:
    start, end = parse_date(start_date, "Start date"), parse_date(end_date, "End date")
    if start and end and end < start:
        raise HTTPException(status_code=400, detail="End date is before the start date.")
    return start, end


def open_sprint(conn, sprint_id: int) -> dict:
    """Load a sprint whose content may still change (not closed)."""
    sprint = get_or_404(conn, "Sprint", sprint_id)
    if sprint["state"] == "closed":
        raise HTTPException(status_code=400, detail="This sprint is closed and cannot be changed.")
    return sprint


@router.get("/projects/{project_id}/sprints")
def sprint_list(request: Request, project_id: int):
    """Sprints of a project, plus the form to create one."""
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        sprints = conn.execute(
            """
            SELECT s.*,
                   (SELECT count(*) FROM sprint_requirements sr
                     WHERE sr.sprint_id = s.id) AS requirement_count
            FROM sprints s
            WHERE s.project_id = %s
            ORDER BY s.id DESC
            """,
            (project_id,),
        ).fetchall()
    return render(request, "sprints.html", project=project, sprints=sprints)


@router.post("/projects/{project_id}/sprints")
def create_sprint(
    project_id: int,
    name: str = Form(),
    goal: str = Form(""),
    start_date: str = Form(""),
    end_date: str = Form(""),
):
    """FR-14: create a sprint. It always starts in the state "planned"."""
    name = required(name, "Sprint name")
    goal = optional(goal, "Goal")
    start, end = sprint_dates(start_date, end_date)
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        row = conn.execute(
            """
            INSERT INTO sprints (project_id, name, goal, start_date, end_date)
            VALUES (%s, %s, %s, %s, %s) RETURNING id
            """,
            (project_id, name, goal, start, end),
        ).fetchone()
    return redirect(f"/sprints/{row['id']}")


def sprint_view(conn, sprint: dict) -> dict:
    """Everything the sprint page and the board show about a sprint's
    requirements, with status derived fresh from the current results."""
    requirements = conn.execute(
        """
        SELECT r.id, r.title, e.title AS epic_title, e.priority AS epic_priority
        FROM sprint_requirements sr
        JOIN requirements r ON r.id = sr.requirement_id
        JOIN epics e ON e.id = r.epic_id
        WHERE sr.sprint_id = %s
        ORDER BY e.priority, r.id
        """,
        (sprint["id"],),
    ).fetchall()
    statuses = derive.requirement_statuses(conn, [r["id"] for r in requirements])
    test_ids = sorted({tid for info in statuses.values() for tid in info["tests"]})
    tests = conn.execute(
        "SELECT id, title FROM test_cases WHERE id = ANY(%s)", (test_ids,)
    ).fetchall()
    return {
        "sprint": sprint,
        "requirements": requirements,
        "statuses": statuses,
        "test_titles": {t["id"]: t["title"] for t in tests},
        "summary": status.summarize([statuses[r["id"]]["status"] for r in requirements]),
    }


@router.get("/sprints/{sprint_id}")
def sprint_page(request: Request, sprint_id: int):
    """Sprint page: plan the sprint and start test runs."""
    with db.connect() as conn:
        sprint = get_or_404(conn, "Sprint", sprint_id)
        view = sprint_view(conn, sprint)
        candidates = conn.execute(
            """
            SELECT r.id, r.title, e.title AS epic_title
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s AND e.archived_at IS NULL
              AND r.id NOT IN (SELECT requirement_id FROM sprint_requirements
                                WHERE sprint_id = %s)
            ORDER BY e.priority, r.id
            """,
            (sprint["project_id"], sprint_id),
        ).fetchall()
    return render(
        request, "sprint.html", candidates=candidates,
        next_state=status.next_sprint_state(sprint["state"]), **view,
    )


# Board columns, left to right: status key -> heading. "no_tests" and
# "waiting" share the first column.
BOARD_COLUMNS = (
    ("waiting", "Waiting for tests"),
    ("failed", "Failed"),
    ("verified", "Verified"),
)


@router.get("/sprints/{sprint_id}/board")
def sprint_board(request: Request, sprint_id: int):
    """FR-22: the sprint board, one column per requirement status."""
    with db.connect() as conn:
        view = sprint_view(conn, get_or_404(conn, "Sprint", sprint_id))
    return render(request, "board.html", columns=BOARD_COLUMNS, **view)


@router.get("/sprints/{sprint_id}/board/live")
def sprint_board_live(request: Request, sprint_id: int):
    """FR-23: only the inner part of the board, as an HTML fragment.

    `static/board.js` asks for this every few seconds and swaps it into the
    page. The server keeps nothing between two polls: every answer is computed
    from the database, so any replica can answer any poll (stateless).
    """
    with db.connect() as conn:
        view = sprint_view(conn, get_or_404(conn, "Sprint", sprint_id))
    response = render(request, "_board.html", columns=BOARD_COLUMNS, **view)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/sprints/{sprint_id}/edit")
def edit_sprint(
    sprint_id: int,
    name: str = Form(),
    goal: str = Form(""),
    start_date: str = Form(""),
    end_date: str = Form(""),
):
    """Edit the name, goal and dates of a sprint that is not closed."""
    name = required(name, "Sprint name")
    goal = optional(goal, "Goal")
    start, end = sprint_dates(start_date, end_date)
    with db.connect() as conn:
        open_sprint(conn, sprint_id)
        conn.execute(
            "UPDATE sprints SET name = %s, goal = %s, start_date = %s, end_date = %s WHERE id = %s",
            (name, goal, start, end, sprint_id),
        )
    return redirect(f"/sprints/{sprint_id}")


@router.post("/sprints/{sprint_id}/requirements")
def add_requirements(sprint_id: int, requirement_ids: list[int] = Form(default=[])):
    """FR-15: add requirements of the same project to the sprint."""
    if not requirement_ids:
        raise HTTPException(status_code=400, detail="Choose at least one requirement.")
    with db.connect() as conn:
        sprint = open_sprint(conn, sprint_id)
        conn.execute(
            """
            INSERT INTO sprint_requirements (sprint_id, requirement_id)
            SELECT %s, r.id
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s AND r.id = ANY(%s)
            ON CONFLICT DO NOTHING
            """,
            (sprint_id, sprint["project_id"], requirement_ids),
        )
    return redirect(f"/sprints/{sprint_id}")


@router.post("/sprints/{sprint_id}/requirements/{requirement_id}/remove")
def remove_requirement(sprint_id: int, requirement_id: int):
    """FR-16: take a requirement out of the sprint (the requirement stays)."""
    with db.connect() as conn:
        open_sprint(conn, sprint_id)
        conn.execute(
            "DELETE FROM sprint_requirements WHERE sprint_id = %s AND requirement_id = %s",
            (sprint_id, requirement_id),
        )
    return redirect(f"/sprints/{sprint_id}")


@router.post("/sprints/{sprint_id}/advance")
def advance_sprint(sprint_id: int, to: str = Form()):
    """FR-17: move planned -> active -> closed. No skipping, no going back.

    The form sends the state it expects to move to. The UPDATE only matches
    when the sprint is still in the state before it, so a double click or two
    people clicking at once cannot advance the sprint twice.
    """
    with db.connect() as conn:
        sprint = get_or_404(conn, "Sprint", sprint_id)
        if status.next_sprint_state(sprint["state"]) != to:
            raise HTTPException(
                status_code=400,
                detail=f"A {sprint['state']} sprint cannot move to \"{to}\".",
            )
        conn.execute(
            "UPDATE sprints SET state = %s WHERE id = %s AND state = %s",
            (to, sprint_id, sprint["state"]),
        )
    return redirect(f"/sprints/{sprint_id}")
