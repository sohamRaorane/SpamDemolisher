# Stage 5 pilot weekly check-in

Complete only for weeks 1, 2, and 3, and only while the team has active opt-in. Week 4's counts are recorded once in the exit review, not here. Use the pseudonymous team ID only. Do not attach code, tickets, logs, screenshots, or reports.

## Record

- Pseudonymous team ID:
- Pilot week: 1 / 2 / 3
- Check-in submitted: yes / no
- Workflow installation state: installed / blocked / not yet installed / unknown
- Workflow currently enabled: yes / no / unknown
- `pull_request_target` workflow attempts this week: integer / unknown
- Observed report outcomes this week (each integer or unknown):
  - PASS:
  - WARN:
  - FAIL:
  - INCOMPLETE:
  - NOT CHECKED:
- Missing-report outcomes this week: integer / unknown
- Main blocker category, if any: installation / permissions / Docker / report clarity / runtime / other-redacted / none / unknown
- Support effort this week: minutes / unknown

## Short questions

1. Could the team understand what action to take from the report? yes / partly / no / unknown
2. Did the workflow interrupt normal pull request work? no / minor / major / unknown
3. What was the most useful part? Answer in one redacted sentence; do not name a repository, person, ticket, or code detail.
4. What should be improved? Answer in one redacted sentence; do not include customer content or secrets.
5. Does the team want to continue for the next week? yes / no / unsure

One attempt means one `pull_request_target` workflow attempt per GitHub Actions run for an `opened`, `synchronize`, or `reopened` pull request targeting `main`. Count a fork attempt that runs as `NOT CHECKED`. If an out-of-target attempt is recorded, count it as `NOT CHECKED`; do not count a pull request event that never started a workflow run. Manual dispatch is unsupported. Each attempt contributes exactly one to one of the five observed statuses or to missing-report outcomes. `attempts = PASS + WARN + FAIL + INCOMPLETE + NOT CHECKED + missing reports`; totals must reconcile. If the team did not submit a check-in, enter `unknown` for its fields. Do not infer status from silence.

## Tracker field rules

- `team_id`: pseudonymous identifier only. `pilot_start_week`: ISO week such as `2027-W03`.
- `consent_state`: `active`, `withdrawn`, or `not_started`; `aggregate_opt_out_consent`: `yes`, `no`, or `unknown`. `opt_in_week` and `withdrawal_week` use ISO week or `unknown`. Do not collect check-in fields unless consent is active.
- `onboarding_state`: `installed`, `blocked`, `not_installed`, or `unknown`.
- The onboarding period starts at installation and ends when the four-week pilot clock starts; do not count an attempt in both onboarding and week 1. `onboarding_attempts`, weekly `*_attempts`, and week-four `*_attempts` are nonnegative integers or `unknown`. Each attempt is exactly one run defined above. Onboarding outcome counters and weekly/week-four status-count columns refer to `PASS`, `WARN`, `FAIL`, `INCOMPLETE`, or `NOT CHECKED`. Counters accept a nonnegative integer or `unknown`; use zero only when the team confirmed there were no results of that outcome. Every period must satisfy `attempts = PASS + WARN + FAIL + INCOMPLETE + NOT CHECKED + missing_report`. Cumulative counts equal onboarding plus weeks 1–4 exactly once.
- `onboarding_missing_report`, weekly `*_missing_report`, and week-four `*_missing_report` are nonnegative integers or `unknown`; they are disjoint from observed statuses. Missing reports are not a sixth observed report status.
- `first_run_outcome` records only the first eligible onboarding attempt: a same-repository pull request targeting `main` with an `opened`, `synchronize`, or `reopened` event. Fork and out-of-target attempts are skipped for this field but remain in the onboarding counters. It is not added again to those counters. Use `PASS`, `WARN`, `FAIL`, `INCOMPLETE`, `NOT CHECKED`, `MISSING_REPORT`, `NO_ELIGIBLE_ATTEMPT`, or `UNKNOWN`. Use `MISSING_REPORT` when that first eligible attempt has no report, `NO_ELIGIBLE_ATTEMPT` when onboarding had no eligible attempt, and `UNKNOWN` when the first eligible outcome cannot be established.
- Check-in, enabled, exit-review, and completed fields accept `yes`, `no`, or `unknown`. `enabled_at_exit` describes the state at the actual exit review; it is `unknown` when no reliable observation exists. Use it in the C/K/E gate only when `completed=yes` and the state was recorded at the week-four review. For an early exit, it is attrition information only and cannot contribute to C, K, or E.
- `exit_reason_category` accepts the categories in the exit review or `unknown`. `support_minutes` accepts a nonnegative integer or `unknown`.
- Missing/blank values are unreported and must be treated as unknown during analysis. Never convert them to zero, `no`, or PASS. Stop collecting new fields as soon as active opt-in is withdrawn. Honor deletion requests for the raw tracker row; if the participant separately consented to retention of a non-attributable aggregate opt-out count, preserve only that aggregate. Otherwise remove the row and report the resulting attrition/unknown count without identifiable details. Suppress aggregate cells smaller than 3; do not promise anonymity for this small cohort.
