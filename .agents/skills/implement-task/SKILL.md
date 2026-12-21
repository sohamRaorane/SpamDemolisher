---
name: implement-task
description: Use when implementing an assigned task with explicit file scope.
---

# implement-task

## Inputs

The task, approved requirements and listed files.

## Steps

1. Read the task and confirm its allowed files and acceptance criteria.
2. Make the smallest change in those files. Add tests for acceptance and failure cases for behavior changes. For docs, check the documented paths and instructions.
3. Run verify-change and report the exact evidence. Leave final approval to an independent reviewer.

## Output format

Changed paths, acceptance results, commands with exit statuses, and open issues.

## Stop conditions

Stop if required work exceeds scope or after two failed attempts at the same problem.
