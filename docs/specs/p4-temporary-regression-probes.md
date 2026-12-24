# Phase 4: Temporary regression probes

## Problem

Phase 3 checks a changed revision against ticket clauses and approved plan evidence. It does not directly compare compatible base and head implementations to expose behavior that changed outside an explicit requirement. Reviewers need temporary, deterministic probes that make these differences visible without adding tests to the PR or treating the base as the specification.

## Users

Reviewers comparing a proposed Python change with its base revision.

## In scope

- Select a changed public callable whose base and head interfaces are compatible.
- Freeze deterministic probe inputs, fixtures and seeds outside the evaluated PR.
- Run base and head separately in the same restricted Docker environment.
- Normalize return values and exceptions before comparing observations.
- Classify intended changes, unexplained differences, incompatible interfaces, unstable observations and execution failures.
- Repeat differences before reporting them as confirmed, group repeated examples, and save a minimal local reproduction.
- Preserve ticket, regression and mutation evidence as distinct report sections.

## Out of scope

- Treating base behavior as the desired behavior or as a ticket requirement.
- Adding generated probes or fixtures to the PR under review.
- Expanding the supported language or application boundary.
- Sending repository code or private data to a remote model.
- Changing existing milestone pass flags.

## Design

The probe runner receives committed base/head revisions, a reviewer-approved callable selection, and a bounded set of deterministic probe cases. A case may also carry an expected outcome derived from reviewer-approved ticket evidence; that expectation is independent of the base implementation. This is required for cases such as the shipping boundary at 50, where both the old base and buggy head return `False` even though the approved ticket requires `True`. It validates compatibility before execution and records the normalized input and each revision's outcome without reordering keyword or nested JSON objects. Each revision runs in a separate fresh sandbox with identical limits and fixtures, `PYTHONHASHSEED=0`, and `random.seed(0)` before module import. Evaluated output cannot impersonate the harness result marker. A difference is repeated in fresh runs; only stable differences with a successful replay are surfaced as confirmed. Incompatible APIs, missing functions, flaky outcomes and sandbox failures remain explicit incomplete classifications. Probe evidence is reported separately from ticket compliance and mutation results.

The shipping fixture is the initial acceptance case: base uses the old threshold, the head contains the known `> 50` regression, and a separate deliberately introduced loss at 120 proves the probe can detect an unrelated behavior change. The threshold at 50 is a known regression; 51 is an expected unchanged case. The ticket remains the authority for intended behavior.

## Failure cases

- Base or head callable is missing or has an incompatible public interface: classify incompatible/incomplete; do not confirm a regression.
- Repeated runs disagree: classify unstable; do not surface as confirmed.
- A sandbox fails, times out or produces an unnormalizable result: classify execution failure/incomplete.
- The output differs at a ticket-approved behavior: retain it as intended change, not a regression alarm.
- The old revision disagrees with the ticket: do not infer that the old result is correct.

## Acceptance criteria

- [ ] Probes and fixed seeds stay outside the evaluated PR and run each revision separately in Docker with the same limits and fixtures.
- [ ] In the shipping fixture, report the known violation at 50, suppress a regression alarm at 51, and flag a deliberately introduced loss at 120.
- [ ] Repeat a difference and confirm only a stable observation; a deliberately flaky case is not confirmed.
- [ ] A missing base function or incompatible signature is classified incomplete and cannot become a confirmed regression.
- [ ] An approved expected outcome can identify a head violation even when base and head agree, without using base behavior as the oracle.
- [ ] Report ticket, regression and mutation evidence separately and include a minimal local reproduction for a confirmed difference.
- [ ] Full tests and Docker-backed Phase 4 acceptance pass; independent review finds no actionable findings.

## Approval status

Approved by the user on 2026-12-24. Implementation may proceed within the scope above.
