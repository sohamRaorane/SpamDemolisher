---
name: review-pr
description: Use when independently reviewing a diff against an approved spec.
---

# review-pr

## Inputs

The approved spec, task, base ref, complete diff and verification evidence.

## Steps

1. Start a fresh review thread and prefer a model different from the author.
2. Read the diff and check correctness, concurrency, transactions, partial failure, security, missing tests and scope creep where applicable.
3. Report severity, file:line, problem and suggested fix for each finding. State which checks or areas were not reviewed.

## Output format

Findings ordered by severity, plus checks run and limits of the review.

## Stop conditions

Stop after reporting. Keep review read-only and leave the merge decision to the user.
