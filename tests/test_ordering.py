"""Table-driven tests for the step reordering helper (pure function)."""

import pytest

from app.ordering import move


@pytest.mark.parametrize(
    "ids, item, direction, expected",
    [
        ([1, 2, 3], 2, "up", [2, 1, 3]),
        ([1, 2, 3], 2, "down", [1, 3, 2]),
        ([1, 2, 3], 1, "up", [1, 2, 3]),      # first item cannot go up
        ([1, 2, 3], 3, "down", [1, 2, 3]),    # last item cannot go down
        ([1, 2, 3], 9, "up", [1, 2, 3]),      # unknown item: unchanged
        ([7], 7, "down", [7]),                # single item
        ([], 1, "up", []),                    # empty list
    ],
)
def test_move(ids, item, direction, expected):
    assert move(ids, item, direction) == expected


def test_move_does_not_change_the_input_list():
    ids = [1, 2, 3]
    move(ids, 2, "up")
    assert ids == [1, 2, 3]
