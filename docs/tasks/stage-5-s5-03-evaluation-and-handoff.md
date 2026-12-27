# Stage 5 S5-03: Pilot evaluation and handoff

- ID: S5-03
- Approved spec: [Stage 5: Pilot readiness and feedback](../specs/stage-5-pilot.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Make the pilot outcome reproducible and prevent missing or incomplete evidence from being counted as adoption or success.

## Files allowed to change

- `docs/pilot/stage-5/evaluation-report.md`
- `docs/handoff.md`
- `.agent/PROGRESS.md`

## Files to read

- [Approved Stage 5 spec](../specs/stage-5-pilot.md)
- [Participant guide](../pilot/stage-5/participant-guide.md)
- [Tracker and review instruments](../pilot/stage-5/pilot-tracker.csv)
- [Stage 4 acceptance task](stage-4-s4-03-first-user-acceptance.md)

## Constraints

- Do not invent pilot results or mark the Stage 5 outcome complete before real teams participate.
- Report denominators and missing values; treat unknown as unknown.
- Keep existing milestone `passes` fields unchanged.

## Acceptance criteria

- [x] The report template defines `C`, `K`, and `E` and uses explicit denominators.
- [x] The gate requires `C >= 3`, `K >= 3`, and `3*E >= 2*C`; unknown exits remain in `C` and insufficient known exits are not evaluated.
- [x] The handoff distinguishes pilot-kit readiness from the real-world pilot outcome, which awaits user recruitment and results.

## Test commands

- `python -m ruff check src tests evals`
- `python -m ruff format --check src tests evals`
- `python -m mypy src`
- `python -m compileall -q src evals`
- `git diff --check`
- Manual review against this task and the approved spec.

## Dependencies

- S5-01 and S5-02.
