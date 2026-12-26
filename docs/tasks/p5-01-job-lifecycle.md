# P5-01: Trusted job identity and recovery

- ID: P5-01
- Approved spec: [Phase 5 GitHub review delivery](../specs/p5-github-review-delivery.md)
- Assigned tier: Builder, OpenCode `opencode/hy4-flash-free`
- Status: implementation integrated locally; recovery/currentness fixes and focused tests pass; final GPT-6.2-Sol review found no P1/P2 blockers in reviewed publisher/restart paths; live Phase 5 acceptance remains pending

## Goal

Define and implement the internal delivery job model, allowlist gate, idempotent event identity, and durable state transitions required for restart recovery. No GitHub writes or secrets are used in this task.

## Files allowed to change

- `src/specoracle/delivery/` (new internal package only)
- `tests/test_delivery_jobs.py`
- `docs/tasks/p5-01-job-lifecycle.md`

## Files to read

- `docs/specs/p5-github-review-delivery.md`
- `docs/architecture.md`
- `src/specoracle/cli.py`
- `src/specoracle/verify/sandbox.py`

## Constraints

- Bind immutable repository, PR, base SHA, head SHA, ticket digest, policy version and event identity before execution.
- Reject non-allowlisted repositories and fork heads before checkout or execution.
- Use standard-library persistence only unless separately approved; never store credentials or raw private prompts in job state.
- Define explicit queued, running, complete, incomplete, obsolete and publish-failed state semantics; updates must be idempotent.
- Do not change CLI, report schema, CI, auth configuration or milestone `passes` fields.

## Acceptance criteria

- [ ] Invalid or inconsistent job identities fail before source access.
- [ ] Repeated delivery of one event maps to one durable job.
- [ ] State can be reopened after process restart and transitions are validated.
- [ ] A changed head/ticket marks a job obsolete and cannot return a current result.
- [ ] Storage tests cover interruption/reopen and competing duplicate claims.

## Test commands

- `python -m pytest -q tests/test_delivery_jobs.py`
- `python -m ruff check src/specoracle/delivery tests/test_delivery_jobs.py`
- `python -m ruff format --check src/specoracle/delivery tests/test_delivery_jobs.py`

## Dependencies

- None. P5-02 consumes the job identity and state interface.
