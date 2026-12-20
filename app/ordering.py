"""Pure helper for reordering test steps. No database access here."""


def move(ids: list[int], item_id: int, direction: str) -> list[int]:
    """Return a new list with `item_id` moved one place up or down.

    `ids` is the current order. Moving the first item up, the last item down,
    or an unknown item leaves the order unchanged.
    """
    result = list(ids)
    if item_id not in result:
        return result
    index = result.index(item_id)
    target = index - 1 if direction == "up" else index + 1
    if target < 0 or target >= len(result):
        return result
    result[index], result[target] = result[target], result[index]
    return result
