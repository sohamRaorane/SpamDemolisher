# Stage 1: Proof of need

## Problem

SpecOracle needs evidence that real GitHub pull requests often include a task that can be checked from public interfaces and that small Python teams want this kind of review. Do not infer product demand from repository popularity or from a PR sample alone.

## Users

Small teams using Python, pytest, GitHub, and AI coding tools.

## In scope

- Study a reproducible exploratory sample of 50 public PRs from 10 active Python repositories, with at most five PRs per repository.
- Use PRs created from 2025-12-26 through 2026-12-26; collect public metadata, issue links, changed-file categories, PR descriptions, and existing test references.
- Select candidates using a documented GitHub API/search procedure and a stable hash-based sample; keep the candidate frame and exclusions.
- Record factual fields deterministically (dates, URLs, issue references, changed paths, additions/deletions, merged state).
- Provide a human annotation form and rubric for requirement clarity, behavioral testability, likely support, ambiguity, and unsupported setup.
- Separate objective counts from human judgments. Leave subjective labels unknown until a person records them. Do not use an AI model to classify or adjudicate PRs.
- Produce a bounded analysis with sampling limitations and a proceed/revise/defer recommendation.

## Out of scope

- Running PR code, generated tests, or mutations.
- Using model-assisted labeling, synthetic examples as real observations, private repositories, or credentialed access.
- Contacting teams, posting surveys, or sending messages without separate explicit authorization and user-provided destinations or introductions.
- Product feature implementation, billing, Java support, or UI work.

## Design

Use only publicly accessible GitHub data. The data collector records observations and source URLs without assigning subjective labels. A reproducible script or documented query extracts the candidate frame; the committed sample includes the selection method and retrieval date. The human form asks the reviewer to assess whether an issue states an observable behavior, whether the PR changes behavior, whether a black-box or public-interface test is feasible, whether setup is supported, and whether evidence is sufficient. Use `unknown` where the task or evidence is missing. Do not quote long copyrighted text; link to the source instead.

The analysis reports denominators and missingness for every metric. It may report objective proxies (linked issue rate, Python implementation changes, test-file changes) without calling those proxies proof of testability. Team interest is `unknown` until actual team feedback is gathered. The stage may conclude that evidence is insufficient and recommend more interviews; it must not fabricate demand.

## Failure cases

- GitHub rate limits, missing fields, deleted or inaccessible PRs: preserve the candidate frame and record unavailable observations.
- Too few eligible repositories or PRs: report the shortfall and do not silently relax the time window or eligibility rules.
- PR descriptions have no linked task: mark task source missing; do not infer requirements from implementation.
- Human annotations disagree or are absent: report disagreement or `unknown`; do not resolve by model.
- No team interviews are completed: demand remains unknown and the report cannot claim teams want the product.
- Sampling is skewed by repository, language, or PR type: disclose the skew and limit conclusions.

## Acceptance criteria

- [ ] A reproducible candidate-frame and sample-selection procedure is documented, with 50 sampled PRs targeted across 10 repositories and at most five per repository, or an explicit evidence-backed shortfall.
- [ ] Every sampled row links to its public PR and records the objective fields plus retrieval date; unknown/missing values remain explicit.
- [ ] No model-generated task clarity, testability, or demand labels are included.
- [ ] A human annotation form/rubric and instructions are provided; any unreviewed subjective fields remain unknown.
- [ ] The report states sample denominators, missingness, limitations, objective findings, human-annotation status, team-interest status, and a proceed/revise/defer recommendation.
- [ ] Public PR study artifacts pass schema/consistency checks and receive fresh independent GPT-6.2-Sol medium review; findings are fixed with GPT-6 Luna low where possible.
- [ ] Stage 1 is merged only with its actual gate status recorded. No claim of validated demand without team feedback.

## Approval status

Approved by the user on 2026-12-26. Scope: public GitHub data, no model-assisted labeling, Stage 1 proof-of-need research; per-stage branch and merge workflow authorized. Team outreach is not authorized.
