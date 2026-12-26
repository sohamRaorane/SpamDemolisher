# Phase 5: Deliver reviews through GitHub

## Problem

SpecOracle can now produce ticket, regression and mutation evidence locally, but it does not yet deliver a current review through GitHub. Phase 5 adds a trusted worker and a narrowly scoped publisher so approved reviews can be run and presented without executing PR-controlled configuration or exposing credentials to evaluated code.

## Users

- Repository maintainers who want a review summary on an approved pull request.
- Operators who install, monitor and recover the trusted worker.

## In scope

- Manual dry runs against an explicitly allowlisted repository and approved demo pull request.
- An installed trusted worker that polls outbound for approved jobs and binds each job to repository, PR, base revision, head revision, ticket digest and policy version.
- Separate fetch, local inference, isolated execution and publishing stages. PR-controlled workflow/configuration cannot change the approved review policy.
- A narrowly scoped publisher as the only component with approved GitHub write access.
- Markdown sanitization and output limits; private prompts, provider logs, credentials and raw sensitive data are excluded from published output.
- Rechecking PR head and ticket digest immediately before publish; idempotent event deduplication; obsolete-job cancellation; restart recovery; explicit worker, job and publish states.
- A review summary with scope, unresolved requirements, strongest reproduced example, mutation counts and a local replay route.
- Setup and worker commands only after the workflow is proven and its public interface is approved.

## Out of scope

- Accepting untrusted-fork jobs before a separate security review.
- Giving the worker or evaluator GitHub write credentials, running PR-controlled configuration, or sending credentials into Docker.
- Automatic merge, approval votes, check-run success claims while the worker is offline, or changing branch protection.
- Public installation or broad repository rollout before the allowlisted manual dry run passes.
- New model roles or changes to test-plan schemas without separate approval.

## Design

Use a trusted outbound-polling worker to claim only server-approved jobs. Validate the allowlist and immutable job identity before fetching source. Keep inference and sandbox execution credential-free. Return bounded structured evidence to a publisher process that has the minimum approved GitHub permission. Before publishing, re-read the PR head and ticket digest; discard or mark obsolete any result that no longer matches. Deduplicate repeated deliveries by stable event/job identity and update one summary per review. Persist enough state to recover interrupted work and distinguish queued, running, complete, incomplete, obsolete, and publish-failed outcomes. Treat offline workers as unavailable, never as successful checks.

## Failure cases

- Repository or PR is not allowlisted, or a fork is untrusted: reject before checkout or execution.
- Job identity, policy version, ticket digest or revisions are missing or inconsistent: reject and record a bounded reason.
- Duplicate event arrives: reuse or update the existing job without creating a duplicate review summary.
- PR head or ticket changes during execution: cancel or mark the result obsolete; do not publish it as current.
- Worker restarts during a job: resume safely or mark incomplete without duplicating execution or publication.
- Sandbox, provider, or evidence collection fails: preserve collected evidence, mark review incomplete, and return nonzero.
- Output is oversized or contains unsafe Markdown/private data: sanitize and truncate within documented limits or fail closed.
- Publisher lacks permission or GitHub rejects the update: report publish failure separately from test/review outcome; retry idempotently where safe.
- Worker is offline: show unavailable/pending state and never report a successful check.

## Acceptance criteria

- [ ] An allowlisted manual dry run binds evidence to the exact repository, PR, base, head, ticket digest and policy version; unallowlisted/fork input is rejected before execution.
- [ ] PR-controlled configuration cannot modify the policy, gain credentials, or execute outside the restricted sandbox.
- [ ] Only the publisher has the approved minimal GitHub write access; secrets do not enter inference or Docker environments.
- [ ] Repeating the same event produces one current summary; a head or ticket change during execution prevents stale evidence from being published as current.
- [ ] A restart during each persisted stage resumes safely or records incomplete/obsolete state without duplicate publication.
- [ ] Offline worker, failed inference/sandbox, and failed publish are distinguishable; incomplete evidence never becomes a successful check.
- [ ] Published Markdown is sanitized and bounded, excludes private prompts/logs, and includes the approved summary fields and local replay route.
- [ ] The demo gate verifies duplicate delivery, a new commit during execution, restart recovery, credential isolation from Docker, and separate failed-publish reporting.
- [ ] Setup and worker commands are documented only after the workflow and user-approved public interface pass the gate.

## Approval status

Approved by the user on 2026-12-24. Scope: the Phase 5 manual allowlisted GitHub delivery workflow above, using the existing demo PR [#8](https://github.com/sohamRaorane/SpamDemolisher/pull/8) in `sohamRaorane/SpamDemolisher` and minimal GitHub write access. PR refs must be read at job time; the currently observed base SHA is historical and is not a fixed acceptance ref. Publishing stays behind the approved publisher boundary.
