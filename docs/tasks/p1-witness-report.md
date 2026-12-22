# Integrate boundary observations into the local check report

- ID `P1-04C`
- Approved spec [Phase 1 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated. Live Docker acceptance pending

## Goal

Run the explicit boundary helper for the accepted local live or replay plan and include its concrete observations in the report.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `tests/test_cli_local.py`

## Constraints

Preserve legacy replay and the exact four-line report header. Use the same committed source and plan for both the property tests and the witness. Keep raw sandbox output out of the report. Preserve property and mutation evidence when the witness fails. The existing sandbox limits apply to every witness call.

## Acceptance criteria

- [x] The report identifies each boundary input, the expected and observed boolean when available, and whether a mismatch was reproduced on a fresh run.
- [x] A repeated mismatch returns nonzero and never becomes a passing report. An unresolved, unstable or failed witness is incomplete and returns nonzero.
- [x] Fully observed agreement leaves the existing property and mutation outcomes intact. Independent evidence remains visible if checks disagree.
- [x] Tests cover both local modes, report wording, pass, mismatch, incomplete, sandbox exceptions, and no witness calls for legacy replay.

## Dependencies

The witness helper is integrated. A validated local plan and working Docker are still needed for the shipping acceptance demo.

Full pytest exited 0 with 397 passed and 10 skipped after report integration. Astra found that a sandbox exception during replay could discard the original boundary observation. The helper now retains it and marks the replay incomplete. All 20 focused witness tests passed after that fix.
