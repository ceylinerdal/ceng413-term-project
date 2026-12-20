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

### Phase 1 — first build failed the image scan

- **Tool:** Claude Code with the VibeHub MCP connector (build, build logs).
- **Task:** First platform build (`20261220.1`), review the scan logs, fix.
- **What happened:** Source scans passed (secrets, SAST, dependencies). The
  image scan blocked the build with 7 `FINDING` lines, 5 of them HIGH:
  `msgpack 1.1.2`, `urllib3 2.7.0`, `setuptools 70.3.0`. None of these are in
  `requirements.txt`. They are libraries bundled inside pip 26.2.2, which
  comes with the `python:3.13.18-slim-trixie` base image (checked by reading
  `pip/_vendor/vendor.txt` in the pip 26.2.2 wheel).
- **What we changed:** The runtime stage of the `Dockerfile` now deletes pip,
  its launchers and the standard library's `ensurepip` directory (which holds
  a bundled pip wheel), then runs a `find` guard that fails the build if any
  copy of pip, setuptools or wheel is left. The app does not need pip at
  runtime. Upgrading pip would not have been enough: pip 26.3.1 still bundles
  `setuptools 70.3.0`. Also marked `.vibehub/**` as vendored in
  `.gitattributes`.
- **Mistake the AI made:** It kept pip in the runtime image, as the platform
  sample does, and did not check what pip itself bundles. Because Docker was
  not running locally, the image was never built or inspected before the first
  platform build, so the problem only showed up in the platform scan.
