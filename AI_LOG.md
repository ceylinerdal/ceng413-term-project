# AI log

One short entry per phase: tool, task, what changed, one mistake the AI made.

## Phase 1 — skeleton, health endpoints, Dockerfile

- **Tool:** Claude Code (desktop app) with the VibeHub MCP connector.
- **Task:** Plan the app, then build the skeleton: FastAPI app, `/healthz`,
  `/readyz`, Dockerfile, pinned dependencies, first docs.
- **What we changed:** Added `app/` (config, db ping, main, entry point,
  base template, CSS), `tests/test_health.py`, `Dockerfile`, `.dockerignore`,
  `.gitignore`, `requirements.in` / `requirements.txt`, `PRODUCT.md`,
  `docs/ARCHITECTURE.md`, `README.md`.
- **Mistake the AI made:** It resolved the pinned dependency list on Windows
  for a Linux image. The first attempt failed because it asked for the wrong
  wheel platform tag for `psycopg-binary`, and the second attempt put the
  Windows-only package `tzdata` into the Linux lock file. It was caught by
  comparing with the platform's sample `requirements.txt` and fixed with a
  `sys_platform == "win32"` marker.
