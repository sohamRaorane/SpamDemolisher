# Phase 3: Deterministic base/head behavior comparison

## Problem

Whole-project test runs show whether each revision's own suite passes, but they do not directly compare selected public behavior between the exact base and head revisions. A bounded, repeatable reviewer-owned harness is needed to report observed differences without claiming equivalence.

## Users

Reviewers investigating a real pull request need exact inputs, repeatability evidence, visible outcomes, and unexecuted changed lines.

## In scope

- Add `specoracle compare --base <sha> --head <sha> --harness <file> --image <ref> --report <file>`.
- Read exact committed whole-project snapshots and run the trusted harness in the restricted, network-disabled Docker sandbox.
- Record exact revisions, image digest, harness digest, seed, bounded inputs and outputs, resource limits, and run results.
- Run base and head twice. Classify side-to-self differences, sandbox errors, timeouts, truncation, invalid schemas, duplicate IDs, and wrong import origins as `INCOMPLETE`.
- Compare records by unique case ID. Report repeatable differences as `DIFFERENT`, and identical results as `NO DIFFERENCE OBSERVED` for the recorded inputs only.
- Report changed head lines that the harness did not execute.
- Include a planted-defect self-test that must produce `DIFFERENT`.
- State that the harness and evaluated code share a process; hostile PR code could forge observations. This compares honest regressions and does not establish hostile-code integrity or equivalence.

## Out of scope

- Model-generated or PR-supplied harnesses.
- Network-enabled evaluation, automatic expected-difference allowlists, GitHub writes, and claims of full behavioral equivalence.
- Expanding Phase 4 target/input support or changing existing product roadmap stages.

## Design

The CLI accepts a local reviewer-owned harness file, hashes and stages it separately from the PR snapshot, and invokes `python <harness> --seed <integer>` against each committed revision using the same immutable image and seed. The harness writes one JSON object to stdout: `{"schema_version": 1, "cases": [...]}`. Each case has exactly `case_id`, `input`, `result`, `exception_type`, and `visible_state`; values are bounded JSON and `exception_type` is either a type name or null. The comparator validates schema and size limits, checks two runs per side for determinism, compares base/head records, and reports changed head lines not covered by recorded execution. All runs use existing sandbox isolation and resource caps.

## Failure cases

Missing or invalid commits, unsafe snapshot paths, missing harness/image, wrong import origin, nonzero harness exit, timeout, output truncation, malformed JSON, duplicate or missing case IDs, nondeterminism, and incomplete changed-line evidence must be `INCOMPLETE`. Stable base/head differences are `DIFFERENT`; matching observations are `NO DIFFERENCE OBSERVED` and explicitly limited to the input set.

## Acceptance criteria

- [ ] CLI runs the same reviewer-owned harness twice on base and twice on head using exact committed snapshots.
- [ ] Harness and image digests, seed, revisions, limits, and per-case observations are recorded.
- [ ] Duplicate/malformed/oversized output, wrong import origins, failures, timeouts, and nondeterminism fail closed as `INCOMPLETE`.
- [ ] Stable differences list minimal case IDs and outcomes as `DIFFERENT`; equal observations say only `NO DIFFERENCE OBSERVED`.
- [ ] Changed head lines not exercised are reported.
- [ ] A planted defect is detected in the sandbox self-test.
- [ ] `python -m pytest -q`, Ruff, mypy, compileall, diff check, and Docker acceptance for the synthetic and HTTPX harnesses are recorded.
- [ ] Independent review reports no unresolved P1/P2 findings.

## Approval status

Approved by the user's explicit instruction on 2026-12-28 to complete Phase 3, using the durable Phase 3 scope in the README readiness plan.
