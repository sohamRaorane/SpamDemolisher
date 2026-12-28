# Run the HTTPX Phase 2 acceptance matrix

- ID: R2-06
- Approved scope: README Real-PR readiness Phase 2 and user's 2026-12-28 approval
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Run the exact HTTPX #4002 base and head project test suites in Docker with the reviewer-owned lock/image, verify staged import origin, and record counts and environment differences without relabeling prior host observations.

## Files allowed to change

- `artifacts/phase-2-project-runs.md`
- `artifacts/phase-2/httpx-acceptance.md`
- `evals/phase2_httpx_acceptance.py` (only if an orchestration script is necessary)
- focused tests for any new orchestration script

## Constraints

- Base: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`; head: `2710ee095137b83f1c81cd9d25d1b05e8f14f479`.
- Run only through the restricted sandbox with network disabled.
- Run base tests, head tests, and head tests against base code; do not edit or comment on the upstream PR.
- Report import origin and exact selected test command for each run.
- Missing dependencies, mismatch from 874/914 reported counts, timeouts, and setup failures remain explicit.

## Acceptance criteria

- [ ] Base and head test suites run with complete evidence and import-origin confirmation.
- [ ] Cross-test result is recorded.
- [ ] Exact image/lock/revision digests, command, counts, and limitations are recorded.
- [ ] No host result is described as SpecOracle evidence.

## Test commands

Record each Docker-backed command and exit status in the acceptance artifact.

## Dependencies

R2-04 and R2-05.
