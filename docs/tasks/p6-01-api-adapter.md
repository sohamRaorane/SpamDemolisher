# P6-01: In-process WSGI API adapter

- ID: P6-01
- Approved spec: [Phase 6 temporary API and database test environments](../specs/p6-api-database-environments.md)
- Assigned tier: Worker, GPT-6 Luna
- Status: implementation and local Docker acceptance complete; final integrated verification recorded in handoff; independent review pending

## Goal

Add a validated, in-process WSGI request/response adapter that runs in the existing restricted sandbox and produces reproducible evidence for a known-good and labeled-bug fixture.

## Files allowed to change

- `src/specoracle/generate/plan.py`
- `src/specoracle/generate/compiler.py`
- `src/specoracle/verify/`
- `tests/`
- `tests/fixtures/phase6_api/`

## Files to read

- `docs/specs/p6-api-database-environments.md`
- `docs/architecture.md`
- `src/specoracle/generate/plan.py`
- `src/specoracle/generate/compiler.py`
- `src/specoracle/verify/sandbox.py`
- Related plan, runner, and sandbox tests

## Constraints

- No network listener, external network, credentials, new dependency, or fallback to function checks.
- Reject malformed and unsupported adapter plans before execution.
- Keep existing function-plan behavior and result semantics unchanged.

## Acceptance criteria

- [ ] Validated WSGI plans invoke only the named in-process application through a bounded request harness.
- [ ] Known-good API fixture passes; labeled response bug fails with repeatable evidence.
- [ ] Invalid plans, import errors, unsupported responses, and timeouts cannot report PASS.
- [ ] Tests prove the existing sandbox boundary is retained and existing plan tests remain green.

## Test commands

- `python -m pytest -q tests/test_plan.py tests/test_api_adapter.py tests/test_sandbox.py`
- `python -m pytest -q`
- `python -m ruff check src tests`
- `python -m mypy src`

## Dependencies

- None. P6-03 integrates the API and database adapters after P6-01 and P6-02.
