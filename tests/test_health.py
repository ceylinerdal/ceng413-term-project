"""Health endpoint tests. No real database is needed: db functions are patched."""

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app

client = TestClient(app)


def test_healthz_is_always_200():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.text == "ok"


@pytest.mark.parametrize(
    "configured, reachable, expected_status",
    [
        (False, False, 200),  # no DATABASE_URL yet: ready, so the first deploy works
        (True, True, 200),    # database answers
        (True, False, 503),   # database configured but unreachable
    ],
)
def test_readyz(monkeypatch, configured, reachable, expected_status):
    monkeypatch.setattr(db, "is_configured", lambda: configured)
    monkeypatch.setattr(db, "ping", lambda: reachable)
    assert client.get("/readyz").status_code == expected_status


def test_home_page_renders(monkeypatch):
    monkeypatch.setattr(db, "is_configured", lambda: False)
    response = client.get("/")
    assert response.status_code == 200
    assert "No database is configured yet" in response.text
