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
- Live status: pages poll a small JSON endpoint every few seconds. The app keeps
  no state in memory.

## Out of scope

Login and roles, file attachments, AI features.

## Functional requirements

Status: `done` = implemented and mapped to code, `planned` = not built yet.

| # | Requirement | Phase | Status | Code |
|---|---|---|---|---|
| FR-01 | Create a project | 2 | planned | |
| FR-02 | Edit and archive a project | 2 | planned | |
| FR-03 | Create and edit epics with a priority | 2 | planned | |
| FR-04 | Archive an epic; epics listed by priority | 2 | planned | |
| FR-05 | Create a requirement under an epic | 2 | planned | |
| FR-06 | Edit a requirement; add and remove acceptance criteria | 2 | planned | |
| FR-07 | Filter requirements (epic, status, text) | 4 | planned | |
| FR-08 | See the test cases linked to a requirement | 2 | planned | |
| FR-09 | Create a test case linked to one or more requirements | 2 | planned | |
| FR-10 | Edit a test case and its requirement links | 2 | planned | |
| FR-11 | Add, edit and delete ordered steps | 2 | planned | |
| FR-12 | Reorder steps | 2 | planned | |
| FR-13 | Copy a test case with its steps | 4 | planned | |
| FR-14 | Create a sprint | 3 | planned | |
| FR-15 | Add requirements to a sprint | 3 | planned | |
| FR-16 | Remove requirements from a sprint | 3 | planned | |
| FR-17 | Sprint states: planned → active → closed | 3 | planned | |
| FR-18 | Start a test run | 3 | planned | |
| FR-19 | Set a step result with an optional evidence note | 3 | planned | |
| FR-20 | Derived test status | 3 | planned | |
| FR-21 | Derived requirement status | 3 | planned | |
| FR-22 | Sprint board grouped by status, with progress | 4 | planned | |
| FR-23 | Live status by polling | 4 | planned | |
| FR-24 | Execution history | 3 | planned | |
