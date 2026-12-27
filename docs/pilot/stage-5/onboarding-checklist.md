# Stage 5 pilot onboarding checklist

Use this checklist with one pseudonymous team ID. Do not enter a team name, repository name, contact details, source, ticket, report, or secret.

## Opt-in and readiness

- [ ] The team has voluntarily agreed to the four-week pilot and understands it can stop at any time.
- [ ] A maintainer can install and disable a GitHub Actions workflow.
- [ ] The project is Python-based, uses pytest, and has Docker available to the GitHub-hosted workflow.
- [ ] The team has reviewed the [participant guide](participant-guide.md) and the Stage 4 [installation guide](../../installation/github-actions.md).
- [ ] The team understands that same-repository pull requests targeting `main` are evaluated; fork pull requests are `NOT CHECKED`; manual dispatch is unsupported.
- [ ] The project owner has assigned a pseudonymous team ID and stored any private mapping outside this repository.

## Installation

- [ ] Follow the Stage 4 installation guide in the team's own repository.
- [ ] Review workflow permissions and the workflow file before enabling it.
- [ ] Confirm no customer credentials or unrelated secrets are added to the workflow or pilot tracker.
- [ ] Enable the workflow using the team's normal review and change process.

## First eligible pull request

- [ ] Open or update a same-repository pull request targeting `main`.
- [ ] Confirm the expected workflow run appears.
- [ ] Read the report status and checked revision.
- [ ] Record only the status category, whether a report was usable, and a short blocker category if needed. Do not copy the report.
- [ ] If the result is `INCOMPLETE` or `NOT CHECKED`, follow the report/guide instructions and record it as incomplete or not checked, not as a pass.
- [ ] If no report appears, record the first failing setup step or `unknown`; do not guess.

## Start the four-week clock

- [ ] Record onboarding completion week/date and first-run state in the tracker.
- [ ] Confirm the team knows how to pause, disable, or remove the workflow.
- [ ] Schedule one manual weekly check-in for each of the next three weeks and one exit review in week four.

## Safe support path

- [ ] For help, send only the pseudonymous team ID, status, and redacted step description through the project owner's provided support channel.
- [ ] Never attach source code, tickets, logs, full reports, screenshots with identifiers, or secrets.
- [ ] If a secret was exposed, rotate or remove it using the team's normal process and report only the exposure category.
