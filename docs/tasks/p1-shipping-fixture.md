# Prepare the Phase 1 shipping example

- ID `P1-02`
- Approved spec [Phase 1 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated. Docker acceptance follows CLI integration

## Goal

Create a synthetic shipping fixture with old, incorrect and corrected behavior for replay and live-plan acceptance checks.

## Files allowed to change

- `tests/fixtures/phase1_shipping/`

## Files to read

- [Phase 1 roadmap](../specs/implementation-roadmap.md)
- [Local-first PR review](../specs/local-first-pr-review.md)
- `evals/cases/boundary_eligibility/`

## Constraints

Keep the reviewer ticket separate from staged PR files in the fixture. Use pure Python and the existing test conventions. Do not invoke evaluated files directly on the host.

## Acceptance criteria

- [x] Old behavior starts free shipping at 100. The approved ticket starts it at 50 inclusive for nonnegative whole-unit totals.
- [x] Incorrect head uses `total > 50`, corrected head uses `total >= 50`, and all versions expose `qualifies(total: int) -> bool`.
- [x] Weak PR tests use totals 40 and 80. A stronger suite also tests total 50.
- [x] Document the staging map for committed evaluation inputs, a conflicting head-supplied ticket and plan, and expected results for 49, 50, 51 and 120.

## Test commands

Ruff check, Ruff format check, Git diff check and a Python validator audit of both plans exited 0 after integration. The [fixture README](../../tests/fixtures/phase1_shipping/README.md) records the expected outcomes. Dynamic behavior is verified later through the Docker CLI integration.

## Dependencies

Independent of the Ollama adapter. Both feed the Phase 1 acceptance run.
