# Requirements, Sprint and Test Tracker

CENG413 term project. A small web app where a manager, a business analyst and
a QA analyst share one picture of a project:
**epic → requirement → test case → step → result**. When QA records a result,
the requirement and the sprint show the new status right away.

Product rules and the FR-01..FR-24 list are in [PRODUCT.md](PRODUCT.md).
The technical overview is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## What it does

- **Manager:** creates a project and its epics (with a priority), opens
  sprints, puts requirements in them, moves a sprint planned → active → closed.
- **Business analyst:** writes requirements under an epic, with acceptance
  criteria; filters them by epic, status or text.
- **QA analyst:** writes test cases linked to one or more requirements, with
  ordered steps; copies a test case; runs it and marks each step Pass or Fail
  with an optional evidence note.
- **Everyone:** sees the status of every test and requirement, the execution
  history, and a live sprint board that updates by itself every 3 seconds.
  The **Traceability** tab shows the whole chain of a project on one page,
  down to the result of each step, and lists requirements without a test.

Status is never typed in or stored. It is worked out from the step results by
[app/status.py](app/status.py):

| Level | Rule |
|---|---|
| Test case (its newest run) | any step failed → **failed**; all steps passed → **passed**; otherwise → **not run** |
| Requirement | any test failed → **failed**; all tests passed → **verified**; otherwise → **waiting for tests** (or **no tests** when none is linked) |

There is no login: this is a course demo, and roles are not enforced.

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

To use it with data, start a throwaway local Postgres (no password, reachable
only from this machine) and point the app at it:

```
docker run -d --name tracker-pg -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55432:5432 postgres:16.6
set DATABASE_URL=postgresql://postgres@127.0.0.1:55432/postgres     # Windows cmd
python -m app
```

The tables are created automatically at startup. On an empty database the home
page shows a **Load demo data** button that creates a sample project with one
verified, one failed, one waiting and one untested requirement.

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

This runs the unit tests and skips the page tests that need a database. To run
everything, point `TEST_DATABASE_URL` at a throwaway Postgres (for example the
container above). **Every table in that database is dropped before each test.**

```
set TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/postgres
pytest
```

## Quality and security checks

```
pip install -r requirements-dev.txt
ruff check .                      # lint (settings in ruff.toml)
pytest --cov=app                  # tests with coverage
bandit -r app                     # code scan
pip-audit -r requirements.txt     # known vulnerabilities in dependencies
```

`.github/workflows/ci.yml` runs the same checks on every pull request and every
push to `main`:

| Job | What it does |
|---|---|
| Lint and tests | ruff; all tests against a throwaway Postgres 16.6; fails under 90% coverage |
| Security checks | bandit (code), pip-audit (dependencies), gitleaks (secrets in the whole git history) |
| Container image | builds the image; checks it runs as user 65532, answers `/healthz` and `/readyz`, sends the security headers and exits cleanly on SIGTERM; trivy image scan |

The VibeHub build runs its own scans again (secrets, SAST, SCA, image, SBOM) and
blocks the release on findings. CI catches the same problems before the merge.

## Security headers

`app/security.py` adds these to every response: a Content-Security-Policy that
allows only this site's own files (no inline scripts or styles, no other sites,
no framing), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and
`Permissions-Policy`. `tests/test_security.py` fails if a template gains inline
code the policy would block.

## Dependencies

`requirements.in` lists the direct dependencies. `requirements.txt` pins them
and every transitive dependency to exact versions; the Dockerfile installs only
from it. After changing `requirements.in`, re-resolve and update
`requirements.txt` in the same commit.

## Architecture

One stateless FastAPI service (server-side Jinja2 pages, plain CSS, one small
vanilla JS file for polling, no CDN) and one Postgres database.

```
Browser ──HTTP──> FastAPI app (uvicorn, port 8080) ──psycopg 3──> Postgres
```

- `app/status.py` holds the status rules as pure functions; `app/derive.py`
  reads the results from Postgres and calls them.
- `app/routers/` has one file per area: projects, requirements, tests, sprints,
  runs.
- The app keeps nothing in memory or on disk between requests, so it can be
  restarted or run as several copies.
- `/healthz` is always 200; `/readyz` is 200 only when the database answers.
- The container runs as a non-root user and shuts down cleanly on SIGTERM.

Details, the data model and the reasons behind the choices are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
