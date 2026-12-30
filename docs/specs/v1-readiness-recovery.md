# SpecOracle v1 readiness recovery plan

**Approved by the owner in this session.** This is a proposal for the next engineering cycle after the [ten-PR round](../../validation/real-10/summary.md). Implementation and a fresh validation round are authorized.

## Release decision and evidence

Hold v1. The original tool was eb065dbb, the freeze was 05ff1e2a and the results were committed at f822ebc3. All ten PRs repeated consistently. Only three completed, both known regressions missed the required FAIL, and 9 of 30 reports included line evidence. Only two of eight intended changes completed, so the absence of false failures is weak evidence.

| PRs, three runs each | Observed evidence | Where to investigate |
|---|---|---|
| More-itertools [1383](../../validation/real-10/results/mi1383/run-1/report.md), 1392, 1393 | INCOMPLETE on base (B), head (H) and original tests on head (X). The known string/range regression in 1383 never reached the harness. | Evidence decoder, then harness scheduling |
| Soup Sieve 347, 348, 349, [360](../../validation/real-10/results/ss360/run-1/report.md) | Same rejection on all three sides. No usable test totals or line list. | Same investigation, verify each pair separately |
| Soup Sieve [306](../../validation/real-10/results/ss306/run-1/report.md) | WARN. All 405 executed head tests passed. Six of 398 original tests failed on head. The inverse selector changed. 343 executable changed lines were unobserved by the harness. | X warnings and comparison policy |
| Soup Sieve [310](../../validation/real-10/results/ss310/run-1/report.md) | WARN. The intended fix also changed the inverse selector. One test skipped on each side. 14 lines unobserved. | Negative control for false FAIL |
| Soup Sieve [316](../../validation/real-10/results/ss316/run-1/report.md) | WARN. The iframe test was skipped on B, H and X. No harness difference. 19 lines unobserved. | Preserve skip evidence and improve explanation |

The [method](../../validation/real-10/method.md) documents a reproduction in both images. A passing unittest subtest emitted setup, call, call, teardown. The plugin appends every make-report event in `verify/pytest_evidence.py:90–105`. The decoder at lines 267–268 requires one parent call. All seven rejected pairs use subtests. The archives contain generic errors only. They cannot establish which validation check failed in each run.

The downstream effects are distinct. `verify/project_runs.py:1442–1467` wraps rejection in another generic error. `cli.py:2663–2689` skips the harness on INCOMPLETE. `report.py:310–328` then has no comparison line data. Separately, `verify/differential.py:186–192` warns on changed base expectations, and `cli.py:2676` can turn a difference into WARN. The current harness has no approved expected value to tell a regression from a correction. Paths above are relative to `src/specoracle/`.

## Proposed order after approval

### 1. Identify each rejection before changing acceptance rules

Work in a new branch from the reviewed candidate. Keep the old freeze, reports and result paths immutable. Use separate diagnostic directories with the old image IDs and selections. Never count these replays toward a new score.

- Add failing tests for the duplicated generic message and a minimal passing subtest in both image families. Include an ordinary passing test as a control.
- Give decoder checks bounded reason codes for malformed transport, collection mismatch, invalid phases, origin mismatch and exit disagreement. Report side, attempt, sanitized node ID and observed phase names where available. Never dump raw payloads or host paths.
- Replay each affected pair diagnostically with the instrumented decoder. Record the first failed invariant separately for B, H and X. If another check failed, investigate that path before attributing it to subtests.

**Exit condition:** each of the seven pairs has a documented failure location or an explicit unresolved reason. No previously invalid record becomes a pass.

### 2. Support genuine subtests without accepting duplicate evidence

Primary files are `verify/pytest_evidence.py`, `verify/project_runs.py`, `tests/test_pytest_evidence.py` and `tests/test_project_differential.py`.

1. Capture finalized pytest reports where the subtest type is available. Carry failure identity from the earlier hook without counting both events. Verify the hook behavior against the pinned pytest version.
2. Distinguish a parent report from an actual subtest report by type. Associate each child with its collected parent, stable context and occurrence. Keep the parent phase sequence strict. Reject stray children, malformed or repeated ordinary phases, missing teardown, inconsistent totals and invalid exit codes.
3. Count a collected parent once. Preserve child outcomes separately. Setup or teardown failure is an error. Failed children must remain visible even when the parent also reports an aggregate failure. Skips and expected failures must remain visible. A suite with only skipped children cannot supply a successful execution claim. Ambiguous evidence stays INCOMPLETE.
4. Exercise unittest and native pytest subtests, mixed pass/fail/skip, duplicate labels, parameterized parents, failure after a subtest, nested contexts, output caps and unsupported pytest versions. Keep all existing strict rejection tests.

**Exit condition:** valid controls decode in both Docker images, a failing child can trigger repeat confirmation, and the seven diagnostic replays expose real outcomes or specific remaining blockers. Do not silently drop extra calls.

### 3. Keep independent line evidence when pytest is incomplete

Primary files are `cli.py`, `report.py`, `verify/compare.py` and the CLI and report tests. This can be designed alongside step 2 after step 1 classifies errors. Integrate under one CLI owner with step 4.

- Require valid trust, immutable revisions, dependency checks, reviewer inputs, image, isolation, resource budget and output destination. Allow an independent harness only for an explicitly classified pytest-only failure after those checks. Fail closed on unknown causes, failed isolation or exhausted budgets.
- Keep the pytest result INCOMPLETE when the harness succeeds. Preserve confirmed FAIL across later evidence loss. Never treat a missing trace as zero missed lines.
- Report whether tracing ran, which executable head lines were unobserved, and any excluded files, deleted lines and non-executable changes. Distinguish harness observations from pytest coverage. Show an explicit zero only after a complete trace.

**Exit condition:** test valid empty traces, incomplete pytest with a working harness, truncated comparison, timeout, unsafe preflight and missing harness. Unsafe inputs must trigger no extra execution. Every scored report must contain usable line evidence to pass the existing gate.

### 4. Confirm a regression against an approved requirement

**Decision required:** add an optional reviewer-owned data file, proposed as `--expectations`, outside the evaluated repository. Bind it to the harness digest, case IDs and exact inputs. Use strict typed JSON for expected results or exception types. Reject duplicate keys, missing or unexpected cases, digest mismatch, unsafe paths and over-limit data. Freeze the file and hash before scoring. Never derive expectations from the validation labels, PR number or observed head output.

| Stable observations | Classification proposed for this evidence |
|---|---|
| Base meets the approved rule and head violates it on repeated identical inputs | FAIL with rule ID, expected value, both observed values and replay command |
| Base violates and head satisfies | Fixed, retain any independent warnings |
| Both violate the same rule | Pre-existing issue, disclose it without claiming a new regression |
| Different behavior without an approved rule, or failing X alone | WARN |
| Missing, invalid or inconsistent required observations | INCOMPLETE unless another failure was already confirmed |

Keep the existing no-expectations behavior. Reuse the comparator's repeated observations and require stable inputs, results and origins on both sides. Validate that the retained comparison includes enough data before implementing the reducer. Preserve exit codes and include the expectation digest in the report and replay. Show concise reasons in the viewer. Do not promote all differences to FAIL.

**Paired acceptance cases:** for the frozen inverse selector, the missing-class element must match and the class-x element must not. Expected IDs are `["a"]`. Confirm that 306 violates the rule and 310 restores it, without hardcoding either PR. For the slice probes, expect `["str", ["b", "c"]]` and `["range", [1, 2]]`. Verify 1383 against those rules and use 1392 and 1393 as controls. Treat deque behavior independently. These are diagnostic fixtures only.

### 5. Verify, review and rescore

Write the failing tests first. Run focused checks after each change, then the full gate once on the integrated candidate in a fresh Linux clone.

```sh
python -m pytest -q tests/test_pytest_evidence.py tests/test_project_differential.py tests/test_differential.py
python -m pytest -q tests/test_cli_pr.py tests/test_pr_report.py tests/test_compare.py tests/test_pr_docker.py
python -m pytest -q -rs
ruff check src tests
ruff format --check src tests
python -m mypy src
python -m mypy --platform win32 src
python -m compileall -q src
git diff --check
```

Require zero Docker skips, record every other skip and check the viewer if its parsing changes. Obtain independent review of evidence handling and verdict precedence. Verify the original archive separately with `python validation/real-10/verify.py`.

Use at least ten **fresh** historical PRs from at least two repositories, including known introductions, intended fixes and refactors. Establish trust, truth and expected evidence independently before running. Freeze tool SHA, revisions, image IDs, locks, test selections, harnesses, approved expectations and thresholds in a new directory. Keep all three runs per PR including failures. Compare verdicts, exits, named outcomes, warnings and line evidence. Require at least 7/10 completed, every known introduction correctly failed, zero false failures, three-way agreement for every PR and line evidence in every report. Publish unresolved cases and denominators. A passing score applies only to the tested scope.

## Approval boundary

Proposed scope includes richer internal pytest evidence, conditional harness execution and the optional public expectations interface. No dependency changes, release, merge, push or edits to historical evidence are proposed. See docs/tasks/v1-r1.md through v1-r5.md.
