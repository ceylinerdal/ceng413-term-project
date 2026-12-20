# Requirements, Sprint and Test Tracker

CENG413 term project. A small web app where a manager, a business analyst and
a QA analyst share one picture of a project:
**epic → requirement → test case → step → result**. When QA records a result,
the requirement and the sprint show the new status right away.

Product rules and the FR-01..FR-24 list are in [PRODUCT.md](PRODUCT.md).
The technical overview is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> Status: Phase 1 (skeleton, health endpoints, container image). Features
> arrive in phases 2–4.

## Run locally

Requires Python 3.13.

```
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m app
```

Then open http://localhost:8080. Without `DATABASE_URL` the app starts and
`/readyz` answers 200, but no data pages are available.

## Environment variables

| Name | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | Port the server listens on |
| `DATABASE_URL` | empty | Postgres connection string. On VibeHub it is injected when the Postgres component is linked. Never commit it |
| `SHUTDOWN_GRACE_SECONDS` | `20` | Time allowed for in-flight requests after SIGTERM |

## Run the tests

```
pytest
```

## Dependencies

`requirements.in` lists the direct dependencies. `requirements.txt` pins them
and every transitive dependency to exact versions; the Dockerfile installs only
from it. After changing `requirements.in`, re-resolve and update
`requirements.txt` in the same commit.

## Architecture

One stateless FastAPI service (server-side Jinja2 pages, plain CSS, a little
vanilla JS) and one Postgres database. See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
