# Stage 3 S3-02: Per-callable evidence and aggregation

- ID: S3-02
- Approved spec: [Stage 3: Real Python functions](../specs/stage-3-real-python-functions.md)
- Assigned tier: GPT-6 Luna low
- Status: Pending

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

- [ ] Three or more changed public callables across multiple files have distinct evidence and plans.
- [ ] Tests cover passing, confirmed failing, incomplete, unmatched, and unsupported target outcomes.
- [ ] Completed siblings remain visible if a later target fails, without being mislabeled.
- [ ] Overall status and exit code follow Stage 3 and Stage 2 precedence.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_cli_local.py tests/test_cli_report.py tests/test_check_scope_integration.py`
- `ruff check src tests`
- `ruff format --check src tests`

## Dependencies

- S3-01.
