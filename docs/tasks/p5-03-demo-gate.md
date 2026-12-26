# P5-03: Phase 5 demo and restart acceptance

- ID: P5-03
- Approved spec: [Phase 5 GitHub review delivery](../specs/p5-github-review-delivery.md)
- Assigned tier: Lead, Codex `gpt-6-luna`
- Status: local and live no-write acceptance pass; inclusive-boundary mutation is killed by combined generated and submitted tests

## Goal

Verify the complete worker flow against the current approved demo PR #8 with dry-run publishing first, then the user-approved minimal publisher capability. Exercise duplicate events, a changing head during execution, process restart, credential isolation and publish failure.

## Files allowed to change

- `tests/test_phase5_delivery_acceptance.py` (new)
- `evals/phase5_github_delivery.py` (new synthetic/demo harness)
- `.github/workflows/specoracle-demo.yml` only if a separately reviewed minimal permission change is required and approved
- `docs/tasks/p5-03-demo-gate.md`
- `artifacts/phase-5-github-delivery.md` (generated evidence only after acceptance)

## Files to read

- `docs/specs/p5-github-review-delivery.md`
- `docs/tasks/p5-01-job-lifecycle.md`
- `docs/tasks/p5-02-trusted-github-boundary.md`
- `docs/handoff.md`
- `.github/workflows/specoracle-demo.yml`

## Constraints

- Use the live PR refs at run time; never treat a stale result as current.
- Start with dry-run publishing. Do not submit/update a GitHub comment or check until tests pass and the exact minimal write operation is reviewed against the approval.
- Keep credentials out of logs, artifacts, inference and Docker.
- Do not merge PR #8 or change branch protection.

## Acceptance criteria

- [ ] Duplicate event yields one current review summary.
- [ ] A head push during execution prevents the old evidence from publishing as current.
- [ ] Restart during work recovers safely or marks the result incomplete/obsolete without duplicate publication.
- [ ] Docker and inference stages cannot access publisher credentials.
- [ ] Offline worker, failed review and failed publish are separately visible.
- [ ] The demo summary is sanitized, bounded, reproducible and bound to exact current PR inputs.

## Test commands

- `python -m pytest -q tests/test_phase5_delivery_acceptance.py`
- `python -m evals.phase5_github_delivery --dry-run`
- Full suite, Ruff, format, mypy, compileall and `git diff --check` after integration.

## Dependencies

- P5-01 and P5-02.
