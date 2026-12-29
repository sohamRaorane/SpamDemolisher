# Explain unsupported target reasons

- ID: P1-02
- Approved spec: [Phase 1: Make verdicts honest](../specs/p1-honest-verdicts.md)
- Assigned tier: Builder — OpenCode free models `opencode/hy4-flash-free` and final fixes `opencode/flint-v1.1-free`
- Status: Implementation, full verification, and independent review complete; latest full suite 843 passed, 2 skipped

## Goal

Replace generic target rejection messages with the precise reason the current
extractor and plan compiler cannot evaluate the requested target.

## Files allowed to change

- `src/specoracle/cli.py`
- `tests/test_cli_local.py`
- `tests/test_phase3_gate.py` (linked-target diagnostic and aggregate evidence regressions)

## Files to read

- `docs/specs/p1-honest-verdicts.md`
- `README.md` Phase 1 readiness section
- `src/specoracle/extract/parser.py`
- `src/specoracle/generate/compiler.py`
- Existing target-selection tests in the allowed test files

## Constraints

- Distinguish absent, ambiguous, private, method, async, and unsupported
  signature targets with clear user-facing reasons.
- Continue to reject all unsupported target forms; this task adds no support
  for methods, private functions, async functions, or new signatures.
- Use source from the exact committed head snapshot. Do not import or execute
  evaluated source to classify the target.
- Do not change public Python APIs or plan schemas, add dependencies, touch CI,
  or change existing milestone flags.

## Acceptance criteria

- [x] Each target rejection category has a focused regression test that checks
      the specific reason and confirms the target is not run.
- [x] Existing accepted public synchronous target behavior remains unchanged.
- [x] Errors remain fail-closed and do not suppress an otherwise confirmed
      requirement mismatch.
- [x] Deletion-only removal of the requested function reports the absent
      target in legacy and local replay modes before the changed-line guard;
      no execution starts.

## Test commands

```text
python -B -m pytest -q -p no:cacheprovider tests/test_cli_local.py tests/test_phase3_gate.py tests/test_cli_failure_classification.py
```

Final integrated verification runs the full suite:

```text
python -B -m pytest -q -rs -p no:cacheprovider
```

Record each command, exit status, counts, failures, and skips. Do not run tests
until the implementation is ready for verification.

## Dependencies

P1-01; perform after its focused tests are recorded so diagnostics do not
interleave with verdict changes.

## Implementation evidence

- OpenCode implemented this task on `phase/1-honest-verdicts`. The first pass used `opencode/hy4-flash-free`; final corrections used `opencode/flint-v1.1-free` after Hy4 stopped responding. No commit or push was made.
- Initial broad P1-02 run returned 81 passed, 9 failed, and 5 skipped. Three failures came from the score-without-outcomes bug; other failures were Docker preflight problems. The later full suite passed, so this is historical evidence.
- Target and weak-fixture regressions, with this worktree on `PYTHONPATH`: `python -B -m pytest -q -p no:cacheprovider tests/test_cli_local.py -k "target_rejection_reason or qualified_method_lookup_ignores_nested_classes or local_live_cache_hit_skips_inference_and_still_executes or pr_tests_fixture_does_not_cover_boundary_mutant"` — exit 0, 19 passed, 41 deselected.
- Multi-target and failure-classification regressions: `python -B -m pytest -q -p no:cacheprovider -k "not docker" tests/test_cli_failure_classification.py tests/test_phase3_gate.py` — exit 0, 41 passed, 1 deselected.
- Full suite: `python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, 813 passed, 2 POSIX-only skips.
- `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, `python -m compileall -q src`, and `git diff --check` — exit 0 each.
- Final independent GPT-6.2-Sol review is pending.
- Follow-up regression confirms deletion-only removal of the requested function in both legacy and local replay modes reports the absent-target reason before the no-changed-lines guard, and never invokes execution.
- Follow-up focused verification, with `PYTHONPATH` set to this worktree's `src`: `python -B -m pytest -q -p no:cacheprovider tests/test_cli_report.py tests/test_requirements.py tests/test_delivery_cli_runner.py tests/test_cli_local.py -k "not docker_timeout"` — exit 0, 124 passed, 1 skipped in 60.56s. Static checks and full-suite status are recorded in P1-01.

### 2026-12-28 GPT-6.2-Sol follow-up

- Target resolution checks the committed head tree before reading the implementation blob. An actually deleted implementation reports the requested target as absent in both legacy and local replay modes, before the changed-line guard; execution remains blocked.
- The deletion diagnostic regression covers both empty-file and committed-file deletion cases in both modes. Focused and full verification commands/results are recorded in P1-01; the full suite passed 831 tests with 2 POSIX-only skips.
- No commit, push, merge, or milestone `passes` change was made. Independent re-review remains pending.
