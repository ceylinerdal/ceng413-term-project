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
