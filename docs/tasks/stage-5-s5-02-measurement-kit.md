# Stage 5 S5-02: Check-ins and outcome tracking

- ID: S5-02
- Approved spec: [Stage 5: Pilot readiness and feedback](../specs/stage-5-pilot.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Provide minimal, opt-in instruments to record pilot operations and the end-of-pilot enabled decision without collecting customer repository content or personal information.

## Files allowed to change

- `docs/pilot/stage-5/weekly-check-in.md`
- `docs/pilot/stage-5/exit-review.md`
- `docs/pilot/stage-5/pilot-tracker.csv`

## Files to read

- [Approved Stage 5 spec](../specs/stage-5-pilot.md)
- [Product vision](../specs/product-vision-and-roadmap.md)
- [Stage 4 install guide](../installation/github-actions.md)

## Constraints

- Use a pseudonymous team ID and avoid personal or repository-identifying fields.
- Define PASS, WARN, FAIL, INCOMPLETE, NOT CHECKED and unknown as separate outcomes.
- Missing reports stay unknown; incomplete runs never count as successful checks.
- Do not add telemetry, automated uploads, or data collection code.

## Acceptance criteria

- [x] The weekly check-in asks about installation, usability, incomplete runs, blockers, support effort, and current enabled state for weeks 1–3 only.
- [x] The exit review captures week-four and cumulative counts, enabled/disabled status and reasons, with optional feedback that does not request code or secrets.
- [x] The tracker has a documented field schema, valid enum values, attempt/outcome reconciliation, consent fields, and no identifying or repository-content columns.

## Test commands

- `git diff --check`
- Manual schema and privacy review against this task and the approved spec.

## Dependencies

- Stage 5 spec approved; S5-03 depends on this task.
