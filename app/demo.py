"""Demo data for the presentation ("Load demo data" button on the home page).

Everything is created with ordinary INSERTs in ONE transaction, so it either
appears completely or not at all. Statuses are not inserted: only step results
are, and the app derives the rest as usual.
"""

DEMO_LOCK_ID = 413_2027  # a different advisory lock from the schema one


def is_empty(conn) -> bool:
    """True when there is no project at all (archived ones count too)."""
    return conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"] == 0


def _insert(conn, sql: str, *values) -> int:
    return conn.execute(sql + " RETURNING id", values).fetchone()["id"]


def _test_case(conn, project_id, title, preconditions, requirement_ids, steps) -> tuple[int, list[int]]:
    test_id = _insert(
        conn, "INSERT INTO test_cases (project_id, title, preconditions) VALUES (%s, %s, %s)",
        project_id, title, preconditions,
    )
    for requirement_id in requirement_ids:
        conn.execute(
            "INSERT INTO test_case_requirements (test_case_id, requirement_id) VALUES (%s, %s)",
            (test_id, requirement_id),
        )
    step_ids = [
        _insert(
            conn,
            "INSERT INTO test_steps (test_case_id, position, action, expected) VALUES (%s, %s, %s, %s)",
            test_id, position, action, expected,
        )
        for position, (action, expected) in enumerate(steps, start=1)
    ]
    return test_id, step_ids


def _run(conn, test_id, sprint_id, results) -> None:
    """results: list of (step_id, "passed" | "failed", note)."""
    run_id = _insert(
        conn, "INSERT INTO test_runs (test_case_id, sprint_id) VALUES (%s, %s)", test_id, sprint_id
    )
    for step_id, result, note in results:
        conn.execute(
            "INSERT INTO step_results (run_id, step_id, result, note) VALUES (%s, %s, %s, %s)",
            (run_id, step_id, result, note),
        )


def load(conn) -> int | None:
    """Create the demo project. Returns the sprint id, or None if the database
    already has a project (so a double click cannot load it twice)."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (DEMO_LOCK_ID,))
    if not is_empty(conn):
        return None

    project = _insert(
        conn, "INSERT INTO projects (name, description) VALUES (%s, %s)",
        "Online Shop (demo)", "Sample data: a small web shop.",
    )
    checkout = _insert(
        conn, "INSERT INTO epics (project_id, title, description, priority) VALUES (%s, %s, %s, %s)",
        project, "Checkout", "Paying for an order", 1,
    )
    catalog = _insert(
        conn, "INSERT INTO epics (project_id, title, description, priority) VALUES (%s, %s, %s, %s)",
        project, "Catalog", "Finding products", 2,
    )

    def requirement(epic, title, description, criteria):
        requirement_id = _insert(
            conn, "INSERT INTO requirements (epic_id, title, description) VALUES (%s, %s, %s)",
            epic, title, description,
        )
        for position, text in enumerate(criteria, start=1):
            conn.execute(
                "INSERT INTO acceptance_criteria (requirement_id, position, text) VALUES (%s, %s, %s)",
                (requirement_id, position, text),
            )
        return requirement_id

    pay = requirement(checkout, "Pay by card", "A customer can pay an order with a credit card.",
                      ["The card is charged exactly once", "A declined card shows a clear error"])
    receipt = requirement(checkout, "Email receipt", "A receipt is emailed after payment.",
                          ["The receipt lists every item and the total"])
    search = requirement(catalog, "Search products", "A customer can search products by name.",
                         ["Search ignores upper and lower case"])
    wishlist = requirement(catalog, "Wishlist", "A customer can save products for later.", [])

    sprint = _insert(
        conn,
        "INSERT INTO sprints (project_id, name, goal, start_date, end_date, state) "
        "VALUES (%s, %s, %s, current_date, current_date + 7, 'active')",
        project, "Sprint 1", "A customer can find a product and pay for it.",
    )
    for requirement_id in (pay, receipt, search, wishlist):
        conn.execute(
            "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (%s, %s)",
            (sprint, requirement_id),
        )

    # Passed -> "Search products" is verified.
    search_test, s = _test_case(
        conn, project, "Search by product name", "The catalog has a product named Blue Mug",
        [search], [("Type blue mug in the search box", "Blue Mug is listed"),
                   ("Type BLUE MUG", "Blue Mug is still listed")],
    )
    _run(conn, search_test, sprint, [(s[0], "passed", ""), (s[1], "passed", "Checked on Chrome")])

    # One failed step -> "Email receipt" is failed.
    receipt_test, s = _test_case(
        conn, project, "Receipt after payment", "An order has just been paid",
        [receipt], [("Open the mailbox of the customer", "A receipt email has arrived"),
                    ("Open the receipt", "Every item and the total are listed")],
    )
    _run(conn, receipt_test, sprint,
         [(s[0], "passed", ""), (s[1], "failed", "The total is missing from the email")])

    # Never run -> "Pay by card" is waiting. It covers two requirements.
    _test_case(
        conn, project, "Card payment happy path", "The cart has one item",
        [pay, receipt], [("Open the cart", "The cart page shows the item"),
                         ("Enter valid card details", "The form accepts the card"),
                         ("Confirm the payment", "A confirmation page is shown")],
    )
    # "Wishlist" has no test case at all -> shown as "no tests".
    return sprint
