# Pin the HTTPX Phase 2 test selection

- ID: R2-06
- Approved scope: README Real-PR readiness Phase 2 and user's 2026-12-28 approval
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Determine the exact base, head, and cross-test commands needed to check the owner-reported HTTPX #4002 counts, using the pinned source revisions and independent evidence. Prepare a command matrix for the Phase 2 lead to run after R2-04 and R2-05 integrate.

## Files allowed to change

- `artifacts/phase-2/httpx-test-selection.md`

## Constraints

- Base: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`; head: `2710ee095137b83f1c81cd9d25d1b05e8f14f479`.
- Do not run HTTPX tests or install dependencies; R2-04/R2-05 own environment setup and safe execution.
- Inspect only the two pinned revisions and public test files. Do not edit or comment on the upstream PR.
- Identify which test command should reproduce the reported 874/914 counts and how head tests can be paired with base code for the cross-run.
- Report import-origin assertions required for each command.

## Acceptance criteria

- [ ] Exact test commands and target commit trees are recorded.
- [ ] Base/head/cross-run command order is explicit.
- [ ] Expected count comparisons and import-origin assertions are explicit.
- [ ] No host result is described as SpecOracle evidence.

## Test commands

No test command is run by this task.

## Dependencies

R2-04 and R2-05.
