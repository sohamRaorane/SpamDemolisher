# Stage 3 S3-01: Live per-callable generation

- ID: S3-01
- Approved spec: [Stage 3: Real Python functions](../specs/stage-3-real-python-functions.md)
- Assigned tier: GPT-6 Luna low
- Status: In progress

## Goal

Generate and validate an independent plan for each linked changed public callable while keeping each model request limited to the ticket and approved public interface.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/generate/`
- `tests/test_cli_local.py`
- `tests/test_generate.py`
- `tests/test_plan.py`

## Files to read

- Approved Stage 3 spec
- `docs/architecture.md`
- `docs/models.md`
- Existing generation and multi-target code in `src/specoracle/cli.py`
- Current plan-cache and generation tests

## Constraints

- Reuse existing provider, validation, budget, cache, and sandbox contracts.
- Never include implementation bodies or submitted PR tests in model requests.
- Preserve preflight-before-execution behavior and exact per-target result identity.
- Do not add dependencies or modify existing milestone `passes` fields.

## Acceptance criteria

- [ ] Each changed public callable gets its own validated live plan or an explicit incomplete result.
- [ ] Request-capture tests prove only approved ticket and public interface fields reach generation.
- [ ] One callable's invalid or failed generation cannot reuse another callable's plan or produce its PASS.
- [ ] Every target is generated and compiled before any sandbox execution begins.

## Test commands

- `python -B -m pytest -q -p no:cacheprovider tests/test_generate.py tests/test_plan.py tests/test_cli_local.py`
- `ruff check src tests`
- `ruff format --check src tests`

## Dependencies

- None. S3-02 depends on this task.
