"""Database access.

The app is stateless: it keeps no connection between requests. Every call
opens a short-lived connection through DATABASE_URL, so the host name is
resolved again each time and a restarted database is picked up automatically.
"""

import psycopg

from app import config


def is_configured() -> bool:
    """True once the platform has injected DATABASE_URL."""
    return bool(config.DATABASE_URL)


def connect() -> psycopg.Connection:
    """Open a new connection. Use it as a context manager: `with connect() as conn:`.

    Leaving the `with` block commits (or rolls back on error) and closes it.
    """
    return psycopg.connect(config.DATABASE_URL, connect_timeout=3)


def ping() -> bool:
    """Return True when the database answers a trivial query."""
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
