# Stage 4 S4-02: First-user install guide

- ID: S4-02
- Approved spec: [Stage 4: Easy install](../specs/stage-4-easy-install.md)
- Assigned tier: GPT-6 Luna low
- Status: In progress

## Goal

Document the supported deterministic replay setup, prerequisites, permissions, event policy, and result interpretation so a first-time user can follow it without maintainer-only steps.

## Files allowed to change

- `README.md`
- `docs/installation/github-actions.md`

## Constraints

- Describe the actual workflow and CLI flags; clearly distinguish replay from local live generation.
- State that replay needs no model provider secret.
- Explain same-repository support and fork NOT CHECKED behavior before credential-bearing steps.
- Preserve honest statuses; exit code 2 is nonblocking only if its status remains visible.

## Acceptance criteria

- [ ] README links to a copyable install guide.
- [ ] Guide accurately documents the current workflow and its limits.
- [ ] A clean-checkout user can build the sandbox image and run the documented replay.

## Test commands

- `git diff --check`
- Follow documented setup in a clean synthetic checkout.

## Dependencies

- S4-01.
