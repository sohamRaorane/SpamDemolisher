# Implement deterministic base/head comparison engine

- ID: R3-01
- Approved spec: [Phase 3 deterministic compare](../specs/real-pr-phase-3-deterministic-compare.md)
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Implement bounded two-runs-per-side harness execution, structured record validation, nondeterminism detection, exact case comparison, and unexecuted changed-line reporting.

## Files allowed to change

- `src/specoracle/verify/compare.py`
- `src/specoracle/verify/__init__.py`
- `tests/test_compare.py`

## Constraints

- Harness is caller-supplied reviewer-owned code, staged separately from the PR snapshot.
- Use exact committed snapshots and the existing restricted sandbox.
- Bound case count, input/output bytes, duration, and record fields.
- Reject malformed records and duplicate IDs. Do not claim equivalence.
- Export `compare_revisions(repo, base, head, harness, image, seed, limits, expected_imports=())` and a typed result with `status`, resolved base/head SHAs, image/harness digests, seed, per-side repeat results, stable differences, unexecuted changed head lines, and an incomplete reason.
- Keep the public protocol from the spec: one stdout JSON object with `schema_version: 1` and bounded `cases`, each containing exactly `case_id`, `input`, `result`, `exception_type`, and `visible_state`.

## Acceptance criteria

- [ ] Both revisions run twice with identical seed/image/limits.
- [ ] Nondeterminism, incomplete execution, invalid output, and wrong imports return `INCOMPLETE`.
- [ ] Stable equal/different case observations classify as specified.
- [ ] Changed head lines not executed by the harness are included.

## Test commands

`python -B -m pytest -q -p no:cacheprovider tests/test_compare.py`

## Dependencies

Phase 2 whole-project runner and the Phase 3 spec.
