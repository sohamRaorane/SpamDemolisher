# Stage 4: Easy install

## Problem

SpecOracle's current GitHub workflow is a demo rather than a repeatable setup for a new team. Stage 4 should let a Python team install and configure the supported GitHub Actions demo in its own GitHub repository without help, while explaining permissions, Docker requirements, and incomplete results clearly.

## Users

Small Python teams using GitHub Actions, pytest, and GitHub-hosted repositories.

## In scope

- A documented, copyable GitHub Actions setup for the supported Stage 3 review flow.
- A minimal setup path that names required permissions, repository settings, supported pull requests, and prerequisites.
- Safe handling of forked pull requests and credentials, with no secrets passed into code-under-test execution.
- Clear setup validation and troubleshooting for missing configuration, Docker/sandbox failures, and unsupported changes.
- A synthetic first-user acceptance exercise that starts from a clean repository and verifies the user can install, configure, and run one review without maintainer intervention.

## Out of scope

- Billing, hosted service, installation marketplace, organization-wide administration, or multi-tenant infrastructure.
- New language or adapter support, new review behavior, provider changes, or relaxing sandbox boundaries.
- Automatically granting repository permissions or writing to customer repositories outside the documented GitHub Actions run.
- Claiming universal PR support; unsupported and skipped changes remain disclosed.
- Changing prior roadmap outcomes or existing milestone `passes` fields.

## Design

- Begin with the current GitHub Actions demo workflow and Stage 3 CLI contracts; preserve the existing local-first execution model.
- Use least-privilege permissions and document each permission's purpose.
- The approved-plan replay demo requires no provider credential. Do not grant fork PR runs access to tokens or sandbox execution.
- Keep customer configuration explicit and reviewable. Avoid requiring a hosted account or new dependency unless a separately approved design demonstrates it is necessary.
- Exercise setup from a clean synthetic repository using only the documented steps, then run the normal Stage 3 review command and inspect the report.

## Failure cases

- Missing or malformed configuration: stop before execution and show the exact setting to fix.
- Missing required configuration: report INCOMPLETE without exposing supplied values.
- Fork PR: report NOT CHECKED before checkout, token-bearing fetch, or sandbox setup.
- Docker/sandbox unavailable: report INCOMPLETE and identify the prerequisite.
- Unsupported or non-behavior changes: retain the existing NOT CHECKED/unsupported disclosure.
- Setup succeeds but review evidence is partial: preserve the honest Stage 3 status; setup success must not imply review success.

## Acceptance criteria

- [ ] A first-time user can configure the supported GitHub Actions flow from the instructions alone in a clean synthetic repository.
- [ ] The guide lists every required repository setting, permission, prerequisite, and supported event with its purpose, and clearly says replay needs no provider secret.
- [ ] A least-privilege permission review records why each workflow permission is needed; no credential reaches sandboxed PR code.
- [ ] Fork behavior is tested and documented as NOT CHECKED before any credential-bearing or execution step.
- [ ] A good synthetic PR produces the expected report; a known defect produces FAIL; missing configuration and unavailable sandbox produce INCOMPLETE.
- [ ] Unsupported and skipped changes remain visible and are never silently treated as PASS.
- [ ] Setup instructions and workflow validation are exercised from a clean checkout without maintainer-only steps.
- [ ] Full tests, lint, format, type, compile, and diff checks pass; independent review finds no unresolved serious findings.
- [ ] Stage 1 remains `revise`; no existing milestone `passes` field changes.

## First-release operating contract

- The initial GitHub Actions path supports pull requests whose head repository is the same repository as the base. Fork pull requests are visibly `NOT CHECKED`; the workflow must make that decision before any step that can access provider credentials or PR execution infrastructure.
- The workflow runs from a protected base revision, fetches and verifies exact base/head commit SHAs, and never checks out PR-controlled files on the runner. PR code and generated tests run only in the existing restricted Docker sandbox.
- Provider credentials, GitHub tokens, host credential mounts, and the Docker socket are not mounted into the sandbox. The initial result is published in the Actions job summary and does not need PR write permission.
- The install guide names the Stage 3 revision/source, reviewer-owned ticket and approved-plan source, Docker image build, event support, report destination, and how PASS/WARN/FAIL/NOT CHECKED/INCOMPLETE map to the Actions job outcome. The replay path requires no provider secret.

## Approval status

Approved by the user on 2026-12-27 after GPT-6.2-Sol medium review. The user selected same-repository pull request runs with fork PRs reported NOT CHECKED. The workflow update is explicitly authorized.
