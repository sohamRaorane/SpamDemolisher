# Stage 5 pilot evaluation report template

> Template only. No pilot results have been collected. Do not publish this as evidence until the user recruits teams and records opt-in outcomes.

## Cohort and period

- Pilot period (four weeks):
- Number of teams opted in (target 3–5): **__/__**
- Number that started onboarding: **__/ opted-in teams**
- Number with an exit review: **__/ opted-in teams**
- Number that completed four weeks: **__/ opted-in teams**
- Withdrawals and early exits: report separately as attrition; they are excluded from `C`, `K`, and `E` even when a disabled state is known. Report affected denominators. Do not retain attributable details after a deletion request. Retain a known opt-out only as an agreed non-attributable aggregate; otherwise report the resulting unknown/attrition count.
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

For “First eligible run reported,” count teams whose first same-repository `main` pull-request attempt during onboarding produced an observed report status. A reported `NOT CHECKED` result counts as a report; `MISSING_REPORT`, `NO_ELIGIBLE_ATTEMPT`, and `UNKNOWN` do not. Disclose unknown outcomes separately.

## Check-in completion

Count one expected check-in for each of weeks 1–3 during which a team's consent was active. Weeks after withdrawal are not expected. If consent timing or submission state is unknown, report the unresolved opportunity count separately rather than treating it as submitted or silently omitting it. Report submitted check-ins separately from missing check-ins; a missing check-in is not a missing workflow report.

- Expected check-ins (denominator): __
- Submitted check-ins: __
- Missing check-ins: __
- Check-in opportunities with unknown submission state: __

## Check results

One attempt is one `pull_request_target` workflow attempt per GitHub Actions run for `opened`, `synchronize`, or `reopened` pull requests targeting `main`. The workflow evaluates only its configured target and needs reviewer-owned ticket/approved plan inputs, target-specific implementation/tests, and sandbox configuration; starting an event does not mean all changed functions were checked. Fork and explicitly recorded out-of-target attempts are `NOT CHECKED`; manual dispatch is unsupported. Each attempt contributes exactly once to one observed status or to missing-report outcomes. `INCOMPLETE`, `NOT CHECKED`, and missing reports are not successful checks.

`N` is the total workflow-attempt denominator across onboarding and weeks 1–4. Include every known attempt exactly once; disclose any period with unknown counts rather than treating it as zero. If any period is unknown, label `N` as partial and mark the outcome shares incomplete; do not present it as full coverage. Each outcome below uses `N` as its denominator.

| Outcome | Count | Denominator | Notes |
| --- | ---: | ---: | --- |
| Total workflow attempts (`N`) |  | All attempts across onboarding and weeks 1–4 |  |
| PASS |  | `N` |  |
| WARN |  | `N` |  |
| FAIL |  | `N` |  |
| INCOMPLETE |  | `N` |  |
| NOT CHECKED |  | `N` |  |
| Missing report/outcome |  | `N` |  |

For each period, `attempts = PASS + WARN + FAIL + INCOMPLETE + NOT CHECKED + missing report/outcome`. Reconcile onboarding, each week, and the cumulative total. Keep check-in submission missingness separate from workflow-attempt missing reports.

## Pilot gate

Define `C` = teams completing all four weeks, `K` = four-week completers with an explicit enabled/disabled state recorded at the week-four exit review, and `E` = four-week completers explicitly enabled at that review. Only four-week completers enter `C`, `K`, or `E`. Early withdrawals and other early exits are reported separately as attrition and never enter the gate, even when disabled at early exit. Unknown week-four states stay in `C`, but are excluded from `K` and `E`.

The gate is **not evaluated** unless `C >= 3` and `K >= 3`. Once both minimums hold, the gate is **met** only if `3*E >= 2*C`:

For example, `C=3, K=3, E=2` passes (`6 >= 6`). `C=4, K=3, E=2` fails (`6 < 8`); an unknown exit cannot disappear from `C`. `C=3, K=2` is not evaluated because known week-four exits are insufficient. A team that opts out before completing all four weeks is attrition, not a member of `C`, `K`, or `E`. A four-week completer with an explicit disabled state at the week-four review is included in `C` and `K`, but not `E`. A stopped response remains in `C` if the team completed four weeks, but not in `K` or `E`. Do not omit a four-week completer that opted out or stopped responding to improve retention.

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
