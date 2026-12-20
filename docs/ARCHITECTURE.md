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
| `app/main.py` | FastAPI app, `/healthz`, `/readyz`, pages |
| `app/db.py` | Short-lived Postgres connections, `ping()` |
| `app/templates/`, `app/static/` | Jinja2 pages, CSS |
| `tests/` | pytest |
| `Dockerfile` | Multi-stage image, non-root |

## Runtime contract (VibeHub)

| Topic | Value |
|---|---|
| Port | `PORT`, default 8080 = Dockerfile `EXPOSE` = service port |
| Liveness | `GET /healthz` — always 200, checks nothing external |
| Readiness | `GET /readyz` — 200 when Postgres answers; 200 while `DATABASE_URL` is unset; 503 otherwise |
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
