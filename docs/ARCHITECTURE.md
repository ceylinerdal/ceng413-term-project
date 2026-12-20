# Architecture

One stateless web service plus one Postgres database.

```
Browser ──HTTP──> FastAPI app (uvicorn, port 8080) ──psycopg 3──> Postgres
                  server-side Jinja2 pages, plain CSS,
                  a little vanilla JS for polling
```

## Where things live

| Path | Role |
|---|---|
| `app/__main__.py` | Starts uvicorn; SIGTERM graceful shutdown |
| `app/config.py` | Reads every setting from environment variables |
| `app/main.py` | FastAPI app, startup, `/healthz`, `/readyz`, error pages |
| `app/db.py` | Schema (`SCHEMA`), short-lived connections, `ensure_schema()`, `ping()` |
| `app/web.py` | Shared helpers: `render`, `redirect`, form validation, `get_or_404` |
| `app/ordering.py` | Pure step-reordering helper |
| `app/routers/projects.py` | Projects and epics |
| `app/routers/requirements.py` | Requirements and acceptance criteria |
| `app/routers/tests.py` | Test cases, requirement links, steps |
| `app/templates/`, `app/static/` | Jinja2 pages, CSS |
| `tests/` | pytest |
| `Dockerfile` | Multi-stage image, non-root |

## Data model

```
projects 1──* epics 1──* requirements 1──* acceptance_criteria
projects 1──* test_cases 1──* test_steps
test_cases *──* requirements   (join table test_case_requirements)
```

- Tables are created at startup by `db.ensure_schema()` with
  `CREATE TABLE IF NOT EXISTS`, under a Postgres advisory lock so two replicas
  starting together do not race. It is safe to run on every start.
- Projects and epics are archived (`archived_at`), never deleted.
- No table stores a status. Status is derived from results (Phase 3).
- Each request opens one connection and runs as one transaction.

## Runtime contract (VibeHub)

| Topic | Value |
|---|---|
| Port | `PORT`, default 8080 = Dockerfile `EXPOSE` = service port |
| Liveness | `GET /healthz` — always 200, checks nothing external |
| Readiness | `GET /readyz` — 200 when Postgres answers and the schema exists; 200 while `DATABASE_URL` is unset; 503 otherwise |
| Shutdown | SIGTERM → stop accepting, finish in-flight requests, exit within `SHUTDOWN_GRACE_SECONDS` (20) |
| State | None in the process or on disk; everything is in Postgres |
| Database | VibeHub Postgres component; `DATABASE_URL` is injected when it is linked |
| User | UID 65532 (non-root) |
| Resources | Set in the VibeHub service settings, not in this repo. Running values (release 20261220.2): CPU 10m request / 300m limit, memory 175Mi request / 350Mi limit. The platform's advisory starting point for a backend is CPU 50m / 500m, memory 64Mi / 512Mi |

## Environment variables

| Name | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | Listen port |
| `DATABASE_URL` | empty | Postgres connection string (injected by the platform; never committed) |
| `SHUTDOWN_GRACE_SECONDS` | `20` | Graceful shutdown window |
