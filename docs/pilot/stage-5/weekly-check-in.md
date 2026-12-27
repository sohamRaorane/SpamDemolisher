# Stage 5 pilot weekly check-in

Complete once per week for four weeks. Use the pseudonymous team ID only. Do not attach code, tickets, logs, screenshots, or reports.

## Record

- Pseudonymous team ID:
- Pilot week: 1 / 2 / 3 / 4
- Check-in submitted: yes / no
- Workflow installation state: installed / blocked / not yet installed / unknown
- Workflow currently enabled: yes / no / unknown
- Eligible same-repository pull requests checked this week: integer / unknown
- Counts by report status (each integer or unknown):
  - PASS:
  - WARN:
  - FAIL:
  - INCOMPLETE:
  - NOT CHECKED:
- Were any reports unusable or missing? yes / no / unknown
- Incomplete or missing run count: integer / unknown
- Main blocker category, if any: installation / permissions / Docker / report clarity / runtime / other-redacted / none / unknown
- Support effort this week: minutes / unknown

## Short questions

1. Could the team understand what action to take from the report? yes / partly / no / unknown
2. Did the workflow interrupt normal pull request work? no / minor / major / unknown
3. What was the most useful part? Answer in one redacted sentence; do not name a repository, person, ticket, or code detail.
4. What should be improved? Answer in one redacted sentence; do not include customer content or secrets.
5. Does the team want to continue for the next week? yes / no / unsure

If the team did not submit a check-in, enter `unknown` for its fields in the tracker. Do not infer status from silence.

## Tracker field rules

- `team_id`: pseudonymous identifier only. `pilot_start_week`: ISO week such as `2027-W03`.
- `onboarding_state`: `installed`, `blocked`, `not_installed`, or `unknown`.
- `first_run_status` and each weekly status count refer to exactly one of `PASS`, `WARN`, `FAIL`, `INCOMPLETE`, `NOT CHECKED`, or `unknown`. Status-count columns accept a nonnegative integer or the literal `unknown`; use zero only when the team confirmed there were no results of that status.
- Check-in, enabled, exit-review, and completed fields accept `yes`, `no`, or `unknown`. `enabled_at_exit` describes the workflow state at the actual exit review; it is `unknown` when no reliable exit observation exists.
- `exit_reason_category` accepts the categories in the exit review or `unknown`. `support_minutes` accepts a nonnegative integer or `unknown`.
- Missing/blank values are unreported and must be treated as unknown during analysis. Never convert them to zero, `no`, or PASS.
