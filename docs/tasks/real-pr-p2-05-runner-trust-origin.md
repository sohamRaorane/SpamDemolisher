# Verify external dependency lock and staged import origin

- ID: R2-05
- Approved scope: README Real-PR readiness Phase 2 and user's 2026-12-28 approval
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Make the Phase 2 runner accept a reviewer-owned external lockfile, verify every declared project dependency manifest is unchanged from the trusted base, bind the resolved image digest to the external lock digest, and record that selected imports resolve from the staged revision.

## Files allowed to change

- `src/specoracle/verify/project_runs.py`
- `src/specoracle/verify/__init__.py`
- `tests/test_project_runs.py`
- `artifacts/phase-2-project-runs.md`

## Constraints

- Keep the reviewer lock outside PR-controlled snapshots and read it as trusted input.
- Require exact trusted base/head commits and verify trusted base ancestry.
- Fail closed if a declared `pyproject.toml` or `requirements.txt` changes or disappears.
- Verify expected module origins inside the same immutable image and record origin evidence.
- Keep network disabled and reuse the existing restricted Docker sandbox.
- Preserve resource limits and statuses; setup or provenance failures are `INCOMPLETE`.

## Acceptance criteria

- [ ] External lock digest is checked against reviewer-attested image provenance.
- [ ] Every declared dependency manifest is compared at base and head.
- [ ] Import origins are inside the exact staged revision for base and head.
- [ ] Tests cover changed/missing manifests, lock mismatch, wrong import origin, Docker error, and incomplete outcomes.

## Test commands

`python -B -m pytest -q -p no:cacheprovider tests/test_project_runs.py`

## Dependencies

R2-04 defines the lockfile and image provenance format.
