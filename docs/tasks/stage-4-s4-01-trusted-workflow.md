# Stage 4 S4-01: Trusted GitHub Actions workflow

- ID: S4-01
- Approved spec: [Stage 4: Easy install](../specs/stage-4-easy-install.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Run the approved deterministic replay for same-repository pull requests while reporting fork PRs as NOT CHECKED before checkout, token-bearing fetch, or sandbox setup.

## Files allowed to change

- `.github/workflows/specoracle-demo.yml`
- `tests/test_stage4_install.py`
- Workflow documentation for accuracy

## Constraints

- Use `pull_request_target` only with the trusted base workflow and job-level fork gating.
- Do not add `workflow_dispatch`: GitHub selects its workflow definition from the dispatch ref, which cannot establish that the definition came from protected `main`.
- Fork result job has `permissions: {}`; evaluation job remains read-only.
- Fetch and verify exact SHAs, never check out PR files on host, and keep token and Docker socket out of sandbox.
- No PR comment/check write permission.

## Acceptance criteria

- [x] Fork events run only tokenless NOT CHECKED summary jobs.
- [x] Same-repository pull requests verify exact commits and use the existing restricted sandbox.
- [x] Tests prove trigger, job gating, permissions, checkout/fetch, and status mapping.
- [x] Workflow and guide YAML parsed successfully; actionlint is unavailable locally.

## Scope note

Manual dispatch was removed after independent review showed that the selected dispatch ref supplies the workflow definition and can replace any in-workflow guard. The user-selected same-repository PR policy remains supported. A future manual runner needs a trust boundary external to the dispatch-selected workflow.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_stage4_install.py`
- `actionlint .github/workflows/specoracle-demo.yml` when installed

## Dependencies

- None.
