"""End-to-end page tests against a real Postgres.

They run only when TEST_DATABASE_URL points at a throwaway database, e.g.
    docker run -d -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55432:5432 postgres:16.6
    TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/postgres pytest
Without it they are skipped, so plain `pytest` needs no database.
WARNING: every table is dropped before each test.
"""

import os
import re

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")

TABLES = (
    "step_results, test_runs, sprint_requirements, sprints, "
    "test_steps, test_case_requirements, test_cases, acceptance_criteria, "
    "requirements, epics, projects"
)


@pytest.fixture
def client(monkeypatch):
    """A client talking to an empty, freshly created schema."""
    monkeypatch.setattr(config, "DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setattr(db, "_schema_ready", False)
    with db.connect() as conn:
        conn.execute(f"DROP TABLE IF EXISTS {TABLES} CASCADE")
    db.ensure_schema()
    return TestClient(app, follow_redirects=False)


def new_id(response) -> int:
    """Read the id from the redirect a create form answers with."""
    assert response.status_code == 303, response.text
    return int(re.search(r"/(\d+)$", response.headers["location"]).group(1))


def make_project(client) -> int:
    return new_id(client.post("/projects", data={"name": "Shop", "description": "Web shop"}))


def make_requirement(client, project_id, title="Pay by card") -> int:
    epic = new_id(client.post(f"/projects/{project_id}/epics", data={"title": "Checkout", "priority": "1"}))
    return new_id(client.post(f"/epics/{epic}/requirements", data={"title": title}))


def step_actions(client, test_id) -> list[str]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT position, action FROM test_steps WHERE test_case_id = %s ORDER BY position",
            (test_id,),
        ).fetchall()
    assert [r["position"] for r in rows] == list(range(1, len(rows) + 1))
    return [r["action"] for r in rows]


def test_schema_creation_is_idempotent(client, monkeypatch):
    monkeypatch.setattr(db, "_schema_ready", False)
    db.ensure_schema()  # second run on existing tables must not fail
    assert client.get("/readyz").status_code == 200


def test_project_create_edit_archive(client):
    pid = make_project(client)
    assert "Shop" in client.get("/").text
    client.post(f"/projects/{pid}/edit", data={"name": "Shop v2", "description": ""})
    assert "Shop v2" in client.get(f"/projects/{pid}").text
    client.post(f"/projects/{pid}/archive")
    assert "Shop v2" not in client.get("/").text
    assert "Shop v2" in client.get("/?show_archived=1").text
    client.post(f"/projects/{pid}/unarchive")
    assert "Shop v2" in client.get("/").text


def test_epics_are_listed_by_priority_and_can_be_archived(client):
    pid = make_project(client)
    low = new_id(client.post(f"/projects/{pid}/epics", data={"title": "Zeta low", "priority": "3"}))
    client.post(f"/projects/{pid}/epics", data={"title": "Alpha high", "priority": "1"})
    page = client.get(f"/projects/{pid}").text
    assert page.index("Alpha high") < page.index("Zeta low")
    client.post(f"/epics/{low}/edit", data={"title": "Zeta now high", "priority": "1"})
    assert "High priority" in client.get(f"/epics/{low}").text
    client.post(f"/epics/{low}/archive")
    assert "Zeta now high" not in client.get(f"/projects/{pid}").text
    assert "Zeta now high" in client.get(f"/projects/{pid}?show_archived=1").text


def test_requirement_with_acceptance_criteria(client):
    pid = make_project(client)
    rid = make_requirement(client, pid)
    client.post(f"/requirements/{rid}/edit", data={"title": "Pay by credit card", "description": "Visa"})
    client.post(f"/requirements/{rid}/criteria", data={"text": "Card is charged once"})
    client.post(f"/requirements/{rid}/criteria", data={"text": "Receipt is emailed"})
    page = client.get(f"/requirements/{rid}").text
    assert "Pay by credit card" in page
    assert page.index("Card is charged once") < page.index("Receipt is emailed")
    with db.connect() as conn:
        first = conn.execute(
            "SELECT id FROM acceptance_criteria WHERE requirement_id = %s ORDER BY position", (rid,)
        ).fetchone()["id"]
    client.post(f"/criteria/{first}/delete")
    page = client.get(f"/requirements/{rid}").text
    assert "Card is charged once" not in page and "Receipt is emailed" in page
    assert "Pay by credit card" in client.get(f"/projects/{pid}/requirements").text


def test_test_case_links_to_multiple_requirements(client):
    pid = make_project(client)
    r1 = make_requirement(client, pid, "Pay by card")
    r2 = make_requirement(client, pid, "Send receipt")
    r3 = make_requirement(client, pid, "Refund")
    tid = new_id(client.post(
        f"/projects/{pid}/tests",
        data={"title": "Card payment happy path", "requirement_ids": [str(r1), str(r2)]},
    ))
    # FR-08: both requirements show the linked test case, the third does not.
    assert "Card payment happy path" in client.get(f"/requirements/{r1}").text
    assert "Card payment happy path" in client.get(f"/requirements/{r2}").text
    assert "Card payment happy path" not in client.get(f"/requirements/{r3}").text
    # FR-10: change the links.
    client.post(f"/tests/{tid}/edit", data={"title": "Card payment", "requirement_ids": [str(r3)]})
    assert "Card payment" not in client.get(f"/requirements/{r1}").text
    assert "Card payment" in client.get(f"/requirements/{r3}").text
    assert f"REQ-{r3}" in client.get(f"/projects/{pid}/tests").text


def test_test_case_needs_a_requirement_of_the_same_project(client):
    pid = make_project(client)
    other = make_requirement(client, make_project(client))
    assert client.post(f"/projects/{pid}/tests", data={"title": "No links"}).status_code == 400
    response = client.post(f"/projects/{pid}/tests",
                           data={"title": "Foreign link", "requirement_ids": [str(other)]})
    assert response.status_code == 400
    with db.connect() as conn:  # the failed create was rolled back
        assert conn.execute("SELECT count(*) AS n FROM test_cases").fetchone()["n"] == 0


def test_steps_add_edit_reorder_delete(client):
    pid = make_project(client)
    rid = make_requirement(client, pid)
    tid = new_id(client.post(f"/projects/{pid}/tests", data={"title": "T", "requirement_ids": [str(rid)]}))
    for action in ("open cart", "enter card", "confirm"):
        client.post(f"/tests/{tid}/steps", data={"action": action, "expected": "ok"})
    assert step_actions(client, tid) == ["open cart", "enter card", "confirm"]

    with db.connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position", (tid,)).fetchall()]
    client.post(f"/steps/{ids[2]}/move", data={"direction": "up"})
    assert step_actions(client, tid) == ["open cart", "confirm", "enter card"]
    client.post(f"/steps/{ids[0]}/move", data={"direction": "up"})  # already first
    assert step_actions(client, tid) == ["open cart", "confirm", "enter card"]
    client.post(f"/steps/{ids[0]}/edit", data={"action": "open the cart", "expected": "cart page"})
    client.post(f"/steps/{ids[2]}/delete")  # "confirm" is in the middle now
    assert step_actions(client, tid) == ["open the cart", "enter card"]
    assert "open the cart" in client.get(f"/tests/{tid}").text


def test_validation_and_not_found(client):
    assert client.post("/projects", data={"name": "   "}).status_code == 400
    assert client.get("/projects/999999").status_code == 404
    assert client.get("/tests/999999").status_code == 404
    pid = make_project(client)
    assert client.post(f"/projects/{pid}/epics", data={"title": "E", "priority": "9"}).status_code == 400


def test_user_text_is_html_escaped(client):
    pid = new_id(client.post("/projects", data={"name": "<script>alert(1)</script>"}))
    page = client.get(f"/projects/{pid}").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


# --- Phase 3: sprints, execution, derived status, history --------------------


def make_test(client, project_id, requirement_ids, steps=2, title="T") -> tuple[int, list[int]]:
    """Create a test case with `steps` steps; return its id and the step ids."""
    tid = new_id(client.post(
        f"/projects/{project_id}/tests",
        data={"title": title, "requirement_ids": [str(r) for r in requirement_ids]},
    ))
    for n in range(steps):
        client.post(f"/tests/{tid}/steps", data={"action": f"step {n + 1}"})
    with db.connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM test_steps WHERE test_case_id = %s ORDER BY position", (tid,)).fetchall()]
    return tid, ids


def requirement_info(requirement_id) -> dict:
    from app import derive
    with db.connect() as conn:
        return derive.requirement_statuses(conn, [requirement_id])[requirement_id]


def test_sprint_create_add_remove_and_states(client):
    pid = make_project(client)
    r1 = make_requirement(client, pid, "Pay by card")
    r2 = make_requirement(client, pid, "Send receipt")
    foreign = make_requirement(client, make_project(client), "Other project")
    sid = new_id(client.post(f"/projects/{pid}/sprints", data={
        "name": "Sprint 1", "goal": "Checkout", "start_date": "2026-12-21", "end_date": "2026-12-28"}))
    assert "planned" in client.get(f"/sprints/{sid}").text
    # FR-15: add (the requirement of another project is ignored)
    client.post(f"/sprints/{sid}/requirements",
                data={"requirement_ids": [str(r1), str(r2), str(foreign)]})
    with db.connect() as conn:
        rows = conn.execute("SELECT requirement_id FROM sprint_requirements WHERE sprint_id = %s "
                            "ORDER BY 1", (sid,)).fetchall()
    assert [r["requirement_id"] for r in rows] == [r1, r2]
    # FR-16: remove
    client.post(f"/sprints/{sid}/requirements/{r2}/remove")
    page = client.get(f"/sprints/{sid}").text
    assert "Pay by card" in page
    # FR-17: planned -> active -> closed, no skipping and no double advance
    assert client.post(f"/sprints/{sid}/advance", data={"to": "closed"}).status_code == 400
    assert client.post(f"/sprints/{sid}/advance", data={"to": "active"}).status_code == 303
    assert client.post(f"/sprints/{sid}/advance", data={"to": "active"}).status_code == 400
    assert client.post(f"/sprints/{sid}/advance", data={"to": "closed"}).status_code == 303
    # a closed sprint is frozen
    assert client.post(f"/sprints/{sid}/requirements", data={"requirement_ids": [str(r2)]}).status_code == 400
    assert client.post(f"/sprints/{sid}/requirements/{r1}/remove").status_code == 400
    assert client.post(f"/sprints/{sid}/advance", data={"to": "active"}).status_code == 400
    assert "Sprint 1" in client.get(f"/projects/{pid}/sprints").text


def test_sprint_dates_are_validated(client):
    pid = make_project(client)
    bad = client.post(f"/projects/{pid}/sprints",
                      data={"name": "S", "start_date": "2026-12-28", "end_date": "2026-12-21"})
    assert bad.status_code == 400
    assert client.post(f"/projects/{pid}/sprints",
                       data={"name": "S", "start_date": "not-a-date"}).status_code == 400


def test_results_drive_test_and_requirement_status(client):
    """The whole chain against real rows: step result -> test -> requirement."""
    pid = make_project(client)
    rid = make_requirement(client, pid)
    assert requirement_info(rid)["label"] == "no tests"

    t1, s1 = make_test(client, pid, [rid], steps=2, title="First")
    t2, s2 = make_test(client, pid, [rid], steps=1, title="Second")
    assert requirement_info(rid)["label"] == "waiting for tests"

    run1 = new_id(client.post(f"/tests/{t1}/runs"))
    assert requirement_info(rid)["tests"][t1] == "not_run"          # run started, no results
    client.post(f"/runs/{run1}/steps/{s1[0]}", data={"result": "passed"})
    assert requirement_info(rid)["tests"][t1] == "not_run"          # one step still missing
    client.post(f"/runs/{run1}/steps/{s1[1]}", data={"result": "passed", "note": "screenshot 12"})
    assert requirement_info(rid)["tests"][t1] == "passed"
    assert requirement_info(rid)["status"] == "waiting"             # second test not run

    run2 = new_id(client.post(f"/tests/{t2}/runs"))
    client.post(f"/runs/{run2}/steps/{s2[0]}", data={"result": "passed"})
    assert requirement_info(rid)["status"] == "verified"

    client.post(f"/runs/{run2}/steps/{s2[0]}", data={"result": "failed", "note": "error 500"})
    assert requirement_info(rid)["status"] == "failed"              # result overwritten
    page = client.get(f"/runs/{run2}").text
    assert "error 500" in page and "failed" in page

    # A new run replaces the old one as "the" status: back to not run -> waiting.
    run3 = new_id(client.post(f"/tests/{t2}/runs"))
    assert requirement_info(rid)["status"] == "waiting"
    client.post(f"/runs/{run3}/steps/{s2[0]}", data={"result": "passed"})
    assert requirement_info(rid)["status"] == "verified"
    assert "verified" in client.get(f"/requirements/{rid}").text
    assert "older run" in client.get(f"/runs/{run2}").text

    # FR-24: history keeps every run, newest first.
    history = client.get(f"/projects/{pid}/history").text
    assert history.index(f"RUN-{run3}") < history.index(f"RUN-{run2}") < history.index(f"RUN-{run1}")
    test_page = client.get(f"/tests/{t2}").text
    assert f"RUN-{run3}" in test_page and f"RUN-{run2}" in test_page and f"RUN-{run1}" not in test_page


def test_a_step_added_after_a_passed_run_makes_the_test_not_run(client):
    pid = make_project(client)
    rid = make_requirement(client, pid)
    tid, steps = make_test(client, pid, [rid], steps=1)
    run = new_id(client.post(f"/tests/{tid}/runs"))
    client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "passed"})
    assert requirement_info(rid)["status"] == "verified"
    client.post(f"/tests/{tid}/steps", data={"action": "new step"})
    assert requirement_info(rid)["tests"][tid] == "not_run"


def test_run_rules(client):
    pid = make_project(client)
    rid = make_requirement(client, pid)
    empty, _ = make_test(client, pid, [rid], steps=0)
    assert client.post(f"/tests/{empty}/runs").status_code == 400      # no steps
    tid, steps = make_test(client, pid, [rid], steps=1)
    other, other_steps = make_test(client, pid, [rid], steps=1)
    sid = new_id(client.post(f"/projects/{pid}/sprints", data={"name": "S"}))
    assert client.post(f"/tests/{tid}/runs", data={"sprint_id": str(sid)}).status_code == 400  # planned
    client.post(f"/sprints/{sid}/advance", data={"to": "active"})
    run = new_id(client.post(f"/tests/{tid}/runs", data={"sprint_id": str(sid)}))
    assert "RUN-" in client.get(f"/runs/{run}").text
    assert client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "maybe"}).status_code == 400
    assert client.post(f"/runs/{run}/steps/{other_steps[0]}", data={"result": "passed"}).status_code == 400
    assert client.get("/runs/999999").status_code == 404


def test_sprint_page_shows_status_and_summary(client):
    pid = make_project(client)
    r1 = make_requirement(client, pid, "Alpha req")
    r2 = make_requirement(client, pid, "Beta req")
    tid, steps = make_test(client, pid, [r1], steps=1)
    sid = new_id(client.post(f"/projects/{pid}/sprints", data={"name": "S"}))
    client.post(f"/sprints/{sid}/requirements", data={"requirement_ids": [str(r1), str(r2)]})
    client.post(f"/sprints/{sid}/advance", data={"to": "active"})
    run = new_id(client.post(f"/tests/{tid}/runs", data={"sprint_id": str(sid)}))
    client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "passed"})
    page = client.get(f"/sprints/{sid}").text
    assert "50% verified" in page and "no tests" in page
    for url in ("/epics/1", f"/projects/{pid}/requirements", f"/projects/{pid}/tests"):
        assert client.get(url).status_code == 200


# --- Phase 4: filters, copy, live board, demo data ---------------------------


def test_requirement_filters(client):
    pid = make_project(client)
    card = make_requirement(client, pid, "Pay by card")          # epic 1
    receipt = make_requirement(client, pid, "Email receipt")     # epic 2
    make_requirement(client, pid, "Give 100% discount")
    tid, steps = make_test(client, pid, [card], steps=1)
    run = new_id(client.post(f"/tests/{tid}/runs"))
    client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "failed"})
    make_test(client, pid, [receipt], steps=1, title="Receipt test")
    url = f"/projects/{pid}/requirements"

    def shown(query):
        page = client.get(url + query).text
        return {t for t in ("Pay by card", "Email receipt", "Give 100% discount") if t in page}

    assert shown("") == {"Pay by card", "Email receipt", "Give 100% discount"}
    assert shown("?q=RECEIPT") == {"Email receipt"}                 # text, case-insensitive
    assert shown("?q=100%25") == {"Give 100% discount"}             # % is literal, not a wildcard
    assert shown("?q=_") == set()                                   # _ is literal too
    assert shown("?state=failed") == {"Pay by card"}
    assert shown("?state=waiting") == {"Email receipt"}
    assert shown("?state=no_tests") == {"Give 100% discount"}
    assert shown("?state=verified") == set()
    with db.connect() as conn:
        epic = conn.execute("SELECT epic_id FROM requirements WHERE id = %s", (receipt,)).fetchone()["epic_id"]
    assert shown(f"?epic_id={epic}") == {"Email receipt"}
    assert shown(f"?epic_id={epic}&state=failed") == set()          # filters combine
    assert shown("?epic_id=abc&state=bogus") == {"Pay by card", "Email receipt", "Give 100% discount"}


def test_copy_test_case(client):
    pid = make_project(client)
    r1 = make_requirement(client, pid, "A")
    r2 = make_requirement(client, pid, "B")
    tid, steps = make_test(client, pid, [r1, r2], steps=3, title="Original")
    run = new_id(client.post(f"/tests/{tid}/runs"))
    for step in steps:
        client.post(f"/runs/{run}/steps/{step}", data={"result": "passed"})
    copy = new_id(client.post(f"/tests/{tid}/copy"))
    assert copy != tid
    assert step_actions(client, copy) == step_actions(client, tid) == ["step 1", "step 2", "step 3"]
    page = client.get(f"/tests/{copy}").text
    assert "Copy of Original" in page and f"REQ-{r1}" in page and f"REQ-{r2}" in page
    from app import derive
    with db.connect() as conn:  # results are not copied
        assert derive.test_statuses(conn, [tid, copy]) == {tid: "passed", copy: "not_run"}
    assert client.post("/tests/999999/copy").status_code == 404


def test_board_moves_a_requirement_when_a_step_fails(client):
    pid = make_project(client)
    rid = make_requirement(client, pid, "Pay by card")
    tid, steps = make_test(client, pid, [rid], steps=2)
    sid = new_id(client.post(f"/projects/{pid}/sprints", data={"name": "S1"}))
    client.post(f"/sprints/{sid}/requirements", data={"requirement_ids": [str(rid)]})
    client.post(f"/sprints/{sid}/advance", data={"to": "active"})

    def column_of_card():
        live = client.get(f"/sprints/{sid}/board/live")
        assert live.status_code == 200 and live.headers["cache-control"] == "no-store"
        assert "<html" not in live.text                      # a fragment, not a page
        before_card = live.text[: live.text.index("Pay by card")]
        return re.findall(r'class="column col-(\w+)"', before_card)[-1]

    assert column_of_card() == "waiting"
    run = new_id(client.post(f"/tests/{tid}/runs", data={"sprint_id": str(sid)}))
    client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "passed"})
    assert column_of_card() == "waiting"
    client.post(f"/runs/{run}/steps/{steps[1]}", data={"result": "failed", "note": "boom"})
    assert column_of_card() == "failed"
    client.post(f"/runs/{run}/steps/{steps[1]}", data={"result": "passed"})
    assert column_of_card() == "verified"

    page = client.get(f"/sprints/{sid}/board").text
    assert "/static/board.js?v=" in page and "/static/style.css?v=" in page and f'data-live-url="/sprints/{sid}/board/live"' in page
    assert client.get("/sprints/999999/board/live").status_code == 404
    assert client.get("/static/board.js").status_code == 200


def test_demo_data_loads_once_and_shows_every_status(client):
    assert "Load demo data" in client.get("/").text
    first = client.post("/demo")
    assert first.status_code == 303 and first.headers["location"].endswith("/board")
    board = client.get(first.headers["location"]).text
    for text in ("Search products", "Email receipt", "Pay by card", "Wishlist", "no tests", "25% verified"):
        assert text in board
    assert client.post("/demo").headers["location"] == "/"   # second click does nothing
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM projects").fetchone()["n"] == 1
    assert "Load demo data" not in client.get("/").text


def test_test_page_shows_run_form_and_history_in_the_body(client):
    """Regression: these sections once ended up inside the <title> element."""
    pid = make_project(client)
    rid = make_requirement(client, pid)
    tid, steps = make_test(client, pid, [rid], steps=1)
    run = new_id(client.post(f"/tests/{tid}/runs"))
    page = client.get(f"/tests/{tid}").text
    title = page[page.index("<title>"): page.index("</title>")]
    body = page[page.index("<body"):]
    assert "<" not in title[len("<title>"):]            # the title holds no HTML
    assert "Run this test" in body and "Start a new run" in body
    assert "Execution history" in body and f"RUN-{run}" in body


def test_no_page_title_contains_html(client):
    client.post("/demo")
    for url in ("/", "/projects/1", "/epics/1", "/projects/1/requirements", "/requirements/1",
                "/projects/1/tests", "/tests/1", "/projects/1/sprints", "/sprints/1",
                "/sprints/1/board", "/runs/1", "/projects/1/history"):
        page = client.get(url).text
        title = page[page.index("<title>") + len("<title>"): page.index("</title>")]
        assert "<" not in title, url


# --- Traceability page --------------------------------------------------------


def test_traceability_page_shows_the_chain_and_the_gap(client):
    pid = make_project(client)
    covered = make_requirement(client, pid, "Pay by card")
    make_requirement(client, pid, "Wishlist")                        # no test case
    tid, steps = make_test(client, pid, [covered], steps=2, title="Card happy path")
    url = f"/projects/{pid}/traceability"

    page = client.get(url).text
    assert "1 of 2</strong> requirements have at least one test case" in page
    assert "Not covered by any test case" in page and "Wishlist" in page
    assert "Card happy path" in page and "never run" in page
    assert page.count("no result") == 2                              # two steps, no run yet

    run = new_id(client.post(f"/tests/{tid}/runs"))
    client.post(f"/runs/{run}/steps/{steps[0]}", data={"result": "passed"})
    page = client.get(url).text
    assert f"RUN-{run}" in page and page.count("no result") == 1     # one step still open

    client.post(f"/runs/{run}/steps/{steps[1]}", data={"result": "failed"})
    page = client.get(url).text
    assert "no result" not in page
    assert "0 verified" in page and "1 failed" in page and "1 waiting" in page

    # A newer run replaces the old results on this page, like everywhere else.
    new_run = new_id(client.post(f"/tests/{tid}/runs"))
    page = client.get(url).text
    assert f"RUN-{new_run}" in page and f"RUN-{run}" not in page
    assert page.count("no result") == 2


def test_traceability_page_edge_cases(client):
    assert client.get("/projects/999999/traceability").status_code == 404
    pid = make_project(client)
    assert "No requirements yet" in client.get(f"/projects/{pid}/traceability").text
    rid = make_requirement(client, pid)
    make_test(client, pid, [rid], steps=0, title="Empty test")
    page = client.get(f"/projects/{pid}/traceability").text
    assert "This test case has no steps yet" in page
    assert 'href="/projects/%d/traceability" class="active"' % pid in page   # tab is marked
