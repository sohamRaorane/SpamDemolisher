# Stage 5 pilot onboarding checklist

Use this checklist with one pseudonymous team ID. Do not enter a team name, repository name, contact details, source, ticket, report, or secret.

The pilot kit adds no telemetry and sends no repository data.

## Opt-in and readiness

- [ ] The team has voluntarily agreed to the four-week pilot and understands it can stop at any time.
- [ ] The project owner has recorded active opt-in before collecting any check-in or tracker fields.
- [ ] The participant has separately chosen whether a non-attributable aggregate count of a known opt-out may be retained.
- [ ] A maintainer can install and disable a GitHub Actions workflow.
- [ ] The project is Python-based, uses pytest, and has Docker available to the GitHub-hosted workflow.
- [ ] The team has reviewed the [participant guide](participant-guide.md) and the Stage 4 [installation guide](../../installation/github-actions.md).
- [ ] The team understands that same-repository pull requests targeting `main` are evaluated; fork pull requests are `NOT CHECKED`; manual dispatch is unsupported.
- [ ] The project owner has assigned a pseudonymous team ID and stored any private mapping outside this repository.

## Installation

- [ ] Follow the Stage 4 installation guide in the team's own repository.
- [ ] Review workflow permissions and the workflow file before enabling it.
- [ ] Confirm no customer credentials or unrelated secrets are added to the workflow or pilot tracker.
- [ ] Confirm the workflow's configured target, reviewer-owned ticket and approved plan, target-specific implementation/tests, and sandbox image/configuration are present. A pull request event can start the workflow, but the demo checks only its configured target; it does not automatically cover every changed function or repository.
- [ ] Enable the workflow using the team's normal review and change process.

## First eligible pull request

- [ ] Open or update a same-repository pull request targeting `main`.
- [ ] Confirm the expected workflow run appears.
- [ ] Read the report status and checked revision.
- [ ] Record only the status category, whether a report was usable, and a short blocker category if needed. Do not copy the report.
- [ ] For every onboarding attempt, record exactly one observed status or one missing-report outcome in the onboarding counters. Set `first_run_outcome` from the first eligible same-repository attempt to a `main` PR; skip fork and out-of-target attempts for this field. It is not an extra count.
- [ ] If the result is `INCOMPLETE` or `NOT CHECKED`, follow the report/guide instructions and record it as incomplete or not checked, not as a pass.
- [ ] Count one attempt per Actions run for each `opened`, `synchronize`, or `reopened` pull request targeting `main`. Include fork/out-of-target attempts when recorded as `NOT CHECKED`; manual dispatch is unsupported.
- [ ] Reconcile attempts to exactly one observed status (`PASS`, `WARN`, `FAIL`, `INCOMPLETE`, `NOT CHECKED`) or one missing-report outcome.
- [ ] If no report appears, record the first failing setup step or `unknown`; do not guess.

## Start the four-week clock

- [ ] Record onboarding completion week/date and first-run state in the tracker.
- [ ] Confirm the team knows how to pause, disable, or remove the workflow.
- [ ] Schedule one manual weekly check-in for each of the next three weeks and one exit review in week four.
- [ ] Stop collecting new fields if the team withdraws. Honor deletion requests for its raw tracker row and record resulting missing/attrition counts without retaining attributable details.

## Safe support path

- [ ] For help, send only the pseudonymous team ID, status, and redacted step description through the project owner's provided support channel.
- [ ] Never attach source code, tickets, logs, full reports, screenshots with identifiers, or secrets.
- [ ] If repository content is shared accidentally, remove or redact the message or attachment where possible, ask the project owner or channel operator to delete retained copies, and do not resend it; provide a short redacted summary instead.
- [ ] If a secret was exposed, rotate or remove it using the team's normal process and report only the exposure category.
