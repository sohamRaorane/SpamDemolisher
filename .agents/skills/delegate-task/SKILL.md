---
name: delegate-task
description: Use when assigning one scoped task to a worker.
---

# delegate-task

## Inputs

One task file, its necessary inputs, model tiers and available delegation capabilities.

## Steps

1. Choose an eligible model and tell the user the exact provider and model before starting.
2. Give one worker the task and only the necessary approved context. Follow the data rules in the model table.
3. Use a supported cross-provider delegation tool when available. Give parallel workers separate Git worktrees and exclusive file ownership.
4. If dispatch is unavailable, print a ready-to-paste prompt with task, inputs, allowed files, acceptance criteria and required report.

## Output format

Provider, model, task, worktree or base reference, and the result or manual prompt.

## Stop conditions

Stop if the model is ineligible, access or data terms are unclear, or a new approval is needed.
