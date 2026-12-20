"""Test cases and their ordered steps (FR-09 .. FR-12)."""

from fastapi import APIRouter, Form, HTTPException, Request

from app import db, derive, ordering
from app.routers.runs import list_runs
from app.web import TEXT_MAX, get_or_404, optional, redirect, render, required

router = APIRouter()


def project_requirements(conn, project_id: int) -> list[dict]:
    """Requirements a test case of this project may be linked to."""
    return conn.execute(
        """
        SELECT r.id, r.title, e.title AS epic_title
        FROM requirements r
        JOIN epics e ON e.id = r.epic_id
        WHERE e.project_id = %s AND e.archived_at IS NULL
        ORDER BY e.priority, lower(e.title), r.id
        """,
        (project_id,),
    ).fetchall()


def set_links(conn, test_case_id: int, project_id: int, requirement_ids: list[int]) -> None:
    """Replace the requirement links of a test case.

    The INSERT ... SELECT only picks requirements that belong to the same
    project, so an id from another project is ignored. A test case must end up
    with at least one link.
    """
    conn.execute("DELETE FROM test_case_requirements WHERE test_case_id = %s", (test_case_id,))
    inserted = conn.execute(
        """
        INSERT INTO test_case_requirements (test_case_id, requirement_id)
        SELECT %s, r.id
        FROM requirements r
        JOIN epics e ON e.id = r.epic_id
        WHERE e.project_id = %s AND r.id = ANY(%s)
        """,
        (test_case_id, project_id, requirement_ids),
    ).rowcount
    if inserted == 0:
        # Raising inside the `with db.connect()` block rolls the whole
        # transaction back, so no unlinked test case is left behind.
        raise HTTPException(
            status_code=400,
            detail="Link the test case to at least one requirement of this project.",
        )


def renumber_steps(conn, test_case_id: int, ordered_ids: list[int]) -> None:
    """Write positions 1..n in the given order."""
    for position, step_id in enumerate(ordered_ids, start=1):
        conn.execute(
            "UPDATE test_steps SET position = %s WHERE id = %s AND test_case_id = %s",
            (position, step_id, test_case_id),
        )


def step_ids(conn, test_case_id: int) -> list[int]:
    """Step ids in their current order. FOR UPDATE locks the rows, so two
    people reordering at the same time cannot interleave."""
    rows = conn.execute(
        "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position, id FOR UPDATE",
        (test_case_id,),
    ).fetchall()
    return [row["id"] for row in rows]


# --- Test cases --------------------------------------------------------------


@router.get("/projects/{project_id}/tests")
def test_list(request: Request, project_id: int, requirement_id: int | None = None):
    """Test cases of a project, plus the form to create one.

    `?requirement_id=` pre-ticks that requirement in the form.
    """
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        test_cases = conn.execute(
            """
            SELECT t.*,
                   (SELECT count(*) FROM test_steps s WHERE s.test_case_id = t.id) AS step_count,
                   coalesce((SELECT array_agg(tr.requirement_id ORDER BY tr.requirement_id)
                               FROM test_case_requirements tr
                              WHERE tr.test_case_id = t.id), '{}') AS requirement_ids
            FROM test_cases t
            WHERE t.project_id = %s
            ORDER BY t.id
            """,
            (project_id,),
        ).fetchall()
        requirements = project_requirements(conn, project_id)
        statuses = derive.test_statuses(conn, [t["id"] for t in test_cases])
    return render(request, "tests.html", project=project, test_cases=test_cases,
                  requirements=requirements, preselected=requirement_id, statuses=statuses)


@router.post("/projects/{project_id}/tests")
def create_test(
    project_id: int,
    title: str = Form(),
    preconditions: str = Form(""),
    requirement_ids: list[int] = Form(default=[]),
):
    """FR-09: create a test case linked to one or more requirements."""
    title = required(title, "Test case title")
    preconditions = optional(preconditions, "Preconditions")
    if not requirement_ids:
        raise HTTPException(status_code=400, detail="Link the test case to at least one requirement.")
    with db.connect() as conn:
        get_or_404(conn, "Project", project_id)
        row = conn.execute(
            "INSERT INTO test_cases (project_id, title, preconditions) VALUES (%s, %s, %s) RETURNING id",
            (project_id, title, preconditions),
        ).fetchone()
        set_links(conn, row["id"], project_id, requirement_ids)
    return redirect(f"/tests/{row['id']}")


@router.get("/tests/{test_case_id}")
def test_page(request: Request, test_case_id: int):
    """Test case page: linked requirements and ordered steps."""
    with db.connect() as conn:
        test_case = get_or_404(conn, "Test case", test_case_id)
        steps = conn.execute(
            "SELECT * FROM test_steps WHERE test_case_id = %s ORDER BY position, id",
            (test_case_id,),
        ).fetchall()
        linked = conn.execute(
            """
            SELECT r.id, r.title
            FROM requirements r
            JOIN test_case_requirements tr ON tr.requirement_id = r.id
            WHERE tr.test_case_id = %s
            ORDER BY r.id
            """,
            (test_case_id,),
        ).fetchall()
        requirements = project_requirements(conn, test_case["project_id"])
        runs = list_runs(conn, "r.test_case_id", test_case_id)  # FR-24 history
        active_sprints = conn.execute(
            "SELECT id, name FROM sprints WHERE project_id = %s AND state = 'active' ORDER BY id",
            (test_case["project_id"],),
        ).fetchall()
        test_status = derive.test_statuses(conn, [test_case_id])[test_case_id]
    return render(request, "test.html", test_case=test_case, steps=steps, linked=linked,
                  linked_ids=[row["id"] for row in linked], requirements=requirements,
                  runs=runs, active_sprints=active_sprints, test_status=test_status)


@router.post("/tests/{test_case_id}/edit")
def edit_test(
    test_case_id: int,
    title: str = Form(),
    preconditions: str = Form(""),
    requirement_ids: list[int] = Form(default=[]),
):
    """FR-10: edit a test case and its requirement links."""
    title = required(title, "Test case title")
    preconditions = optional(preconditions, "Preconditions")
    if not requirement_ids:
        raise HTTPException(status_code=400, detail="Link the test case to at least one requirement.")
    with db.connect() as conn:
        test_case = get_or_404(conn, "Test case", test_case_id)
        conn.execute(
            "UPDATE test_cases SET title = %s, preconditions = %s WHERE id = %s",
            (title, preconditions, test_case_id),
        )
        set_links(conn, test_case_id, test_case["project_id"], requirement_ids)
    return redirect(f"/tests/{test_case_id}")


@router.post("/tests/{test_case_id}/copy")
def copy_test(test_case_id: int):
    """FR-13: copy a test case with its requirement links and steps.

    Runs and results are NOT copied: the copy starts as "not run".
    """
    with db.connect() as conn:
        original = get_or_404(conn, "Test case", test_case_id)
        title = ("Copy of " + original["title"])[:200]
        new_id = conn.execute(
            "INSERT INTO test_cases (project_id, title, preconditions) VALUES (%s, %s, %s) RETURNING id",
            (original["project_id"], title, original["preconditions"]),
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO test_case_requirements (test_case_id, requirement_id)
            SELECT %s, requirement_id FROM test_case_requirements WHERE test_case_id = %s
            """,
            (new_id, test_case_id),
        )
        conn.execute(
            """
            INSERT INTO test_steps (test_case_id, position, action, expected)
            SELECT %s, position, action, expected FROM test_steps WHERE test_case_id = %s
            """,
            (new_id, test_case_id),
        )
    return redirect(f"/tests/{new_id}")


# --- Steps -------------------------------------------------------------------


@router.post("/tests/{test_case_id}/steps")
def add_step(test_case_id: int, action: str = Form(), expected: str = Form("")):
    """FR-11: add a step at the end."""
    action = required(action, "Step action", TEXT_MAX)
    expected = optional(expected, "Expected result")
    with db.connect() as conn:
        get_or_404(conn, "Test case", test_case_id)
        position = len(step_ids(conn, test_case_id)) + 1
        conn.execute(
            "INSERT INTO test_steps (test_case_id, position, action, expected) VALUES (%s, %s, %s, %s)",
            (test_case_id, position, action, expected),
        )
    return redirect(f"/tests/{test_case_id}")


@router.post("/steps/{step_id}/edit")
def edit_step(step_id: int, action: str = Form(), expected: str = Form("")):
    """FR-11: edit a step."""
    action = required(action, "Step action", TEXT_MAX)
    expected = optional(expected, "Expected result")
    with db.connect() as conn:
        step = get_or_404(conn, "Step", step_id)
        conn.execute(
            "UPDATE test_steps SET action = %s, expected = %s WHERE id = %s",
            (action, expected, step_id),
        )
    return redirect(f"/tests/{step['test_case_id']}")


@router.post("/steps/{step_id}/delete")
def delete_step(step_id: int):
    """FR-11: delete a step, then close the gap in the numbering."""
    with db.connect() as conn:
        step = get_or_404(conn, "Step", step_id)
        conn.execute("DELETE FROM test_steps WHERE id = %s", (step_id,))
        renumber_steps(conn, step["test_case_id"], step_ids(conn, step["test_case_id"]))
    return redirect(f"/tests/{step['test_case_id']}")


@router.post("/steps/{step_id}/move")
def move_step(step_id: int, direction: str = Form()):
    """FR-12: move a step one place up or down."""
    if direction not in ("up", "down"):
        raise HTTPException(status_code=400, detail="Direction must be up or down.")
    with db.connect() as conn:
        step = get_or_404(conn, "Step", step_id)
        current = step_ids(conn, step["test_case_id"])
        renumber_steps(conn, step["test_case_id"], ordering.move(current, step_id, direction))
    return redirect(f"/tests/{step['test_case_id']}")
