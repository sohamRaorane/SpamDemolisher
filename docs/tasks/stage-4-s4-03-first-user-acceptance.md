# Stage 4 S4-03: First-user acceptance and handoff

- ID: S4-03
- Approved spec: [Stage 4: Easy install](../specs/stage-4-easy-install.md)
- Assigned tier: GPT-6 Luna low
- Status: Pending

## Goal

Verify the workflow and guide from a clean synthetic repository, including success, defect, fork, and incomplete outcomes.

## Files allowed to change

- `tests/test_stage4_install.py`
- `docs/handoff.md`
- `.agent/PROGRESS.md`
- `docs/tasks/stage-4-s4-*.md`

## Constraints

- Do not use real secrets or customer repositories.
- Do not weaken existing tests or claim Action-host behavior from static checks alone.
- Preserve Stage 1's revise result and existing milestone flags.

## Current acceptance limitation

Two local synthetic CLI runs failed during Git revision resolution. The second cause is not established. Per the repository's two-attempt rule, do not retry this path in the same task; the clean-repository success/defect evidence remains pending. The workflow-only tests and static checks do not replace that acceptance evidence.

## Acceptance criteria

- [ ] Workflow acceptance tests pass, including the fork job gate.
- [ ] A clean synthetic setup follows only the user guide and obtains the expected report.
- [ ] Known defect is FAIL; missing prerequisites are INCOMPLETE; fork is NOT CHECKED.
- [ ] Full tests, lint, format, mypy, compileall, diff check, and independent review pass.
- [ ] Handoff records exact results and merge state.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider`
- `python -m ruff check src tests evals`
- `python -m ruff format --check src tests evals`
- `python -m mypy src`
- `python -m compileall -q src evals`
- `git diff --check`

## Dependencies

- S4-01 and S4-02.
