# Phase 0 evaluation analysis

## What ran

The [corrected T-010 comparison](baseline-comparison-2026-12-21-v2-replay.md) completed after Docker restarted. All three methods evaluated the same 20 synthetic cases. Each has a reference and a labeled off-by-one implementation for an inclusive integer threshold. The two recorded model methods use three independent attempts per evaluated group. Visible generation runs the same plan on the reference and buggy variant.

On 22 December, the same v2 cohort was replayed again from the integrated Phase 3 branch with the local Docker Desktop engine. `python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json` exited 0 and refreshed the current [comparison artifact](baseline-comparison.md). The numbers below are unchanged.

| Method | Defects detected | Correct versions flagged | Unanimous groups |
| --- | ---: | ---: | ---: |
| Developer-written tests | 0/20 | 0/20 | N/A |
| Direct model review | 20/20 | 0/20 | 40/40 |
| Implementation-visible generation | 20/20 | 0/20 | 40/40 |

All three methods completed 20/20 cases. Direct review was scored from saved responses. The visible generation row used fresh Luna responses then replayed their plans inside Docker. Both model rows use majority decisions. Consistency counts bug and reference groups separately. Developer-written tests ran once per variant.

## Misses, false alarms and coverage

The developer suites missed all 20 defects. Away from the threshold, the strict and inclusive comparisons agree. The [golden evaluation](golden-evaluation.md) also records 20/20 weak suites with surviving mutations. Each model method detected all labeled defects and had no observed false alarms on these references. This set was designed around that one defect family. The results give no estimate of performance on ambiguous tickets, unrelated regressions, new assertion types or broader PRs.

In the [first Docker comparison after recovery](baseline-comparison-2026-12-21.md), 14 of 60 recorded plans in 10 cases set the minimum equal to the threshold. The prompt allowed equality while the validator required a value below it. The affected cases were incomplete. The new prompt states the strict rule, and the [new cohort](../evals/recordings/t10-2026-12-21-v2.json) has 60/60 plans with a below-threshold value. The direct-review records and all inputs were preserved. Both visible cohorts are archived. This sequence compares two samples and cannot isolate the effect size of the prompt edit.

In the new cohort, 38/60 plan ranges ended at the threshold. Those plans cover the off-by-one witness and inputs below the threshold. They cannot measure behavior above it. Resource use and provider cost were not measured. The comparison was run from a working tree containing the Phase 0 changes on base `9d1ac9b`.

## Demo evidence

The [local PR demo](t11-demo-local-2026-12-21.md) exited 0 and reported `c45d389b33fe982e8a06fb304910c5b1519e995e`. Requirement tests passed, the PR suite baseline passed, and one mutation survived. The [automatic Actions attempt](https://github.com/sohamraorane/spamdemolisher/actions/runs/50356330750) failed at startup before any jobs executed. The [first manual run](https://github.com/sohamRaorane/SpamDemolisher/actions/runs/50843218975) rejected both SHA inputs because they contained backticks. The [corrected manual run](https://github.com/sohamRaorane/SpamDemolisher/actions/runs/50843580629) passed. The job log confirms the trusted base, PR head and completed report, and the summary-publishing step passed the exact-head header check. A successful manual run verifies hosting and head attribution. Automatic triggering remains unverified.
