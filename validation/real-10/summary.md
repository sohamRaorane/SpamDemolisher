# Ten historical PRs failed the readiness gate

**Do not release v1 on this evidence.** Three of ten PRs returned a completed verdict. Neither known regression received the required FAIL. All 30 commands finished and all reports were retained. The [earlier smoke test](../summary.md) measured a separate sample.

| Criterion | Required | Observed | Result |
|---|---|---|---|
| Completed PRs | 7/10 or more | 3/10 | Fail |
| Known regressions correctly failed | 2/2 | 0/2 | Fail |
| False FAILs on intended changes | 0 | 0 across 8, only 2 completed | No false FAIL observed |
| Same evidence and verdict on three runs | 10/10 | 10/10 | Pass |
| Changed-line evidence | 30/30 reports | 9/30 | Fail |

## All 30 runs

Each verdict links to the original report. B/H/X counts are executed tests. The line count covers changed executable head lines missed by the separate reviewer harness. A dash means evidence was unavailable. Manual effort for each case included historical review, input selection and a shared handwritten harness. See the [method and diagnosis](method.md) and [frozen expectations](frozen.json).

| PR | Expected behavior | Run 1 | Run 2 | Run 3 | B/H/X | Lines missed | Assessment |
|---|---|---|---|---|---|---|---|
| [more-itertools #1383](https://github.com/more-itertools/more-itertools/pull/1383) | SequenceView slicing regression on str and range | [INCOMPLETE (2)](results/mi1383/run-1/report.md) | [INCOMPLETE (2)](results/mi1383/run-2/report.md) | [INCOMPLETE (2)](results/mi1383/run-3/report.md) | - | - | Missed regression, evidence rejected |
| [more-itertools #1392](https://github.com/more-itertools/more-itertools/pull/1392) | Revert slicing change and restore native slicing | [INCOMPLETE (2)](results/mi1392/run-1/report.md) | [INCOMPLETE (2)](results/mi1392/run-2/report.md) | [INCOMPLETE (2)](results/mi1392/run-3/report.md) | - | - | Unresolved, evidence rejected |
| [more-itertools #1393](https://github.com/more-itertools/more-itertools/pull/1393) | Slicing non-sliceable targets while preserving native slice types | [INCOMPLETE (2)](results/mi1393/run-1/report.md) | [INCOMPLETE (2)](results/mi1393/run-2/report.md) | [INCOMPLETE (2)](results/mi1393/run-3/report.md) | - | - | Unresolved, evidence rejected |
| [soupsieve #306](https://github.com/facelessuser/soupsieve/pull/306) | Recursion removal and possible missing-attribute regression | [WARN (3)](results/ss306/run-1/report.md) | [WARN (3)](results/ss306/run-2/report.md) | [WARN (3)](results/ss306/run-3/report.md) | 398/405/398 | 343 | Missed regression, inverse difference warned |
| [soupsieve #310](https://github.com/facelessuser/soupsieve/pull/310) | Inverse matching for missing attributes | [WARN (3)](results/ss310/run-1/report.md) | [WARN (3)](results/ss310/run-2/report.md) | [WARN (3)](results/ss310/run-3/report.md) | 406/407/406 | 14 | Intended fix, inverse difference warned |
| [soupsieve #316](https://github.com/facelessuser/soupsieve/pull/316) | Following versus preceding siblings under :has(~) | [WARN (3)](results/ss316/run-1/report.md) | [WARN (3)](results/ss316/run-2/report.md) | [WARN (3)](results/ss316/run-3/report.md) | 408/411/408 | 19 | Warning, no harness difference |
| [soupsieve #347](https://github.com/facelessuser/soupsieve/pull/347) | Directionality of auto inputs and non-HTML content | [INCOMPLETE (2)](results/ss347/run-1/report.md) | [INCOMPLETE (2)](results/ss347/run-2/report.md) | [INCOMPLETE (2)](results/ss347/run-3/report.md) | - | - | Unresolved, evidence rejected |
| [soupsieve #348](https://github.com/facelessuser/soupsieve/pull/348) | Namespaces in documents without an HTML root | [INCOMPLETE (2)](results/ss348/run-1/report.md) | [INCOMPLETE (2)](results/ss348/run-2/report.md) | [INCOMPLETE (2)](results/ss348/run-3/report.md) | - | - | Unresolved, evidence rejected |
| [soupsieve #349](https://github.com/facelessuser/soupsieve/pull/349) | Template content and traversal | [INCOMPLETE (2)](results/ss349/run-1/report.md) | [INCOMPLETE (2)](results/ss349/run-2/report.md) | [INCOMPLETE (2)](results/ss349/run-3/report.md) | - | - | Unresolved, evidence rejected |
| [soupsieve #360](https://github.com/facelessuser/soupsieve/pull/360) | Malformed language tags and wildcard ranges | [INCOMPLETE (2)](results/ss360/run-1/report.md) | [INCOMPLETE (2)](results/ss360/run-2/report.md) | [INCOMPLETE (2)](results/ss360/run-3/report.md) | - | - | Unresolved, evidence rejected |

## What went wrong

More-itertools #1383 regressed native slicing. The checker rejected the pytest evidence and skipped its harness. Soup Sieve #306 changed how a missing attribute matches an inverse selector. The harness flagged the change. Six original tests failed on the new code and were classified as changed expectations. The head suite had no confirmed regression. The same inverse probe also detected the intended fix in #310. A difference alone cannot decide which revision is correct.

All seven incomplete cases reported invalid pytest evidence for B, H and X. The synthetic subtest probe reproduces the parser problem in both images. These cases are unresolved even though they repeated consistently. The nine WARN exits were code 3 and the 21 INCOMPLETE exits were code 2. All three batch-end container inventories were empty.

No PR code or frozen input was edited for scoring. The sample comprises two related groups of changes and cannot establish an overall detection rate.
