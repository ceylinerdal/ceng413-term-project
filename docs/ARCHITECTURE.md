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
| `app/routers/sprints.py` | Sprints: create, add / remove requirements, states |
| `app/routers/runs.py` | Test runs, step results, execution history |
| `app/routers/traceability.py` | Traceability page: the whole chain on one screen |
| `app/security.py` | Security headers on every response |
| `app/status.py` | **Core status rules.** Pure functions, no database |
| `app/derive.py` | Reads results from Postgres and calls `status.py` |
| `app/demo.py` | Sample data for the "Load demo data" button |
| `app/static/board.js` | Polls the live board every 3 seconds |
| `app/templates/`, `app/static/` | Jinja2 pages, CSS |
| `tests/` | pytest |
| `Dockerfile` | Multi-stage image, non-root |
| `.github/workflows/ci.yml` | CI: lint, tests, scans, image checks |

## Data model

```
projects 1──* epics 1──* requirements 1──* acceptance_criteria
projects 1──* test_cases 1──* test_steps
test_cases *──* requirements   (join table test_case_requirements)
projects 1──* sprints *──* requirements   (join table sprint_requirements)
test_cases 1──* test_runs 1──* step_results *──1 test_steps
test_runs *──0..1 sprints
```

- Tables are created at startup by `db.ensure_schema()` with
  `CREATE TABLE IF NOT EXISTS`, under a Postgres advisory lock so two replicas
  starting together do not race. It is safe to run on every start.
- Projects and epics are archived (`archived_at`), never deleted.
- Each request opens one connection and runs as one transaction.
- No table stores a test or requirement status. The only thing QA writes is
  `step_results.result` (`passed` / `failed`); a step with no row is "not run".
  `sprints.state` (planned / active / closed) is a planning state set by the
  manager, not a derived status.

## How status is derived

```
step_results ──► test status ──► requirement status ──► sprint summary
   (rows)        status.test_status   status.requirement_status   status.summarize
```

1. `derive.run_statuses` loads, for a run, one value per current step of the
   test case: `passed`, `failed` or `None` (no result yet).
2. `status.test_status`: any failed → `failed`; all passed → `passed`;
   otherwise `not_run`. A test case's status is the status of its **newest**
   run; older runs are the execution history.
3. `status.requirement_status`: any test failed → `failed`; all passed →
   `verified`; otherwise `waiting`. With no linked test the UI shows
   "no tests".

Because it is computed on every page view, a new result is visible on the
requirement and sprint pages immediately, and there is nothing to keep in sync.
Trade-off: adding a step to a test case after a passed run makes it `not_run`
again until that step gets a result.

## Live sprint board

`GET /sprints/{id}/board` renders the page. `static/board.js` then fetches
`GET /sprints/{id}/board/live` every 3 seconds. That endpoint returns only the
inner part of the board, rendered by the same template (`_board.html`), and the
script swaps it in when it differs from the last answer. Polling pauses while
the browser tab is hidden.

Why polling and not WebSockets: every poll is an ordinary stateless request, so
the server holds no open connections or in-memory subscriber list, any replica
can answer, and a restart loses nothing. Cost: up to 3 seconds of delay and one
small request per open board every 3 seconds.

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

## Security headers and static files

- `app/security.py` is a middleware: it runs around every request and adds
  the security headers. The Content-Security-Policy allows only files from
  this site, so the templates contain no inline script, no `style="..."` and no
  `on...=` attribute. The progress bar on the board is an SVG drawn with
  attributes for that reason. A test checks every template.
- The platform's edge cache keeps `/static/*` for 4 hours. `static_version()`
  in `app/web.py` hashes the files in `app/static` at startup, and the
  templates add it to the address (`style.css?v=...`). A changed file gets a
  new address, so the old copy cannot be served.

## Continuous integration

`.github/workflows/ci.yml` has three jobs: lint and tests (with a Postgres
service, coverage at least 90%), security checks (bandit, pip-audit,
gitleaks) and the container image (build, non-root user, health endpoints,
clean SIGTERM exit, trivy). It checks before the merge what the VibeHub build
gate checks before the release.

## Environment variables

| Name | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | Listen port |
| `DATABASE_URL` | empty | Postgres connection string (injected by the platform; never committed) |
| `SHUTDOWN_GRACE_SECONDS` | `20` | Graceful shutdown window |
