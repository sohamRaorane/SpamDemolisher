# Add a fresh-thread discovery checklist

- ID `workflow-pilot`
- Approved spec [Workflow pilot](../specs/workflow-pilot.md)
- Assigned tier Builder
- Status Verified and independently reviewed. Awaiting user merge approval.

## Goal

Add a concise checklist readers can use to test instruction and skill discovery in fresh provider sessions.

## Files allowed to change

- [Workflow](../workflow.md)

## Files to read

- [Approved spec](../specs/workflow-pilot.md)
- [Workflow](../workflow.md)
- [Models](../models.md)

## Constraints

Cover Codex, OpenCode and Antigravity. For OpenCode, use a public or synthetic checkout and a currently eligible free model. Use verified provider behavior and avoid unverified commands or configuration keys. Keep this task documentation-only.

## Acceptance criteria

- [x] Each provider gets a fresh-session test of automatic rules and skill discovery.
- [x] The test detects a model that merely opens the instructions or skill files on demand.
- [x] The checklist records provider, model, observed rules, observed skills and blockers.

## Test commands

- `git diff --check`
- Inspect the workflow diff against these criteria and run the relevant repository checks from [AGENTS.md](../../AGENTS.md).

## Dependencies

Workflow setup and user approval.
