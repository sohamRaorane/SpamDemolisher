# Phase 0 baseline reconciliation

**Baseline:** `main` at `a730a2782bef50ad56ad668d00ed6fc36c312020`
**Worktree:** `phase/0-baseline-reconcile`, based directly on that commit
**Scope:** Evidence review only. No product code or tests were changed.

## Finding-by-finding result

Each finding below is **present** at the baseline and in this phase worktree.
The readiness changes are documentation and evidence only, so the code
observations apply equally to both revisions.

| Finding | Result and baseline evidence |
|---|---|
| Generated tests are concatenated with PR tests for mutation | **PRESENT** — `src/specoracle/harness/coordinator.py:158-180` constructs `pr_tests.py` from `generated` followed by `test_source` and passes that file to mutation evaluation. |
| Third-party imports can be rejected during staging | **PRESENT** — `src/specoracle/verify/staging.py:115-138` rejects non-stdlib imports in the flat layout; `:141-209` accepts package imports only when they resolve to staged modules or the standard library. |
| Only one test file is staged and project `conftest.py` is absent | **PRESENT** — `src/specoracle/verify/mutation_runner.py:21-31` invokes pytest on `pr_tests.py`; `:132-159` stages that single test file alongside source and the classifier plugin. Project test directories and `conftest.py` are not staged. |
| Plans use bounded integer inputs with Boolean or built-in exception results | **PRESENT** — `src/specoracle/generate/plan.py:15,28-45,136-219,589-592` caps integer values, validates the threshold plan and exact examples, and restricts exception expectations to built-in exception names. |
| Extraction is limited to public top-level synchronous functions | **PRESENT** — `src/specoracle/extract/parser.py:1-3,179-192` documents and filters to public `ast.FunctionDef` nodes; async definitions and methods are not selected. |
| Mutation operators cover comparisons only | **PRESENT** — `src/specoracle/verify/mutation.py:26-33,39-56` defines comparison operator replacements and locates comparison tokens for mutation. |
| Ollama response schema only emits the threshold plan | **PRESENT** — `src/specoracle/generate/ollama.py:31-79` permits the integer-range and threshold assertion plan, plus an explicit unsupported response. |
| GitHub Actions workflow is fixture-specific | **PRESENT** — `.github/workflows/specoracle-demo.yml:4-8,86-103` triggers on the boundary-eligibility fixture and invokes the CLI with that fixture's fixed paths. |

These observations reconcile the listed limitations against current `main`;
they do not assert that the limitations should be fixed in Phase 0. The
baseline source remains unchanged.

## Baseline suite

Command:

```text
python -B -m pytest -q -rs -p no:cacheprovider
```

Result: **exit 1** — 774 passed, 2 skipped, 2 failed.

Skipped tests and reasons from `-rs`:

- `tests/test_cli_local.py::test_reviewer_path_rejects_checkout_symlink_before_parent_traversal` —
  `POSIX link traversal semantics` (`tests/test_cli_local.py:1068-1071`).
- `tests/test_sandbox.py::test_pipe_polling_supports_descriptors_above_fd_setsize` —
  `high descriptor polling is POSIX-only` (`tests/test_sandbox.py:668-669`).

The failures are in `tests/test_delivery_cli_runner.py`: mocks
expected to produce `WARN` reports instead yield `INCOMPLETE`, because those
mock reports omit evidence now required by the delivery runner. This mismatch
is recorded as baseline evidence and was not changed in Phase 0.

## HTTPX #4002 evidence boundary

`artifacts/httpx-4002-independent-evidence.md` records the owner's reported
host-side run as independent evidence and marks SpecOracle support
**blocked: unsupported**. It is not a SpecOracle verdict or a reproduction.
The reported observer description includes a zero-sized chunk choice that
may leave the offset unchanged for an iteration. The prototype was not
available in this review to establish that it can hang indefinitely. Any
adaptation needs a bounded run and a guaranteed progress condition.

## Phase 0 gate

- Named baseline SHA: recorded above.
- Finding-by-finding comparison: recorded above; all eight findings are
  present at baseline and in the unchanged code worktree.
- Skip reasons and complete suite result: recorded above.
- No product-code fixes, milestone changes, PR writes, push, or merge were
  performed for this phase.
