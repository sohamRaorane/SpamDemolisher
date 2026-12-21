---
name: plan-tasks
description: Use when splitting an approved spec into independently verifiable tasks.
---

# plan-tasks

## Inputs

The approved spec, task template and model tiers.

## Steps

1. Confirm the recorded approval and identify dependencies.
2. Write one file per small task under docs/tasks/. Record allowed files, read scope, constraints, test commands, acceptance criteria, status and assigned tier.
3. Sequence dependent work. Give parallel workers nonoverlapping write scope.

## Output format

Task IDs, paths, assigned tiers and dependency order.

## Stop conditions

Stop if the spec is unapproved or a change in scope needs user approval.
