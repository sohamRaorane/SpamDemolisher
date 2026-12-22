# Align the evaluation prompt with plan validation

- ID `T-010 prompt correction`
- Approved spec [Phase 0 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated and independently reviewed

## Goal

Tell the implementation-visible model to choose a minimum below the threshold and pin the corrected prompt as a new experiment. Keep the direct-review prompt and original recordings intact.

## Files allowed to change

- `evals/compare.py`
- `tests/test_eval_comparison.py`

## Files to read

- `src/specoracle/generate/plan.py`
- `src/specoracle/generate/request.py`

## Constraints

Use an isolated worktree and apply the supplied pending T-010 changes first. Preserve existing validation and data. No dependency, CI, publishing or public interface change.

## Acceptance criteria

- [x] The visible prompt states `minimum < threshold <= maximum` and explains below-boundary coverage.
- [x] A regression test checks exported instructions against the validator and preserves the direct-review prompt.
- [x] A new visible prompt identity distinguishes the corrected experiment. Existing direct-review hashes stay compatible.

## Test commands

`python -m pytest -q tests/test_eval_comparison.py` and `git diff --check`.

## Dependencies

Fresh visible-generation recordings, Docker replay and independent review follow integration.
