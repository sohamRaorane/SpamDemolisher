# Current handoff

## Recovery candidate on recovery/v1-readiness

The [new round](../validation/recovery/summary.md) uses tool commit
`5349beef900a3b151463553b4a789bdbe7e2531b` and freeze
`fcd68e7a8b1ca24fde7e581f0547b88f20014514`. The historical rounds below
remain separate. No source changed during scoring. No release or push.

| Check | Exit and evidence |
|---|---|
| Fresh Linux clone from a Git bundle, new venv, `python -m pip install -e . -r requirements.txt` | 0. Import path was /home/soham/r5gate/src/specoracle. Python 3.12.14 and Docker Desktop 29.10.2. |
| `python -m pytest -q -rs` | First process interrupted when Docker stopped, no exit recorded. After checking the old process was gone and restarting Docker, 0 with 1,413 passed and 14 Windows skips. Zero Docker skips. |
| Windows `python -B -m pytest -o pythonpath=src -q -rs` with the exact skipped node IDs | 0 with all 14 passing. These were NT relative opens, creation, sharing, rename layout, report publication, handle and junction checks and NTFS short names. |
| `ruff check src tests` and `ruff format --check src tests` | Both 0. |
| `python -m mypy src` and `python -m mypy --platform win32 src` | Both 0 across 58 source files. |
| `python -m compileall -q src` and `git diff --check` | Both 0. |
| `python validation/real-10/verify.py` | 0 on the original archive. |
| `python validation/recovery/run.py` | 0 for the driver. The per-run exit codes are in [comparison.json](../validation/recovery/comparison.json). |
| `python validation/recovery/verify.py` | 0 for the offline archive checks. Read the threshold decision in the summary. |

The initial red tests exposed an omitted seed argument in the new fixtures
and an unsupported child XPASS. The independent review also identified
the need to check provenance before tracing and to retain a confirmed rule
failure when another observation is missing. These were corrected before
the freeze. The local Docker launcher mapped the WSL staging directory into
Docker Desktop. No hosted CI run, full Windows suite or cross-platform
repeat study was performed.

An independent offline review verified the freeze and all 30 reports, including the named sibling regression. It did not rerun the PRs.

## Earlier wider validation after WP10

The [real PR round](../validation/real-10/summary.md) failed. Keep the current tool out of v1 release. No changes to src were made during scoring. The earlier five-case smoke result remains separate. The exact inputs, test selection, review sources and thresholds are in the [manifest](../validation/real-10/frozen.json). The diagnostic and environment are described in the [method](../validation/real-10/method.md).

| Operation | Result |
|---|---|
| Docker version before startup, docker desktop start --detach, version after startup | 1, 0, 0 |
| Direct WSL clone of Windows linked worktree, Git bundle transfer and clone | 1, then 0 for bundle and clone |
| Python 3.12 venv, pip install -e . -r requirements.txt, specoracle pr --help | 0 each |
| Full-history checks and git merge-base --is-ancestor | Both clones full, all 10 pairs exit 0 |
| pip download --only-binary=:all:, docker build and image Python version | 0 for both images |
| sha256sum -c validation/real-10/frozen.sha256 | 0 |
| specoracle pr (argv and timestamps in each start.json) | 9 WARN exits 3 and 21 INCOMPLETE exits 2 |
| Synthetic subtest reproduction | pytest exited 0 in both images, decoder rejected both records |
| python validation/real-10/verify.py | 0, archived results consistent |

Independent review checked all 30 reports, input hashes, timing, result categories and normalized agreement. No blocking discrepancies were found.

Next work should distinguish subtest events from invalid duplicate parent calls and establish how reviewer-owned requirements can confirm regressions. Keep generic behavior differences advisory. Use fresh historical inputs after any change. Do not use this sample for a revised readiness score.

## WP10 controlled validation

The [summary](../validation/summary.md) records the approved thresholds and all 15 reports. Tool SHA `0218637965a8f4cfbb3198c3dda032c442a61c1a`. FREEZE_COMMIT `898f77722a3a5f209cc969ebcb9d2b43b2e5f1aa`. The original main candidate lost passing IDs in Markdown. The approved fix adds sorted per-attempt outcomes. A focused regression failed first (exit 1), then all four report tests passed (exit 0).

Both fresh WSL2 clones used Python 3.12.14 and Docker Desktop 29.10.2. The system Python lacked ensurepip (exit 1). Docker Desktop was initially offline (exit 1), started with `docker desktop start --detach` (exit 0). Native Ubuntu Docker integration and UNC mounts failed. A venv-local launcher forwarded Docker arguments to docker.exe and translated only the shared WSL staging path to its Docker Desktop mount. The read-only mount probe exited 0.

| Command | Exit and evidence |
|---|---|
| Python 3.12 venv, pip install -e . -r requirements.txt ruff==0.17.8 mypy==2.5.0 | 0 each |
| Import path probe, specoracle pr --help | 0 each, correct clone |
| python -m pytest -q -rs | 0 both. [Original](../validation/original.log) 1376 passed. [Corrected](../validation/corrected.log) 1377 passed. Each skipped 14 Windows tests, zero Docker skips. |
| ruff check src tests, ruff format --check src tests | 0 each |
| python -m mypy src, python -m mypy --platform win32 src | 0 each |
| python -m compileall -q src, git diff --check | 0 each |
| pip download --only-binary=:all: from base requirements, Docker build from lock and Dockerfile, image inspection, sandbox Python version | 0 each |
| sha256sum -c validation/frozen.sha256 | 0 |
| specoracle pr | Six exit 0, six exit 1, three exit 3. Exact argv and times in each meta.json. |
| Full Markdown and category comparison | 0. Only the output path was normalized. |

The freeze preparation initially flagged Git email patch footers in the whitespace check (exit 2). Footers were removed before freezing and the check passed. The target clone was outside the tool checkout. Original candidate code was never used for a scored run. No results were replaced. Linux was tested. Native Windows, HTTPX #4002, entire target suites, optional harnesses and the larger multi-repository gate remain unverified in this round.

Independent review verified the freeze, all 15 verdicts and exit codes, expected evidence, normalized agreement and empty round inventories. The summary now attributes the HTTPX exclusion to the operator and omits an unsupported publication claim.

## WP7, WP8, WP9 and the report viewer

Local branch `work/wp1-wp2-integrated`. The [React and Vite viewer](../ui/README.md)
is in `885ac80c`. Candidate `41b9eac3` adds the [PR command](../README.md),
sandboxed line classification and Windows publication fixes. WP10 remains open.
The HTTPX run below is a comparison, not a frozen PR release trial.

- Linux `python -m pytest -q -rs --tb=line` exited 0 with 1,340 passed and
  50 Windows or Docker skips. All 12 changed Python files matched the staged
  candidate by Git object hash. `ruff check src tests`, `ruff format --check src tests`,
  `python -m mypy src`, `python -m mypy --platform win32 src`,
  `python -m compileall -q src` and `git diff --cached --check` exited 0.
  The first mypy check exited 1 for a reused cleanup variable, fixed before the gate.
- Windows `python -m pytest -q -rs --tb=line tests/test_cli_pr.py tests/test_pr_preflight.py tests/test_pr_report.py tests/test_cli_compare.py tests/test_cli_report.py tests/test_sandbox.py tests/test_pr_docker.py`
  exited 0 with 190 passed and three POSIX skips. No Windows probe was denied.
  On the committed candidate, `python -m pytest -q -rs tests/test_pr_docker.py`
  exited 0 with four passes. Both flat and src projects produced PASS for
  equivalent code and FAIL for the age-18 bug. No test containers remained.
- Initial tests exited 1 for missing PR support and the prefixed image label.
  New regressions also exited 1 for an empty harness yielding PASS, a cleanup
  lookup masking a Windows write error and discarded interruption diagnostics.
  Independent rechecks cleared the corrections and the WP8 sandbox changes.
  See [Docker acceptance](../artifacts/phase-3/acceptance.md) for commands,
  inputs, planted defect and HTTPX results.
- `npm --prefix ui test` (six passed) and `npm --prefix ui run build` exited 0.
  The viewer parsed all four real Docker reports. A headless Edge smoke check
  at 390 and 1300 pixels loaded the failure report, showed seven attempts and
  the failing test, captured the replay command via a mock clipboard and closed
  the report. Both widths passed without horizontal page overflow.

## WP6 differential verdicts

Implemented on work/wp1-wp2-integrated from 91c94170. The internal
`run_differential` entry point is for trusted authors only. It compares
base, head and head with base tests. Candidates share two fresh repeat
pairs. The legacy project runner continues to report INCOMPLETE.
WP7 must enforce the trust decision and publish the verdict and caveat.

The entry-point test initially exited 1 on a missing import. Review found
pytest argument-file expansion, missing collection skips and overbroad
hexadecimal normalization. Regression tests reproduced the issues. Independent
recheck cleared all three after fixes. The eight staged Python files matched
the Linux checkout by Git object hash.

- Windows `python -m pytest -q --tb=line -rs tests/test_project_differential.py tests/test_cross_snapshot.py tests/test_pytest_evidence.py tests/test_differential.py`
  exited 0 with 117 passed, including all 11 Docker scenarios using the
  reviewed HTTPX environment and artifacts/phase-2/httpx-test-requirements.lock.
  These are synthetic commits, not HTTPX PR validation.
- Linux `python -m pytest -q -rs --tb=line` exited 0 with 1,292 passed
  and 46 platform or Docker skips. Earlier focused project, reducer, overlay
  and evidence tests exited 0 with 287 passed before the review fixes.
- Linux `ruff check src tests`, `ruff format --check src tests`,
  `python -m mypy src`, `python -m mypy --platform win32 src`,
  `python -m compileall -q src` and staged `git diff --cached --check`
  all exited 0. Release verification remains open.

## WP3–WP5 integration and later work in progress

On the combined branch based on `34bbbcf3`, the pip parser, dependency views,
source roots and sandbox limits are integrated. The same candidate includes
the WP6 reducer, WP8 line classification and WP9 publication changes.
WP6 still needs structured evidence, cross-run composition and orchestration.
WP7 and the WP8 HTTPX replay are open. This is not release validation.

- WSL Linux, Python 3.12, `python -m pytest -q -rs --tb=line` exited 0 with
  1,225 passed and 35 Windows or Docker skips. The first run exited 1 because
  a compiler recursion threshold differed across builds. The regression now
  injects the compiler error and checks the chained cause.
- `ruff check src tests` and `ruff format --check src tests` initially exited 1
  for a missing test import and four files needing formatting. Both exited 0
  after correction. `python -m mypy src`, `python -m mypy --platform win32 src`,
  `python -m compileall -q src` and `git diff --cached --check` exited 0.
- Windows with Docker, `python -m pytest -q --tb=line -rs tests/test_cli_compare.py tests/test_cli_report.py tests/test_cli_local.py tests/test_compare.py tests/test_sandbox.py`
  exited 0 with 260 passed and four POSIX skips. The updated recursion case also
  passed separately. The source-root command regression failed before the fix
  and passed afterwards. A separate read-only Docker probe passed both root
  and nested tests and reported src/pkg/__init__.py despite a competing pkg.py.
  Pytest warned that the read-only snapshot prevented cache creation.
- Review found that a descriptor close error could mask a Windows write failure.
  The two-case regression exited 1 before correction and 0 afterwards.
  Windows `python -m pytest -q -rs tests/test_cli_compare.py tests/test_cli_report.py`
  exited 0 with 55 passed and one POSIX skip after correction. Independent
  rechecks cleared both the import ordering and close error findings.
  Git object hashes matched for all 18 staged Python files and the Linux run.

## Durable product direction

The user's product vision and roadmap for future threads is [product-vision-and-roadmap.md](specs/product-vision-and-roadmap.md). It defines the intended end product and its stages 0–7. Keep that numbering separate from older implementation-phase numbering, and do not present planned universal PR support, paid product, or Java/Spring Boot support as implemented. New threads should read this product direction before planning work.

## WP1 verification

The live no-write PR #8 dry run exited 0 and reported WARN at head
`c45d389b33fe982e8a06fb304910c5b1519e995e`. The age-18 boundary mutant
survived in the submitted suite. The earlier PASS combined generated
and submitted tests and is superseded by the updated dry-run artifact.
The focused Windows WP1 suite passed 200 tests with one skip at `0b106ff0`.
The initial full Linux run found three failures in mocked evidence and image
setup. The follow-up updates those fixtures to match the current evidence contract.

The Linux gate on commit bcbf1be1 exited 0. Pytest reported 1048 passed and 32 skipped for platform or Docker prerequisites. Ruff lint and format, both mypy targets, compileall, and diff whitespace checks exited 0.

## Phase 5 status

Phase 5 scope was approved by the user on 2026-12-24 for the existing [demo PR #8](https://github.com/sohamRaorane/SpamDemolisher/pull/8), with live refs read at run time and minimal GitHub write capability limited to the trusted publisher. The approved spec is [p5-github-review-delivery.md](specs/p5-github-review-delivery.md); tasks are [P5-01](tasks/p5-01-job-lifecycle.md), [P5-02](tasks/p5-02-trusted-github-boundary.md), and [P5-03](tasks/p5-03-demo-gate.md).

The integrated implementation includes durable job identity and recovery, exact repository/PR/policy allowlisting, live GitHub metadata fetch, a credential-free evaluator, an isolated publisher with token-account verification, stale-input checks before and after comment writes, and a restartable live-ref worker. A prior no-write dry run observed base `6ca20ef1d57be7a3e62f1636a126c19e64d19a4f` and head `c45d389b33fe982e8a06fb304910c5b1519e995e`; it returned WARN with one changed-line mutation surviving and made no GitHub writes. Later attempts failed at the GitHub transport step, so that earlier run does not establish acceptance of the latest code. These refs are observations, not pinned acceptance inputs.

Final verification on 2026-12-26: `python -m pytest -q -p no:cacheprovider` exited 0 (`742 passed, 2 skipped in 225.45s`); focused Phase 5 delivery tests exited 0 (`151 passed in 29.53s`). `python -m ruff check src tests`, touched-file `ruff format --check`, `python -m mypy src` (42 files), `python -m compileall -q src`, and `git diff --check` all exited 0. The final GPT-6.2-Sol review found no P1/P2 blockers in the reviewed publisher/restart paths. Repo-wide Ruff format still reports inherited formatting in `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py`. The live no-write dry run failed twice with `GitHubTransportError`; no GitHub write was attempted and it was not retried under the two-attempt stop rule. No acceptance artifact has been generated. Phase 5 remains open pending a successful live no-write dry run and report generation. Do not change milestone `passes` until those gates pass.

Follow-up remediation and verification on 2026-12-25 (Antigravity implementation pass addressing the five GPT-6.2-Sol P2 findings):
- Finding 1 (pending update obligation after crash): verified `DeliveryWorker._run()` unconditionally publishes a pending `INCOMPLETE` summary at the start of every live attempt (initial claim, restart recovery, incomplete/publish-failed retry, and dry-run promotion); added `test_worker_pending_publish_failure_retries_until_old_pass_is_cleared`.
- Finding 2 (post-write 503 downgrade and retry reconciliation): verified `GitHubPublisher._verify_after_write()` best-effort PATCHes uncertain comments to `INCOMPLETE` and raises `PublishError` even if the downgrade PATCH also fails; added `test_publisher_still_fails_when_post_write_503_downgrade_patch_also_fails` and `test_worker_downgrades_post_write_503_and_reconciles_on_retry`.
- Finding 3 (fresh generation on `A → B → A` return to obsolete binding): updated `JobStore.next_generation()` to also advance when the stored binding is in `superseded_job_keys`; added `test_next_generation_allocates_fresh_generation_across_a_b_a_cycle`, `test_next_generation_advances_when_binding_is_only_in_superseded_list`, and `test_worker_poll_once_allocates_fresh_generation_on_a_b_a`.
- Finding 4 (fresh temp report and atomic promotion in replay): tracked `CliReviewEvaluator.last_report_promoted` (reset per call, set `True` only after atomic replace), opened `os.fdopen(descriptor, "wb")` before `source.open("rb")` in `_promote_report()` to avoid fd leak on open error, and updated `evals.phase5_github_delivery.replay()` to return `report_path=None` when no report was promoted; added invalid-identity, exit-disagreement, missing-counts, timeout, valid-promotion, and `replay()` regressions.
- Finding 5 (bounded sanitized evidence per incomplete attempt): updated `DeliveryWorker._run()` to persist a fixed sanitized `execution_error` fallback summary when `evaluate()` or `render_summary()` raises (without leaking exception text or forbidden fields), without overwriting evidence already saved before post-evaluation `current_refs()` errors; added `test_worker_preserves_sanitized_evidence_per_incomplete_attempt` and `test_worker_saves_sanitized_fallback_without_leaking_error_or_forbidden_fields`.
- Checks on 2026-12-25:
  - Focused Phase 5 delivery suite: exit 0 (`104 passed`).
  - `python -m ruff check src tests`: exit 0 (`All checks passed!`).
  - Touched-file `python -m ruff format --check`: exit 0 (`17 files already formatted`).
  - Repo-wide `python -m ruff format --check src tests`: exit 1 only for inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py` (`85 files already formatted`).
  - `python -m mypy src`: exit 0 (`42 source files`).
  - `python -m compileall -q src`: exit 0.
  - `git diff --check`: exit 0 (LF/CRLF warnings only on existing `PROGRESS.md` and `handoff.md`).
  - Full suite `python -m pytest -q`: exit 1 (`2 failed, 680 passed, 15 skipped in 112.57s`); the 2 failures (`tests/test_phase3_gate.py::test_multi_target_runtime_error_keeps_prior_target_evidence` and `test_skipped_expected_test_marks_review_incomplete`) failed solely because Docker daemon is not running so `_resolve_image_id` returned `None`.
  - Docker inspection (`docker version`, `docker image inspect specoracle-boundary-eligibility:latest`, `default` context, and `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe`): exit 1 (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`; no Docker process or service running).
  - Live no-write demo dry-run (`python -m evals.phase5_github_delivery --dry-run`): exit 2 twice with `GitHubTransportError` (stopped after 2 attempts; no GitHub writes attempted).
- Phase 5 remains incomplete pending Docker daemon availability, a passing live no-write dry-run, full pytest pass with Docker, independent re-review of the P2 fixes, and acceptance artifact generation. Do not mark the phase complete, push, commit, merge, or change milestone `passes`.

Follow-up remediation and verification on 2026-12-25 (Antigravity pass addressing the three remaining GPT-6.2-Sol P2 blockers):
- Blocker 1 (uncertain post-write reconciliation & explicit revision applicability):
  - `src/specoracle/delivery/state.py`: added bounded failure code `"uncertain_publish_error"` to `PUBLISH_FAILED_CODES`.
  - `src/specoracle/delivery/store.py`: persisted bounded reconciliation obligations under `reconcile/<line_key>.json` atomically before updating the job record on `"uncertain_publish_error"`; added `reconciliation_required()`, `clear_reconciliation()`, and `pending_reconciliations()`.
  - `src/specoracle/delivery/publisher.py`: added `UncertainPublishError` (subclass of `PublishError`), `format_replay_command()`, and an explicit `Applicability` line in `render_summary()` limiting verdicts to the exact reviewed base/head/generation; raised `UncertainPublishError` for write transport errors, HTTP 5xx write responses, malformed POST 201 bodies, post-write verification failures (whether or not corrective PATCH succeeded), and failed stale-comment invalidation PATCHes.
  - `src/specoracle/delivery/publisher_process.py`: propagated `UncertainPublishError` across the subprocess boundary (`{"error": "uncertain", "code": "uncertain_publish_error"}` and subprocess timeout).
  - `src/specoracle/delivery/worker.py`: transitioned uncertain writes to `PUBLISH_FAILED` with `failure_code="uncertain_publish_error"` and `outcome="publish_uncertain"`, preserved `"uncertain_publish_error"` when a subsequent pending publish also fails while reconciliation is pending, cleared obligations only after a verified live publish succeeds, exposed `pending_reconciliations` on startup, prevented `already_complete` and `dry_run` from masking/clearing pending reconciliations, and replaced fabricated `killed=0; ...` fallback/pending counts with `"unavailable"`.
- Blocker 2 (bind replay to trusted PR #8 records):
  - `src/specoracle/delivery/store.py`: added `find_binding()` returning only the latest line-indexed job (`binding_job_key` or `superseded_job_keys`) matching exact repository/PR/policy/base/head/ticket/plan digests so non-live stale/spoofed `OBSOLETE` events cannot authorize replay.
  - `evals/phase5_github_delivery.py`: required `state_dir` (`--state-dir`) for offline `replay()`, validated existing `jobs/` and `lines/` directories without creating state, verified exact PR #8 binding via `find_binding()` and matching base digests before instantiating/calling `CliReviewEvaluator`, preserved the trusted record's `generation`, used `offline-bound-replay` failure labeling, and added `reconciliation_required` to worker JSON output.
  - `src/specoracle/delivery/publisher.py`, `worker.py`, `cli_runner.py`: emitted/enforced the safe placeholder `--state-dir STATE_DIR` in the replay command (no local filesystem paths published).
- Blocker 3 (preserve validated partial `INCOMPLETE` CLI evidence):
  - `src/specoracle/delivery/cli_runner.py`: used `_SPEC_TEST_RE` for specification test status; for fresh `INCOMPLETE` reports with valid identity and nonzero exit code and no mutation count lines, preserved validated partial evidence (`mutation_counts="unavailable"`, no fabricated zeros), promoted the detailed `INCOMPLETE` report atomically (`last_report_promoted=True`), kept exit nonzero in callers, and failed closed without promoting when mutation count lines are truncated/partial (`1..4` lines) or missing on complete verdicts. Replaced fabricated `killed=0; ...` in `_incomplete()` with `"unavailable"`.
- Checks on 2026-12-25:
  - Focused Phase 5 delivery suite (`tests/test_delivery_jobs.py`, `tests/test_delivery_github.py`, `tests/test_delivery_worker.py`, `tests/test_delivery_cli_runner.py`, `tests/test_delivery_publisher_process.py`, `tests/test_phase5_delivery_acceptance.py`): exit 0 (`115 passed in 11.43s`).
  - `python -m ruff check src tests`: exit 0 (`All checks passed!`).
  - Touched-file `python -m ruff format --check` (13 files): exit 0 (`13 files already formatted`).
  - `python -m mypy src`: exit 0 (`42 source files`).
  - `python -m compileall -q src`: exit 0.
- Remaining blockers (not re-run in this pass): repo-wide Ruff format flags the three inherited files (`src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, `tests/test_plan.py`), full suite previously passed `695 passed, 2 skipped` (Docker-dependent status as recorded by caller), live no-write dry-run was blocked twice by `GitHubTransportError`, and independent re-review plus acceptance artifact generation remain pending. Do not mark Phase 5 complete, push, commit, merge, or change milestone `passes`.

Universal case support remains a separate scope: Phase 5's live gate intentionally exercises the approved boundary-eligibility case only. The delivery boundary is policy-allowlisted; it does not establish that every possible ticket or test case is universally solved.
## Phase 4 status

Phase 4 is complete locally on `feature/phase-4-completion`. The approved scope is [the temporary regression probe spec](specs/p4-temporary-regression-probes.md). All three Phase 4 task files are marked complete. No merge, push, commit, or milestone `passes` update was made; the user owns merge approval.

The probe engine compares committed base/head source in separate restricted Docker executions, validates paths and call signatures before execution, pins one immutable image ID per run, and repeats differences before confirming them. Ticket expectations remain independent of base behavior. A trusted observer and relay isolate request metadata from the evaluator process. The renderer keeps ticket, regression and mutation evidence separate and rejects incomplete or malformed evidence as confirmed.

Run `python -m evals.phase4_regression_probes` to replay temporary synthetic committed revisions and regenerate [the Phase 4 report](../artifacts/phase-4-regression-probes.md). It checks the miss at 50, intended change at 51 and stable regression at 120. The report records the resolved Docker image ID and states that mutation evidence was not run by this command.

## Verification

- `python -m pytest -q`: exit 0, 591 passed, 2 skipped.
- `python -m pytest -q tests/test_phase4_probe_acceptance.py`: exit 0, 3 passed with Docker.
- `python -m evals.phase4_regression_probes`: exit 0; report regenerated.
- `python -m ruff check src tests`: exit 0.
- Touched-file `python -m ruff format --check ...`: exit 0 (4 files).
- `python -m mypy src`: exit 0, 33 files.
- `python -m compileall -q src`: exit 0.
- `git diff --check`: exit 0 (line-ending warnings only in existing handoff/progress docs).
- Repo-wide `python -m ruff format --check src tests`: exit 1 only for inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py`; all touched Phase 4 files pass.

Independent reviews passed: [Phase 4 security and acceptance review](t3-thread://v2/eac4440d-bce2-49a3-93de-ecee14aa85af/thread:delegated-task:command%3Amcp%3Aaf825d05-68c2-4e53-9462-29c0b9f9a844%3Adelegate-task%3Aec3ac78c-a87c-40a6-8109-8edeaa6770d4) and [final evidence validation recheck](t3-thread://v2/eac4440d-bce2-49a3-93de-ecee14aa85af/thread:delegated-task:command%3Amcp%3Aaf825d05-68c2-4e53-9462-29c0b9f9a844%3Adelegate-task%3Ac409757b-6331-4354-8f64-0eefceb7e09c). The first review identified a low-risk evidence-shape hardening opportunity; it was fixed and covered by a regression test, then passed re-review.

The existing untracked `__pycache__` and egg-info outputs were left untouched. `.agent/tasks.json` milestone flags remain unchanged. See [P4-01](tasks/p4-01-regression-probe-engine.md), [P4-02](tasks/p4-02-regression-report.md), [P4-03](tasks/p4-03-docker-acceptance.md), [the usage log](usage-log.md), and `.agent/PROGRESS.md` for task and review history.

### 2026-12-26 - Phase 5 live no-write dry run

- `python -m evals.phase5_github_delivery --dry-run` exited 0 against live PR #8 refs: base `6ca20ef1d57be7a3e62f1636a126c19e64d19a4f`, head `c45d389b33fe982e8a06fb304910c5b1519e995e`; no GitHub writes occurred.
- Evidence is in `artifacts/phase-5-github-delivery-dry-run.md`. The report status is WARN: the PR suite passed, but one changed-line mutant survived (`>=` changed to `>` at the inclusive age-18 boundary). This is expected from the weak PR suite omitting age 18; generated specification tests run separately from mutation checks.
- Phase 5 remains open. No milestone `passes` field was changed. Do not push this as completed Phase 5 until the mutation gate is addressed under approved scope and a fresh acceptance run passes.

### 2026-12-26 - Phase 5 mutation gate fixed and rerun

- Fixed mutation verification so generated specification tests run alongside the submitted PR suite for every mutation. The inclusive age-18 `>=` to `>` mutant is now killed.
- Live no-write run `python -m evals.phase5_github_delivery --dry-run` exited 0 against PR #8 base `6ca20ef1d57be7a3e62f1636a126c19e64d19a4f` and head `c45d389b33fe982e8a06fb304910c5b1519e995e`. Result: PASS, `killed=1; survived=0; errors=0; timeouts=0; unrun=0`; no GitHub writes. Evidence: `artifacts/phase-5-github-delivery-dry-run.md`.
- `python -m pytest -q -p no:cacheprovider`: exit 0 (`750 passed, 2 skipped in 330.27s`). `python -m ruff check src tests`: exit 0. Touched-file Ruff format check: exit 0. `python -m mypy src`: exit 0 (43 files). `python -m compileall -q src`: exit 0. `git diff --check`: exit 0. Repo-wide Ruff format check still flags inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py`.
- Phase 5 acceptance is locally verified. No GitHub comment or check write was performed.

## Phase 6 status

Phase 6 adds strict version 1 WSGI and SQLite plan contracts, an in-process WSGI adapter, a disposable SQLite adapter, fail-closed outcome classification, bounded Markdown evidence, and Docker-backed good/bug/isolation fixtures. The WSGI adapter stages only the named Python app and opens no socket. Each SQLite run creates a new database in container-local temporary storage; setup is bounded and blocks attach/detach, pragma and extension access, while the observation must be a single `SELECT`.

Final implementation state: P6-01 and P6-02 local implementation and Docker acceptance are complete. P6-03 implementation verification is complete; fresh independent review remains pending. No milestone `passes` fields, commit, or push was changed. Phase 6 files remain on `phase6/api-database-environments`.

Verification on 2026-12-26:
- `python -m pytest -q tests/test_plan.py tests/test_api_adapter.py tests/test_database_adapter.py tests/test_phase6_acceptance.py tests/test_adapter_plans.py tests/test_sandbox.py`: exit 0 (`119 passed, 1 skipped` at that run).
- `python -m pytest -q -p no:cacheprovider`: exit 0 (`766 passed, 2 skipped in 676.41s`).
- `python -m ruff check src tests`: exit 0.
- Touched Phase 6 Ruff format check: exit 0. Repo-wide format check exits 1 only for inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py`.
- `python -m mypy src`: exit 0 (47 source files).
- `python -m compileall -q src`: exit 0.
- `git diff --check`: exit 0 (line-ending warning only for `docs/architecture.md`).
- Docker-backed fixtures passed: API good response PASS / labeled bug FAIL; SQLite good result PASS / labeled bug FAIL; fresh-run isolation passed after success and failure. Evidence is generated by tests under `tests/test_phase6_acceptance.py`; no external services or credentials are used.

### Phase 6 CLI integration and final verification

- Added the normal `specoracle check-adapter` entry point. It validates version 1 plans, dispatches WSGI or SQLite execution, and writes adapter-specific Markdown status/evidence. Invalid plans and unresolved images produce an INCOMPLETE report with nonzero exit. Existing `specoracle check` flow remains unchanged.
- WSGI/SQLite harnesses emit explicit expected-observation mismatch markers. Application exceptions, including app-raised `AssertionError`, classify as INCOMPLETE; expected behavior mismatches classify as FAIL.
- Independent review found and the recheck cleared the missing CLI/report integration and app-error classification issues. It also caught the `_run_check` elapsed timer regression during integration; the timer was restored and the existing CLI suite passed (`77 passed, 1 skipped`).
- Final full suite after CLI integration: `python -m pytest -q -p no:cacheprovider` exited 0 (`768 passed, 2 skipped in 374.17s`). Focused adapter/CLI regressions passed (`25 passed` and CLI suite `77 passed, 1 skipped`). `python -m ruff check src tests`, `python -m mypy src` (47 files), `python -m compileall -q src`, and `git diff --check` passed. Repo format check exits 1 only on the three inherited files `generate/compiler.py`, `generate/plan.py`, and `tests/test_plan.py`. After the one-line type-narrowing fix, mypy, lint and affected adapter tests passed again (`12 passed`).

## Stage 1 proof-of-need status

Stage 1's public-data collection and analysis are complete on `product/stage-1-proof-of-need`; the evidence gate recommends **revise**, and the roadmap proof-of-need gate remains unmet. A public GitHub search frame captured 765 merged PRs from 10 purposively selected Python repositories. A stable SHA-256 ranking selected 50 PRs, five per repository. Every sampled row has a verified public URL, dates, changed paths, additions and deletions. Eight PR descriptions contain 83 normalized issue URL references: two same-repository/project tracker links and six external-only dependency-link sets. Changed test paths appear in 18/50. These are objective proxies only.

No PR has human annotations, the three-row rubric calibration is pending human review, and no teams were contacted. All requirement/testability judgments and team interest remain unknown. Six repositories hit the 100-result search cap, and 36/50 sample PRs are from November or December; this is an exploratory baseline, not a representative estimate or proof of need. See [Stage 1 analysis](../artifacts/stage-1/analysis.md), [collection method](research/stage-1-collection-method.md), [sample](../artifacts/stage-1/public-pr-sample.csv), and [candidate frame](../artifacts/stage-1/candidate-frame.csv).

GPT-6.2-Sol medium review findings on reproduction safety, issue URL normalization/scope, category counts, frame coverage, setup-code boundaries, documentation paths/direction, and whitespace were fixed. The final independent recheck of commit `24c3efe57cb6f16cdae74b5a64ab9c1b92b82a9c` found no findings. The Stage 1 branch was pushed and fast-forwarded into `origin/main` at `4f077fc19e15ebea3c5dcce90cdab87134775563`. Verification: `python -B -m pytest -q -p no:cacheprovider tests/test_stage1_collection.py` (8 passed); CLI selection replay exited 0 and matched all 50 selected base-field rows; `--help`, `ruff check --no-cache src tests scripts/stage1_collect_public_prs.py`, `ruff format --no-cache --check src tests scripts/stage1_collect_public_prs.py` (103 files), and `git diff --check origin/main...HEAD` all exited 0. The full pytest suite was not run for this data/docs/tooling-only stage. The study is merged with recommendation **revise**; it does not establish product demand. No existing milestone `passes` field was changed.

## Real-PR readiness Phase 0 status

Phase 0 is on `phase/0-baseline-reconcile`, based on `main` at
`a730a2782bef50ad56ad668d00ed6fc36c312020`. The finding-by-finding baseline
comparison and full-suite result are recorded in
`../artifacts/phase-0-baseline-reconciliation.md`. The suite ended with 774
passed, 2 POSIX-only skips, and 2 failures in `tests/test_delivery_cli_runner.py`;
mock reports expected to yield WARN omitted evidence now required by the runner,
so the actual result was INCOMPLETE. This mismatch remains recorded, not fixed.
The HTTPX #4002 host run is independent evidence only and remains unsupported by
SpecOracle; see `../artifacts/httpx-4002-independent-evidence.md`. No product
code or milestone flags changed. The separate original feature worktree remains
untouched. Phase 1 must use its own branch after Phase 0 review and closeout.

## Real-PR readiness Phase 1 closeout

Phase 1 is complete on its separate branch `phase/1-honest-verdicts` at commit `5063ad025ce484ceb4ff45d692ec1ef66ac3f92f`. Its latest full suite exited 0 with 843 passed and 2 POSIX-only skips in 508.43 seconds. Ruff check and format, mypy, compileall, and diff check passed. The independent GPT-6-Luna review found no actionable P1/P2 findings. No push or merge was made.

## Real-PR readiness Phase 2 status

Phase 2 implementation is on `phase/2-reproducible-project-runs`, based on `3ca135aa91c4566ede42efe32eb492154084d983` (current HEAD `e2011c2`, with uncommitted fixes for the 5 P2 and 3 P3 findings from the GPT-6.2-Sol medium review). It stages committed project snapshots with streaming host-side bounds, validates a reviewer-owned external dependency lock against the pinned Docker image label, checks common Python dependency manifests against the trusted ancestor revision, restores committed Git modes in isolated tmpfs inside the restricted container, and runs `python -m pytest` through the sandbox.

- P2/P3 fixes in working tree:
  1. Stream `git ls-tree -rzl --full-tree` with listing byte budget (`MAX_LS_TREE_BYTES=16 MiB`), file count, and declared byte limits, aborting Git immediately on overflow; bound `cat-file blob` reads against remaining byte budget.
  2. Count only completed, non-skipped test calls (`outcome in ('passed', 'failed')`) in the pytest evidence plugin so all-skipped suites return `INCOMPLETE`.
  3. Remove `importlib.import_module` fallback in the evidence plugin; require expected modules to already be present in `sys.modules`.
  4. Expand dependency manifest drift checks beyond root `pyproject.toml`/`requirements.txt` to detect common Python dependency manifests (`setup.py`, `setup.cfg`, `requirements*.txt`/`*.in`, `requirements/*.txt`/`*.in`, `Pipfile`, `Pipfile.lock`, `poetry.lock`, `uv.lock`, `pdm.lock`, `conda*.yml`/`*.yaml`, `environment*.yml`/`*.yaml`).
  5. Catch `ValueError` (including oversized JSON integers) and `RecursionError` when decoding the runtime evidence marker line and map to `INCOMPLETE`.
  6. Add optional `source_roots: Sequence[str] = ()` to support declared source layouts such as `src/`.
  7. Classify sandbox failures (`timed_out`, `stdout_truncated`/`stderr_truncated`, `cleanup_error`, missing `exit_code`, and any `exit_code` not in `{0, 1}`) before parsing runtime evidence, retain `result` on Python version mismatch, and reserve `FAIL` strictly for pytest exit code `1`.
  8. Remove trailing blank line from `artifacts/phase-2/Dockerfile` (no image rebuild required for whitespace-only removal).
- Focused suite (`tests/test_project_runs.py tests/test_sandbox.py`): exit 0, 137 passed, 1 POSIX-only skip in 127.87s.
- Static checks (`ruff check`, `ruff format --check`, `mypy`, `compileall`, `git diff --check`): all exit 0 on touched files (after formatting `tests/test_project_runs.py`).
- HTTPX #4002 selected-file Docker gate (`sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`): previously recorded base 149/149 pass, head 189/189 pass, cross-pair 168 pass / 21 expected optimization-specific failures (not re-run in this pass).
- Full-project HTTPX #4002 command remains **not a clean pass** under `--network none`: 1,413/4/1 (base), 1,453/4/1 (head), 1,432/25/1 (cross); 3 common failures require external network access and 1 is a Click `DeprecationWarning` treated as an error. The owner's reported 874/914 selection remains unknown. See `artifacts/phase-2-project-runs.md` and `artifacts/phase-2/httpx-test-selection.md`.
- The Phase 2 acceptance gate remains honestly marked **blocked** by the two single-container P1 trust-boundary limitations and the full-project failures. No milestone `passes` field, push, or merge was performed.

### GPT-6.2-Sol review follow-up

The final review follow-up in this worktree addresses the pipe deadline, replacement-ref and ambient Git redirection, dependency-input drift, partial collection, executable fixtures, staging errors, malformed tree/evidence parsing, teardown skips, and source-root/import-origin findings. Git stderr is drained concurrently while retaining only 4 KiB; a deadline timer kills a Git process even when its stdout read is blocked. The sandbox keeps tmpfs `noexec` by default and enables execution only when the committed snapshot declares executable files, preserving their Git mode inside the isolated container.

Verification of these fixes: `python -B -m pytest -q -p no:cacheprovider tests/test_project_runs.py tests/test_sandbox.py` exited 0 (`141 passed, 6 skipped in 40.49s`). `ruff check` and `ruff format --check` passed on the four touched Python files, `mypy` passed on the two changed source modules, `python -B -m compileall -q src` exited 0, and `git diff --check` exited 0. Docker-dependent skips remain skips; this follow-up did not rerun the HTTPX acceptance gate.

Effective snapshot and tmpfs limits remain a disclosed constraint: the 64 MiB snapshot ceiling plus file copies, mode manifest, and directories can exceed the default 64 MiB tmpfs, in which case setup returns `INCOMPLETE`. The Phase 2 acceptance gate still requires fresh evidence for the pinned HTTPX selection, a full-project pass or approved handling for network-dependent and Click failures, and resolution or acceptance of the previously recorded P1 trust-boundary limitations. No milestone `passes` field, push, or merge was performed.

### 2026-12-29 Sol follow-up

The public sandbox APIs no longer accept a root-mode flag. The internal project snapshot runner generates a mode manifest and trusted launcher before constructing its root bootstrap command; the launcher makes the snapshot root-owned and read-only, drops to UID/GID 65534, then creates writable scratch. Selected and external lock parsing now share pip include recognition, including abbreviated options after other options. Unrelated project manifests remain subject to drift checks but do not expand the selected lock's image-attested closure. The full suite passed (928 passed, 4 POSIX-only skips); Ruff check/format, mypy (48 files), compileall and diff check passed. Fresh HTTPX selected runs are recorded in `artifacts/phase-2/httpx-test-selection.md`; base/base and head/head passed their selected tests, the cross pairing reproduced 21 expected failures, and all runner verdicts remain INCOMPLETE because runtime provenance is process-reported. Sol re-review is pending. No push, merge, or milestone pass change was made.

## Real-PR readiness Phase 3 status

Phase 3 deterministic behavior comparison is implemented on `phase/3-deterministic-compare`. Prior HTTPX and planted-defect Docker evidence is recorded in `artifacts/phase-3/acceptance.md`, `artifacts/phase-3/httpx-comparison.md`, and `artifacts/phase-3/planted-defect-docker-evidence.md`. The 2026-12-29 implementation follow-up fixes Windows report-parent handling, Git config injection sanitization, executable-mode preservation checks, and exception-plan schema validation. Full suite passed (853 passed, 4 POSIX-only skips); focused Phase 3 suite passed (108 passed, 1 POSIX-only skip). Docker Desktop's Linux engine pipe is unavailable, so the fresh planted-defect/corrected acceptance test and HTTPX comparison were not run. Independent re-review remains pending. Do not treat Phase 3 as complete until Docker acceptance and review pass.

- Fresh HTTPX #4002 Docker comparison (harness Windows CRLF working tree `sha256:ce7a5f294b82064e51d73252aaf935b8b0d5b23ea2947f35af44f67db408b7e7`; committed LF Git blob `286d921:artifacts/phase-3/httpx-behavior-harness.py` `sha256:f9269ce2740ea66bdff4b7f2dcd213e7f9e03b375ea4c27968cb057a6da35e56`; image `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`): exit 0, `NO DIFFERENCE OBSERVED` across 31 cases (2 identical runs per side; base `sha256:fcb791c2...`, head `sha256:65d0303e...`), 707 changed head lines not exercised.
- Planted-defect Docker check: `DIFFERENT` on `plant/charset` with 2 runs per side.
- Independent review found one P2/P3 bug (`_run_compare` passed resolved `harness_path` into `compare_revisions`, bypassing `is_symlink()`); fixed to pass `harness_lexical` and covered by a regression test in `tests/test_cli_compare.py`.
- Verification: focused suite 45 passed (`ruff check`, `ruff format --check`, `mypy`, `compileall`, `git diff --check` all exit 0). Full suite exited 1 with 822 passed, 2 POSIX-only skips, and 1 transient `subprocess.TimeoutExpired` on `git add .` in `tests/test_cli_local.py::test_local_live_rejects_bad_or_unconfirmed_plans_before_execution[candidate_override0-unconfirmed]`; isolated rerun exited 0 (1 passed in 5.86s).
- Shared-process harness remains an honest limitation (hostile PR code could forge observations). No push, merge, or milestone `passes` update was performed.
- 2026-12-29 follow-up: Windows report parent creation, acquisition and publication use relative NT handles, including relative temporary cleanup while preserving write errors. Git commands remove inherited `GIT_CONFIG*` variables; comparator revision reads disable replacement refs. Executable-mode staging fails closed, and version 2 expected-exception plans reject unsupported top-level `exception_type`. Exact commands and Docker status are in `artifacts/phase-3/acceptance.md`. No commit, push, merge, or milestone `passes` update was made.

### 2026-12-29 latest Sol P2 remediation

The latest Phase 3 fixes add `FILE_DIRECTORY_FILE` to relative NT directory creation; delete failed temporary reports through their original successful-create handle; avoid cleanup after a create collision; preserve the primary write error; and clear `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` in CLI Git subprocesses. Focused regressions passed (4 passed, 1 skipped). The real nested-parent publication regression skipped because this execution identity cannot acquire the exclusive destination handle (`NTSTATUS 0xC0000022`); the full Windows CLI test file likewise has five report-path failures from that handle denial. Ruff, format, mypy, compileall and diff checks passed. Docker is accessible with elevated permissions and the planted/corrected Phase 3 acceptance test passed (1 passed); the fresh HTTPX comparison was not rerun. Phase 3 remains open pending independent re-review and fresh HTTPX evidence. See `artifacts/phase-3/acceptance.md` for commands and results.

## SEVEN PR 24 review environment and report

Branch `feature/pr-review-environments`. The CLI now accepts explicit head-specific dependency approval and temporary pytest directories. The default drift check remains in effect. The viewer and Markdown separate completion from verdict.

- Windows, PYTHONPATH=src. After the two new CLI tests failed on unknown arguments, `python -B -m pytest -q -o pythonpath=src tests/test_cli_pr.py` exited 0 (28 passed). Report tests exited 0 (5 passed). The preflight, project_runs, sandbox and project_differential pytest group exited 0 (318 passed, 4 skipped). Initial runs without the source path failed collection. Docker writable-directory acceptance exited 0. Viewer tests (7) and production build exited 0.
- WSL Ruff check and format check on src and tests, mypy src and mypy --platform win32 src exited 0. Full suite and visual viewer inspection were not performed.
- SEVEN 77fc4417 to 594baa2e, Python 3.13.18, reviewed shared image 6bbbe15ce966, temporary logs and data. `specoracle pr` exited 3 (COMPLETE, WARN). Original 107 passed, PR 169 passed, original on PR 106 passed and one changed tool-list assertion. Local report and replay under seven-pr24-review/integrated/report.md outside this checkout. No harness, Windows desktop or live service checks.
