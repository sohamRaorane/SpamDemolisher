# SpecOracle Stage 5 pilot: participant guide

## What this pilot is

The four-week pilot checks whether a Python team can install SpecOracle's Stage 4 GitHub Actions workflow, use its pull-request reports, and choose to keep the workflow enabled. Participation is voluntary. A team may pause or leave at any time.

The pilot kit does not send telemetry or upload repository data. The project owner must have your active opt-in before collecting any check-ins. At opt-in, choose whether the project owner may retain a non-attributable aggregate count of a known opt-out; this choice is separate from joining the pilot. Your team keeps its source code, tickets, test output, and full reports in its own repository. If you opt in to the pilot tracker, share only the pseudonymous operational fields listed in the tracker template. You can withdraw at any time; withdrawal stops new collection. You may request deletion of the team's raw tracker row. If you previously consented to aggregate retention, only the non-attributable aggregate opt-out count may remain; otherwise that outcome becomes unknown in the report.

## Before opting in

Confirm that the team:

- uses a Python project with pytest and GitHub Actions;
- has a maintainer who can install and disable the workflow;
- has reviewed the [Stage 4 installation guide](../../installation/github-actions.md), including its permissions and Docker requirements;
- agrees to the four-week schedule and minimal manual check-ins; and
- will not put names, email addresses, repository names, source, tickets, full reports, or secrets in the pilot tracker.

The Stage 4 workflow can start for `opened`, `synchronize`, or `reopened` same-repository pull requests targeting `main`. That event does not mean every changed function was evaluated: the demo evaluates only its configured target and requires reviewer-owned ticket/approved-plan inputs, target-specific implementation/tests, and the configured sandbox image. Fork pull requests are reported as `NOT CHECKED`. Manual dispatch is not supported. An incomplete check is not a pass. Review each result with the report and existing project checks.

## Opt in and onboarding

The project owner assigns a pseudonymous team ID. Record that ID only; keep any private mapping outside this repository and do not put it in the tracker. The owner records the opt-in date and the team confirms the installation checklist before the pilot clock starts.

Follow the [onboarding checklist](onboarding-checklist.md). Keep the workflow in a test or low-risk repository if the team prefers. Do not add credentials or repository content to the pilot kit.

## Four-week schedule

1. **Onboarding:** install the workflow, complete the configured-target preflight, and record whether the first eligible same-repository pull request targeting `main` produced a usable report. Fork and out-of-target attempts are still counted in onboarding totals but do not determine this first-run measure.
2. **Weeks 1–3:** complete one short [weekly check-in](weekly-check-in.md) each week. Report workflow-attempt counts by status; do not attach reports.
3. **Week 4:** record week-four counts and the final enabled state once in the [exit review](exit-review.md). Do not duplicate week-four counts in a weekly check-in.

If a check is `INCOMPLETE`, `NOT CHECKED`, or missing, report that status as-is. It does not count as a successful check. A missing response is unknown, not PASS.

## Support and incidents

For a blocker, share the pseudonymous team ID, the status, a short description, and the step where it occurred through the support channel the project owner provides. Do not send source code, tickets, logs, full reports, screenshots containing identifiers, or secrets. If repository content is shared accidentally, remove or redact the message or attachment where possible, ask the project owner or channel operator to delete retained copies, and do not resend it; provide a short redacted summary instead. If a secret was exposed, remove or rotate it using your normal process and report only that a secret was exposed.

For a suspected unsafe permission or unexpected data exposure, disable the workflow and notify the project owner with a redacted description. The owner should record the incident category and outcome without copying customer content into this repository.

## Pause, disable, or leave

You may stop check-ins or leave the pilot without penalty. To pause evaluation, disable the workflow in your repository's Actions settings. To remove it, delete the workflow file following your team's review process. Record the observed enabled state and reason in the exit review if you are willing. Do not keep a team in the denominator as enabled after it has disabled the workflow.

## Data handling

The tracker is manual and opt-in. It asks for a pseudonymous team ID, dates or week numbers, counts, status categories, support effort, and enabled/disabled/unknown state. It must not contain names, email addresses, repository identifiers, source, tickets, full reports, secrets, or free-text details that reveal them. Keep any raw reports locally in the team's own repository and share none through the pilot kit.

The project owner uses the aggregate template to report denominators and missing values. Teams can request that their submitted tracker row be removed; the owner should remove it, recompute denominators, and report any resulting attrition/unknown count. A known opt-out remains in the aggregate as disabled only where the participant separately consented to retaining that non-attributable fact. The cohort is only 3–5 teams, so aggregation does not guarantee anonymity; suppress cells smaller than 3 and never publish attributable quotes.

## What counts as the pilot gate

Use `C` for four-week completed teams, `K` for completed teams with an explicit enabled/disabled exit state, and `E` for completed teams explicitly enabled at exit. The gate is not evaluated unless `C >= 3` and `K >= 3`; then it is met only if `3*E >= 2*C`. Unknown exit states stay in `C`, not `K` or `E`, so they cannot improve the retention fraction. Show opt-outs as disabled when known. Explain any deletion-request impact without preserving attributable details. Aggregated reporting suppresses small cells, but the 3–5 team cohort is small and cannot be promised anonymous. The pilot result is not established until real teams participate; preparing this guide does not complete Stage 5.
