# Stage 2 S2-04: Verification, documentation, and handoff

- ID: S2-04
- Approved spec: [Stage 2: Any pull request](../specs/stage-2-any-pull-request.md)
- Assigned tier: GPT-6 Luna low
- Status: In progress

## Goal

Complete acceptance coverage, document the scope/check behavior, run the required verification, obtain an independent GPT-6.2-Sol medium review, fix findings, and record the actual handoff evidence.

## Files allowed to change

- `README.md`
- `docs/handoff.md`
- `tests/test_change_inventory.py`
- `tests/test_scope_command.py`
- `tests/test_check_scope_integration.py`
- `tests/test_pr_coverage.py`
- `src/specoracle/cli.py`, `src/specoracle/report.py`, `src/specoracle/extract/changes.py`, and `src/specoracle/coverage.py` only for accepted fixes discovered during integration/review

## Files to read

- Approved Stage 2 spec and S2-01 through S2-03 task files
- Existing README demo and handoff
- Full implementation diff and verification output

## Constraints

- Depend on S2-01 through S2-03.
- Keep Stage 1's `revise` status unchanged; do not change existing milestone `passes` fields.
- Report exact commands, exit statuses, and any failures. Never state unrun checks passed.
- No new dependencies, auth/CI changes, external publication, or secret reads.

## Acceptance criteria

- [ ] README documents scope inventory, conservative PR status, protected reports, and supported/unsupported categories.
- [ ] Required mixed, Git config, linked-worktree, no-Docker/model, and renderer injection regressions are present and pass.
- [ ] Full suite, Ruff lint, Ruff format check, mypy, compileall, and diff check are recorded with exact status.
- [ ] Fresh independent GPT-6.2-Sol medium review has no unresolved serious findings; all fixes are rechecked.
- [ ] Handoff records branch, commits, tests, review, merge state, and Stage 1 caveat.

## Test commands

- `python -m pytest -q`
- `ruff check src tests`
- `ruff format --check src tests`
- `python -m mypy src`
- `python -m compileall -q src`
- `git diff --check`

## Dependencies

- S2-01, S2-02, and S2-03.
