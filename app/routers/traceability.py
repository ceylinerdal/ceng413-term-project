"""Traceability page: the whole chain of a project on one screen.

    epic -> requirement -> test case -> step -> result

It only reads. Statuses come from `derive.py`, the same code every other page
uses, so this page can never disagree with the board or the lists.
"""

from fastapi import APIRouter, Request

from app import db, derive, status
from app.web import get_or_404, render

router = APIRouter()


@router.get("/projects/{project_id}/traceability")
def traceability_page(request: Request, project_id: int):
    """Every requirement of the project with its tests, steps and latest results.

    Also shows the gap: requirements that no test case covers yet.
    Requirements of archived epics are left out, as in the requirement list.
    """
    with db.connect() as conn:
        project = get_or_404(conn, "Project", project_id)
        requirements = conn.execute(
            """
            SELECT r.id, r.title, e.id AS epic_id, e.title AS epic_title, e.priority AS epic_priority
            FROM requirements r
            JOIN epics e ON e.id = r.epic_id
            WHERE e.project_id = %s AND e.archived_at IS NULL
            ORDER BY e.priority, lower(e.title), e.id, r.id
            """,
            (project_id,),
        ).fetchall()
        statuses = derive.requirement_statuses(conn, [r["id"] for r in requirements])
        test_ids = sorted({test_id for info in statuses.values() for test_id in info["tests"]})
        titles = conn.execute(
            "SELECT id, title FROM test_cases WHERE id = ANY(%s)", (test_ids,)
        ).fetchall()
        steps = derive.latest_run_steps(conn, test_ids)

    # Group the flat list by epic, keeping the order of the query.
    epics: list[dict] = []
    for requirement in requirements:
        if not epics or epics[-1]["id"] != requirement["epic_id"]:
            epics.append({
                "id": requirement["epic_id"],
                "title": requirement["epic_title"],
                "priority": requirement["epic_priority"],
                "requirements": [],
            })
        epics[-1]["requirements"].append(requirement)

    untested = [r for r in requirements if statuses[r["id"]]["test_count"] == 0]
    return render(
        request, "traceability.html", project=project, epics=epics, statuses=statuses,
        test_titles={t["id"]: t["title"] for t in titles}, steps=steps,
        summary=status.summarize([info["status"] for info in statuses.values()]),
        total=len(requirements), covered=len(requirements) - len(untested), untested=untested,
    )
