# Capture responses for the corrected comparison

- ID `T-010 corrected recordings`
- Approved spec [Phase 0 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Codex Lead for capture, Codex `gpt-6-luna` for evaluation responses
- Status Recordings and Docker replay complete

## Goal

Record 60 genuine independent first responses using three fresh contexts for each corrected implementation-visible prompt.

## Files allowed to change

- `evals/recordings/t10-2026-12-21-v2.json`

## Files to read

- [Corrected prompt packet](../../artifacts/t10-prompts-2026-12-21-v2.json)
- [Recording format](../../evals/recordings/README.md)
- `evals/recordings/t10.json`

## Constraints

Use the original model on the existing subscription. Take one first response per context and preserve it verbatim with its provenance. Keep the old cohort intact. Copy the original direct-review records only after verifying their inputs and hashes.

## Acceptance criteria

- [x] The corrected cohort has 60 visible-generation records and 120 unchanged direct-review records.
- [x] Every record passes the loader's provenance and fingerprint checks.
- [x] Docker replays the new cohort and reports complete and incomplete groups with their denominators.

The [first replay](../../artifacts/baseline-comparison-2026-12-21-v2.md) exited 1 when Docker preflight returned HTTP 500. The [replay after the Docker restart](../../artifacts/baseline-comparison-2026-12-21-v2-replay.md) exited 0 with 20/20 complete cases in each method.

## Test commands

`python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json`. Write the output to a separate artifact in the integration run.

## Dependencies

The prompt correction and hash audit are complete. Final Phase 0 analysis follows the replay and T-011 demo verification.
