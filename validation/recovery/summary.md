# Recovery validation passed

Tool `5349beef900a3b151463553b4a789bdbe7e2531b`. Freeze `fcd68e7a8b1ca24fde7e581f0547b88f20014514`.
[Inputs and thresholds](frozen.json) | [Per-run checks](comparison.json) | [Separate diagnostics](diagnostics/README.md)

| Check | Required | Observed |
|---|---|---|
| Completed on all attempts | At least 7/10 | 10/10 |
| Named regression detected | All | 1/1 |
| False failures on intended changes | 0 | 0/9 |
| Three matching reports and exits | All | 10/10 |
| Changed-line evidence | All | 30/30 |
| Verdict agrees with exit | All | 30/30 |

## All 30 runs

The last numeric column counts executable changed head lines missed by the harness on the first run. It does not measure pytest coverage. Each verdict opens the original report.

| PR | Expected | Run 1 | Run 2 | Run 3 | Match | Missed | What happened on run 1 |
|---|---|---|---|---|---|---|---|
| [facelessuser/soupsieve #304](https://github.com/facelessuser/soupsieve/pull/304) | FAIL | [FAIL](results/ss304/run-1/report.md) | [FAIL](results/ss304/run-2/report.md) | [FAIL](results/ss304/run-3/report.md) | Yes | 88 | The head incorrectly included element 4 alongside 2. |
| [facelessuser/soupsieve #301](https://github.com/facelessuser/soupsieve/pull/301) | PASS or WARN | [WARN](results/ss301/run-1/report.md) | [WARN](results/ss301/run-2/report.md) | [WARN](results/ss301/run-3/report.md) | Yes | 47 | Odd indices preserved. An iframe test was skipped. |
| [facelessuser/soupsieve #315](https://github.com/facelessuser/soupsieve/pull/315) | PASS or WARN | [WARN](results/ss315/run-1/report.md) | [WARN](results/ss315/run-2/report.md) | [WARN](results/ss315/run-3/report.md) | Yes | 9 | The document stopped matching as an element parent. An iframe test was skipped. |
| [facelessuser/soupsieve #399](https://github.com/facelessuser/soupsieve/pull/399) | PASS or WARN | [WARN](results/ss399/run-1/report.md) | [WARN](results/ss399/run-2/report.md) | [WARN](results/ss399/run-3/report.md) | Yes | 73 | The large index now selects nothing. The original test expected a syntax error. |
| [facelessuser/soupsieve #383](https://github.com/facelessuser/soupsieve/pull/383) | PASS or WARN | [WARN](results/ss383/run-1/report.md) | [WARN](results/ss383/run-2/report.md) | [WARN](results/ss383/run-3/report.md) | Yes | 47 | Custom selector flags now work. A parser test was skipped. |
| [facelessuser/soupsieve #289](https://github.com/facelessuser/soupsieve/pull/289) | PASS or WARN | [WARN](results/ss289/run-1/report.md) | [WARN](results/ss289/run-2/report.md) | [WARN](results/ss289/run-3/report.md) | Yes | 8 | Valid quoted attribute matching preserved. An iframe test was skipped. |
| [facelessuser/soupsieve #288](https://github.com/facelessuser/soupsieve/pull/288) | PASS or WARN | [WARN](results/ss288/run-1/report.md) | [WARN](results/ss288/run-2/report.md) | [WARN](results/ss288/run-3/report.md) | Yes | 18 | Non-string namespace keys are rejected. Week range expectations changed. |
| [facelessuser/soupsieve #280](https://github.com/facelessuser/soupsieve/pull/280) | PASS or WARN | [WARN](results/ss280/run-1/report.md) | [WARN](results/ss280/run-2/report.md) | [WARN](results/ss280/run-3/report.md) | Yes | 47 | The muted selector now matches. Iframe failure evidence needs review. |
| [more-itertools/more-itertools #1401](https://github.com/more-itertools/more-itertools/pull/1401) | PASS or WARN | [PASS](results/mi1401/run-1/report.md) | [PASS](results/mi1401/run-2/report.md) | [PASS](results/mi1401/run-3/report.md) | Yes | 0 | The example retained combination index 20. |
| [more-itertools/more-itertools #1420](https://github.com/more-itertools/more-itertools/pull/1420) | WARN | [WARN](results/mi1420/run-1/report.md) | [WARN](results/mi1420/run-2/report.md) | [WARN](results/mi1420/run-3/report.md) | Yes | 0 | In-range seek preserved. The beyond-end expectation was removed. |

## Scope and reproducibility

These are ten historical changes from two repositories, with one known regression and zero planted bugs. The reviewer supplied one explicit example per PR before scoring. A positive result on one example cannot establish general bug detection. WARN counts as completed and still calls for review. The earlier failed round remains separate.

The GitHub REST pull lists supplied the merged revisions, author associations and matching repository names. For more-itertools #1401 the recorded API base diverged. The ancestor used for all checks is the merge base. The reviewed Python 3.12.16 images and hashed wheel locks from the previous round were reused after dependency preflight and image label checks. Each run selected the full tests directory. The tool ran under Python 3.12.14 on WSL2 with Docker Desktop 29.10.2 and a launcher translating only the WSL staging mount path.

Run `python validation/recovery/verify.py` from the repository root to audit the archive offline. The comparison hashes the entire UTF-8 report after substituting only the output destination and checks exits separately. It retains named outcomes, warnings, line evidence and rule observations. Each run directory includes start metadata, stdout, stderr, the report and completion metadata. The after-round files record remaining sandbox containers.

Evidence is process-reported by the project's pytest run; valid only for trusted authors.
