# Stage 3 S3-02: Per-callable evidence and aggregation

- ID: S3-02
- Approved spec: [Stage 3: Real Python functions](../specs/stage-3-real-python-functions.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Preserve property, mutation, boundary, and failure evidence per callable and aggregate only after all required target outcomes are known.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `src/specoracle/coverage.py`
- `tests/test_cli_local.py`
- `tests/test_cli_report.py`
- `tests/test_check_scope_integration.py`

## Files to read

- Approved Stage 3 spec
- Stage 2 PR inventory and coverage report behavior
- Existing multi-target execution and report tests

## Constraints

- A sibling target never inherits another target's status.
- Confirmed failures remain visible, while any incomplete required target keeps the overall result INCOMPLETE.
- Do not weaken sandboxing, coverage, or report-path protections.
- Do not change schemas or existing milestone `passes` fields.

## Acceptance criteria

- [x] Three or more changed public callables across multiple files have distinct evidence and plans.
- [x] Tests cover passing, confirmed failing, incomplete, unmatched, and unsupported target outcomes.
- [x] Completed siblings remain visible if a later target fails, without being mislabeled.
- [x] Overall status and exit code follow Stage 3 and Stage 2 precedence.

Verification: focused CLI/report/scope suite passed 75 tests with 2 skipped; Ruff lint and format passed. The final Stage 3 verification is recorded in S3-04.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_cli_local.py tests/test_cli_report.py tests/test_check_scope_integration.py`
- `ruff check src tests`
- `ruff format --check src tests`

## Dependencies

- S3-01.
