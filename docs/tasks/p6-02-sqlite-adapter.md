# P6-02: Disposable SQLite adapter

- ID: P6-02
- Approved spec: [Phase 6 temporary API and database test environments](../specs/p6-api-database-environments.md)
- Assigned tier: Worker, GPT-6 Luna
- Status: implementation and local Docker acceptance complete; final integrated verification recorded in handoff; independent review pending

## Goal

Add a validated SQLite adapter that creates an isolated temporary database per sandbox check, executes deterministic synthetic setup, and always cleans up after success, failure, or timeout.

## Files allowed to change

- `src/specoracle/generate/plan.py`
- `src/specoracle/generate/compiler.py`
- `src/specoracle/verify/`
- `tests/`
- `tests/fixtures/phase6_database/`

## Files to read

- `docs/specs/p6-api-database-environments.md`
- `docs/architecture.md`
- `src/specoracle/generate/plan.py`
- `src/specoracle/generate/compiler.py`
- `src/specoracle/verify/sandbox.py`
- Related plan, runner, and sandbox tests

## Constraints

- SQLite standard library only; synthetic data only; no production endpoints or credentials.
- Database files must be unique per run and remain inside the sandbox's temporary writable area.
- Unsupported plans and setup/teardown failures cannot produce PASS.

## Acceptance criteria

- [ ] Known-good database fixture passes; labeled database bug fails with reproducible evidence.
- [ ] Consecutive checks cannot observe each other's writes.
- [ ] Cleanup is covered after normal completion and execution failure/timeout.
- [ ] Existing function checks and sandbox boundaries remain unchanged.

## Test commands

- `python -m pytest -q tests/test_plan.py tests/test_database_adapter.py tests/test_sandbox.py`
- `python -m pytest -q`
- `python -m ruff check src tests`
- `python -m mypy src`

## Dependencies

- None. P6-03 integrates the API and database adapters after P6-01 and P6-02.
