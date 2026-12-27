# Stage 5 S5-01: Participant onboarding kit

- ID: S5-01
- Approved spec: [Stage 5: Pilot readiness and feedback](../specs/stage-5-pilot.md)
- Assigned tier: GPT-6 Luna low
- Status: In progress

## Goal

Give volunteer teams clear, repeatable instructions for deciding whether to join, installing the Stage 4 workflow, getting support, pausing, and exiting the pilot.

## Files allowed to change

- `docs/pilot/stage-5/participant-guide.md`
- `docs/pilot/stage-5/onboarding-checklist.md`

## Files to read

- [Approved Stage 5 spec](../specs/stage-5-pilot.md)
- [Stage 4 install guide](../installation/github-actions.md)
- [Product vision](../specs/product-vision-and-roadmap.md)

## Constraints

- Do not contact or recruit teams.
- Do not request repository contents, tickets, reports, secrets, names, or email addresses.
- State that participation and data sharing are optional and explain how to disable or remove the workflow.
- Refer to supported Stage 4 behavior accurately; do not promise broader triggers or model support.

## Acceptance criteria

- [ ] The participant guide explains purpose, prerequisites, opt-in, data boundaries, support/incident steps, disablement, and exit.
- [ ] The checklist has observable setup and first-run steps and a safe path for an incomplete result.
- [ ] Both documents make clear that a team can stop at any time and that no telemetry is sent by the kit.

## Test commands

- `git diff --check`
- Manual review against this task and the approved spec.

## Dependencies

- Stage 4 install guide; Stage 5 spec approved.
