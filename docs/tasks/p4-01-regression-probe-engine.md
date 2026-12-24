# Temporary regression probe engine

- ID: P4-01
- Approved spec: [Phase 4 temporary regression probes](../specs/p4-temporary-regression-probes.md)
- Assigned tier: Builder, OpenCode `opencode/deepseek-v4.1-flash-free` (retry: `opencode/hy4-flash-free`)
- Status: complete; independent review passed

## Goal

Implement the internal runner that compares selected compatible callables from two committed-source snapshots using frozen JSON probe cases in separate restricted Docker sandboxes. Normalize return values and exceptions, repeat differences, and classify stable differences, intended changes, incompatible interfaces, unstable outcomes and execution failures. Do not treat base behavior as a specification.

## Files allowed to change

- `src/specoracle/verify/regression_probe.py`
- `tests/test_regression_probe.py`

## Files to read

- `src/specoracle/verify/sandbox.py`
- `src/specoracle/verify/staging.py`
- `src/specoracle/verify/__init__.py`
- `tests/test_sandbox.py`
- `tests/fixtures/phase1_shipping/`

## Constraints

- No dependency, CLI, report schema, public API, CI or milestone-flag changes.
- Keep source and probe fixtures ephemeral; resolve the requested Docker image to its immutable local ID once per probe run, then use that ID and the same `SandboxLimits` for every revision and replay. Fail incomplete if the image identity cannot be resolved.
- Validate staged packages before Docker host staging; reject unsupported or incompatible interfaces before execution.
- Fixed probe cases are bounded JSON input values. Normalize JSON returns and exception type/message without unstable traceback paths.
- Repeat every behavior difference in fresh runs. Only a stable difference may be confirmed; an unstable or failed run is incomplete.
- Add unit tests for classification and normalization; Docker behavior will be verified at the parent after integration.

## Acceptance criteria

- [x] Base and head execute separately with identical sandbox limits and frozen cases.
- [x] Every invocation in a probe run uses the same immutable Docker image ID.
- [x] Interface incompatibility, missing callables, execution failures and nondeterministic observations cannot be confirmed as regressions.
- [x] Stable return/exception differences are reported with a minimal reproducible input and can be marked intended by an explicit reviewer-supplied case label. A reviewer/ticket-approved expected outcome can identify a head violation even where base and head agree (the shipping case at 50); never infer this expectation from the base.
- [x] Repeated cases do not cause the base result to become a behavioral specification.

## Test commands

- `python -m pytest -q tests/test_regression_probe.py`
- `python -m ruff check src/specoracle/verify/regression_probe.py tests/test_regression_probe.py`
- `python -m ruff format --check src/specoracle/verify/regression_probe.py tests/test_regression_probe.py`

## Dependencies

- None. P4-02 consumes the rendered evidence contract at integration time.
