# Stage 4 S4-01: Trusted GitHub Actions workflow

- ID: S4-01
- Approved spec: [Stage 4: Easy install](../specs/stage-4-easy-install.md)
- Assigned tier: GPT-6 Luna low
- Status: In progress

## Goal

Run the approved deterministic replay for same-repository pull requests and manual dispatch while reporting fork PRs as NOT CHECKED before checkout, token-bearing fetch, or sandbox setup.

## Files allowed to change

- `.github/workflows/specoracle-demo.yml`
- `tests/test_stage4_install.py`
- Workflow documentation for accuracy

## Constraints

- Use `pull_request_target` only with the trusted base workflow and job-level fork gating.
- Fork result job has `permissions: {}`; evaluation job remains read-only.
- Fetch and verify exact SHAs, never check out PR files on host, and keep token and Docker socket out of sandbox.
- No PR comment/check write permission.

## Acceptance criteria

- [ ] Fork events run only the tokenless NOT CHECKED summary job.
- [ ] Same-repository and dispatch runs verify exact commits and use the existing restricted sandbox.
- [ ] Tests prove trigger, job gating, permissions, checkout/fetch, and status mapping.
- [ ] Workflow syntax is validated by available tooling.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_stage4_install.py`
- `actionlint .github/workflows/specoracle-demo.yml` when installed

## Dependencies

- None.
