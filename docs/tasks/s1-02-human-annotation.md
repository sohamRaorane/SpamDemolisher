# S1-02: Human annotation form and rubric

- ID: S1-02
- Approved spec: [Stage 1: Proof of need](../specs/stage-1-proof-of-need.md)
- Assigned tier: Worker, GPT-6 Luna, low reasoning effort
- Status: form and rubric delivered; three-row human calibration and PR annotations pending

## Goal

Create a concise human form and coding guide to assess task clarity and potential testability without model labeling.

## Files allowed to change

- `docs/research/stage-1-human-annotation-form.md`
- `docs/research/stage-1-annotation-rubric.md`

## Constraints

- Use observable criteria and explicit `unknown` values.
- Do not contact teams or participants.
- Keep task/testability judgments separate from objective GitHub metadata.

## Acceptance criteria

- [ ] Two reviewers can apply the rubric independently without model-generated labels.
- [ ] Form captures task source, observable behavior, public-interface feasibility, setup support, evidence sufficiency, and confidence/disagreement.
- [ ] The form states that unreviewed rows remain unknown.

## Test commands

- Pending human calibration: two reviewers apply the rubric independently to three sample rows before broader annotation. Do not generate or publish model-assigned labels.

## Dependencies

- Approved Stage 1 spec.
