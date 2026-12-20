"""Table-driven unit tests for the core status logic (no database needed)."""

import pytest

from app import status
from app.status import FAILED, NOT_RUN, PASSED, VERIFIED, WAITING

P, F, N = PASSED, FAILED, None


@pytest.mark.parametrize(
    "step_results, expected",
    [
        # all steps passed -> passed
        ([P], PASSED),
        ([P, P, P], PASSED),
        # any step failed -> failed (even with passed or missing steps around it)
        ([F], FAILED),
        ([P, F, P], FAILED),
        ([F, F], FAILED),
        ([F, N], FAILED),
        ([N, P, F], FAILED),
        # steps missing a result -> not_run
        ([N], NOT_RUN),
        ([P, N], NOT_RUN),
        ([N, N, N], NOT_RUN),
        # no run at all, or a test case without steps -> not_run
        (None, NOT_RUN),
        ([], NOT_RUN),
    ],
)
def test_test_status(step_results, expected):
    assert status.test_status(step_results) == expected


@pytest.mark.parametrize(
    "test_statuses, expected",
    [
        # all tests passed -> verified
        ([PASSED], VERIFIED),
        ([PASSED, PASSED], VERIFIED),
        # any test failed -> failed (even when others passed or have not run)
        ([FAILED], FAILED),
        ([PASSED, FAILED], FAILED),
        ([FAILED, NOT_RUN], FAILED),
        ([PASSED, FAILED, NOT_RUN], FAILED),
        # some tests have not run yet -> waiting
        ([NOT_RUN], WAITING),
        ([PASSED, NOT_RUN], WAITING),
        ([NOT_RUN, NOT_RUN], WAITING),
        # no linked test cases -> waiting
        ([], WAITING),
    ],
)
def test_requirement_status(test_statuses, expected):
    assert status.requirement_status(test_statuses) == expected


@pytest.mark.parametrize(
    "requirement_status, test_count, expected",
    [
        (WAITING, 0, "no tests"),            # no linked test cases
        (WAITING, 2, "waiting for tests"),
        (VERIFIED, 1, "verified"),
        (FAILED, 3, "failed"),
    ],
)
def test_requirement_label(requirement_status, test_count, expected):
    assert status.requirement_label(requirement_status, test_count) == expected


@pytest.mark.parametrize(
    "test_status, expected",
    [(PASSED, "passed"), (FAILED, "failed"), (NOT_RUN, "not run")],
)
def test_test_label(test_status, expected):
    assert status.test_label(test_status) == expected


@pytest.mark.parametrize(
    "statuses, expected",
    [
        ([], {"total": 0, "verified": 0, "failed": 0, "waiting": 0, "percent_verified": 0}),
        ([VERIFIED], {"total": 1, "verified": 1, "failed": 0, "waiting": 0, "percent_verified": 100}),
        ([VERIFIED, FAILED, WAITING, WAITING],
         {"total": 4, "verified": 1, "failed": 1, "waiting": 2, "percent_verified": 25}),
        ([VERIFIED, VERIFIED, FAILED],
         {"total": 3, "verified": 2, "failed": 1, "waiting": 0, "percent_verified": 67}),
    ],
)
def test_summarize(statuses, expected):
    assert status.summarize(statuses) == expected


@pytest.mark.parametrize(
    "state, expected",
    [("planned", "active"), ("active", "closed"), ("closed", None), ("unknown", None)],
)
def test_next_sprint_state(state, expected):
    assert status.next_sprint_state(state) == expected


def test_full_chain_from_step_results_to_requirement():
    """One requirement with two tests: it follows the results step by step."""
    first, second = [N, N], [N]
    chain = lambda: status.requirement_status(  # noqa: E731
        [status.test_status(first), status.test_status(second)]
    )
    assert chain() == WAITING          # nothing run yet
    first[:] = [P, P]
    assert chain() == WAITING          # second test still not run
    second[:] = [P]
    assert chain() == VERIFIED         # everything passed
    first[1] = F
    assert chain() == FAILED           # one failed step fails the requirement


@pytest.mark.parametrize(
    "requirement_status, test_count, expected",
    [
        (WAITING, 0, "no_tests"),
        (WAITING, 1, "waiting"),
        (VERIFIED, 2, "verified"),
        (FAILED, 1, "failed"),
    ],
)
def test_requirement_key(requirement_status, test_count, expected):
    assert status.requirement_key(requirement_status, test_count) == expected


def test_every_filter_choice_is_a_possible_key():
    possible = {status.requirement_key(s, n) for s in (VERIFIED, FAILED, WAITING) for n in (0, 1)}
    assert set(status.REQUIREMENT_FILTERS) == possible
