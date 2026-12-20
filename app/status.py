"""Core status logic. Pure functions: no database, no web, no clock.

Status is never stored. It is always worked out from step results:

    step results  ->  test status  ->  requirement status  ->  sprint summary
"""

# A step result as entered by QA. A step with no result is None ("not run").
PASSED = "passed"
FAILED = "failed"

# Test (run) status.
NOT_RUN = "not_run"

# Requirement status.
VERIFIED = "verified"
WAITING = "waiting"
NO_TESTS = "no_tests"   # only a filter / display key; the status itself is "waiting"

# Filter choices for the requirement list: key -> text shown in the UI.
REQUIREMENT_FILTERS = {
    VERIFIED: "verified",
    FAILED: "failed",
    WAITING: "waiting for tests",
    NO_TESTS: "no tests",
}

# Sprint states and the only allowed move from each one.
SPRINT_STATES = ("planned", "active", "closed")
SPRINT_NEXT = {"planned": "active", "active": "closed"}


def test_status(step_results: list[str | None] | None) -> str:
    """Status of one test case from the step results of its latest run.

    `step_results` has one entry per step of the test case, in any order:
    "passed", "failed", or None when that step has no result yet.
    Pass None when the test case has never been run.

    - any failed step             -> failed
    - every step passed           -> passed
    - otherwise                   -> not_run
      (never run, a step is missing its result, or the test has no steps)
    """
    if not step_results:
        return NOT_RUN
    if FAILED in step_results:
        return FAILED
    if all(result == PASSED for result in step_results):
        return PASSED
    return NOT_RUN


def requirement_status(test_statuses: list[str]) -> str:
    """Status of one requirement from the statuses of its linked test cases.

    - any test failed             -> failed
    - every test passed           -> verified
    - otherwise                   -> waiting
      (some test has not run yet, or no test case is linked at all)
    """
    if not test_statuses:
        return WAITING
    if FAILED in test_statuses:
        return FAILED
    if all(status == PASSED for status in test_statuses):
        return VERIFIED
    return WAITING


def requirement_label(status: str, test_count: int) -> str:
    """Text shown in the UI. A requirement without tests is "no tests"."""
    if test_count == 0:
        return "no tests"
    return {VERIFIED: "verified", FAILED: "failed", WAITING: "waiting for tests"}[status]


def requirement_key(status: str, test_count: int) -> str:
    """Key used by the requirement filter and the board columns.

    Same as the status, except that a requirement without tests gets its own
    key so it can be told apart from one whose tests are still running.
    """
    return NO_TESTS if test_count == 0 else status


def test_label(status: str) -> str:
    """Text shown in the UI for a test status."""
    return {PASSED: "passed", FAILED: "failed", NOT_RUN: "not run"}[status]


def summarize(requirement_statuses: list[str]) -> dict:
    """Counts for a sprint (or any list of requirements) and percent verified."""
    total = len(requirement_statuses)
    verified = requirement_statuses.count(VERIFIED)
    return {
        "total": total,
        "verified": verified,
        "failed": requirement_statuses.count(FAILED),
        "waiting": requirement_statuses.count(WAITING),
        "percent_verified": round(100 * verified / total) if total else 0,
    }


def next_sprint_state(state: str) -> str | None:
    """The state a sprint may move to, or None when it is closed."""
    return SPRINT_NEXT.get(state)
