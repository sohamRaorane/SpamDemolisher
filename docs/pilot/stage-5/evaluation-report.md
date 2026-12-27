# Stage 5 pilot evaluation report template

> Template only. No pilot results have been collected. Do not publish this as evidence until the user recruits teams and records opt-in outcomes.

## Cohort and period

- Pilot period (four weeks):
- Number of teams opted in (target 3–5): **__/__**
- Number that started onboarding: **__/ opted-in teams**
- Number with an exit review: **__/ opted-in teams**
- Number that completed four weeks: **__/ opted-in teams**
- Withdrawals, early exits, and deletion requests: report counts and affected denominators. Do not retain attributable details after a deletion request. Retain a known opt-out only as an agreed non-attributable aggregate; otherwise report the resulting unknown/attrition count.
- Check-in collection began only after active opt-in: yes / no. Collection stopped on withdrawal: yes / no.
- Aggregate treatment: suppress cells smaller than 3. A 3–5 team cohort cannot be promised anonymous, even when the report contains only pseudonymous or aggregate data.

## Onboarding and operation

| Measure | Numerator | Denominator | Result | Unknown/missing |
| --- | ---: | ---: | ---: | ---: |
| Installed |  | Teams opted in |  |  |
| First eligible run reported |  | Teams opted in |  |  |
| Team completed four weeks |  | Teams opted in |  |  |
| C: teams completed four weeks |  | Teams opted in |  |  |
| K: completed teams with explicit enabled/disabled exit |  | C |  |  |
| E: completed teams explicitly enabled at exit |  | C |  |  |
| Completed teams explicitly disabled at exit |  | C |  |  |
| Completed teams with unknown exit state |  | C |  |  |

## Check results

One attempt is one `pull_request_target` workflow attempt per GitHub Actions run for `opened`, `synchronize`, or `reopened` pull requests targeting `main`. The workflow evaluates only its configured target and needs reviewer-owned ticket/approved plan inputs, target-specific implementation/tests, and sandbox configuration; starting an event does not mean all changed functions were checked. Fork and explicitly recorded out-of-target attempts are `NOT CHECKED`; manual dispatch is unsupported. Each attempt contributes exactly once to one observed status or to missing-report outcomes. `INCOMPLETE`, `NOT CHECKED`, and missing reports are not successful checks.

| Status | Count | Denominator / coverage | Notes |
| --- | ---: | ---: | --- |
| PASS |  |  |  |
| WARN |  |  |  |
| FAIL |  |  |  |
| INCOMPLETE |  |  |  |
| NOT CHECKED |  |  |  |
| Missing report/outcome |  |  |  |

`attempt count = PASS + WARN + FAIL + INCOMPLETE + NOT CHECKED + missing report/outcome`. Reconcile this equality for every week and for the cumulative total. Keep check-in submission missingness separate from workflow-attempt missing reports.

## Pilot gate

Define `C` = teams completing all four weeks, `K` = completed teams with an explicit enabled/disabled exit state, and `E` = completed teams explicitly enabled at exit. Unknown exit states stay in `C`, but are excluded from `K` and `E`.

The gate is **not evaluated** unless `C >= 3` and `K >= 3`. Once both minimums hold, the gate is **met** only if `3*E >= 2*C`:

For example, `C=3, K=3, E=2` passes (`6 >= 6`). `C=4, K=3, E=2` fails (`6 < 8`); an unknown exit cannot disappear from `C`. `C=3, K=2` is not evaluated because known exits are insufficient. An opt-out with a known disabled state is included in `K` and `C`, and not in `E`. A stopped response remains in `C` if the team completed four weeks, but not in `K` or `E`. Do not omit a team that opted out or stopped responding to improve retention.

- Completed-team threshold: met / unmet / not evaluated; `C=__; require C >= 3`
- Known-exit threshold: met / unmet / not evaluated; `K=__; require K >= 3`
- Retention threshold: met / unmet / not evaluated; `E=__; C=__; check 3*E >= 2*C`
- Unknown exit states: `C-K=__`
- Overall result: met / unmet / not evaluated

## Reliability and support

- Incomplete runs: count / denominator / unknown:
- Install blockers by redacted category:
- Support effort: total minutes / teams with known effort:
- Safety or privacy incidents: count by redacted category; do not include contents:
- Reasons teams disabled or left, by redacted category:

## Interpretation and limitations

Summarize what teams found useful, confusing, or burdensome using redacted feedback. Separate observed facts from opinions. State the number of teams and missing outcomes. This small volunteer cohort is not representative of all Python teams. The pilot kit itself is not evidence that teams adopted or retained the product.

## Decision and next steps

- Decision: continue / revise / stop / insufficient evidence
- Evidence for the decision:
- Changes proposed for a later stage (do not expand this pilot scope retroactively):
