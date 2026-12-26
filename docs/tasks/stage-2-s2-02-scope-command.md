# Stage 2 S2-02: Standalone scope command

- ID: S2-02
- Approved spec: [Stage 2: Any pull request](../specs/stage-2-any-pull-request.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Add `specoracle scope` to emit a complete, non-executing inventory report with `NOT CHECKED` behavior status and protected atomic output.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `tests/test_scope_command.py` (new)

## Files to read

- Approved Stage 2 spec
- `src/specoracle/extract/changes.py`
- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- Relevant CLI/report tests

## Constraints

- Depends on S2-01's committed inventory interface.
- Scope must not call Docker, model providers, or execute PR code.
- Use one shared result object for displayed status and exit status.
- Escape all repository-controlled text; use the protected atomic writer and protect Git metadata, `.git` pointer, tracked endpoints, and any input paths before writing.
- Do not alter check behavior in this task beyond shared helpers required for scope.

## Acceptance criteria

- [ ] CLI accepts base, head, and report path; resolves base/head/merge base once.
- [ ] Every changed endpoint is rendered with escaped path, category, disposition, and reason.
- [ ] Complete inventory returns `NOT CHECKED`/2; inventory failure returns `INCOMPLETE`/1 when a safe report can be written.
- [ ] Scope report destinations cannot replace protected files or Git metadata, including linked-worktree `.git` pointers.
- [ ] Tests prove no Docker/model/execution calls and inert Markdown rendering.

## Test commands

- `python -m pytest -q tests/test_scope_command.py tests/test_change_inventory.py`
- `git diff --check`

## Dependencies

- S2-01.
