# Map approved clauses to changed callables and report coverage

- ID `P3-01`
- Approved spec [Phase 3 roadmap](../specs/implementation-roadmap.md)
- Status Complete

## Goal

Keep each approved ticket clause visible, let the reviewer own the clause-to-callable mapping, and report per-clause evidence without counting uncovered or unexecuted clauses as passed.

## Files allowed to change

- `src/specoracle/requirements/` (clause parsing, strict mapping, coverage evidence)
- `src/specoracle/generate/compiler.py` and `src/specoracle/harness/coordinator.py` (compiler-declared test identities)
- `src/specoracle/cli.py` and `report.py`
- focused tests for these paths

## What changed

- `parse_requirement_clauses` extracts numbered (`1.` or `(1)`), labeled (`R1:`) top-level clauses and indented continuations, preserving exact clause text with stable identifiers. Duplicate ids are rejected.
- `parse_requirement_map` accepts a strict version 1 JSON document `{"version": 1, "links": [{"requirement_id", "path", "qualified_name"}]}` outside the evaluated checkout.
- `build_requirement_coverage` resolves links against changed public callables (`internal/path.py::qualified_name`) and preserves unmatched clauses, unmatched callables, missing links and uncertain links.
- `assess_requirement_coverage` reports per-clause state for the executed target(s): `executed`, `linked_not_executed`, `partial`, `unmatched`, `failed`, `incomplete`. Coverage is complete only when every clause is executed/passed and no uncertain link exists.
- `--requirement-map` is an optional reviewer-owned local-mode flag. Map files are protected from report aliasing. Any incomplete coverage marks the check incomplete and returns nonzero.
- Clause execution evidence is granted only when the approved plan criterion is an exact substring of that clause. A plan that matches introductory prose or another clause cannot mark every linked clause as executed.
- The compiler now declares expected test identities (`CompiledTests`, `expected_test_identities`) and generates test functions from the same list. The coordinator consumes those identities instead of recomputing fixed names and rejects empty or duplicate declarations before execution.
- All linked targets are resolved, staged-layout validated and compiled before the first sandbox run. A later sandbox failure retains earlier target results and marks the failed target incomplete.
- Sandbox destination paths and trusted source files are fully validated before creating the host staging directory. Ambiguous paths, including NTFS short-name forms, fail without writes.
- Added `tests/test_phase3_gate.py`: mocked coverage and error-retention gates, unsupported package-layout rejection, and an actual Docker mapped replay across two same-name functions in separate package modules.

## Acceptance criteria

- [x] Exact clause text and identifiers survive parsing; malformed or duplicate mappings fail closed.
- [x] Multi-target execution reports per-clause evidence, unmatched entries on both sides, and partial/missing links.
- [x] Coverage gaps mark the result incomplete and exit nonzero; the report cannot render PASS.
- [x] Compiler-declared test identities match generated source and are validated by the coordinator.
- [x] Package staging/dependency-layout validation is covered by focused tests (imports intact for supported package layouts; unsupported imports/dynamic imports/ambiguous or escaping layouts rejected).
- [x] Docker replay of a mapped multi-target check passes; uncovered clauses remain incomplete.
- [x] Independent review of the fixes found no actionable findings.
- [ ] New plan families, per-clause coverage from compiler plans instead of a reviewer map, and hosted mode remain a separate schema-approved task.

## Dependencies

This increment is additive to the v1 plan schema and replay/legacy CLI behavior. Docker Desktop's CLI is installed under `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin` and was added to the session PATH for verification. The full suite and mapped Docker replay passed, and independent review found no actionable findings. New plan families, compiler-derived clause coverage, and hosted mode remain outside this increment.
