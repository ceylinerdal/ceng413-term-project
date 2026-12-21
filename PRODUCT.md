# Product — Requirements, Sprint and Test Tracker

A tracker where three roles share one picture of a project.

| Role | What they do |
|---|---|
| Manager / PM | Creates the project, enters epics, opens sprints and puts requirements in them |
| Business analyst | Writes functional requirements under each epic, with acceptance criteria |
| QA analyst | Writes test cases linked to requirements, runs them and records step results |

Traceability chain: **epic → requirement → test case → step → result**.

## Business rules

- A test case can be linked to **several** requirements (`test_case_requirements`).
- A step result is `passed` or `failed`. A step with no result is `not run`.
- Status is **always derived** from step results, never stored or set by hand
  (`app/status.py`). The latest run of a test case decides its status:
  - any failed step → test `failed`
  - all steps passed → test `passed`
  - otherwise (no run, or steps missing a result) → test `not_run`
- Requirement status, from its linked test cases:
  - any test failed → `failed`
  - all tests passed → `verified`
  - otherwise (some test not run, or no linked tests) → `waiting`
    (a requirement with no linked tests is shown as "no tests")
- Live status: the sprint board asks the server for a fresh copy of itself
  every 3 seconds (simple polling). The app keeps no state in memory.
- Sprint states go planned → active → closed only. Tests can be run inside an
  active sprint (or with no sprint). A closed sprint cannot be changed.
- "Load demo data" appears on the home page only while the database has no
  project at all.

## Out of scope

Login and roles, file attachments, AI features.

## Functional requirements

Status: `done` = implemented and mapped to code, `planned` = not built yet.

| # | Requirement | Phase | Status | Code (under `app/`) |
|---|---|---|---|---|
| FR-01 | Create a project | 2 | done | `routers/projects.py` `create_project`, `home` |
| FR-02 | Edit and archive a project | 2 | done | `routers/projects.py` `edit_project`, `archive_project`, `unarchive_project` |
| FR-03 | Create and edit epics with a priority | 2 | done | `routers/projects.py` `create_epic`, `edit_epic`; `web.py` `priority` |
| FR-04 | Archive an epic; epics listed by priority | 2 | done | `routers/projects.py` `archive_epic`, `project_page` (ORDER BY priority) |
| FR-05 | Create a requirement under an epic | 2 | done | `routers/requirements.py` `create_requirement` |
| FR-06 | Edit a requirement; add and remove acceptance criteria | 2 | done | `routers/requirements.py` `edit_requirement`, `add_criterion`, `delete_criterion` |
| FR-07 | Filter requirements (epic, status, text) | 4 | done | `routers/requirements.py` `requirement_list`, `like_pattern`; `status.py` `requirement_key` |
| FR-08 | See the test cases linked to a requirement | 2 | done | `routers/requirements.py` `requirement_page` |
| FR-09 | Create a test case linked to one or more requirements | 2 | done | `routers/tests.py` `create_test`, `set_links` |
| FR-10 | Edit a test case and its requirement links | 2 | done | `routers/tests.py` `edit_test`, `set_links` |
| FR-11 | Add, edit and delete ordered steps | 2 | done | `routers/tests.py` `add_step`, `edit_step`, `delete_step` |
| FR-12 | Reorder steps | 2 | done | `routers/tests.py` `move_step`; `ordering.py` `move` |
| FR-13 | Copy a test case with its steps | 4 | done | `routers/tests.py` `copy_test` |
| FR-14 | Create a sprint | 3 | done | `routers/sprints.py` `create_sprint` |
| FR-15 | Add requirements to a sprint | 3 | done | `routers/sprints.py` `add_requirements` |
| FR-16 | Remove requirements from a sprint | 3 | done | `routers/sprints.py` `remove_requirement` |
| FR-17 | Sprint states: planned → active → closed | 3 | done | `routers/sprints.py` `advance_sprint`; `status.py` `next_sprint_state` |
| FR-18 | Start a test run | 3 | done | `routers/runs.py` `start_run` |
| FR-19 | Set a step result with an optional evidence note | 3 | done | `routers/runs.py` `record_result`, `run_page` |
| FR-20 | Derived test status | 3 | done | `status.py` `test_status`; `derive.py` `run_statuses`, `test_statuses` |
| FR-21 | Derived requirement status | 3 | done | `status.py` `requirement_status`, `requirement_label`; `derive.py` `requirement_statuses` |
| FR-22 | Sprint board grouped by status, with progress | 4 | done | `routers/sprints.py` `sprint_board`, `sprint_view`; `templates/_board.html` |
| FR-23 | Live status by polling | 4 | done | `routers/sprints.py` `sprint_board_live`; `static/board.js` |
| FR-24 | Execution history | 3 | done | `routers/runs.py` `project_history`, `list_runs`; `routers/tests.py` `test_page` |

Beyond the 24 requirements: a **Traceability** page per project
(`routers/traceability.py` `traceability_page`; `derive.py` `latest_run_steps`)
shows epic → requirement → test case → step → result on one screen and lists
the requirements that no test case covers.
