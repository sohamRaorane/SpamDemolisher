# Stage 5 pilot exit review

Complete at the end of week four, or when a team leaves early, only while the team's active opt-in permits collection. This form records week-four and cumulative counts once; do not copy week-four counts into a weekly check-in. For an early exit, record only outcomes observed by that date and leave unobserved future-week fields unknown, not zero. Record early exits as attrition; only teams that complete all four weeks are eligible for the `C`, `K`, and `E` pilot gate. Use the pseudonymous team ID only. Do not attach source, tickets, logs, full reports, screenshots, secrets, or contact information.

## Outcome fields

- Pseudonymous team ID:
- Exit review completed: yes / no
- Pilot completed: yes / no / unknown
- Workflow enabled at exit: yes / no / unknown
- If disabled or leaving early, reason category: installation / permissions / reliability / report usefulness / workload / policy / other-redacted / prefer-not-to-say / unknown
- Number of weekly check-ins submitted: integer from 0 to 3 / unknown
- Onboarding workflow attempts: integer / unknown
- Onboarding outcomes (each integer or unknown): PASS / WARN / FAIL / INCOMPLETE / NOT CHECKED
- Onboarding missing-report count: integer / unknown
- Workflow attempts with an observed report across the pilot: integer / unknown
- Workflow attempts during week 4: integer / unknown
- Week-four observed status counts: PASS / WARN / FAIL / INCOMPLETE / NOT CHECKED (each integer or unknown)
- Week-four missing-report count: integer / unknown
- Cumulative attempts across onboarding and weeks 1–4: integer / unknown
- Cumulative observed status counts: PASS / WARN / FAIL / INCOMPLETE / NOT CHECKED (each integer or unknown)
- Cumulative missing-report count: integer / unknown
- Support effort across the pilot: minutes / unknown

## Questions

1. Did the team keep the workflow enabled through the end of the pilot? yes / no / unknown
2. Would the team keep it enabled after the pilot? yes / no / unsure
3. What most influenced that decision? Answer briefly without identifying repository, person, ticket, code, or secret.
4. Which result types were clear or unclear? PASS / WARN / FAIL / INCOMPLETE / NOT CHECKED / not observed / unknown.
5. Did any safety or privacy concern occur? no / yes-redacted-category / unknown. Do not include the content of an exposure.
6. What single change would most improve use? One redacted sentence.

For an early exit, record the observed state only as attrition information; it never contributes to `C`, `K`, or `E`. `C` includes only teams completing the full four weeks. Among those completers, a non-response or unknown week-four state stays in `C` but not in known-exit count `K` or enabled count `E`. The retention gate is not evaluated unless `C >= 3` and `K >= 3`; if both hold it is met only when `3*E >= 2*C`. A non-response cannot improve retention by shrinking `C`.

Check reconciliation: one attempt is one `pull_request_target` workflow attempt per Actions run for `opened`, `synchronize`, or `reopened` pull requests targeting `main`. Fork and explicitly recorded out-of-target attempts are `NOT CHECKED`; manual dispatch is unsupported. Onboarding starts at installation and ends when the four-week clock starts; do not count an attempt in both onboarding and week 1. Each attempt maps to one observed status or one missing-report outcome. For onboarding, each week, and cumulative totals, `attempts = PASS + WARN + FAIL + INCOMPLETE + NOT CHECKED + missing reports`. Cumulative totals include onboarding plus weeks 1–4 exactly once. `first_run_outcome` records only the first eligible same-repository onboarding attempt to a `main` PR and is not added again to these counts; fork and out-of-target attempts remain in the counters but are skipped for this field.

Collection requires active opt-in. Stop collecting on withdrawal. Honor a deletion request by removing the raw tracker row. Keep a known opt-out in aggregate attrition only if the participant explicitly agreed that a non-attributable aggregate may remain; otherwise remove it and report the resulting unknown count. Aggregate reports suppress small cells, but do not promise anonymity for a cohort of 3–5 teams.
