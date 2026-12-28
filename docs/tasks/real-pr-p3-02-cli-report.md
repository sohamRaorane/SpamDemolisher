# Add compare CLI and bounded report

- ID: R3-02
- Approved spec: [Phase 3 deterministic compare](../specs/real-pr-phase-3-deterministic-compare.md)
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Expose the comparator as `specoracle compare` and write a Markdown report with honest DIFFERENT, NO DIFFERENCE OBSERVED, and INCOMPLETE verdicts.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `tests/test_cli_compare.py`
- `tests/test_cli_report.py` only for focused compare report coverage

## Constraints

- Validate base/head refs, reviewer-owned harness path, image, seed, report path, and limits.
- Do not let output files alias the harness or repository-controlled inputs.
- Preserve exact SHA, harness/image digests, seed, run counts, differences, and limitations.
- State “no difference observed for these inputs only”; never state equivalence.

## Acceptance criteria

- [ ] `specoracle compare --help` exposes the documented interface.
- [ ] Every comparator status has a report and a nonzero result when incomplete.
- [ ] Report includes changed lines not exercised and process-sharing limitations.
- [ ] Tests cover base/head resolution, verdict rendering, and incomplete report behavior.

## Test commands

`python -B -m pytest -q -p no:cacheprovider tests/test_cli_compare.py tests/test_cli_report.py`

## Dependencies

R3-01 comparator result contract.
