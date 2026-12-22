# Record and repeat the local boundary observation

- ID `P1-04B`
- Approved spec [Phase 1 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated. CLI and live sandbox verification pending

## Goal

Add an internal sandbox helper that runs explicit boundary inputs from a reviewer-confirmed plan and repeats a mismatch in a fresh container. The result should give the caller the concrete input, expected and observed behavior, and replay status.

## Files allowed to change

- `src/specoracle/verify/boundary_witness.py`
- `tests/test_boundary_witness.py`

## Constraints

Use the existing restricted Docker runner and version 1 plan. Evaluate only source staged by the trusted caller from a committed snapshot. Never import the implementation on the host. Retain the distinction between a mismatched boolean, an incompatible return, and incomplete execution. Keep the helper internal and leave CLI and report integration for the next task.

## Acceptance criteria

- [x] Stage threshold minus one, threshold and threshold plus one when within approved bounds, using identical explicit inputs on a fresh replay. Verified with a recording runner.
- [x] Identify a reproduced mismatch only if both completed runs agree. Label instability and incomplete output explicitly.
- [x] Test complete agreement, repeated threshold mismatch, replay disagreement and failures such as timeouts or unusable results with a recording runner.
- [x] Keep Docker sandbox configuration, v1 plan schema, and legacy check behavior unchanged.

Parent verification exited 0 for 19 focused tests, Ruff check and format, mypy and Git diff check. The delegate first hit an editable-install import error. The tests then passed with its source directory on the Python path and again from the integrated workspace.

## Dependencies

Independent of the live structured-output trial. See [local witness reporting](p1-witness-report.md) for integration.
