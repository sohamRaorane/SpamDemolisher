# Stage 3 S3-04: Full verification, review, and handoff

- ID: S3-04
- Approved spec: [Stage 3: Real Python functions](../specs/stage-3-real-python-functions.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Verify Stage 3 against its acceptance criteria, obtain the requested independent review if quota permits, and record exact results.

## Files allowed to change

- `docs/specs/stage-3-real-python-functions.md`
- `docs/tasks/stage-3-s3-*.md`
- `docs/handoff.md`
- `.agent/PROGRESS.md`
- Existing Stage 3 implementation and tests only for accepted verification/review fixes

## Files to read

- Approved Stage 3 spec and S3-01 through S3-03
- Current handoff and Stage 3 diff
- `AGENTS.md` commands

## Constraints

- Keep Stage 1's `revise` recommendation unchanged.
- Do not change existing milestone `passes` fields.
- Record any unavailable review model honestly; never imply a review passed if it did not complete.
- Do not push or merge unless the user's current authorization covers that exact action.

## Acceptance criteria

- [x] Full suite, Ruff lint/format, mypy, compileall, and diff check are recorded with exact results.
- [x] Independent GPT-6.2-Sol medium re-review reports no unresolved P1/P2 findings; fixture-specific scope limitations are documented by the reviewer.
- [x] Task statuses and handoff reflect actual evidence and branch state.

Verification recorded in [the handoff](../handoff.md). Final full suite passed (882 passed, 2 skipped); the Stage 3 evaluator completed with all three clean callables supported, 2/2 defects detected, zero false alarms, and the expected partial-target incomplete result. The deterministic repeat check reported identical output. Ruff, mypy, compileall, and diff check passed. The follow-up fixes are on PR #13 and are ready to merge after pushing the verified head.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider --tb=short`
- `ruff check src tests`
- `ruff format --check src tests`
- `python -m mypy src`
- `python -m compileall -q src`
- `git diff --check`

## Dependencies

- S3-01, S3-02, and S3-03.
