---
name: debug-issue
description: Use when reproducing and fixing a specific defect.
---

# debug-issue

## Inputs

Observed behavior, expected behavior, reproduction and allowed scope.

## Steps

1. Reproduce the defect and capture the failing result.
2. Add a failing regression test and verify that it fails for the intended reason.
3. Identify the root cause, make the smallest fix and rerun the regression and relevant checks.

## Output format

Reproduction, failing and passing commands, root cause, fix and remaining issues.

## Stop conditions

Stop if the failure cannot be reproduced, the fix exceeds scope, or two attempts at the same problem fail.
