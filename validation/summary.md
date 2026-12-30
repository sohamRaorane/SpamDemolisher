# WP10 smoke test

**PASS under the approved thresholds.** The sample covers one repository, two historical pull requests and three local planted changes. It measures one selected test file per case. The broader readiness gate of ten or more PRs across at least two repositories remains open.

Tool commit `0218637965a8f4cfbb3198c3dda032c442a61c1a` · freeze commit `898f77722a3a5f209cc969ebcb9d2b43b2e5f1aa`. The [manifest](frozen.json) and [checksum](frozen.sha256) pin the expectations. No harness was used. The pinned image ran Python 3.12.16.

| Case | Expected | Run 1 | Run 2 | Run 3 | Evidence |
|---|---|---|---|---|---|
| P1 [PR #13](https://github.com/sohamRaorane/SpamDemolisher/pull/13) | PASS | [PASS / 0](results/P1/run-1/report.md) | [PASS / 0](results/P1/run-2/report.md) | [PASS / 0](results/P1/run-3/report.md) | [Clause coverage](inputs/P1/truth.md) |
| P2 [PR #6](https://github.com/sohamRaorane/SpamDemolisher/pull/6) | PASS | [PASS / 0](results/P2/run-1/report.md) | [PASS / 0](results/P2/run-2/report.md) | [PASS / 0](results/P2/run-3/report.md) | [Cache identity](inputs/P2/truth.md) |
| P3 Planted regression | FAIL | [FAIL / 1](results/P3/run-1/report.md) | [FAIL / 1](results/P3/run-2/report.md) | [FAIL / 1](results/P3/run-3/report.md) | [Indentation lost](inputs/P3/truth.md) |
| P4 Planted new failure | FAIL | [FAIL / 1](results/P4/run-1/report.md) | [FAIL / 1](results/P4/run-2/report.md) | [FAIL / 1](results/P4/run-3/report.md) | [Tab ignored](inputs/P4/truth.md) |
| P5 Planted weakened test | WARN | [WARN / 3](results/P5/run-1/report.md) | [WARN / 3](results/P5/run-2/report.md) | [WARN / 3](results/P5/run-3/report.md) | [Original expectation changed](inputs/P5/truth.md) |

Each link shows the verdict and process exit code. Each run directory also contains the exact command, start time, duration, captured streams and container snapshot. Parallel runs shared an image. A snapshot can include another active run. All three end-of-round inventories were empty.

| Criterion | Required | Observed |
|---|---|---|
| Completed cases | At least 4/5 | 5/5 |
| Known issues identified for the expected reason | All 3 | 3/3, including the named warning |
| False failures on selected historical changes | 0 | 0/2 |
| Repeat agreement | 3/3 per case | 3/3 for all 5 |
| Verdict and exit agree | All | 15/15 |

No misses, false alarms, incomplete runs or missing reports occurred in this sample. P3 and P4 produced repeated assertion failures in the expected categories. P5 passed with the edited test, but the original test failed on the changed code. P3 and P5 exercise the same defect with different tests. They are related scenarios.

The comparison replaced only the run-specific report destination and compared full Markdown, including sorted test outcomes for each attempt, warnings and unchecked items. P1 and P2 required the frozen head test to pass. A pass covers only the selected behavior. The results rely on honest pytest evidence from trusted authors.

The operator excluded HTTPX #4002 because its origin and author could not be verified. The owner-authored PRs were verified against the GitHub API. P3–P5 are controlled changes based on P1's base. Their patches are preserved under inputs.
