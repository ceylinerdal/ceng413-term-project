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

## Phase 2 — Postgres, projects, epics, requirements, test cases and steps

- **Tool:** Claude Code with the VibeHub MCP connector; local Postgres 16.6 in
  Docker for tests.
- **Task:** Schema created at startup, and the pages for FR-01..06 and
  FR-08..12.
- **What we changed:** `app/db.py` now holds the schema and `ensure_schema()`.
  Added `app/web.py` (shared helpers), `app/ordering.py` (step reordering),
  three routers under `app/routers/`, eight templates, more CSS, and tests
  (`tests/test_ordering.py`, `tests/test_pages_db.py`). Test cases link to
  several requirements through the join table `test_case_requirements`.
- **Mistake the AI made:** The first version of "create test case" only
  checked that the form sent at least one requirement id. If every id belonged
  to another project, the insert matched nothing and a test case with no
  requirement was saved. Fixed in `set_links` by checking the number of
  inserted rows and raising an error, which rolls the transaction back;
  `test_test_case_needs_a_requirement_of_the_same_project` covers it. It also
  forgot to update the Phase 1 home page test after changing the page title;
  pytest caught that.

## Phase 3 — sprints, test execution, derived status, history

- **Tool:** Claude Code with the VibeHub MCP connector; local Postgres 16.6 in
  Docker for tests.
- **Task:** FR-14..21 and FR-24: sprints with states, test runs, step results
  with an evidence note, derived test and requirement status, execution
  history.
- **What we changed:** Added `app/status.py` (pure status rules) with
  table-driven tests in `tests/test_status.py`, `app/derive.py` (reads rows and
  calls `status.py`), routers `sprints.py` and `runs.py`, four new tables
  (`sprints`, `sprint_requirements`, `test_runs`, `step_results`), new
  templates, and status labels on the existing pages.
- **Mistake the AI made:** It named the status functions `test_status` and
  `test_label`. pytest treats any function whose name starts with `test_` as a
  test when it is imported by name into a test file, so the test file must use
  `status.test_status(...)` and never `from app.status import test_status`.
  This is a trap for the next change, not a bug today. It also decided two
  rules on its own instead of asking first: tests can only be run inside an
  *active* sprint, and a closed sprint cannot be edited. Both are listed for
  the student to confirm.

## Phase 4 — filters, copy, live board, demo data

- **Tool:** Claude Code with the VibeHub MCP connector; local Postgres 16.6 in
  Docker for tests; the built-in browser to watch the board update.
- **Task:** FR-07 (requirement filters), FR-13 (copy a test case), FR-22 and
  FR-23 (live sprint board with polling), the "Load demo data" button, final
  README.
- **What we changed:** `requirement_list` got epic / status / text filters;
  `copy_test` copies a test case with its links and steps; `sprint_board` and
  `sprint_board_live` plus `static/board.js` make the live board; `app/demo.py`
  creates sample data in one transaction. All 24 FRs are now marked done in
  PRODUCT.md.
- **Mistake the AI made:** The plan and PRODUCT.md promised "a small JSON
  endpoint" for live status. While building it the AI switched to returning an
  HTML fragment rendered by the same template, because that avoids writing the
  board twice (once in Jinja, once in JavaScript). It did this without asking,
  and PRODUCT.md still said "JSON" until the docs pass caught it. Also, in the
  first draft of the board template it called a helper function that did not
  exist; it was replaced before the first test run.

## UI polish — visual pass and one bug it uncovered

- **Tool:** Claude Code; the built-in browser to look at every page, including
  the board at 1920x1080.
- **Task:** Make the UI clean and readable on a projector. Visual only: CSS and
  Jinja templates, no Python changes.
- **What we changed:** Rewrote `app/static/style.css` (top bar, tabs with the
  current page marked, card panels, tidy tables and forms, filled status
  badges with a text label and a mark, green Pass / red Fail). The board has
  coloured column headers, a progress bar, and larger text on wide screens.
  Small template edits in `base.html`, `_tabs.html`, `_board.html`,
  `board.html`, `run.html`. No external fonts, libraries or CDNs.
- **Mistake the AI made:** A real bug from Phase 3 was live for two releases.
  When adding "Run this test" and "Execution history" to `test.html`, the AI's
  edit script replaced the first `{% endblock %}` in the file, which closed the
  *title* block, so both sections were rendered inside `<title>` and never
  shown on the page. The tests still passed because they only checked that the
  text was somewhere in the HTML. It was found only by looking at the page in a
  browser. Fixed in the template, with two regression tests that check the
  sections are in the body and that no page title contains HTML.
- **Second mistake, found right after the deploy:** the platform's edge cache
  keeps `/static/style.css` for 4 hours, and it was still serving the Phase 1
  file. So on the live site the Phase 2, 3 and 4 pages had been shown with the
  tiny Phase 1 stylesheet. The AI had only checked that the file answered 200,
  never its content, and had looked at the pages only on the local server.
  Fixed by adding a version to the static file addresses (`?v=...` in
  `base.html` and `board.html`), which must be changed with every CSS or JS
  change.

## Teammate UI change — board summary and run page

- **Who / tool:** Dilara used OpenAI Codex (ChatGPT) to prepare the UI changes
  on `ui/dilara-sprint-board` (commit `06a2edd`). She ran the app locally
  with Docker Desktop, marked a test step as failed, and confirmed that the
  sprint board updated. Claude Code reviewed it and merged it.
- **Task:** Improve the sprint board summary and the test run page. Visual
  only: `style.css`, `_board.html`, `run.html`, `base.html`.
- **What we changed:** The board summary is now a large "% verified" figure
  with four metric boxes; the evidence note has a visible label; Pass / Fail
  sit side by side; the steps table scrolls sideways on narrow screens; darker
  top bar and rounder corners. After the merge, Claude Code made the metric
  labels larger for projector use and changed the static file version.
- **Review:** 77 tests passed on the branch; the board and run page were
  looked at in a browser at laptop, phone and 1920x1080 sizes.
- **Mistake the AI made:** In the review it reported the live update as
  working after only seeing the "Last checked" time advance. It did not fail a
  step and watch the card move on this branch; that is covered by an automated
  test, not by a visual check.

## Infrastructure pass — CI, security headers, lint

- **Who / tool:** Ceylin with Claude Code (Claude Fable 5.2).
- **Task:** After reading another team's project that the instructor liked
  (ideas only, no code copied): add a GitHub Actions pipeline, security
  headers, lint and scan tools, and an automatic static file version.
- **What we changed:** `.github/workflows/ci.yml` (lint, tests with a Postgres
  service and a 90% coverage floor, bandit, pip-audit, gitleaks, image build
  with non-root / health / SIGTERM checks, trivy); `app/security.py` and
  `tests/test_security.py`; `ruff.toml`; the board progress bar became an SVG
  so the policy can forbid inline styles; `static_version()` in `app/web.py`
  replaces the version text that had to be changed by hand.
- **What the human decided / checked:** Ceylin chose which ideas to take and
  set the time limit; approves every build and deploy.
- **Checks:** 100 tests pass (95% coverage); ruff, bandit and pip-audit are
  clean; the image was built and run locally; the board was opened in a
  browser with the policy active and showed no blocked content.
- **Mistake the AI made:** The first lint run reported 37 findings in code the
  AI itself had written earlier, among them an unused variable in a test and
  an exception raised without `from`. bandit also flagged the `0.0.0.0` bind;
  that one is needed in a container and is now marked with a reason instead
  of being silently ignored.

## Traceability page

- **Who / tool:** Ceylin with Claude Code (Claude Fable 5.2).
- **Task:** One page per project that shows epic → requirement → test case →
  step → result, and the requirements no test covers. The idea came from the
  other team's project; the code was written for this app's own data model.
- **What we changed:** `app/routers/traceability.py`,
  `templates/traceability.html`, `latest_run_steps` in `app/derive.py`, a new
  tab, a few CSS rules, three tests. Read-only: no new table, no status rule
  changed.
- **What the human decided / checked:** Ceylin chose this page over the
  dashboard, language switch and dark theme because of the time left.
- **Checks:** 103 tests pass (95% coverage); the page was opened in a browser
  with the demo data.
- **Mistake the AI made:** Earlier the same day it told Ceylin that the
  platform had no limit on releases. The next deploy answered that the allowed
  number of releases without a published Market listing was used up. The AI
  had read the platform guide but drew the wrong conclusion from an earlier
  warning that had disappeared.
