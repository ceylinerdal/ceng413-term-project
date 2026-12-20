"""Bridge between the database and the pure status rules in `status.py`.

These functions only READ rows and hand plain lists to `status.py`. No status
is ever written back to the database.
"""

from app import status


def run_statuses(conn, run_ids: list[int]) -> dict[int, str]:
    """Status of each given run: one entry per CURRENT step of its test case.

    The LEFT JOINs keep steps that have no result yet (result = NULL -> None),
    which is exactly the "step missing" case of `status.test_status`.
    """
    run_ids = list(run_ids)
    if not run_ids:
        return {}
    rows = conn.execute(
        """
        SELECT r.id AS run_id, s.id AS step_id, sr.result
        FROM test_runs r
        LEFT JOIN test_steps s ON s.test_case_id = r.test_case_id
        LEFT JOIN step_results sr ON sr.run_id = r.id AND sr.step_id = s.id
        WHERE r.id = ANY(%s)
        """,
        (run_ids,),
    ).fetchall()
    results: dict[int, list] = {run_id: [] for run_id in run_ids}
    for row in rows:
        if row["step_id"] is not None:  # a test case without steps gives one NULL row
            results[row["run_id"]].append(row["result"])
    return {run_id: status.test_status(step_results) for run_id, step_results in results.items()}


def test_statuses(conn, test_case_ids: list[int]) -> dict[int, str]:
    """Status of each test case = status of its NEWEST run (not_run if none)."""
    test_case_ids = list(test_case_ids)
    if not test_case_ids:
        return {}
    rows = conn.execute(
        """
        SELECT DISTINCT ON (test_case_id) test_case_id, id
        FROM test_runs
        WHERE test_case_id = ANY(%s)
        ORDER BY test_case_id, id DESC
        """,
        (test_case_ids,),
    ).fetchall()
    latest_run = {row["test_case_id"]: row["id"] for row in rows}
    by_run = run_statuses(conn, list(latest_run.values()))
    return {
        test_id: by_run[latest_run[test_id]] if test_id in latest_run else status.test_status(None)
        for test_id in test_case_ids
    }


def requirement_statuses(conn, requirement_ids: list[int]) -> dict[int, dict]:
    """For each requirement: derived status, UI label and its tests' statuses."""
    requirement_ids = list(requirement_ids)
    if not requirement_ids:
        return {}
    links = conn.execute(
        """
        SELECT requirement_id, test_case_id
        FROM test_case_requirements
        WHERE requirement_id = ANY(%s)
        ORDER BY test_case_id
        """,
        (requirement_ids,),
    ).fetchall()
    tests_of: dict[int, list[int]] = {requirement_id: [] for requirement_id in requirement_ids}
    for link in links:
        tests_of[link["requirement_id"]].append(link["test_case_id"])
    by_test = test_statuses(conn, sorted({link["test_case_id"] for link in links}))

    out = {}
    for requirement_id, test_ids in tests_of.items():
        derived = status.requirement_status([by_test[test_id] for test_id in test_ids])
        out[requirement_id] = {
            "status": derived,
            "label": status.requirement_label(derived, len(test_ids)),
            "key": status.requirement_key(derived, len(test_ids)),
            "test_count": len(test_ids),
            "tests": {test_id: by_test[test_id] for test_id in test_ids},
        }
    return out
