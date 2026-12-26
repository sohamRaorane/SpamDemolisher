# S1-03: Stage 1 synthesis and gate

- ID: S1-03
- Approved spec: [Stage 1: Proof of need](../specs/stage-1-proof-of-need.md)
- Assigned tier: Lead, GPT-6 Luna, low reasoning effort
- Status: complete; recommendation is revise because human annotations and team feedback are absent

## Goal

Synthesize objective PR observations, human annotations if supplied, and team feedback if supplied; state whether Stage 1 evidence supports proceeding.

## Files allowed to change

- `artifacts/stage-1/analysis.md`
- `docs/handoff.md`
- `.agent/PROGRESS.md`
- `docs/tasks/s1-03-stage-gate.md`

## Constraints

- Never convert objective proxies into a task-testability or demand claim.
- Report unknowns and missing data with denominators.
- No outreach, product-code changes, milestone `passes` edits, or UI work.

## Acceptance criteria

- [ ] Analysis accounts for every sampled PR and every missing/unknown field.
- [ ] Demand is labeled unknown unless actual team feedback is available.
- [ ] Recommendation is proceed, revise, or defer, with supporting evidence and limitations.
- [ ] Independent review findings are addressed before the stage branch is merged.

## Test commands

- Stage 1 collection and schema tests; `git diff --check`.

## Dependencies

- S1-01 and S1-02.
