"""Database access and schema.

The app is stateless: it keeps no connection between requests. Every request
opens a short-lived connection through DATABASE_URL, so the host name is
resolved again each time and a restarted database is picked up automatically.
"""

import threading

import psycopg
from psycopg.rows import dict_row

from app import config


class DatabaseNotConfigured(RuntimeError):
    """Raised when a page needs the database but DATABASE_URL is not set."""


# Every statement is idempotent (IF NOT EXISTS), so running this at each
# startup is safe. Nothing here stores a status: status is always derived.
SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    archived_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS epics (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id  BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    priority    SMALLINT NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),
    archived_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS epics_project_idx ON epics(project_id);

CREATE TABLE IF NOT EXISTS requirements (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    epic_id     BIGINT NOT NULL REFERENCES epics(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS requirements_epic_idx ON requirements(epic_id);

CREATE TABLE IF NOT EXISTS acceptance_criteria (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    requirement_id BIGINT NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    position       INTEGER NOT NULL,
    text           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS acceptance_criteria_requirement_idx
    ON acceptance_criteria(requirement_id);

CREATE TABLE IF NOT EXISTS test_cases (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id    BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    preconditions TEXT NOT NULL DEFAULT '',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS test_cases_project_idx ON test_cases(project_id);

-- Join table: one test case can cover several requirements, and one
-- requirement can be covered by several test cases.
CREATE TABLE IF NOT EXISTS test_case_requirements (
    test_case_id   BIGINT NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    requirement_id BIGINT NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    PRIMARY KEY (test_case_id, requirement_id)
);
CREATE INDEX IF NOT EXISTS test_case_requirements_requirement_idx
    ON test_case_requirements(requirement_id);

CREATE TABLE IF NOT EXISTS test_steps (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_case_id BIGINT NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    action       TEXT NOT NULL,
    expected     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS test_steps_test_case_idx ON test_steps(test_case_id);

-- A sprint has its own lifecycle state (planned -> active -> closed). That is
-- a planning fact set by the manager, not a derived test status.
CREATE TABLE IF NOT EXISTS sprints (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    goal       TEXT NOT NULL DEFAULT '',
    start_date DATE,
    end_date   DATE,
    state      TEXT NOT NULL DEFAULT 'planned'
               CHECK (state IN ('planned', 'active', 'closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sprints_project_idx ON sprints(project_id);

CREATE TABLE IF NOT EXISTS sprint_requirements (
    sprint_id      BIGINT NOT NULL REFERENCES sprints(id) ON DELETE CASCADE,
    requirement_id BIGINT NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    PRIMARY KEY (sprint_id, requirement_id)
);

-- One execution of a test case. The newest run of a test case decides its
-- status; older runs are the execution history.
CREATE TABLE IF NOT EXISTS test_runs (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_case_id BIGINT NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
    sprint_id    BIGINT REFERENCES sprints(id) ON DELETE SET NULL,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS test_runs_test_case_idx ON test_runs(test_case_id, id DESC);

-- The only thing QA enters: passed or failed per step, with an optional note.
-- A step without a row here has not been run.
CREATE TABLE IF NOT EXISTS step_results (
    run_id      BIGINT NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
    step_id     BIGINT NOT NULL REFERENCES test_steps(id) ON DELETE CASCADE,
    result      TEXT NOT NULL CHECK (result IN ('passed', 'failed')),
    note        TEXT NOT NULL DEFAULT '',
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, step_id)
);
"""

# Any fixed number: it names the Postgres advisory lock used while creating
# the schema, so two app replicas starting together do not race each other.
SCHEMA_LOCK_ID = 413_2026

# Process-local memo ("the schema was already checked by this process").
# It is not application data: losing it on restart only means one more check.
_schema_ready = False
_schema_lock = threading.Lock()


def is_configured() -> bool:
    """True once the platform has injected DATABASE_URL."""
    return bool(config.DATABASE_URL)


def connect() -> psycopg.Connection:
    """Open a new connection. Use it as `with connect() as conn:`.

    Leaving the `with` block commits (or rolls back on an error) and closes the
    connection, so each request is one transaction. Rows come back as dicts.
    """
    if not is_configured():
        raise DatabaseNotConfigured("DATABASE_URL is not set")
    return psycopg.connect(config.DATABASE_URL, connect_timeout=3, row_factory=dict_row)


def ensure_schema() -> None:
    """Create the tables if they are missing. Safe to call many times."""
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        with connect() as conn:
            # Held until this transaction ends; other replicas wait here.
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK_ID,))
            conn.execute(SCHEMA)
        _schema_ready = True


def ping() -> bool:
    """Return True when the database answers and the schema is in place."""
    try:
        ensure_schema()
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
