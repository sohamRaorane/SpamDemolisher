# Phase 1: Make verdicts honest

## Problem

SpecOracle currently stages generated specification tests together with the
submitted PR tests for mutation scoring. Its report also makes all required
evidence complete before it considers a confirmed specification mismatch,
describes several unsupported target shapes with one generic message, and
treats a completed zero-mutant run as incomplete without explaining that no
mutants were available. These behaviors can hide a known mismatch or make the
strength of evidence unclear.

This phase implements the Phase 1 items in the [real-PR readiness plan](../../README.md#phase-1--make-verdicts-honest).
It is separate from the product roadmap's Stage 1 and from the Phase 1 in the
older implementation roadmap.

## Users

The reviewer needs a verdict that keeps confirmed requirement failures visible
and distinguishes a weak PR test suite from missing execution evidence. The
maintainer needs clear rejection reasons for targets the current plan format
cannot evaluate.

## In scope

- Run submitted PR tests alone in changed-line mutation evaluation. Keep
  generated specification tests in their existing separate property check.
- Give confirmed requirement mismatches precedence over incomplete or skipped
  mutation evidence when choosing the final verdict. Keep the mutation gap
  visible in the report.
- Report `WARN` for a completed zero-mutant result with an explicit
  “no mutants generated for these changed lines” explanation. It must never
  produce `PASS`.
- Explain target rejection with the specific supported reason available from
  the head source: absent, ambiguous, private, method, async, or unsupported
  signature. This phase does not add support for those target forms.
- Add regression coverage for a confirmed buggy case, a weak PR test suite,
  incomplete mutation evidence, zero mutants, generated-test separation, and
  each target rejection category.
- Update the current handoff with the actual Phase 1 verification and review
  result.

## Out of scope

- Adding target kinds, plan families, mutation operators, Docker behavior, or
  dependency changes.
- Adding a separate measurement that mutates against generated tests.
- Changing public Python APIs, plan schemas, CI, GitHub permissions, or
  repository policy.
- Running the HTTPX project, scoring real PRs, or editing or posting to a PR.
- Changing existing milestone acceptance criteria or `passes` fields.

## Design

Mutation evaluation receives only the submitted test source. Generated tests
continue to run through the property-check stage. The report must not label
generated-test outcomes as PR-test mutation coverage.

Final verdict precedence:

1. A confirmed property or boundary requirement mismatch is `FAIL`, even if
   mutation verification is skipped, fails, or is incomplete. The report still
   names the incomplete mutation evidence.
2. Without a confirmed mismatch, any required check that did not complete is
   `INCOMPLETE`.
3. With completed checks, surviving mutants or zero generated mutants produce
   `WARN`. The zero-mutant case has no mutation score and must say so directly.
4. `PASS` requires all required checks complete, no confirmed mismatch, at
   least one generated mutant, and no surviving, failed, timed-out, or unrun
   mutants.

Target diagnostics use AST and interface facts already available from the
committed head snapshot. A method, async function, private function, absent
name, duplicate name, and an in-scope public function with an unsupported
signature receive distinct reasons. The report must not suggest that an
unsupported target was evaluated.

Keep the current sandbox boundary and immutable committed-revision reads.
Implementation and tests use only this public repository and synthetic or
repository-local fixtures. The builder is OpenCode `opencode/hy4-flash-free`,
subject to a fresh availability and free-terms check at dispatch. OpenCode's
current model page lists this model as temporarily free and states its
provider uses zero retention and does not train on submitted data; its status
must be rechecked before use ([model pricing and privacy](https://opencode.ai/docs/console/models)).
GPT-6.2-Sol performs the independent review after implementation and
verification.

## Failure cases

- A known requirement mismatch plus mutation timeout remains `FAIL`; the report
  separately shows that mutation was incomplete.
- Passing property tests plus mutation infrastructure failure is `INCOMPLETE`,
  not `WARN` or `PASS`.
- Passing property tests plus surviving PR-test mutants is `WARN`.
- Passing property tests plus zero eligible mutants is `WARN`, with no score
  and a clear no-mutants explanation.
- A test killed by generated specification code but not by the submitted PR
  suite does not count as a PR-test mutant kill.
- A missing target, duplicate target, private function, method, async function,
  or unsupported signature reports its own reason and does not run the target.

## Acceptance criteria

- [ ] Mutation runs receive submitted PR test source only; regression evidence
      proves generated specification tests cannot kill a mutant in that stage.
- [ ] A confirmed mismatch remains `FAIL` with nonzero CLI status when
      mutation is incomplete; the report retains the mutation limitation.
- [ ] With no mismatch, incomplete mutation evidence yields `INCOMPLETE`.
- [ ] A completed weak-suite case yields `WARN` because a PR-test mutant
      survives.
- [ ] A zero-mutant case reports zero mutants and no score, yields `WARN`, and
      never yields `PASS`.
- [ ] Target diagnostics distinguish absent, ambiguous, private, method, async,
      and unsupported-signature cases without adding support for them.
- [ ] The known buggy fixture is `FAIL`; the weak-test fixture is `WARN`.
- [ ] Focused affected tests and the full test suite complete without weakening
      or skipping tests; command, exit status, counts, and failures are recorded.
- [ ] A fresh GPT-6.2-Sol review finds no unresolved P1/P2 issue, or each issue
      is fixed and rechecked.
- [ ] No dependency, plan-schema, public Python API, CI, permission, milestone,
      or GitHub PR changes are made.

## Approval status

Approved by the user on 2026-12-27. Scope approved as written above. The two
implementation tasks are recorded in `docs/tasks/p1-01-mutation-and-verdict.md`
and `docs/tasks/p1-02-target-diagnostics.md`.
