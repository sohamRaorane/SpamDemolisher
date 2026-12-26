# Stage 2 S2-03: Check integration and PR-wide result

- ID: S2-03
- Approved spec: [Stage 2: Any pull request](../specs/stage-2-any-pull-request.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Make complete inventory and positive two-sided hunk/callable accounting prerequisites for every legacy, replay, and live check; compute a conservative PR-wide result separately from target evidence.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `src/specoracle/extract/changes.py`
- `src/specoracle/extract/git_reader.py`
- `src/specoracle/coverage.py` (new)
- `tests/test_check_scope_integration.py` (new)
- `tests/test_pr_coverage.py` (new)
- Existing related CLI/report/extraction tests only as needed

## Files to read

- Approved Stage 2 spec and S2-01/S2-02 task files
- Inventory/classifier implementation
- Existing check CLI and report writer/renderer
- Existing extraction and check integration tests

## Constraints

- Depend on S2-01 and S2-02; no parallel editing with those tasks.
- Inventory and patch ranges use the same resolved SHAs and pinned Git options.
- Do not pass inventory, file bodies, or scope labels into generation payloads.
- Do not weaken Docker sandbox, credential separation, or committed-input boundaries.
- Status is computed once and drives both report and exit code.
- Never emit PR `FAIL` from an unchanged or ineligible selected implementation.

## Acceptance criteria

- [ ] Inventory runs before Docker/model work in all three check modes and is retained for safe failure reports.
- [ ] No eligible target yields `NOT CHECKED`/2 without Docker/model; invalid selected target when eligible behavior exists yields `INCOMPLETE`/1 before execution.
- [ ] Coverage reconciles old and new ranges, binary/missing patch evidence, every hunk, changed/deleted callables, and unaccounted module/private/extra changes.
- [ ] Tests assert every result/exit-table case, including mixed changes and target resolution failures.
- [ ] Report protections and inert rendering apply to all modes and early failure paths.

## Test commands

- `python -m pytest -q tests/test_check_scope_integration.py tests/test_pr_coverage.py`
- `python -m pytest -q` (final integrated verification in S2-04)
- `git diff --check`

## Dependencies

- S2-01 and S2-02.
