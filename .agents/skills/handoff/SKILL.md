---
name: handoff
description: Use when recording current state at completion or a blocker.
---

# handoff

## Inputs

Goal, constraints, completed work, actual checks, issues and next step.

## Steps

1. Rewrite docs/handoff.md as a current snapshot under 60 lines. Git keeps prior versions.
2. Move lasting decisions and rationale into docs/decisions/ using the decision template.
3. Record the model and actual first-pass and fix-round results in the usage log when applicable.

## Output format

Handoff path, verification status and the next actionable step.

## Stop conditions

Stop once the current state and any decisions or blockers are recorded.
