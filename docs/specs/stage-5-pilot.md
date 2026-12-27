# Stage 5: Pilot readiness and feedback

## Problem

Stage 5 asks whether 3–5 Python teams can install SpecOracle, use it in their normal pull request workflow, and choose to keep it enabled. The repository has no Stage 5 pilot protocol or participant materials yet. No pilot teams have been arranged, so the project cannot claim the product outcome until the user recruits teams and runs the pilot.

## Users

- The project owner, who will recruit teams, support the pilot, and decide whether the product is ready to continue.
- Volunteer Python teams using GitHub Actions and pytest, who need clear setup, data handling, support, and exit instructions.

## In scope

- Prepare a small, repeatable pilot kit for 3–5 volunteer teams.
- Define a proposed four-week pilot with onboarding, weekly check-ins, and an exit review.
- Provide a participant-facing overview, installation checklist, support/incident instructions, short check-in and exit questions, and a tracking/report template.
- Track only team-submitted, pseudonymous operational facts such as setup completion, check counts by result, incomplete runs, support blockers, and whether the workflow remains enabled.
- Define denominators and treat missing or unreported values as unknown, never as success.
- Keep all collection manual and opt-in. The kit must not add product telemetry or upload source code, tickets, reports, secrets, or personal data.
- State that the pilot outcome is pending until the user runs it with real teams.

## Out of scope

- Recruiting teams or sending invitations on the user's behalf.
- Automatically collecting data from participant repositories or GitHub.
- Storing customer code, tickets, full reports, secrets, names, or contact details in this repository.
- Changing SpecOracle runtime behavior, GitHub permissions, billing, or supported languages.
- Claiming Stage 5 success before at least three teams complete the pilot and provide an end-of-pilot enabled/disabled answer.

## Design

Create a documentation-only pilot kit after this spec is approved. Give each team a pseudonymous identifier selected by the project owner. Teams keep their reports and code in their own repositories; the project owner records only the minimal agreed metrics in the template. Explain how to pause or uninstall the workflow and how to report a blocker without sharing repository contents.

Proposed schedule: four weeks after onboarding. Record one onboarding result, weekly check-ins, and an exit result. The tracking template must show each team's denominator and missing fields. At the end, the project owner summarizes adoption, reliability, support effort, and whether each team kept the workflow enabled. The proposed success gate is at least three completed teams and at least two thirds of those teams still enabled at the exit review. A result below that gate is reported as unmet; it must not be hidden by excluding teams that opted out or stopped responding.

## Failure cases

- Fewer than three teams start or complete the pilot: report the gate as not evaluated or unmet, with the actual count.
- A team cannot install or disables the workflow: record the blocker and the enabled state as observed; do not count the team as a success.
- A check is incomplete or a team does not report a result: record it as incomplete or unknown, not PASS.
- A team shares repository content or secrets while asking for help: the kit instructs them to remove it and provide a redacted summary instead.
- The pilot kit is used with a team that has not opted in: stop collection for that team.

## Acceptance criteria

- [ ] The kit has participant overview, prerequisites and installation checklist, opt-in/data handling and exit instructions, support/incident steps, weekly check-in, exit questions, and a tracking/report template.
- [ ] The tracker contains no fields for names, email addresses, source code, tickets, secrets, or full reports; it uses a pseudonymous team ID.
- [ ] The report template states counts and denominators for participating, completed, enabled, disabled, incomplete, and unknown outcomes.
- [ ] The proposed four-week schedule and two-thirds retention threshold are explicit and can be changed only through an approved spec update.
- [ ] The kit makes clear that real pilot participation and outcomes remain pending until the user recruits 3–5 teams.
- [ ] An independent review finds no P1/P2 issue in data minimization, outcome accounting, or the pilot gate.

## Approval status

Approved by the user on 2026-12-27. Approved scope is preparation of a privacy-conscious pilot kit; the user will recruit teams and run the real pilot. The approved duration is four weeks, with a success threshold of at least three completed teams and at least two thirds still enabled at exit.
