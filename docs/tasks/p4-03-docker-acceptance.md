# Phase 4 Docker acceptance

- ID: P4-03
- Approved spec: [Phase 4 temporary regression probes](../specs/p4-temporary-regression-probes.md)
- Assigned tier: Lead, Codex `gpt-6-luna`
- Status: complete; Docker acceptance and independent review passed

## Goal

Add a runnable internal evaluation entry point and verify the complete probe and evidence path against committed synthetic shipping revisions in Docker. Add a separate deliberately regressed head to prove a stable difference at 120, while an approved ticket outcome proves the known miss at 50 and marks 51 as intended behavior.

## Files allowed to change

- `tests/test_phase4_probe_acceptance.py`
- `evals/phase4_regression_probes.py`
- `artifacts/phase-4-regression-probes.md` (generated evidence only, after the acceptance test is complete)

## Files to read

- `docs/specs/p4-temporary-regression-probes.md`
- `docs/tasks/p4-01-regression-probe-engine.md`
- `docs/tasks/p4-02-regression-report.md`
- `tests/fixtures/phase1_shipping/`
- `src/specoracle/verify/regression_probe.py`
- `src/specoracle/verify/regression_report.py`

## Constraints

- Do not use base behavior as an expected-value oracle; use the reviewer-owned shipping ticket for the expected outcome.
- Keep probe inputs outside each staged implementation and use separate fresh Docker executions with identical limits/image.
- Use synthetic committed revisions only. Do not add fixture implementations to a PR checkout.
- Add deterministic unit coverage for flaky observations and missing/incompatible base functions; these cases cannot be confirmed.
- Do not modify the CLI, existing report schema, dependencies, CI or milestone flags.

## Acceptance criteria

- [x] The buggy shipping head's miss at 50 is visible against the reviewer-approved expected `True` even though base and head agree.
- [x] The base-to-head change at 51 is classified as intended from reviewer ticket evidence.
- [x] A deliberately regressed head at 120 produces a stable confirmed difference with a minimal reproduction.
- [x] Flaky, missing-base and incompatible cases stay incomplete/unconfirmed.
- [x] The generated Markdown keeps ticket, regression and mutation evidence in separate sections.
- [x] A documented local evaluation command replays the synthetic committed revisions and emits the Markdown evidence without changing the SpecOracle CLI.

## Test commands

- `python -m pytest -q tests/test_phase4_probe_acceptance.py`
- `python -m evals.phase4_regression_probes`
- Full suite, Ruff, format, mypy and compileall from `AGENTS.md` after integration.

## Dependencies

- P4-01 and P4-02.
