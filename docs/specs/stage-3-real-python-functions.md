# Stage 3: Real Python functions

## Problem

Stage 2 accounts for every committed PR path and reports honestly, but the checker still relies on a narrow function example and does not establish that live plan generation can cover ordinary Python pull requests with several changed functions. Stage 3 must test the product's core claim on realistic Python changes while keeping generated tests independent of implementation bodies and preserving honest incomplete results.

## Users

Small Python teams using pytest, GitHub, and AI coding tools; reviewers who need evidence that a task's requirements apply to every changed supported function.

## In scope

- Generate a validated test plan at runtime from reviewer-approved ticket text and approved public interface data only.
- Handle multiple changed public functions in one or more eligible Python implementation files, using requirement links to associate clauses with changed callables.
- Run generated tests and changed-line mutations in the existing restricted Docker sandbox for each selected supported callable.
- Preserve per-callable evidence and aggregate the PR result without letting an unchecked callable inherit another callable's PASS.
- Evaluate a documented, deterministic set of realistic committed PR fixtures, including multiple functions, multiple files, supported signatures, boundary behavior, unclear requirements, and known defects.
- Measure confirmed bug detection, false alarms, incomplete runs, and supported-callable coverage with explicit denominators.

## Out of scope

- Arbitrary Python program execution patterns, module-level behavior, dynamic dispatch, frameworks, or unsupported syntax beyond current extractor/compiler contracts.
- Other languages, additional service adapters, GitHub installation/onboarding, pilots, billing, or Java support.
- Changing the Stage 1 `revise` outcome or existing milestone `passes` fields.
- Treating model output as an oracle or claiming that a PASS proves absence of bugs.

## Design

- Resolve committed Git revisions and use the Stage 2 inventory and coverage gates.
- Keep repository bodies, PR tests, and untrusted file content out of generation requests. Generation receives only the ticket and approved public interface fields for the target callable.
- Generate or replay a separately validated plan for each linked changed callable. Preflight the complete selected target set before starting sandbox runs.
- Record generation, property, mutation, and boundary evidence per callable. Any target that cannot be generated or executed remains INCOMPLETE and cannot inherit a sibling target's result.
- Keep existing PASS, WARN, FAIL, NOT CHECKED, and INCOMPLETE semantics. A confirmed mismatch is visible even if another required target is incomplete; an incomplete required check cannot become an overall PASS or be hidden by a sibling failure.
- Use deterministic labeled fixtures and a written scoring method. Report counts and denominators; do not tune the same fixtures and then call them an independent evaluation.

## Failure cases

- A clause maps to no changed callable or maps ambiguously: report the mapping gap and keep the result incomplete or warning according to existing Stage 2 policy.
- The model emits invalid, unsupported, or unconfirmed output: do not execute it as accepted evidence; report INCOMPLETE.
- One of several changed targets fails preflight, generation, compilation, sandbox execution, mutation, or witness replay: retain completed siblings' evidence and report that target as incomplete.
- A repeatable generated-test mismatch is confirmed: report FAIL with the target and reproduction evidence, unless another required stage remains incomplete, in which case the overall result is INCOMPLETE and the confirmed mismatch remains visible.
- A target changes outside supported callable boundaries or cannot be tied to positive changed-line coverage: preserve target evidence but do not claim full PR coverage.
- The evaluation harness encounters provider, Docker, timeout, or fixture errors: count and disclose incomplete cases; never count them as passes or false alarms.

## Acceptance criteria

- [ ] Live generation uses only ticket text and approved public interface fields; tests prove implementation bodies, submitted tests, secrets, and unrelated repository text are absent from the generation request.
- [ ] A committed multi-file fixture with at least three changed public callables receives distinct per-callable plans and evidence, and no target inherits another target's result.
- [ ] Fixtures cover good behavior, at least two labeled behavioral defects, a regression, unclear or unmatched requirements, unsupported callable shapes, and a target that fails after another target completes.
- [ ] All selected targets are preflighted before the first sandbox execution; failures preserve completed evidence and produce the correct overall status and exit code.
- [ ] Changed-line mutation evidence is measured per callable, including surviving, killed, error, timeout, and unrun outcomes.
- [ ] The evaluation command is deterministic and prints detection, false-alarm, coverage, and incomplete counts with denominators; evaluation inputs are not reused as prompt-tuning evidence without being labeled as such.
- [ ] Full relevant tests, Ruff lint/format, mypy, compileall, and `git diff --check` pass.
- [ ] A fresh independent review finds no unresolved serious findings; the full suite and review result are recorded in the handoff.
- [ ] Stage 1 remains `revise`; no existing milestone `passes` field changes.

## Approval status

Approved by the user on 2026-12-26. The user authorized implementation at low effort and requested independent GPT-6.2-Sol medium review if available. OpenCode is not selected because current free entitlement and terms were not confirmed.
