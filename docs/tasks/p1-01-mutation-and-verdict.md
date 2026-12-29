# Separate mutation evidence and preserve verdicts

- ID: P1-01
- Approved spec: [Phase 1: Make verdicts honest](../specs/p1-honest-verdicts.md)
- Assigned tier: Builder — OpenCode free models `opencode/hy4-flash-free` and final fixes `opencode/flint-v1.1-free`
- Status: Implementation, full verification, and independent review complete; latest full suite 843 passed, 2 skipped

## Goal

Use submitted PR tests alone for mutation scoring and make report verdicts
reflect confirmed mismatches, incomplete evidence, survivors, and zero mutants
as defined in the approved spec.

## Files allowed to change

- `src/specoracle/harness/coordinator.py`
- `src/specoracle/report.py`
- `src/specoracle/verify/mutation_runner.py`
- `src/specoracle/delivery/cli_runner.py`
- `tests/test_coordinator.py`
- `tests/test_cli_report.py`
- `tests/test_cli_failure_classification.py` (successful test doubles need a killed mutant)
- `tests/test_delivery_cli_runner.py`
- `tests/test_cli_git_acceptance.py`
- `tests/test_mutation_runner.py` (focused zero-mutant regression only)

## Files to read

- `docs/specs/p1-honest-verdicts.md`
- `README.md` Phase 1 readiness section
- `src/specoracle/verify/mutation_runner.py`
- `src/specoracle/verify/mutation.py`
- `src/specoracle/cli.py` for exit-code integration only
- Existing tests in the allowed test files

## Constraints

- Keep generated specification tests in the property stage; do not pass them
  to PR-test mutation evaluation.
- A confirmed specification or boundary mismatch is `FAIL`, even if mutation
  evidence is incomplete. Keep the mutation limitation visible.
- With no mismatch, incomplete required evidence remains `INCOMPLETE`.
- Surviving PR-test mutants remain `WARN`.
- Zero generated mutants are a completed no-mutant observation with no score;
  report `WARN` and explain why it is not a pass.
- Do not add dependencies, change public Python APIs or plan schemas, touch CI,
  or change existing milestone flags.

## Acceptance criteria

- [x] Regression evidence proves generated specification tests are absent from
      the mutation test file.
- [x] Confirmed mismatch plus incomplete mutation evidence renders `FAIL` and
      returns nonzero while retaining the mutation limitation.
- [x] No mismatch plus incomplete mutation evidence renders `INCOMPLETE`.
- [x] A survivor renders `WARN`.
- [x] Zero mutants render `WARN`, state zero mutants and no score, and never
      render `PASS`.
- [x] Existing relevant behavior remains covered without weakened or skipped
      assertions.
- [x] Confirmed property and boundary mismatch outcomes remain `failed` under
      mutation timeout; linked requirement evidence preserves failed versus
      incomplete classifications.
- [x] Delivery parsing accepts count rows only under `## Mutation results`,
      accepts only the exact unavailable sentence, and rejects invalid or
      partial count rows.

## Test commands

```text
python -B -m pytest -q -p no:cacheprovider tests/test_coordinator.py tests/test_cli_report.py tests/test_mutation_runner.py tests/test_mutation.py
```

Final integrated verification also runs the full suite:

```text
python -B -m pytest -q -rs -p no:cacheprovider
```

Record each command, exit status, counts, failures, and skips. Do not run tests
until the implementation is ready for verification.

## Dependencies

None. P1-02 follows P1-01 so implementation and integration checks remain
sequential on the Phase 1 branch.

## Provider discovery preflight

- OpenCode CLI 1.19.6, model `opencode/hy4-flash-free`, Plan agent.
- The fresh no-file/no-shell probe summarized the active SpecOracle rules and
  identified the native `implement-task`, `verify-change`, `review-pr`, and
  related workflow skills. No discovery blocker was reported.
- Implementation will use a fresh Build agent session in the clean public
  Phase 1 branch. No secrets or `.env` files are part of the task.

## Implementation evidence

- OpenCode implemented this task on `phase/1-honest-verdicts`. The first pass used `opencode/hy4-flash-free`; final corrections used `opencode/flint-v1.1-free` after Hy4 stopped responding. No commit or push was made.
- Focused mutation/report/delivery tests, with this worktree on `PYTHONPATH`: `python -B -m pytest -q -p no:cacheprovider -k "not docker_timeout" tests/test_delivery_cli_runner.py tests/test_cli_report.py tests/test_coordinator.py tests/test_mutation.py tests/test_mutation_runner.py` — exit 0, 64 passed, 1 deselected.
- Full suite: `python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, 813 passed, 2 skipped in 312.21s. Skips: POSIX link traversal semantics (`tests/test_cli_local.py:1084`) and high-descriptor polling (`tests/test_sandbox.py:668`).
- `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, `python -m compileall -q src`, and `git diff --check` — exit 0 each.
- GPT-6.2-Sol review findings were fixed; final independent re-review is pending.
- Follow-up review regressions: property and confirmed boundary mismatches keep the execution outcome `failed` when mutation evidence times out; linked requirement evidence preserves `failed` separately from `incomplete`. Delivery count parsing is confined to the `## Mutation results` section; only the exact unavailable sentence is accepted as unavailable evidence, and invalid or partial count rows remain malformed.
- Follow-up focused verification, with `PYTHONPATH` set to this worktree's `src`: `python -B -m pytest -q -p no:cacheprovider tests/test_cli_report.py tests/test_requirements.py tests/test_delivery_cli_runner.py tests/test_cli_local.py -k "not docker_timeout"` — exit 0, 124 passed, 1 skipped in 60.56s.
- Static checks after formatting the changed tests: `ruff check src tests` exit 0; `ruff format --check src tests` exit 0; `python -m mypy src` exit 0 (47 files); `python -m compileall -q src` exit 0; `git diff --check` exit 0 (line-ending warning only). The full suite was not rerun for this follow-up.

### 2026-12-28 GPT-6.2-Sol follow-up

- Delivery parsing now starts generated mutation evidence after `## Completion`, so a `## Mutation results` heading in verbatim ticket text cannot shadow report evidence. Mixing the unavailable marker with count rows is rejected as malformed.
- A failed linked callable now keeps its requirement in `failed` state when another mapped callable is missing; the missing-link detail is retained.
- Regressions cover embedded ticket headings and mixed mutation evidence (`tests/test_delivery_cli_runner.py`), failed linked evidence with a missing link (`tests/test_requirements.py`), and actual committed implementation deletion in legacy and local replay (`tests/test_cli_local.py`).
- Focused command with worktree `src` on `PYTHONPATH`: `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_requirements.py tests/test_cli_local.py -k "not docker_timeout"`  -  exit 0, 105 passed, 1 skipped in 114.90s.
- Full command with worktree `src` on `PYTHONPATH`: `python -B -m pytest -q -rs -p no:cacheprovider`  -  exit 0, 831 passed, 2 skipped in 573.39s. Skips: POSIX link traversal semantics (`tests/test_cli_local.py:1084`) and high-descriptor polling (`tests/test_sandbox.py:668`).
- Static checks: Ruff check, Ruff format check, mypy (47 files), compileall, and `git diff --check` each exited 0. No commit, push, merge, or milestone `passes` change was made. Independent re-review remains pending.

### 2026-12-28 remaining P2 remediation

- Delivery now anchors generated fields immediately after the exact ticket text verified by the evaluator. The specification-test result is read only from `Completion`, mutation counts only from `Mutation results`, requirement summary only from `Requirement coverage`, and the strongest example only from `Boundary observations`. Reports without generated `Completion` or `Mutation results` sections are rejected. Regressions cover ticket-injected headings, spec result, requirement summary, boundary mismatch, and mutation counts, plus missing required sections.
- Requirement evidence now preserves confirmed `failed` precedence while reporting missing-link details independently. Missing links remain `partial` when the resolved callable did not run or when no link resolves. Regressions cover both cases.
- `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_requirements.py` exited 0: 44 passed. The broader targeted command `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_requirements.py tests/test_cli_local.py tests/test_cli_report.py tests/test_cli_failure_classification.py tests/test_phase3_gate.py` exited 0: 177 passed, 1 skipped in 329.11s.
- Full suite `python -B -m pytest -q -rs -p no:cacheprovider` exited 0: 835 passed, 2 skipped in 604.46s. Skips: POSIX link traversal semantics (`tests/test_cli_local.py:1084`) and high-descriptor polling (`tests/test_sandbox.py:668`). This full-suite run preceded the final refinements for additional boundary-observation sections and missing-only-link states; after both refinements, `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_requirements.py` exited 0: 45 passed.
- Final static checks: `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src` (47 files), `python -m compileall -q src`, and `git diff --check` each exited 0. An earlier format check exited 1 on the three modified files; they were formatted before the passing check.
- No commit, push, merge, or milestone `passes` change was made. The two P2 findings are fixed locally; independent re-review remains pending.



### 2026-12-28 final P2 regressions and verification

- Delivery ticket identity is checked against full decoded ticket content after normalizing CRLF and CR line endings to LF, matching report read_text normalization. Generated sections are checked only after exact ticket content and separator; missing sections retain their rejection.
- Regression coverage includes a multiline CRLF ticket with injected headings/results and a same-length substituted ticket. Missing link plus incomplete execution stays partial while preserving missing-link detail; confirmed-failure precedence remains covered.
- Focused command with this worktree src on PYTHONPATH: python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_requirements.py exited 0: 47 passed in 2.01s.
- Full suite with this worktree src on PYTHONPATH: python -B -m pytest -q -rs -p no:cacheprovider exited 0: 838 passed, 2 skipped in 298.86s. Skips: POSIX link traversal semantics (	ests/test_cli_local.py:1084) and high-descriptor polling (	ests/test_sandbox.py:668).
- python -m ruff check src tests, python -m ruff format --check src tests (102 files), python -m mypy src (47 files), and python -m compileall -q src each exited 0. git diff --check exited 0 with the handoff line-ending warning.
- No commit, push, merge, or milestone passes change was made. Independent re-review remains pending.

### 2026-12-28 final reviewer findings

- Delivery header validation now reads `Status` and `Checked revision` only before the generated `**Ticket:**` field. Parameterized regressions put convincing replacement status and revision lines in the approved ticket while omitting each corresponding generated header; both reports are rejected as `INCOMPLETE` and not promoted.
- Docker image preflight reports now include the exact validated local ticket text and retain the unresolved image limitation. Delivery regression verifies the report is accepted and promoted as `INCOMPLETE`.
- Focused final regressions: `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py -k 'ticket_supplied_replacement_header or docker_preflight_incomplete_report'` exited 0 (3 passed). Expanded CLI/delivery command: `python -B -m pytest -q -p no:cacheprovider tests/test_delivery_cli_runner.py tests/test_cli_local.py tests/test_cli_report.py` exited 0 (112 passed, 1 skipped in 127.61s).
- Full suite: `python -B -m pytest -q -rs -p no:cacheprovider` exited 0 (841 passed, 2 skipped in 334.56s). Skips: POSIX link traversal semantics (`tests/test_cli_local.py:1084`) and high-descriptor polling (`tests/test_sandbox.py:668`). This completed before a type-only assertion cleanup in the Docker preflight branch; focused Docker/header regressions were rerun afterward (4 passed).
- Final `ruff check src tests`, `ruff format --check src tests` (102 files), `python -m mypy src` (47 files), `python -m compileall -q src`, and `git diff --check` exited 0. Diff check emitted only the existing handoff CRLF conversion warning.
- No commit, push, merge, or milestone `passes` change was made. Independent re-review remains pending.
