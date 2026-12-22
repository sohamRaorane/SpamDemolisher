# Move verification sequencing into the harness

- ID `P2-01`
- Approved spec [Phase 2 roadmap](../specs/implementation-roadmap.md)
- Assigned tier OpenCode Hy4 Flash Free on high effort for the synthetic design, then Codex integration
- Status Integrated and independently reviewed. Fresh Docker replay blocked

## Goal

Extract the property, mutation and boundary-witness sequencing from the CLI into one internal coordinator. Preserve completed evidence when a check fails. Keep Git revision selection, reviewer input handling, generation and Markdown output in their current locations for this step.

## Files allowed to change

- `src/specoracle/harness/__init__.py`
- `src/specoracle/harness/coordinator.py`
- `src/specoracle/cli.py`
- `tests/test_coordinator.py`

## Constraints

Reuse existing verifier functions, sandbox limits and completion rules. Do not add any dependencies, change command options or schemas, import the CLI into the harness, or change the report header, verdicts or exit codes. Maintain the existing test seams so legacy and local CLI tests run unchanged.

## Acceptance criteria

- [x] The same coordinator supports legacy and local verification and runs a witness only on accepted local plans.
- [x] The caller receives separate property, mutation and optional witness observations with explicit completion or limitations. A failure in one check preserves evidence collected by the others.
- [x] Tests exercise recorded success, witness failure and partial evidence. Existing CLI/report behavior remains covered by the current suite.

## Dependencies

Phase 1 shipping acceptance passed. Context and cache policy follow in later Phase 2 tasks.

The initial Antigravity `gemini-helium` attempt hit its individual quota after staging copies of the Phase 1 baseline. The free-quota Hydrogen fallback hit the same quota. The user then authorized a separate thread in the Synthetic shipping-plan prompt lab. OpenCode used only synthetic inputs and its prototype passed seven standard-library tests. The integrated coordinator adapts the typed outcomes to SpecOracle's existing evidence and keeps replay in the existing witness helper.

Astra identified an empty baseline error that could cause inconsistent completion. The coordinator now treats every non-None baseline error as incomplete. After this correction, `python -m pytest -q tests/test_coordinator.py tests/test_cli_local.py tests/test_cli_report.py` exited 0 with 49 passed and one platform skip. The earlier full suite exited 0 with 406 passed and 10 skipped. Ruff check and format, mypy, compileall and Git diff check exited 0. A fresh Docker replay remains blocked by the engine's HTTP 500.

## Synthetic-only brief

Use Python 3.11 and the standard library. Design a small typed coordinator that calls an injected property check, mutation check and optional replay witness. The first two are always selected. The witness is selected only after a reviewer approves a plan. Keep each stage's completed observations when another stage raises or returns an incomplete result. Keep a verified mismatch separate from an execution failure. Return typed observations and a completion summary. Use only synthetic callables and fixtures. Include tests for all-success, a downstream failure after a completed observation, an unstable witness and a disabled witness. Explain how a CLI could call the coordinator without the coordinator depending on it. Do not access another project folder or provider credentials.
