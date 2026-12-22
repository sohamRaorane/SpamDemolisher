# Separate plan reuse from committed-revision execution

- ID `P2-03`
- Approved spec [Phase 2 roadmap](../specs/implementation-roadmap.md)
- Status In progress
- Depends on [review budgets](p2-review-budgets.md)

## Goal

Reuse validated plans across identical approved inputs without skipping execution, and record enough identity to replay a check.

## Files allowed to change

- `src/specoracle/generate/cache.py`, `generator.py`, `ollama.py`, `compiler.py`
- `src/specoracle/cli.py` and `report.py`
- focused tests for these paths

## What changed

- `--plan-cache-dir` is an optional local-live flag. The directory must be outside the evaluated checkout; relative paths resolve from the invocation directory.
- The cache key now includes the approved request (ticket plus interface fields), provider identity, model name, resolved model revision when available, fixed provider settings, retry settings and prompt/plan versions.
- Cached entries are revalidated against the reviewer ticket and approved interface before reuse. A hit makes zero provider calls and still runs the property tests, mutation baseline and boundary witness against the committed head.
- Provenance records the compiler identity, image reference, resolved model, plan digest and generated-test digest. The accepted plan JSON lists the concrete boundary examples.
- Plan reuse never records a test result, and no execution output is sent to the planner.

## Acceptance criteria

- [x] `--plan-cache-dir` inside the checkout is rejected before any provider call.
- [x] A cache hit avoids inference and still executes the sandbox checks.
- [x] A changed ticket invalidates the cached plan.
- [x] A tampered cache entry fails revalidation and is regenerated.
- [ ] Independent review and a Docker replay on the shipping revisions remain pending.

## Dependencies

Cancellation during inference, sandbox startup and mutation runs, timeout cleanup, escaped output and bounded logs are covered by the review-budget tests and the existing sandbox tests. Plan-family schema changes stay in Phase 3 behind separate approval.
