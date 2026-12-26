# Stage 3 S3-03: Realistic callable evaluation

- ID: S3-03
- Approved spec: [Stage 3: Real Python functions](../specs/stage-3-real-python-functions.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Create a deterministic committed-fixture evaluation that measures detection, false alarms, supported-callable coverage, and incomplete runs with denominators.

## Files allowed to change

- `evals/`
- `tests/test_stage3_evaluation.py`
- `docs/research/`
- `README.md` only for the Stage 3 evaluation command

## Files to read

- Approved Stage 3 spec
- Existing evaluation case and runner conventions
- `docs/architecture.md` and `docs/models.md`

## Constraints

- Use committed synthetic fixtures; do not run public or private customer PR code.
- Keep prompt-tuning cases separate from held-out evaluation cases and label any overlap.
- Record runtime provider/model when generated plans are involved; use saved approved plans for deterministic offline replay.
- Never count provider, Docker, or fixture errors as successful detections or false alarms.

## Acceptance criteria

- [x] The evaluation includes good behavior, two distinct labeled defects, a regression, unclear requirements, unsupported signatures, and a multi-target partial failure.
- [x] One command prints detection, false alarms, coverage, and incomplete cases with denominators.
- [x] Replays are deterministic and tests verify all reported counts.
- [x] Documentation states limitations and avoids claims beyond the fixture set.

Verification: evaluator and mutation tests passed (7 passed). The repeat-check reported identical output on two evaluator runs. Mutation results are reported per callable and incomplete runs are excluded from the score.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_stage3_evaluation.py`
- Run the documented evaluation command twice and compare stable result fields.
- `git diff --check`

## Dependencies

- S3-01 and S3-02.
