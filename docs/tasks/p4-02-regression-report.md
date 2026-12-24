# Temporary regression evidence report

- ID: P4-02
- Approved spec: [Phase 4 temporary regression probes](../specs/p4-temporary-regression-probes.md)
- Assigned tier: Builder, OpenCode `opencode/mimo-v2.6-flash-free`
- Status: complete; independent review passed

## Goal

Add a focused internal Markdown renderer for Phase 4 evidence. The document must keep ticket, regression and mutation evidence in distinct sections, state incomplete classifications honestly, and include a minimal reproduction for stable confirmed differences.

## Files allowed to change

- `src/specoracle/verify/regression_report.py`
- `tests/test_regression_report.py`

## Files to read

- `src/specoracle/report.py`
- `tests/test_report.py`
- `src/specoracle/verify/regression_probe.py` (interface may not yet exist in the origin base; use a mapping-friendly renderer contract and avoid importing absent names)

## Constraints

- No dependency, CLI, existing report schema, public API, CI or milestone-flag changes.
- Accept Phase 4 evidence as typed or mapping-like data; do not import CLI internals.
- Clearly distinguish confirmed stable differences, intended changes, unstable probes, incompatible interfaces and execution failures.
- Escape Markdown table/control characters and do not claim incomplete evidence is confirmed.
- Keep reproduction inputs machine-readable and minimal.

## Acceptance criteria

- [x] Ticket, regression and mutation sections remain separate and independently readable.
- [x] Stable confirmed differences include target, input, base/head normalized outcomes and reproducible invocation guidance.
- [x] Intended, unstable, incompatible and failed probes remain explicitly classified; incomplete evidence is not presented as confirmed.
- [x] Tests cover empty evidence, Markdown-sensitive input, each classification and incomplete runs.

## Test commands

- `python -m pytest -q tests/test_regression_report.py`
- `python -m ruff check src/specoracle/verify/regression_report.py tests/test_regression_report.py`
- `python -m ruff format --check src/specoracle/verify/regression_report.py tests/test_regression_report.py`

## Dependencies

- Independent of P4-01 implementation. Parent will adapt the P4-01 typed results to the renderer during integration and run end-to-end acceptance.
