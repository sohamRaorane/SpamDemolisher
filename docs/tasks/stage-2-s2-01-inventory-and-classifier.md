# Stage 2 S2-01: Git inventory and classifier

- ID: S2-01
- Approved spec: [Stage 2: Any pull request](../specs/stage-2-any-pull-request.md)
- Assigned tier: GPT-6 Luna low
- Status: Complete

## Goal

Build deterministic committed-change records from one resolved merge-base-to-head range and classify every changed endpoint without losing raw Git path identity.

## Files allowed to change

- `src/specoracle/extract/changes.py` (new)
- `src/specoracle/extract/__init__.py` only if needed for the approved interface
- `tests/test_change_inventory.py` (new)
- `tests/conftest.py` only if a reusable committed-Git fixture is required

## Files to read

- Approved Stage 2 spec
- `src/specoracle/extract/git_reader.py`
- `src/specoracle/extract/__init__.py`
- `tests/test_extract.py`
- Closest Git fixture helpers in `tests/`

## Constraints

- Read only committed Git metadata; never import or execute PR code.
- Use resolved commit SHAs, raw NUL-delimited byte parsing, pinned Git options and fail-closed malformed records.
- Preserve old/new endpoint, status, modes, rename/copy provenance, and special Git object cases.
- Deterministically classify configuration, tests, behavior, documentation candidates, asset candidates, unsupported source, and unknown paths. Documentation/assets are unverified and block PR `PASS`.
- No dependencies, model calls, network calls, schema changes, or milestone `passes` edits.

## Acceptance criteria

- [ ] Add/modify/delete/rename/copy/type/mode changes match Git's committed range and retain both endpoint identities.
- [ ] NUL, invalid UTF-8 bytes, tabs, newlines, Unicode, and Markdown punctuation survive inventory and render-safe encoding.
- [ ] Config precedence, exact documentation candidates, assets, unsupported and unknown paths have deterministic dispositions; no docs/assets are automatically skipped.
- [ ] Symlinks/gitlinks and malformed raw output are visible/fail closed.
- [ ] Tests cover configured rename/copy and path quoting behavior and special modes.

## Test commands

- `python -m pytest -q tests/test_change_inventory.py`
- `git diff --check`

## Dependencies

- None. S2-02 and S2-03 depend on this task.
