# Stage 5 pilot evaluation report template

> Template only. No pilot results have been collected. Do not publish this as evidence until the user recruits teams and records opt-in outcomes.

## Cohort and period

- Pilot period (four weeks):
- Number of teams opted in (target 3–5): **__/__**
- Number that started onboarding: **__/ opted-in teams**
- Number with an exit review: **__/ opted-in teams**
- Number that completed four weeks: **__/ opted-in teams**
- Missing or withdrawn team outcomes: list pseudonymous IDs only; explain which denominator is affected.

## Onboarding and operation

| Measure | Numerator | Denominator | Result | Unknown/missing |
| --- | ---: | ---: | ---: | ---: |
| Installed |  | Teams opted in |  |  |
| First eligible run reported |  | Teams opted in |  |  |
| Team completed four weeks |  | Teams opted in |  |  |
| Team with known exit state |  | Teams opted in |  |  |
| Enabled at exit |  | Teams completed |  |  |
| Disabled at exit |  | Teams completed |  |  |
| Unknown exit state |  | Teams completed |  |  |

## Check results

Report check counts by status with an explicit denominator. `INCOMPLETE`, `NOT CHECKED`, and missing reports are not successful checks.

| Status | Count | Denominator / coverage | Notes |
| --- | ---: | ---: | --- |
| PASS |  |  |  |
| WARN |  |  |  |
| FAIL |  |  |  |
| INCOMPLETE |  |  |  |
| NOT CHECKED |  |  |  |
| Unknown or unreported |  |  |  |

## Pilot gate

The gate is **met** only if:

1. at least **3 teams completed** the four-week pilot; and
2. at least **two thirds** of completed teams were known to be still enabled at exit.

Calculate `enabled fraction = teams known enabled at exit / teams completed`. Unknown exit states remain in the completed-team denominator and do not count in the enabled numerator; show their count separately (for example, `2 enabled / 3 completed = 66.7%, 1 unknown`). If fewer than three teams completed, record the gate as **not evaluated**. If the completed-team threshold is met but retention is below two thirds, record **unmet**. Do not omit a team that opted out or stopped responding to improve the result.

- Completed-team threshold: met / unmet; `__/3 minimum`
- Retention threshold: met / unmet / unknown; `enabled __ / completed __; unknown exit __`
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
