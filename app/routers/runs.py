"""Test execution and execution history (FR-18, FR-19, FR-24)."""

from fastapi import APIRouter, Form, HTTPException, Request

from app import db, derive, status
from app.web import get_or_404, optional, redirect, render

router = APIRouter()

RUN_LIST = """
    SELECT r.id, r.started_at, r.test_case_id, r.sprint_id,
           t.title AS test_title, s.name AS sprint_name,
           (SELECT count(*) FROM step_results sr
             WHERE sr.run_id = r.id AND sr.result = 'passed') AS passed_count,
           (SELECT count(*) FROM step_results sr
             WHERE sr.run_id = r.id AND sr.result = 'failed') AS failed_count,
           (SELECT count(*) FROM test_steps ts
             WHERE ts.test_case_id = r.test_case_id) AS step_count
    FROM test_runs r
    JOIN test_cases t ON t.id = r.test_case_id
    LEFT JOIN sprints s ON s.id = r.sprint_id
"""


def list_runs(conn, where: str, value: int) -> list[dict]:
    """Runs, newest first, each with its derived status.

    `where` is one of two fixed column names chosen by the code below, never
    text from a user.
    """
    runs = conn.execute(
        RUN_LIST + f" WHERE {where} = %s ORDER BY r.id DESC LIMIT 200", (value,)
    ).fetchall()
    by_run = derive.run_statuses(conn, [run["id"] for run in runs])
    for run in runs:
        run["status"] = by_run[run["id"]]
    return runs


@router.post("/tests/{test_case_id}/runs")
def start_run(test_case_id: int, sprint_id: str = Form("")):
    """FR-18: start a new run of a test case, optionally inside a sprint."""
    with db.connect() as conn:
        test_case = get_or_404(conn, "Test case", test_case_id)
        steps = conn.execute(
            "SELECT count(*) AS n FROM test_steps WHERE test_case_id = %s", (test_case_id,)
        ).fetchone()["n"]
        if steps == 0:
            raise HTTPException(status_code=400, detail="Add at least one step before running this test.")
        sprint = None
        if sprint_id.strip():
            if not sprint_id.strip().isdigit():
                raise HTTPException(status_code=400, detail="Unknown sprint.")
            sprint = get_or_404(conn, "Sprint", int(sprint_id))
            if sprint["project_id"] != test_case["project_id"]:
                raise HTTPException(status_code=400, detail="That sprint belongs to another project.")
            if sprint["state"] != "active":
                raise HTTPException(status_code=400, detail="Tests can only be run in an active sprint.")
        row = conn.execute(
            "INSERT INTO test_runs (test_case_id, sprint_id) VALUES (%s, %s) RETURNING id",
            (test_case_id, sprint["id"] if sprint else None),
        ).fetchone()
    return redirect(f"/runs/{row['id']}")


@router.get("/runs/{run_id}")
def run_page(request: Request, run_id: int):
    """The page QA works on: one row per step with Pass / Fail and a note."""
    with db.connect() as conn:
        run = get_or_404(conn, "Run", run_id)
        steps = conn.execute(
            """
            SELECT s.id, s.position, s.action, s.expected,
                   sr.result, sr.note, sr.recorded_at
            FROM test_steps s
            LEFT JOIN step_results sr ON sr.step_id = s.id AND sr.run_id = %s
            WHERE s.test_case_id = %s
            ORDER BY s.position, s.id
            """,
            (run_id, run["test_case_id"]),
        ).fetchall()
        latest = conn.execute(
            "SELECT max(id) AS id FROM test_runs WHERE test_case_id = %s", (run["test_case_id"],)
        ).fetchone()["id"]
    return render(
        request, "run.html", run=run, steps=steps, is_latest=(latest == run_id),
        run_status=status.test_status([step["result"] for step in steps]),
    )


@router.post("/runs/{run_id}/steps/{step_id}")
def record_result(run_id: int, step_id: int, result: str = Form(), note: str = Form("")):
    """FR-19: set passed / failed for one step, with an optional evidence note.

    Saving again for the same step overwrites the earlier result (upsert).
    """
    if result not in (status.PASSED, status.FAILED):
        raise HTTPException(status_code=400, detail="Result must be passed or failed.")
    note = optional(note, "Evidence note")
    with db.connect() as conn:
        run = get_or_404(conn, "Run", run_id)
        step = get_or_404(conn, "Step", step_id)
        if step["test_case_id"] != run["test_case_id"]:
            raise HTTPException(status_code=400, detail="That step does not belong to this run.")
        conn.execute(
            """
            INSERT INTO step_results (run_id, step_id, result, note)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (run_id, step_id)
            DO UPDATE SET result = EXCLUDED.result, note = EXCLUDED.note, recorded_at = now()
            """,
            (run_id, step_id, result, note),
        )
    return redirect(f"/runs/{run_id}#step-{step_id}")


@router.get("/projects/{project_id}/history")
def project_history(request: Request, project_id: int):
    """FR-24: execution history of the whole project, newest first."""
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        runs = list_runs(conn, "t.project_id", project_id)
    return render(request, "history.html", project=project, runs=runs)
