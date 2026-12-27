# Current handoff

## Durable product direction

The user's product vision and roadmap for future threads is [product-vision-and-roadmap.md](specs/product-vision-and-roadmap.md). It defines the intended end product and its stages 0–7. Keep that numbering separate from older implementation-phase numbering, and do not present planned universal PR support, paid product, or Java/Spring Boot support as implemented. New threads should read this product direction before planning work.

## Stage 2 status

Stage 2 implementation is on `product/stage-2-any-pull-request`, based on the current `origin/main` at branch creation. It adds committed Git change inventory and deterministic classification, `specoracle scope`, and normal-check PR-wide coverage/status aggregation with protected report output. The approved Stage 2 spec is [Any pull request](specs/stage-2-any-pull-request.md); task records are [S2-01](tasks/stage-2-s2-01-inventory-and-classifier.md), [S2-02](tasks/stage-2-s2-02-scope-command.md), [S2-03](tasks/stage-2-s2-03-check-integration.md), and [S2-04](tasks/stage-2-s2-04-verification-and-handoff.md). Stage 1 remains `revise`; no existing milestone `passes` field was changed.

Verification on 2026-12-26: `python -B -m pytest -q -p no:cacheprovider --tb=short` exited 0 (`839 passed, 18 skipped in 210.35s`); focused regressions for the latest status fixes exited 0 (`6 passed`); `ruff check src tests`, `ruff format --check src tests` (`108 files already formatted`), `python -m mypy src` (`49 source files`), `python -m compileall -q src`, and `git diff --check` all exited 0. The embedded workflow report validator compiled successfully. Review findings about incomplete-execution precedence, exact path attribution, type-change patch accounting, and selected-target headline attribution are fixed. The GPT-6.2-Sol medium re-review run hit its usage limit before returning a review; no replacement model was used. The branch was pushed as `product/stage-2-any-pull-request`, and [PR #10](https://github.com/sohamRaorane/SpamDemolisher/pull/10) is open. The PR is not merged; Stage 1 remains `revise` and no milestone `passes` field changed.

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

## Stage 3 status

Stage 3 implementation is complete on `product/stage-3-real-python-functions`, commit `c690dac`. It adds per-callable live plan generation and evidence aggregation, realistic multi-file labeled fixtures, deterministic evaluation and repeat checking, mutation outcome denominators, and Stage 3 documentation. Stage 1's `revise` recommendation and existing milestone `passes` fields remain unchanged.

Verification on 2026-12-27:
- `python -B -m pytest -q -p no:cacheprovider`: exit 0, 882 passed, 2 skipped in 495.96s.
- `python -B -m evals.stage3_realistic --timeout 20`: exit 0, status COMPLETE; supported callables 3/3, defects detected 2/2, false alarms 0/3, expected incomplete count 1/12.
- `python -B -m evals.stage3_repeat_check -- python -B -m evals.stage3_realistic`: exit 0, identical output across two Docker-backed runs.
- `python -m ruff check src tests evals`: exit 0.
- `python -m ruff format --check src tests evals`: exit 0, 190 files already formatted.
- `python -m mypy src`: exit 0, 49 source files.
- `python -m compileall -q src evals`: exit 0.
- `git diff --check`: exit 0.

A GPT-6.2-Sol medium re-review reported no unresolved P1/P2 findings; it notes that unclear-ticket and async-signature checks are fixture-specific. Follow-up review fixes were merged through [PR #13](https://github.com/sohamRaorane/SpamDemolisher/pull/13). Stage 3's original implementation was merged through [PR #11](https://github.com/sohamRaorane/SpamDemolisher/pull/11) into `main` at merge commit `497180f`. No milestone `passes` fields changed.

## Stage 4 status

Stage 4's trusted-base replay workflow and install guide were merged into `main` through PR #14. Same-repository pull requests targeting `main` are evaluated; fork PRs get a tokenless `NOT CHECKED` summary before checkout or fetch. The workflow has no path filter. The GitHub token is used only by the trusted SHA-fetch step; PR files are staged into the existing restricted sandbox. Manual dispatch was removed after independent review confirmed the selected dispatch ref supplies the workflow definition and can replace an in-workflow trust guard.

Verification on 2026-12-27:
- `python -B -m pytest -q -p no:cacheprovider`: exit 0, 897 passed, 2 skipped in 798.87s.
- `python -B -m pytest -q -p no:cacheprovider tests/test_stage4_install.py`: exit 0, 15 passed.
- Workflow plus two copyable guide YAML snippets parsed with PyYAML; exact fork and evaluation job gates are asserted in tests. `actionlint` is unavailable locally.
- Ruff lint and format (191 files), mypy (49 files), compileall, and `git diff --check`: exit 0.
- A local replay against the Stage 4 PR itself returned NOT CHECKED because it does not change the demo's selected Python target. No hosted workflow run was available before the workflow reached `main`.
- Two local clean-synthetic CLI attempts stopped at Git revision resolution; the second cause was not established. Per the repository's two-attempt rule, this path was not retried, so S4-03 acceptance remains open.
- GPT-6.2-Sol medium found three remaining Stage 4 test-guard gaps. Commit `6ba5594` now asserts the exact fork condition and empty permissions and scopes the setup reporter condition to that named step. Focused tests and a separate read-only verification found no remaining P1/P2 issue in those checks.

Stage 4 implementation is merged, while S4-03 first-user acceptance remains pending because the clean synthetic success/defect run is unresolved. Keep implementation state distinct from real-user acceptance. No existing milestone `passes` fields changed.

## Stage 5 pilot kit status

Stage 5's approved pilot kit is prepared on `stage5/pilot`. It includes participant and onboarding guidance, opt-in/withdrawal and data-handling rules, weeks 1–3 check-ins, a week-four exit review, a pseudonymous tracker schema, and an evaluation template. No telemetry or automatic upload was added. S5-01, S5-02, and S5-03 kit deliverables are prepared; independent review acceptance is pending.

The Stage 5 real-world outcome remains pending: the user must recruit 3–5 volunteer teams and run the four-week pilot. The gate defines `C` as teams completing all four weeks, `K` as four-week completers with an explicit enabled/disabled state at the week-four exit review, and `E` as four-week completers explicitly enabled at week four. Early withdrawals are recorded separately as attrition and excluded from `C`, `K`, and `E`. The gate is not evaluated unless `C >= 3` and `K >= 3`; then it is met only when `3*E >= 2*C`. Unknown week-four states remain in `C`, not `K` or `E`. A known disabled state for a four-week completer remains counted; deletion requests remove the raw row and are handled according to the participant's separate consent for retaining a non-attributable aggregate.

Attempt unit: one `pull_request_target` workflow attempt per Actions run for an `opened`, `synchronize`, or `reopened` PR targeting `main`. Fork and explicitly logged out-of-target attempts are `NOT CHECKED`. Each attempt must reconcile to one status (`PASS`, `WARN`, `FAIL`, `INCOMPLETE`, `NOT CHECKED`) or one missing-report outcome. Weeks 1–3 are weekly check-ins; week 4 is recorded once in the exit review. No existing milestone `passes` fields changed.

Initial pilot-kit verification on 2026-12-27: `python -m ruff check src tests evals`, `python -m ruff format --check --no-cache src tests evals` (191 files), `python -m mypy src` (49 files), and `python -m compileall -q src evals` exited 0 before the latest documentation-only fixes. Astra's first review identified gaps in the gate denominator, onboarding attempt reconciliation, accidental-content removal, check-in accounting, and explicit no-telemetry wording; a follow-up closed those and found an ambiguity between the first onboarding attempt and first eligible run. `first_run_outcome` now means the first eligible same-repository `main` PR attempt; forks/out-of-target attempts remain in onboarding counters. Fresh independent review is pending. Latest focused checks: `git diff --check` and `git diff --check origin/main` exited 0; manual link/schema/accounting validation exited 0, with all 7 pilot/spec/handoff Markdown files' local links resolving, 62 unique non-identifying tracker columns, and the first-run, attempt, check-in, privacy, and gate rules explicit. One earlier focused assertion exited 1 because it expected a specific phrase instead of equivalent wording; the corrected validator passed. These checks establish kit readiness only; the four-week pilot and real-world outcome remain pending.
