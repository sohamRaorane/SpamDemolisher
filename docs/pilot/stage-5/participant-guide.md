# SpecOracle Stage 5 pilot: participant guide

## What this pilot is

The four-week pilot checks whether a Python team can install SpecOracle's Stage 4 GitHub Actions workflow, use its pull-request reports, and choose to keep the workflow enabled. Participation is voluntary. A team may pause or leave at any time.

The pilot kit does not send telemetry or upload repository data. Your team keeps its source code, tickets, test output, and full reports in its own repository. If you opt in to the pilot tracker, share only the pseudonymous operational fields listed in the tracker template.

## Before opting in

Confirm that the team:

- uses a Python project with pytest and GitHub Actions;
- has a maintainer who can install and disable the workflow;
- has reviewed the [Stage 4 installation guide](../../installation/github-actions.md), including its permissions and Docker requirements;
- agrees to the four-week schedule and minimal manual check-ins; and
- will not put names, email addresses, repository names, source, tickets, full reports, or secrets in the pilot tracker.

The Stage 4 workflow evaluates same-repository pull requests targeting `main`. Fork pull requests are reported as `NOT CHECKED`. Manual dispatch is not supported. An incomplete check is not a pass. Review each result with the report and existing project checks.

## Opt in and onboarding

The project owner assigns a pseudonymous team ID. Record that ID only; keep any private mapping outside this repository and do not put it in the tracker. The owner records the opt-in date and the team confirms the installation checklist before the pilot clock starts.

Follow the [onboarding checklist](onboarding-checklist.md). Keep the workflow in a test or low-risk repository if the team prefers. Do not add credentials or repository content to the pilot kit.

## Four-week schedule

1. **Onboarding:** install the workflow and record whether the first eligible pull request produced a usable report.
2. **Weeks 1–3:** complete one short [weekly check-in](weekly-check-in.md) each week. Report counts by status if convenient; do not attach the reports.
3. **Week 4:** complete the [exit review](exit-review.md), including whether the workflow is still enabled.

If a check is `INCOMPLETE`, `NOT CHECKED`, or missing, report that status as-is. It does not count as a successful check. A missing response is unknown, not PASS.

## Support and incidents

For a blocker, share the pseudonymous team ID, the status, a short description, and the step where it occurred through the support channel the project owner provides. Do not send source code, tickets, logs, full reports, screenshots containing identifiers, or secrets. If a secret was exposed, remove or rotate it using your normal process and report only that a secret was exposed.

For a suspected unsafe permission or unexpected data exposure, disable the workflow and notify the project owner with a redacted description. The owner should record the incident category and outcome without copying customer content into this repository.

## Pause, disable, or leave

You may stop check-ins or leave the pilot without penalty. To pause evaluation, disable the workflow in your repository's Actions settings. To remove it, delete the workflow file following your team's review process. Record the observed enabled state and reason in the exit review if you are willing. Do not keep a team in the denominator as enabled after it has disabled the workflow.

## Data handling

The tracker is manual and opt-in. It asks for a pseudonymous team ID, dates or week numbers, counts, status categories, support effort, and enabled/disabled/unknown state. It must not contain names, email addresses, repository identifiers, source, tickets, full reports, secrets, or free-text details that reveal them. Keep any raw reports locally in the team's own repository and share none through the pilot kit.

The project owner uses the aggregate template to report denominators and missing values. Teams can request that their submitted tracker row be removed before the aggregate is finalized; the owner should then recompute the denominators and label the missing outcome unknown.

## What counts as the pilot gate

The proposed gate requires at least **3 completed teams** and at least **2/3 of completed teams still enabled at exit**. The enabled fraction is `completed teams enabled at exit / completed teams with a known exit state`. Missing exit states remain unknown and are shown separately. The pilot result is not established until real teams participate; preparing this guide does not complete Stage 5.
