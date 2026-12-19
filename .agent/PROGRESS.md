# Progress

## Current focus

T-010 - Compare PR tests, model review, and implementation-visible test generation.

## Handoff log (append only, newest last)

### 2026-12-18 12:12 · T-001 · partial · parent cb91570

- Changed the operating contract, task list and [architecture decisions](../ENGINEERING_DECISIONS.md). OpenCode owns the first implementation in an isolated checkout.
- Verified Python 3.12.3, pytest 9.1.1, Ruff 0.11.8 and mypy 2.3.1 are available. The baseline fast command found no test file in the original documentation-only commit.
- Next, review the OpenCode diff and run the acceptance checks independently before setting T-001 to passing.
- The user selected GPT-6 Luna medium for coordination and maintenance. Verified the thread setting. Astra medium owns design and evaluation. OpenCode medium owns coding.

## Gotchas

- A deletion-only Git hunk points at a gap. Avoid assigning it to the next function. See [extractor design](../ENGINEERING_DECISIONS.md#extractor-design-and-scaling).

## Backlog

- No unrelated issues recorded.

### 2026-12-18 13:10 · T-001 · done · 53833c3

- Astra reviewed the extractor fixes, including deletion-only edits, renamed files, quoted Unicode paths, safe `None` annotations, bounded docstrings and body-only changes. Review passed after the rename fix.
- Verified `python -m pytest -q` (12 passed), `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, and `python -m compileall -q src`.
- Pushed `53833c3` to `origin/main`. The local and remote main refs matched.
- Next, implement T-002's first labeled boundary fixture in an isolated OpenCode checkout.
- Caveat: Python bytecode caches remain untracked in the local worktree.

### 2026-12-18 13:20 · T-002 · done · 8859f99

- Added the boundary eligibility ticket, known-good and off-by-one implementations, weak PR suite and fixture documentation.
- Astra independently verified age 18 is the counterexample and the weak tests pass both implementations. Fixture tests and full suite passed with 16 tests. Ruff, format, mypy and compileall passed.
- Pushed `8859f99` to `origin/main` after Astra review.
- Next, implement the Docker sandbox and timeout acceptance for T-003.
- Caveat: Astra's review environment did not have Docker, so sandbox verification remains for T-003.

### 2026-12-18 14:50 - T-003 - in progress - parent 4a13067

- Continued on `feature/m3-sandbox-hardening`; left Python cache directories untracked. Added fixed Docker `none` logging, finite timeout validation, cancellable pipe draining, bounded process cleanup, safer reader startup, staged path control/prefix validation, and symlinked-root support while rejecting symlink children.
- Added regression coverage for non-finite API/CLI timeouts, logging args, path controls and conflicts, symlinked roots, retained pipe writers, reader startup failure, reaping failure, delayed container creation cleanup, unexpected reader errors, high file descriptors, and bounded `docker rm` handling.
- Checks: focused sandbox suite passed (53 passed, 1 skipped); full suite and remaining static checks are next. Docker is available again (27.0.3), and `python:3.12-slim` is present locally.
- Astra re-review is pending after addressing the second review's findings. T-003 remains `passes: false` until review and full acceptance are complete.
- Next: run full pytest with Docker, Ruff, format, mypy, compileall, address Astra findings, then update task status and commit after review. Push the feature branch and open its PR after acceptance.
- Caveat: local `main` and remote refs were not changed; cache folders remain untracked.

### 2026-12-18 14:52 - T-003 - in progress - parent 4a13067

- Re-ran full acceptance with Docker Desktop 27.0.3 and the pinned image available: `python -m pytest -q` passed (69 passed, 1 skipped). Live integration covered the offline network, infinite-loop timeout/container removal, and good/buggy fixture executions.
- Focused sandbox suite passed (53 passed, 1 platform-dependent symlink skip). Ruff check, Ruff format check, mypy, compileall, and `git diff --check` passed.
- Fixed all findings from Astra's first two reviews, including bounded Docker cleanup without captured pipes, protection around all post-launch setup, and POSIX polling for high-numbered descriptors. Astra's final read-only review is pending.
- T-003 remains `passes: false` until Astra approves. Next: address any final review findings, then update task status, commit, push the feature branch, and open its PR. Continue with T-004 afterward within the active work session.
- Caveat: cache folders remain untracked; local `main` and remote refs remain unchanged.

### 2026-12-18 14:58 - T-003 - in progress - parent 4a13067

- Addressed Astra's Windows alias findings: reject trailing dots/spaces, invalid Windows filename characters, and reserved device names; detect case-insensitive aliases; reserve staging destinations before copying to catch NTFS 8.3 collisions. Pipe probes now use `WinDLL(..., use_last_error=True)`, treat broken pipes as EOF, and surface other errors without blocking reads.
- Added an NTFS short-name regression test; it passed on this host. Focused sandbox tests now pass (64 passed, 1 skipped). Full suite and static checks are being rerun after these final changes.
- Astra's next read-only review is pending. Do not mark T-003 complete until review passes; live Docker integration had passed before this final Windows-only staging adjustment.

### 2026-12-18 15:10 - T-003 - in progress - parent 4a13067

- Fixed Astra's final cleanup findings: if temporary capture files cannot be created, Docker removal falls back to five bounded `DEVNULL` attempts; truncated capture output forces another removal attempt so a late `No such container` message cannot produce false success.
- Added regressions for zero-exit absent-container output, absent-container text after the capture limit, and temporary-file creation failure. Full suite passed (84 passed, 1 skipped); focused sandbox passed (68 passed, 1 skipped); Ruff, format, mypy, and compileall passed. Live Docker tests passed.
- Astra final re-review is required for the latest cleanup changes. T-003 remains `passes: false` pending approval.
- The two-hour keep-awake helper is running as hidden PowerShell process 24204 and logs its start under the user temp directory; it will clear the system sleep request and delete its script after two hours.

### 2026-12-18 15:13 - T-003 - done - commit c40bf23 (parent 4a13067)

- Committed the reviewed sandbox hardening as `c40bf23` (`fix(m3): harden sandbox staging and cleanup`) and pushed `feature/m3-sandbox-hardening`.
- Opened PR https://github.com/sohamRaorane/SpamDemolisher/pull/1 against `main`.
- Next: start T-004 when the user approves adding Hypothesis; then continue the lowest-priority incomplete task while the two-hour session remains active.

### 2026-12-18 15:28 - T-004 - in progress - parent 24655ca

- Started `feature/t4-structured-plans`, based on the pushed M3 feature head so T-004 remains separate from T-003 and can later target its base branch.
- Added a strict standard-library parser for one bounded integer-threshold plan, a fixed Hypothesis source compiler, a labeled JSON plan for the age-18 boundary, and eight validator/compiler tests. No Hypothesis dependency or Docker image changes made.
- Checks: `python -m pytest -q tests/test_plan.py` (8 passed), Ruff, format check, mypy, compileall passed.
- Next: user approval for Hypothesis dependency is pending. Once approved, add the pinned runtime image, execute the compiled plan against both fixture implementations, verify Hypothesis shrinks the buggy case to age 18, then seek Astra review.
- Caveat: T-004 remains incomplete and uncommitted. Python caches remain untracked; no changes to `main`.

### 2026-12-18 15:32 - T-004 - in progress - parent 24655ca

- Hardened the fixed-plan model against direct constructor use and capped identifier lengths. The internal compiler ignores ticket criterion text and emits only fixed, supported Hypothesis constructs.
- Checks: plan suite passed (10 passed); full suite passed (90 passed, 5 skipped); Ruff, format, mypy, compileall passed. Four sandbox integration tests skipped because Docker Desktop stopped again; its service cannot be started from this non-elevated session. Earlier M3 live Docker checks passed.
- Hypothesis dependency approval is still pending. T-004 replay and Docker image packaging remain blocked on that approval and a working Docker engine.

### 2026-12-18 15:11 - T-003 - done - parent 4a13067

- Astra independently approved T-003 after the cleanup, Docker race, proxy, path, and Windows alias findings were fixed. Updated T-003 acceptance to passing.
- Final checks: full `python -m pytest -q` passed (84 passed, 1 skipped); focused sandbox passed (68 passed, 1 skipped); Ruff, format, mypy, compileall passed. Docker 27.0.3 live integration covered disabled network, timeout removal, fixture behavior, and synthetic proxy credentials.
- Next: commit and open the M3 feature PR; start T-004 after dependency authorization. Hypothesis is not installed and no dependency manifest exists, so T-004 is paused pending the user's answer to the AGENTS.md dependency approval question.
- Caveat: Python cache directories remain untracked. No changes to local or remote `main`.

### 2026-12-18 15:52 - T-004 - partial - parent 24655ca

- Added the fixed integer-threshold plan fixture, bounded JSON/schema validation, duplicate-key and forged primitive/subclass regressions, and a Hypothesis source compiler. The compiler now requires the exact validated plan type and a real extracted `PublicFunction`; its target and keyword argument must match the parsed interface, and unsupported required parameters are rejected.
- Astra reviewed the complete local diff with no remaining code findings. `python -m pytest -q tests/test_plan.py` passed (16 tests); full `python -m pytest -q` passed (96 passed, 5 skipped); Ruff check and format, mypy, compileall passed.
- T-004 stays `passes: false`: Hypothesis is not installed and approval to add the dependency/runtime image is still pending; Docker Desktop's engine is unavailable. Generated tests have not yet run in the sandbox, and the minimized failure has not been observed.
- Next: after dependency approval and Docker availability, run the generated plan against good and buggy implementations, verify the `age=18` counterexample, then repeat all checks and get Astra's final acceptance review. Do not push this incomplete task. Python caches remain untracked; no `main` changes.

### 2026-12-18 16:30 - T-004 - partial - parent a6acfc3

- Added a Hypothesis image recipe and sandbox replay test. The generated plan runs directly with Python so pytest is not needed in the image; the image installs only the pinned runtime requirement and does not copy fixture sources.
- Astra reviewed the revised diff with no actionable code findings. The focused suite passed (16 passed, 1 skipped); Ruff, format, mypy, and compileall passed. A local non-sandbox replay passed the good fixture and reproduced the buggy fixture at `age=18`.
- Live verification remains blocked: Docker API requests fail under both `desktop-linux` and `default` contexts; `com.docker.service` reports stopped. The integration test skipped because the daemon/image was unavailable. Keep T-004 `passes: false`; do not push.
- Next: restore a reachable Docker daemon, build `specoracle-boundary-eligibility:latest`, run the sandbox replay and full checks, then complete T-004 review. Continue to T-005 afterward. Cache directories remain untracked.

### 2026-12-18 16:44 - T-004 - passed - parent 2145140

- Built the pinned Hypothesis runtime and replayed both fixtures in Docker 27.0.3. Reference exited 0 and the buggy fixture exited 1 with Hypothesis reporting `age=18`. Neither timed out or reported cleanup errors.
- Full suite passed with 101 passed and one POSIX-only skip on Windows. Ruff check, Ruff format, mypy, and compileall passed.
- Astra independently reran extraction and Docker replay and approved T-004. The result is the unique minimal failing age; it does not demonstrate a separate shrink step.
- Next: merge T-004 through its feature PR and begin T-005 from main.

### 2026-12-18 17:18 - T-005 - implementation reviewed - parent 73c13e6

- Added a fixed request boundary over ticket plus approved callable fields, bounded plan generation with safe retries, strict unsupported responses, and a bounded OpenAI Responses transport tested with mocked I/O. Added a replay CLI that fingerprints the exact request and checks ten independent thread links, unique normalized IDs/URLs, provider/model identity, and per-attempt request hashes.
- Astra's findings on schema correctness, unsupported markers, response validation, attempt provenance, and canonical link uniqueness were fixed and re-reviewed. Luna added edge-case tests for bounds, retry attempts and data leakage.
- Checks: full suite passed (144 passed, 6 skipped). The six skips are one Windows-inapplicable POSIX test and five Docker integration cases because Docker is unavailable. Ruff, format, mypy, compileall passed. Focused generation and recording suite passed (48 tests).
- T-005 remains `passes: false` pending the user's authorized ten independent model recordings and replay with at least 9 valid first responses. No external API key is available; user directs Luna subagents as the evaluation provider. The API adapter is tested with mocked transport only.
- Next: make ten fresh Luna requests against the frozen prompt, retain each task link and response, replay the recording, then get Astra's final acceptance review and merge the T-005 PR. Python caches remain untracked.

### 2026-12-18 17:26 - T-005 - passed - parent 92c0676

- Added `evals/generation/recording.json` containing ten independent GPT-6 Luna delegated-task first responses, their unique task links, and the frozen request fingerprint. The replay evaluator accepted all ten (10/10, above the 9/10 threshold).
- Checks: full `python -m pytest -q` passed (144 passed, 6 skipped); `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, and `python -m compileall -q src` passed. The six skips are five Docker integration cases and the Windows-inapplicable POSIX case. Recording replay passed 10/10.
- T-005 acceptance is true. The Responses API transport remains tested with mocked I/O; these recorded evaluations used the user's requested GPT-6 Luna delegated tasks, not an OpenAI API key or API call.
- Next: Astra's read-only review of the final commit, then push the feature branch, open and merge its PR. After merge, start a new thread for T-006 through T-008 as requested. Python cache directories remain untracked.

### 2026-12-18 20:06 - T-006 - passed - parent c40add8

- Added AST/token-based changed-line comparison mutants and a Docker sandbox runner with a non-empty passing-baseline gate, separate killed/survived/error/timeout outcomes, and a nullable resolved-mutant score. Added pytest to the sandbox requirements with user approval.
- Live Docker acceptance on 27.0.3: labeled weak suite baseline passed and score was 0.0% (boundary mutant survived); suite asserting age 18 passed baseline and scored 100% (mutant killed).
- Checks: full suite 162 passed, 1 skipped; focused mutation suites 13 passed; Ruff check/format, mypy and compileall passed. Docker integration ran without skip.
- Next: Astra final review, then feature PR and merge. Python caches remain untracked.

### 2026-12-18 20:42 - T-006 - fixes implemented - parent b83720b

- Addressed Astra's five findings: only assertion failures from test cases count as kills; form-feed does not split source lines; AST UTF-8 byte columns convert to tokenizer character offsets; chained comparison mutation IDs include operator columns; Current focus is T-006.
- Added regression tests for runtime/setup failures, form-feed, Unicode, and chained comparisons. Focused mutation and live Docker acceptance tests passed (19 passed); full suite passed (168 passed, 1 skipped). Ruff, format, mypy, compileall passed.
- T-006 remains `passes: false` pending Astra re-review. Next: commit fixes, request Astra re-review, then merge the T-006 PR.

### 2026-12-18 20:16 - T-006 - re-review pending - parent 0f8563e

- Replaced global output matching with a staged pytest hook that records per-test call/setup outcomes; only call-phase assertion failures kill. All-skipped runs are errors and excluded from the score. Added mixed-failure and all-skipped regressions.
- Rechecked: full suite 171 passed, 1 skipped; focused mutation suite including live Docker acceptance 14 passed; Ruff check/format, mypy, compileall passed.
- Historical T-006 entries above were appended out of chronological order; retained per append-only rule. Keep T-006 `passes: false` until Astra re-review.

### 2026-12-18 20:18 - T-006 - teardown finding open - parent 447b4ff

- Astra found pytest teardown TypeErrors were not included in scoring classification when the call phase also asserted. T-006 remains `passes: false`.
- Luna workers are adding teardown-phase handling and a regression. Next: focused tests, live Docker replay, full checks, then Astra final review.

### 2026-12-18 20:20 - T-006 - teardown fix ready for review - parent 447b4ff

- Pytest plugin now records teardown failures; any teardown error makes the mutant unresolved even when its call phase asserted. Baselines with teardown errors fail closed.
- Regression covers call AssertionError plus teardown TypeError. Focused mutation and live Docker acceptance passed (23 passed); full suite 172 passed, 1 skipped; Ruff, format, mypy, compileall passed.
- T-006 remains `passes: false` pending Astra re-review.

### 2026-12-18 20:22 - T-006 - accepted - parent 5143f75

- Astra confirmed no blocking findings and verified teardown failures remain excluded. Fixed the low-severity diagnostic by including call/setup/teardown counts in the error detail.
- Checks after the diagnostic change: focused regressions 7 passed; Ruff check/format, mypy, compileall, and diff checks passed. Prior full suite 172 passed, 1 skipped; live Docker acceptance weak 0.0 versus boundary 1.0.
- T-006 acceptance is true. Next: commit diagnostic, push feature branch, open/merge PR, then start T-007 on its separate branch.

### 2026-12-18 20:31 - T-007 - implementation in progress - parent efd09c4

- Started `feature/t7-check-report` from merged T-006 `origin/main`; fast baseline passed 12 tests. Added `specoracle check` console entry point and fail-closed Markdown report, and corrected the boundary fixture plan criterion using Astra's recommendation.
- Tests so far: report/CLI unit tests and plan tests passed (22 passed, 1 Docker skip); Ruff, format, mypy passed. Editable install succeeded. Installed CLI wrote an `INCOMPLETE` report with spec outcome unknown when Docker returned HTTP 500.
- Next: complete temp-Git dirty-worktree acceptance, rerun the demo with a healthy Docker engine, full checks, and Astra review. T-007 remains `passes: false`.

### 2026-12-18 20:34 - T-007 - implementation verified - parent efd09c4

- Added `specoracle check` console entry, committed-head snapshot loading, offline plan validation/compiler, sandbox spec execution, changed-line mutation evaluation, typed fail-closed Markdown report, and README demo command. The fixture plan criterion now matches the ticket exactly per Astra's recommendation.
- Installed command and README demo ran against refs `cb91570..857fef0`: report `WARN`, spec passed, mutation score 0.0%, one boundary edit survived. Temp-Git acceptance dirtied worktree decoys and confirmed the CLI read committed head blobs. Incomplete Docker run also produced INCOMPLETE with unknown spec evidence and nonzero exit.
- Checks: full suite 179 passed, 1 skipped; CLI/report/plan focused 24 passed; Ruff, format, mypy, compileall passed. T-007 remains `passes: false` pending Astra final review.

### 2026-12-18 20:37 - T-007 - review changes requested - parent a8a1080

- Astra found exit codes 2–5 and 137 were treated as completed spec failures, historical reads required live worktree files, and README report path disagreed with the demo artifact.
- T-007 remains `passes: false`. Luna fixes and regression tests are in progress; README path corrected.
- Next: rerun report/CLI tests, full suite, installed demo, static gates, then Astra re-review.

### 2026-12-18 20:40 - T-007 - review fixes verified - parent a8a1080

- Addressed Astra's findings: pytest infrastructure exits 2–5 and container exits 125–127/137 are INCOMPLETE/unknown, ordinary assertion exit 1 remains a completed FAIL, refs are pinned once, and missing worktree files do not prevent committed-head reads. README report path matches artifact.
- Checks: full suite 190 passed, 1 skipped; focused CLI/report/plan and temp-Git tests passed; Docker 27.0.3 reachable; Ruff, format, mypy, compileall passed.
- Next: rerun installed demo, commit fixes, and request Astra re-review. T-007 remains `passes: false`.

### 2026-12-18 20:30 - T-006 - review changes requested - parent b83720b

- Astra found that non-assertion pytest failures could count as kills, form-feed line semantics could target the wrong source line, Unicode offsets could miss operators, chained comparisons could share IDs, and Current focus remained stale.
- T-006 acceptance reset to false while fixes are in progress. Fixes are split by file across Luna workers; regressions are being added separately. No PR has been opened.
- Next: rerun focused and full tests plus live Docker weak/strong score replay, then request Astra re-review.

### 2026-12-18 20:48 - T-007 - second review fixes verified - parent b04db89

- Astra found skipped generated properties could appear successful, unrecognized pytest exits were treated as completed, and worktree symlinks could redirect Git input paths. The CLI now requires pytest's two-property pass summary with no skips, accepts only exits 0/1 as completed, and preserves lexical requested paths when loading pinned commit blobs.
- Demo rerun against Docker: report `WARN`, spec properties passed, mutation score 0.0%, one boundary mutant survived. Full suite 199 passed, 1 skipped; Ruff, format, mypy, compileall and diff checks passed.
- T-007 remains `passes: false` pending Astra's next independent review. Next: commit the latest fixes, re-review, then merge the T-007 branch before starting T-008 on its own branch.

### 2026-12-18 20:51 - T-007 - skip-proof follow-up verified - parent b04db89

- Generated Hypothesis properties are now pytest-collected rather than called at import. This lets pytest report per-property skips; a Docker regression reproduced exit 0 with one pass and one skip, which the CLI rejects as incomplete. T-004 replay now invokes pytest and asserts both properties passed. Unknown process exits and lexical Git paths remain covered.
- Docker README demo still reports `WARN`, checks complete, spec passed, 0.0% mutation score, and one surviving boundary mutant. Full suite 200 passed, 1 skipped; Ruff, format, mypy, compileall and diff checks passed.
- T-007 remains `passes: false` pending Astra re-review. Commit these fixes, then request a new independent review.

### 2026-12-18 20:59 - T-007 - structured property evidence verified - parent 0a47f71

- Astra found that matching terminal text could be spoofed and exit-0 skips were still treated as completed failures. The CLI now collects per-property setup/call/teardown outcomes through a generated pytest plugin. It requires exactly the two expected properties, complete phases, and consistent process exit status; skips, xfails, teardown failures, missing tests, and unknown exits produce INCOMPLETE with unknown spec status.
- Docker reproduced both properties passing and the skip case exiting 0 with one pass/one skip; the classifier accepts only the former. README demo reports WARN, spec passed, score 0.0%, and one survivor. Full suite 203 passed, 1 skipped; Ruff, format, mypy, compileall and diff checks passed.
- T-007 remains `passes: false` pending Astra's independent re-review. Next: commit, re-review, then merge T-007 and start T-008 on a separate branch.

### 2026-12-18 21:05 - T-007 - bounded and malformed evidence fixes verified - parent a04ed5f

- Astra found bounded capture could elide skip evidence and malformed JSON phase values could raise. The plugin marker now uses the dedicated stderr stream; SandboxResult reports truncation for both streams, and the classifier rejects any truncated evidence. JSON phase values must be exact strings before outcome checks.
- Added regressions for truncated output, malformed arrays/lists, marker text in ordinary stdout, and live skip/xfail. Docker demo remains WARN with both spec properties passed and one mutation survivor. Full suite 208 passed, 1 skipped; Ruff, format, mypy, compileall and diff checks passed.
- T-007 remains `passes: false` pending Astra re-review. Commit and request a fresh review.

### 2026-12-18 21:09 - T-007 - duplicate and oversized evidence fixes verified - parent 7e7379e

- Astra found repeated pytest phase reports and duplicate JSON keys could overwrite skipped evidence, and very large integer decoding could raise. The plugin now marks repeated phase reports invalid; JSON parsing rejects duplicate keys at every level and catches oversized/deep input failures.
- Full suite 212 passed, 1 skipped. Ruff, format, mypy, compileall and diff checks passed. Docker demo remains WARN with spec passed and one surviving boundary mutation.
- T-007 remains `passes: false` pending Astra re-review. Commit and request review of this revision.

### 2026-12-18 21:14 - T-008 - implementation planning - parent d643c89

- T-007 passed Astra review and merged via PR #5 at `d643c89`. Created the separate `feature/t8-usage-cache` branch from updated `origin/main`; the unmodified fast extraction baseline passed 12/12.
- T-008 acceptance is to report tokens, cost and latency, and prove identical requests hit cache while changed prompts invalidate. No API key is available; provider tests must remain mocked. Astra design recommendation is pending before implementation.
- Next: record Astra's decision, split independent provider/cache work across Luna agents, integrate sequentially, run full checks and acceptance, request Astra review, and merge T-008.

### 2026-12-18 21:39 - T-008 - implementation verified, review pending - parent 764cbe4

- Implemented metered Responses usage, Decimal cost estimates when rates are supplied, cumulative retry metrics, validated-plan atomic JSON caching, cache-key invalidation, and usage/replay reporting. The CLI remains offline and labels committed-plan replay with zero provider calls/spend and total elapsed time.
- Checks: full suite 241 passed, 9 skipped; focused provider/cache/report tests passed; Ruff, format, mypy, compileall and diff checks passed. No API key or live provider call was used. Docker returned HTTP 500 during the demo rerun; the run reported INCOMPLETE and the prior tracked successful T-007 artifact was restored.
- T-008 remains `passes: false` pending Astra review. Next: commit the implementation, obtain Astra review, address findings, rerun tests, then open/merge the separate T-008 PR.

### 2026-12-18 21:13 - T-007 - acceptance passed - parent a3489fa

- Astra's independent review found no actionable issues at `a3489fa`. T-007 acceptance is supported: the installed README command completed against Docker and reported the checked revision, passing specification properties, 0.0% mutation score, and the surviving age-boundary edit; incomplete execution and skipped/xfail outcomes fail closed.
- Final checks: 212 passed, 1 skipped; Ruff check/format, mypy, compileall and diff checks passed. Docker demo returned WARN with checks complete and one expected survivor. `.agent/tasks.json` now records T-007 as passing.
- Next: commit acceptance state, push/open/merge T-007 PR, then create a separate T-008 feature branch from updated main.

### 2026-12-18 21:52 - T-008 - acceptance passed - parent 0de9649

- Astra found and reviewed fixes for cache model/settings identity, dynamic mock handling, measured-usage report labeling, strict cache version types, metered callback binding, and uninitialized optional slots. Astra's acceptance evaluation passed T-008: usage reporting, validated cache hits, and changed-request invalidation are covered.
- Final checks: `python -m pytest -q` passed (254 passed, 9 skipped); focused generation/cache/provider/report tests passed (74); Ruff, format, mypy, compileall, and `git diff --check` passed. Provider calls remain mocked; no live API key was used. Docker demo had previously returned HTTP 500 and remains unavailable for that optional live check.
- `.agent/tasks.json` records T-008 as passing. Next: commit and push the feature branch, open and merge the T-008 PR, then begin T-009 on a separate feature branch.
- Caveat: generated `__pycache__` and `src/specoracle.egg-info` remain untracked and are excluded from commits.

### 2026-12-18 22:10 - T-009 - implementation pending Docker acceptance - parent 121aa06

- Started `feature/t9-golden-evaluation` from the merged T-008 `origin/main`. Astra recommended deterministic offline replay and explicitly limiting the interpretation of the first supported-plan dataset.
- Added 20 hand-labeled inclusive-integer boundary folders, `python -m evals.run`, six-metric Markdown output, denominator/incomplete reporting, Docker preflight, a saved evaluation artifact, and shared spec-result classification outside the CLI module.
- Checks: full suite 258 passed, 9 skipped; golden catalog/report tests and extraction baseline passed; Ruff, format, mypy, compileall, and diff checks passed. The actual eval command exited 1 before starting cases: Docker CLI returned exit 125 because the Docker Desktop `_ping` API returned HTTP 500. Artifact records 0/20 attempted and every metric as N/A; T-009 remains `passes: false`.
- Next: request Astra review of the committed runner and catalog, retry full Docker evaluation when the engine responds, then continue T-010 on a separate feature branch. T-011 still requires explicit CI/publishing approval. T-012 depends on measured evaluation artifacts.
- Caveat: the initial catalog is intentionally narrow: all plans exercise inclusive integer thresholds and the labeled bugs are strict-boundary off-by-one variants. It does not establish general ticket understanding or live-model cost/quality.

### 2026-12-18 22:22 - T-009 - Astra findings fixed, Docker acceptance blocked - parent 78c5f44

- Astra found metric denominator errors, an unchecked Docker preflight marker/dependencies, unverified witness metadata, and weak suites accepting partial passes. The runner now requires pytest/Hypothesis imports and its exact marker, verifies each reference/bug pair at the witness inside Docker, requires all weak-suite tests to pass, counts each complete mutation-backed PR suite once, and keeps completed bug evidence even if unrelated checks are incomplete.
- Added focused tests for preflight markers, witness classification, complete weak suites, mutation denominator exclusion, and manifest safety; a separate Luna task added AST-only checks for all 20 fixtures.
- Checks: full suite 272 passed, 9 skipped; Ruff check/format, mypy, compileall, and diff checks passed. Golden command still stops before case execution because Docker Desktop `_ping` returns HTTP 500 (exit 125); T-009 remains `passes: false`.
- Next: commit fixes and ask Astra for re-review; retry T-009's complete Docker run when the engine is available. T-010 design is ready; start its separate branch after T-009 review.
- Caveat: benchmark scope remains inclusive integer thresholds and strict-boundary off-by-one bugs only.

### 2026-12-18 22:26 - T-009 - review coverage complete, acceptance still blocked - parent 62437a2

- Added Astra-requested regressions proving weak-test detection counts one PR suite once when a case has multiple bugs, and that every bug witness executes before the bug enters detection metrics. Invalid witnesses are excluded and recorded as incomplete.
- Checks: full suite 274 passed, 9 skipped; focused evaluation/classification/catalog tests passed; Ruff, format, mypy, compileall, and diff checks passed.
- Docker preflight still fails with the Desktop `_ping` HTTP 500, so no golden case was executed. Keep T-009 `passes: false`; next obtain Astra re-review, then continue T-010 on its own feature branch while waiting for Docker.

### 2026-12-18 22:31 - T-009 - final test coverage re-review - parent 0e54d3a

- Strengthened the witness regression to use distinct bug implementations, run the invalid witness first, and assert which implementation was mounted for each witness. This prevents repeatedly checking the same implementation or stopping at the first invalid witness from passing the test.
- Checks: full suite 274 passed, 9 skipped; Ruff check/format, mypy, compileall, and `git diff --check` passed. `python -m evals.run` still exits 1 at Docker preflight: the Desktop engine `_ping` returns HTTP 500, so 0/20 cases ran and T-009 remains `passes: false`.
- Next: commit the test and progress update, request Astra's independent re-review, and continue with T-010 while Docker acceptance remains blocked.
- Caveat: generated `__pycache__` and `src/specoracle.egg-info` remain untracked and excluded from commits.

### 2026-12-18 22:35 - T-009 - Astra test-fixture correction - parent 64578a2

- Astra identified that the invalid witness mock contradicted the first mounted implementation at age 18. Changed that distinct implementation to `age >= 17`, which agrees with the reference at age 18, and updated the mount assertion.
- Focused checks: `python -m pytest -q tests/test_eval_runner.py` passed (14). T-009 remains `passes: false`; the Docker `_ping` API returned HTTP 500 during the 20-case run, leaving 0/20 cases attempted.
- Next: rerun the full suite and checks, request Astra re-review, then continue T-010 on its feature branch.

### 2026-12-18 22:42 - T-009 - witness fixture naming cleanup - parent 5c13d58

- Renamed the synthetic `>=17` fixture and its label from “high threshold” to “low threshold,” as requested in Astra's final review. The fixture remains distinct from the known `>18` bug and agrees with the reference at witness age 18.
- Focused evaluation tests passed (14). No Docker acceptance change; T-009 remains pending the 20-case sandbox run.

### 2026-12-18 23:32 - T-011 - isolated feature branch ready - parent 121aa06

- The workflow restricts `pull_request_target` to `main`, uses trusted base code, fetches the base and authenticated PR head ref with a read-only token, verifies both SHAs, runs staged PR files only inside Docker, validates and HTML-escapes the report before job-summary publication, and propagates the CLI exit.
- Astra's final review found no blocker; the uppercase-SHA mismatch was fixed. YAML, Bash, embedded Python, exact-header behavior, HTML escaping, and diff checks passed. The full suite at the reviewed commit passed (294 passed, 9 skipped), and later workflow-only edits passed dedicated checks.
- At that time, Docker returned HTTP 500, so T-011 remained pending a real demo PR run. The follow-up PR run is now blocked before jobs by the public-repository Actions event policy; user approved allowing `pull_request_target` for only `.github/workflows/specoracle-demo.yml`, but the connected GitHub tools cannot change that repository setting.


### 2026-12-19 23:23 - T-009 - 20-case Docker evaluation completed - parent 68b8a08

- Docker recovered at 27.0.3. `python -m evals.run` completed all 20 cases: bug detection 20/20 (100%), false positives 0/20 (0%), mutation kills 0/20 resolved mutants (0%), weak-test detection 20/20 (100%), replay cost $0/0 tokens, average latency 21.752s; 0/20 incomplete.
- Full verification: `python -m pytest -q` passed 279 tests, 4 skipped; Ruff, format, mypy, compileall and `git diff --check` passed. The run used committed deterministic plans; it does not measure live model performance.
- `.agent/tasks.json` keeps T-009 `passes: false` pending independent acceptance review. Next: Astra review the refreshed artifact and evaluation implementation, then update results documentation and continue T-010.

### 2026-12-19 23:34 - T-009 - resolved-outcome denominator fix - parent 4278493

- Astra's final review found that an incomplete mutation run discarded already-resolved kills and survivals from the metric. Updated aggregation to count resolved statuses independently while retaining the incomplete warning and requiring complete mutation evidence for weak-suite scoring.
- Added a mixed kill/timeout regression. The Docker golden evaluation completed 20/20 with bug detection 100%, false positives 0%, mutation kill score 0%, weak-test detection 100%, replay cost $0/0 tokens, average latency 11.055s, and no incomplete cases.
- Checks: `python -m pytest -q` (283 passed, 1 skipped), focused evaluation tests (15 passed), Ruff, format, mypy, compileall, and `git diff --check` passed.
- Astra re-review found no blockers and supports acceptance. The reviewed report and implementation now preserve resolved outcomes from incomplete mutation runs without promoting incomplete cases or weak-suite results to complete.
- T-009 acceptance is complete for this narrow dataset. Next: finish T-010 comparison evidence. Its PR-test baseline is completed; model review and visible-generation baselines remain incomplete until genuine recordings are available.
- Caveat: the golden set still covers only inclusive integer threshold plans and strict-boundary off-by-one bugs; it does not estimate live-model quality.

### 2026-12-19 23:40 - T-010 - Docker PR baseline completed; model evidence missing

- Ran `python -m evals.compare --recordings evals/recordings/t10.json` with Docker available. PR-suite results completed for 20/20 cases: 0/20 buggy variants detected and 0/20 false positives. Model review and visible-generation remain `N/A` because genuine independent-context records are absent; the report lists both missing groups. T-010 remains `passes: false`.
- T-009's reviewed denominator fix and T-011's merged workflow were integrated from updated `main` on this T-010 feature branch. T-009 remains passing; T-011 awaits the user-approved repository event-policy setting and a successful demo run.
- Next: obtain genuine independent T-010 responses or keep those baselines explicitly incomplete; then finish T-012 documentation without claiming missing metrics.

### 2026-12-19 23:40 - T-010 - Docker PR baseline completed; model evidence missing

- Ran `python -m evals.compare --recordings evals/recordings/t10.json` with Docker available. The PR-suite baseline completed 20/20 with 0/20 bug detections and 0/20 false positives. Model review and visible-generation remain `N/A` because genuine independent-context records are absent; the report lists both missing groups. T-010 remains `passes: false`.
- T-009's reviewed denominator fix and T-011's merged workflow were integrated from updated `main` on this T-010 feature branch. T-009 remains passing; T-011 still awaits the user-approved repository event-policy setting and a successful demo run.
- Next: obtain genuine independent T-010 responses or keep the evaluation explicitly incomplete; then finish T-012 documentation without claiming missing metrics.
