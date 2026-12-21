---
name: verify-change
description: Use when checking a change against its task and repository commands.
---

# verify-change

## Inputs

The change, acceptance criteria and commands from AGENTS.md.

## Steps

1. Run relevant tests, lint, format, type checks and build commands from AGENTS.md.
2. Check acceptance criteria through their normal entry points. For docs, check local links, required paths and documented commands.
3. Record the command, exit status, failures and skipped or blocked checks. Keep test assertions and skip conditions intact.

## Output format

One result per command, with exit status and failures, followed by acceptance status and any unverified items.

## Stop conditions

Stop and report if prerequisites are missing or acceptance evidence is incomplete.
