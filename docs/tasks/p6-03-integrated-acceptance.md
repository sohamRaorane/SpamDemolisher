# P6-03: Integrated Phase 6 acceptance

- ID: P6-03
- Approved spec: [Phase 6 temporary API and database test environments](../specs/p6-api-database-environments.md)
- Assigned tier: Lead, GPT-6 Luna
- Status: local integration and full verification complete; independent review pending

## Goal

Verify both adapters end to end, run their good and labeled-bug fixtures, confirm isolation and incomplete-result handling, and record final evidence.

## Files allowed to change

- `docs/handoff.md`
- `.agent/PROGRESS.md`
- `docs/tasks/p6-01-api-adapter.md`
- `docs/tasks/p6-02-sqlite-adapter.md`
- `docs/tasks/p6-03-integrated-acceptance.md`
- Focused integration regressions if needed

## Files to read

- Approved Phase 6 spec and task files
- `docs/architecture.md`
- `docs/workflow.md`

## Constraints

- Do not modify existing milestone `passes` fields.
- Report exact command, exit, skips, known-good and known-bug outcomes.
- Run a fresh independent review after integration.

## Acceptance criteria

- [ ] Both adapters pass known-good fixtures and catch labeled bugs.
- [ ] Two SQLite runs are isolated, including cleanup after failure/timeout.
- [ ] Unsupported/setup/test/timeout cases do not report PASS.
- [ ] Full verification and independent review pass, and handoff records actual results.

## Test commands

- `python -m pytest -q`
- `python -m ruff check src tests`
- `python -m ruff format --check src tests`
- `python -m mypy src`
- `python -m compileall -q src`
- `git diff --check`

## Dependencies

- P6-01 and P6-02.
