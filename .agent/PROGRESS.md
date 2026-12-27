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

### 2026-12-19 23:49 - T-010 - fresh-context response collection started

- Exported all 60 canonical prompts (40 model reviews and 20 visible-generation prompts), requiring 180 independent first responses. Captured three genuine GPT-6 Luna responses for the `adult_eligibility` reference review in three separate T3 threads; the recording loader validates the group and its prompt/input hashes.
- Started two bounded Luna coordination batches for the next six prompt rows. Astra's final read-only code review is in progress. No response records are synthesized; T-010 remains `passes: false` until all required groups validate and the full Docker comparison completes.
- The latest Docker report still records a 20/20 PR baseline (0 bug detections, 0 false positives); model metrics remain unavailable until the recordings are complete.

### 2026-12-19 23:40 - T-010 - Docker PR baseline completed; model evidence missing

- Ran `python -m evals.compare --recordings evals/recordings/t10.json` with Docker available. The PR-suite baseline completed 20/20 with 0/20 bug detections and 0/20 false positives. Model review and visible-generation remain `N/A` because genuine independent-context records are absent; the report lists both missing groups. T-010 remains `passes: false`.
- T-009's reviewed denominator fix and T-011's merged workflow were integrated from updated `main` on this T-010 feature branch. T-009 remains passing; T-011 still awaits the user-approved repository event-policy setting and a successful demo run.
- Next: obtain genuine independent T-010 responses or keep the evaluation explicitly incomplete; then finish T-012 documentation without claiming missing metrics.

### 2026-12-20 00:04 - T-010 - comparison implementation verified, live replay blocked

- Completed T-010's canonical URL rejection fix and regression tests. Astra's independent review reported no findings. The strict recording loader now validates 30 model-review and 15 visible-generation attempts across 10 and 5 complete groups (45/180 required responses); all records have unique thread provenance and match exported prompt/input hashes.
- Full suite: 298 passed, 9 skipped. Ruff, format, mypy, compileall, and diff checks passed. Focused comparison tests: 23 passed.
- Docker Desktop's CLI still returns HTTP 500 from the Linux engine `/info` route, despite the user's restart. No new live comparison or GitHub Action acceptance could run. The current Markdown comparison artifact is from a prior Docker run before the recordings existed; do not treat its model N/A section as the latest recording summary.
- Next: retry Docker after a healthy engine response, finish all 180 first responses without synthesized entries, rerun T-010 in Docker, request Astra's final acceptance, then proceed to T-011's approved workflow policy and T-012 results write-up. Keep T-010, T-011, and T-012 `passes: false` until their acceptance evidence exists.

### 2026-12-20 00:14 - T-010 - partial model baseline recorded

- Added fresh GPT-6 Luna outputs through the `delivery_distance_band` group. Current validated recordings: 48 model-review attempts (16 complete groups) and 24 visible-generation attempts (8 complete groups), 72/180 total. An offline classification of only completed model-review groups yields 8/8 labeled bugs flagged, 0/8 reference false positives, and 16/16 unanimous decisions across 8/20 completed cases; these are partial exploratory numbers, not final dataset metrics.
- Focused comparisons (23 passed) and full suite (298 passed, 9 skipped), lint, format, mypy and compileall all pass. Astra found no issue with the latest canonical URL fix.
- Rechecked Docker Desktop: both `/info` and `/containers/json` return HTTP 500 from the Linux engine. No Docker replay can run until Docker responds. T-010, T-011 and T-012 remain pending; do not publish partial rates as acceptance results.
- Next: finish the remaining first responses, rerun the full comparison when Docker recovers, obtain Astra final review, then complete the GitHub Action and measured-results write-up. `artifacts/baseline-comparison.md` is still an older generated report and predates these records.

### 2026-12-20 00:20 - T-010 - half of model recordings validated

- Recorded 90/180 independent first responses: 60 model-review and 30 visible-generation, all strict-loader-valid across 20 and 10 complete prompt groups respectively. Partial offline model-review classification covers 10/20 cases (10/10 bugs flagged, 0/10 reference false positives, 20/20 unanimous groups); these are interim counts only.
- Docker remains unavailable: `docker info` returns HTTP 500 from `dockerDesktopLinuxEngine`. The repository-wide suite and static checks pass as recorded above. No PR or task acceptance state has been updated.
- Next: finish the remaining 30 prompt groups, run the complete Docker comparison after engine recovery, obtain Astra final review, and then continue T-011/T-012. Keep T-010 through T-012 false until their acceptance evidence and required workflow event policy are in place.

### 2026-12-20 00:49 - T-010 - recordings complete; Docker execution still blocked

- Completed the 180 genuine first responses and validated them with `load_recordings`: 120 model-review attempts across 40 groups and 60 visible-generation attempts across 20 groups, covering all 20 cases. No T-010 metrics are accepted until the full comparison completes.
- Verification: full suite 306 passed, 1 skipped; focused comparison suite 23 passed; `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, `python -m compileall -q src`, and `git diff --check` passed. The full-suite and focused test results were run before the final recording additions; the recording loader passed after them.
- Docker Desktop remains unstable: `docker info` returned engine 27.0.3 once, but `docker ps` then returned HTTP 500 from `/containers/json`; the full compare also failed during Docker preflight. No cases completed. T-011 PR #8 currently reports zero check runs, and the repository event-policy setting has not been verified as enabled. T-012 remains blocked on final T-010 metrics.
- Next: retry live T-010 comparison when Docker endpoints respond consistently; confirm the approved workflow policy and rerun PR #8; then write T-012 only from completed measured artifacts. Keep T-010, T-011 and T-012 `passes: false` until each acceptance criterion is met. Astra's independent review of the latest canonical-URL diff is pending.

### 2026-12-20 00:56 - T-010/T-012 - partial metrics reported; full acceptance blocked

- Following Astra's recommendation, the comparison now preserves validated offline model-review metrics when Docker preflight fails. PR tests and implementation-visible generation stay N/A, the report explicitly says INCOMPLETE, and the command exits 1. Added coverage for offline scoring, invalid recordings, and the normal complete-report path. Astra's independent review found no blockers; all 25 focused comparison tests passed.
- The generated [baseline report](../artifacts/baseline-comparison.md) records 20/20 bugs detected, 0/20 reference false positives, 40/40 unanimous groups, 20/20 model-review cases complete, and Docker preflight failure. README now describes these as preliminary, limits the claim to this dataset, and links the report. It makes no cross-baseline claim.
- Full suite: 300 passed, 9 skipped. Ruff check/format, mypy, compileall, strict recording validation (180/180), and diff checks passed. The comparison command exited 1 as required because Docker `/_ping` returned HTTP 500 before either sandbox baseline could execute. GitHub Actions run 50356330750 ended `startup_failure` with no jobs; PR #8 still has zero checks at its current head.
- Next: rerun the complete comparison when Docker responds consistently; enable/verify the already-approved event policy and rerun PR #8; then replace preliminary documentation with complete measured analysis. T-010, T-011 and T-012 remain `passes: false`.

### 2026-12-22 - Phase 2 complete; Phase 3 requirements increment

- Phase 2 implementation finished: shared review budgets (context overflow before transport, deadlines and sandbox/mutation allowances, evidence preservation), plan reuse via `--plan-cache-dir` (outside checkout, live local only, model-revision provenance, cache-hit execution with zero inference, ticket invalidation, poisoned-entry revalidation, identity-failure handling), and provenance fields (compiler identity, image, plan digest, generated-test digest).
- Phase 3 started: added `src/specoracle/requirements/` for exact numbered/labeled clause parsing, strict version 1 reviewer mapping, and per-clause coverage evidence; added local-only `--requirement-map` with report-aliasing protection and incomplete/nonzero results on coverage gaps; compiler now declares expected test identities consumed by the coordinator.
- Verification: `python -m pytest -q` exited 0 with 449 passed and 10 skipped. Focused `tests/test_requirements.py tests/test_coordinator.py tests/test_cli_local.py` exited 0 with 71 passed and 1 skipped. `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src` and `python -m compileall -q src` exited 0. Independent review and Docker replays are deferred at the user's request; Docker Desktop still returns HTTP 500. Package staging and new plan families remain pending.

### 2026-12-22 - Phase 3 P1 follow-up - verified

- Located the running Docker Desktop CLI at `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe`; client and engine 29.10.2 respond, and the Phase 3 replay image is available.
- Fixed clause-specific evidence: only a clause containing the approved plan criterion can receive execution evidence. Prevalidated all linked target snapshots, package layouts and compiled tests before sandbox execution. Preserved earlier target evidence and marked later sandbox errors incomplete. Validated all sandbox package paths and sources before creating the host staging directory.
- Added mocked gate regressions and a real Docker mapped multi-target replay test. Full suite: `python -m pytest -q` exited 0 (473 passed, 2 skipped), including Docker-backed tests. Focused mapped Docker replay exited 0 (1 passed). Ruff check on touched files, mypy and compileall exited 0; formatting was applied to touched code/tests.
- Independent review found no actionable findings. Existing milestone `passes` flags remain unchanged.

### 2026-12-22 - T-010/T-011/T-012 evidence closeout

- Replayed `python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json` from the integrated local review pipeline with Docker Desktop 29.10.2. Exit 0; all three baselines completed 20/20. Bug detections: PR tests 0/20, direct review 20/20, visible generation 20/20. False positives: 0/20 for all three. Model consistency: 40/40 unanimous groups for each model method.
- T-011 manual acceptance was verified against Actions run 50843580629: completed/success, workflow_dispatch, exact checked head `fdfc55f398125a4c9468882cc09e74c36a432dff`, successful summary-publishing step. Automatic event triggering remains a repository event-policy check.
- T-010, T-011 and T-012 now meet their task acceptance criteria; their existing task flags were set to true by the user's closeout instruction. The current comparison and evidence artifacts were refreshed and linked from README, roadmap and analysis.

### 2026-12-22 - Review follow-up

- Namespaced local plan-cache entries by evaluated checkout path to prevent two repositories sharing the same reviewer cache directory from reusing each other's plans. Added a regression assertion.
- Ollama now resolves the installed model identity again after inference and rejects the response if the tag digest changed while the request was running. Added a transport regression.
- Focused verification: `python -m pytest -q tests/test_cli_local.py tests/test_ollama_provider.py` exited 0 (92 passed, 1 skipped). Full suite with Docker Desktop on PATH: `python -m pytest -q` exited 0 (475 passed, 2 skipped). Static checks passed; see `docs/handoff.md` for command details.
- Remaining audit follow-ups: Docker end-to-end cache-hit/timeout evidence, immutable image ID provenance, and pending/running coordinator-state records. No acceptance claim is made for those items.

### 2026-12-23 - Phase 2 audit closeout

- Added Docker-backed coverage for an end-to-end plan cache hit followed by sandbox execution, and for a mutation baseline timeout after the generated property check passed. The timeout test verifies the completed evidence remains available, the review is incomplete/nonzero, and Docker removed the timed-out container.
- The CLI pins each check to the resolved local Docker image ID and reports both the user's image reference and immutable ID. `run_sandbox` finds Docker Desktop's installed executable when it is not on PATH.
- Verification coordinator reports pending/running/complete/incomplete stage transitions, with witness marked not_applicable when absent. User approved the additive Markdown report fields.
- Full suite with Docker Desktop available: `python -m pytest -q` exited 0 (477 passed, 2 skipped). Focused coordinator/CLI/report/sandbox suite exited 0 (134 passed, 2 skipped). New Docker acceptance tests exited 0 (2 passed). Ruff check, touched-file format, mypy, compileall and diff check exited 0.
- Independent review identified mutable-tag fallback when image inspection fails and a timeout sleep too close to the test timeout. The CLI now explicitly marks unresolved-image runs incomplete/nonzero, a regression covers that behavior, and the Docker timeout fixture sleeps 60 seconds against a 10-second limit. Both Docker acceptance tests passed again after those corrections.
- Final full suite after review fixes: `python -m pytest -q` exited 0 (478 passed, 2 skipped). Repo-wide Ruff, touched-file format, mypy, compileall and diff checks exited 0.
- Re-review confirmed unresolved-image runs must stop before any sandbox stage; the CLI now does so. The four focused regressions (successful pinning, unresolved identity, cache hit and timeout retention/cleanup) all passed.
- Final review follow-up marks property and mutation transitions pending-to-incomplete when unresolved image identity blocks execution. The unresolved-image regression checks those transitions and still confirms no sandbox call. Final full suite: `python -m pytest -q` exited 0 (478 passed, 2 skipped).

### 2026-12-24 - Phase 4 kickoff

- Read the current AGENTS.md and Phase 4 roadmap. No `intent.md` file was found in the checkout. The user approved `docs/specs/p4-temporary-regression-probes.md` for deterministic, ephemeral base/head probes and the shipping fixture gate. Tasks P4-01 and P4-02 split sandbox probe execution from Markdown evidence rendering in isolated worktrees; P4-03 owns the end-to-end Docker acceptance harness. The first DeepSeek P4-01 dispatch completed without changes, so the scoped task was retried with Hy4. OpenCode discovery was completed on synthetic inputs before dispatch; see `docs/handoff.md` for model and blocker details.

### 2026-12-24 - Phase 4 integration

- Added `regression_probe.py`: committed-source-compatible base/head probes, signature and package prevalidation, immutable Docker image identity, bounded JSON calls, normalized return/exception outcomes, repeated differences, and explicit intended/ticket/regression/incomplete classifications. Added the standalone ticket/regression/mutation Markdown renderer in `regression_report.py`.
- Added `evals.phase4_regression_probes`, which creates a temporary synthetic Git history and uses `git show` for source, then runs the reviewer-ticket boundary at 50, intended change at 51, and deliberate loss at 120 through restricted Docker. It writes `artifacts/phase-4-regression-probes.md`; the report records the resolved image ID.
- `python -m evals.phase4_regression_probes` exited 0. Docker acceptance `python -m pytest -q tests/test_phase4_probe_acceptance.py` exited 0 (3 passed). Full suite `python -m pytest -q` exited 0 (576 passed, 2 skipped). Ruff check, mypy (33 source files), compileall and `git diff --check` exited 0. Repo-wide Ruff format check exits 1 only for the same inherited `generate/compiler.py`, `generate/plan.py` and `tests/test_plan.py` files.
- The first combined focused run had one failing test assertion for a stale reproduction module name; the adapter and assertion were corrected and the Docker acceptance test passed. Independent review is pending; no milestone pass flags were changed.

### 2026-12-24 - Phase 4 review remediation

- GPT-6.2-Sol review found incomplete result-channel isolation, escaped-display comparisons affecting verdicts, confirmations without successful repeats, order-changing call serialization, ambiguous duplicate target signatures, missing deterministic seeds, an unexecuted below-boundary ticket clause, and stale temporary-revision repro wording.
- Fixed the marker channel by redirecting evaluated stdout/stderr and the stdout file descriptor during import/call, with the trusted result marker on captured stdout; a live Docker regression prints a forged marker to stderr. Calls preserve keyword and nested JSON insertion order. Replays set and record `PYTHONHASHSEED=0` and `random.seed(0)`.
- Renderer verdicts compare normalized outcomes before escaping, preserve exact JSON values in dynamically fenced code spans, and require complete stable observations plus at least one successful replay for confirmed/intended differences. Missing, error, unstable, and non-replayed evidence stays incomplete. Duplicate/decorated/rebound target definitions are rejected before Docker.
- The synthetic acceptance now checks 49, 50 and 51 against the approved ticket, then confirms the separate loss at 120. It records the pinned image/seeds and states that reproduction reconstructs equivalent commits because temporary revisions are deleted.
- Focused engine/report tests passed (102 passed); Docker probe and acceptance tests passed (4 passed); `python -m evals.phase4_regression_probes` exited 0. Ruff check/format, mypy and compileall passed. Final full suite and independent re-review are in progress.

### 2026-12-24 - Phase 4 closeout

- Follow-up review found observer startup path exposure, request metadata sharing, positional-only `**kwargs` validation, nested helper locals misread as module rebinding, and malformed exception outcomes. The runner now uses `-P` for all trusted child starts and separates trusted observer/relay from the evaluator, corrects signature binding for positional-only keyword capture, performs scope-aware module rebinding checks (including match captures), and validates exception type names and allowed keys.
- Added focused regressions for each issue, including live Docker acceptance for the multi-process runner and positional-only `**kwargs`. Independent review passed with no P1/P2 findings; a further strict exception-outcome shape check was added after the first review and passed re-review.
- Final verification: `python -m pytest -q` exited 0 (591 passed, 2 skipped); Docker acceptance `python -m pytest -q tests/test_phase4_probe_acceptance.py` exited 0 (3 passed); `python -m evals.phase4_regression_probes` exited 0 and refreshed the artifact. Ruff check, touched-file format, mypy (33 files), compileall and diff check exited 0. Repo-wide Ruff format check still exits 1 only for inherited `generate/compiler.py`, `generate/plan.py`, and `tests/test_plan.py`.
- P4-01, P4-02 and P4-03 acceptance criteria are complete. No `.agent/tasks.json` milestone flags, commit, merge or push were changed; existing untracked cache/egg-info outputs remain untouched.

### 2026-12-24 - Phase 5 kickoff

- The user approved the Phase 5 GitHub delivery scope with minimal GitHub write access and identified the existing demo PR #8 in `sohamRaorane/SpamDemolisher`. The PR is currently open; its base SHA is historical, so acceptance must read current PR refs at job time.
- Spec: `docs/specs/p5-github-review-delivery.md`. Tasks: P5-01 trusted job identity/recovery, P5-02 GitHub fetch/publisher boundary, P5-03 demo/restart acceptance. P5-01 is dispatched in an isolated worktree to OpenCode `opencode/hy4-flash-free`; P5-02/03 depend on its interface.
- OpenCode discovery used a synthetic prompt only, with no files or shell. Current model terms were checked; Hy4 is listed as free for a limited time with a zero-retention/no-training provider. Only the public repo and synthetic inputs may be sent. No credentials or publishing are included in P5-01.

### 2026-12-24 - Phase 5 integration verification

- Integrated the current job lifecycle, GitHub adapter/publisher, trusted CLI evaluator and fixed-target PR #8 dry-run through `DeliveryWorker`. Review fixes bind the approved base ticket and plan to the identity digest, fence stale completion, recover interrupted jobs on worker startup, and constrain publisher reads/writes to the approved PR and policy.
- `python -m pytest -q tests/test_delivery_jobs.py tests/test_delivery_github.py tests/test_delivery_worker.py tests/test_delivery_cli_runner.py tests/test_phase5_delivery_acceptance.py` exited 0 (74 passed). `python -m evals.phase5_github_delivery --dry-run` exited 0 against live refs (base `6ca20ef...`, head `c45d389...`), reported WARN and one surviving mutation, and performed no GitHub writes.
- `python -m pytest -q` exited 0 (665 passed, 2 skipped). Repo Ruff check, touched-file Ruff format check, mypy (41 files), compileall and `git diff --check` exited 0. Repo-wide Ruff format check exits 1 only on inherited `generate/compiler.py`, `generate/plan.py` and `tests/test_plan.py`.
- Final GPT-6.2-Sol independent review is pending. Phase 5 task files remain in review; no milestone `passes` flags, commits, merges or pushes were changed.

### 2026-12-24 - Phase 5 review-fix verification

- Fixed review blockers for canonical SHA fetch, rate-limit backoff, credential-free evaluator environment, generation recovery, stale child error propagation, superseded verdict visibility, token account identity, post-write ref verification and persistent SHA-bound replay reports.
- Focused delivery tests: `python -m pytest -q tests/test_delivery_cli_runner.py tests/test_delivery_github.py tests/test_delivery_worker.py tests/test_delivery_publisher_process.py tests/test_phase5_delivery_acceptance.py` exited 0 (40 passed). Full suite: `python -m pytest -q` exited 0 (680 passed, 2 skipped).
- `python -m ruff check src tests`, `python -m mypy src` (42 files), `python -m compileall -q src`, and `git diff --check` exited 0. Touched-file Ruff format check exited 0. Repo-wide format check still exits 1 only on the three inherited files listed in the handoff.
- Docker daemon and the pinned acceptance image are available. A first live dry-run attempt received a GitHub transport error; retry exited 0 against base `6ca20ef...` and head `c45d389...`, reported WARN with one surviving mutation, and made no GitHub writes.
- GPT-6.2-Sol independent review is pending. Replay artifact generation and Phase 5 closure remain pending review; no milestone `passes`, commit, merge or push was changed.

### 2026-12-25 - Phase 5 P2 review remediation (blocked on Docker and GitHub transport)

- Re-audited all five GPT-6.2-Sol P2 findings against the current local tree and hardened remaining edge cases:
  - `src/specoracle/delivery/store.py`: `next_generation()` now also checks `superseded_job_keys` before reusing a line generation.
  - `src/specoracle/delivery/worker.py`: persists a fixed sanitized `execution_error` fallback summary when `evaluate()` or `render_summary()` raises (without leaking exception text or rejected fields), preserving already-saved evidence if post-eval `current_refs()` fails.
  - `src/specoracle/delivery/cli_runner.py` & `evals/phase5_github_delivery.py`: added `last_report_promoted` tracking, avoided fd leak in `_promote_report()`, and prevented `replay()` from returning a stale `report_path` when no report was promoted.
- Added regressions across `tests/test_delivery_jobs.py`, `tests/test_delivery_github.py`, `tests/test_delivery_worker.py`, `tests/test_delivery_cli_runner.py`, and `tests/test_phase5_delivery_acceptance.py` (including full `A → B → A` generation allocation, pending publish retry clearing old PASS, post-write 503 downgrade + retry reconciliation + double-503 failure, per-attempt sanitized incomplete evidence and error/forbidden-field fallback, invalid replay non-promotion, and `report_path=None` on unpromoted replay).
- Checks: focused Phase 5 delivery suite passed (exit 0, 104 passed); `python -m ruff check src tests` (exit 0); touched-file `ruff format --check` (exit 0, 17 files); repo-wide `ruff format --check src tests` (exit 1 only on inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, `tests/test_plan.py`); `python -m mypy src` (exit 0, 42 files); `python -m compileall -q src` (exit 0); `git diff --check` (exit 0, LF/CRLF warnings only).
- Blockers: Docker Desktop daemon is not running (`dockerDesktopLinuxEngine` and `docker_engine` pipes missing; no Docker process/service), causing `python -m pytest -q` to exit 1 (`2 failed, 680 passed, 15 skipped in 112.57s` — both failures in `tests/test_phase3_gate.py` due to unresolved Docker image ID). Live no-write `python -m evals.phase5_github_delivery --dry-run` exited 2 twice with `GitHubTransportError` (stopped after 2 attempts).
- Phase 5 remains open pending Docker availability, passing live no-write dry-run, full pytest with Docker, and independent re-review. No commit, push, merge, GitHub write, or milestone `passes` change was performed.

### 2026-12-25 - Phase 5 remaining three P2 blockers remediation

- Addressed the three concrete P2 blockers from the fresh GPT-6.2-Sol review (fixed approved demo PR #8 only; no commit, push, merge, GitHub write, secret read, or milestone `passes` change):
  - Blocker 1 (uncertain writes & revision applicability): added `"uncertain_publish_error"` to `PUBLISH_FAILED_CODES`, persisted `reconcile/<line_key>.json` atomically in `JobStore`, added `UncertainPublishError` and explicit exact-revision `Applicability` line in `render_summary()`, propagated `UncertainPublishError` through `publisher_process.py`, and updated `DeliveryWorker` to record `outcome="publish_uncertain"`, keep the obligation across failed pending-publish retries and dry runs, and clear it only after a verified live write.
  - Blocker 2 (bound offline replay): added `JobStore.find_binding()` (line-indexed jobs only, excluding non-live `OBSOLETE` events), required `--state-dir` / `state_dir` for `evals.phase5_github_delivery.replay()`, verified exact PR #8 binding and base digests before calling `CliReviewEvaluator`, and updated the rendered replay command to require `--state-dir STATE_DIR`.
  - Blocker 3 (partial `INCOMPLETE` evidence): updated `CliReviewEvaluator` to parse spec tests via `_SPEC_TEST_RE`, preserve validated partial evidence with `mutation_counts="unavailable"` (no fabricated `killed=0`) and promote valid `INCOMPLETE` reports atomically, reject truncated partial mutation count blocks, keep nonzero exit codes, and replace fabricated zeros in `_incomplete()`, `_execution_error_fields()`, and `_pending_fields()`.
- Added regression tests across `tests/test_delivery_jobs.py`, `tests/test_delivery_github.py`, `tests/test_delivery_publisher_process.py`, `tests/test_delivery_worker.py`, `tests/test_delivery_cli_runner.py`, and `tests/test_phase5_delivery_acceptance.py`.
- Checks: focused Phase 5 delivery suite exit 0 (`115 passed in 11.43s`); `python -m ruff check src tests` exit 0; touched-file `ruff format --check` exit 0 (`13 files already formatted`); `python -m mypy src` exit 0 (`42 source files`); `python -m compileall -q src` exit 0.
- Remaining blockers: repo-wide Ruff format still flags three inherited files (`src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, `tests/test_plan.py`), full suite not re-run here (prior note: `695/2`), live no-write dry-run blocked twice by `GitHubTransportError`, and fresh independent review + acceptance artifact generation remain pending.

### 2026-12-26 - Phase 5 final verification in progress

- Docker Desktop was started by the user; server `29.10.2` and `specoracle-boundary-eligibility:latest` were available.
- The latest full suite exited 1 with one timing-sensitive failure in `tests/test_ollama_provider.py::test_sends_only_loopback_requests_without_proxies_or_redirects`, alongside 705 passed and 2 skipped. The exact test passed on isolated rerun. Focused Phase 5 delivery tests passed (115).
- Ruff lint, touched-file formatting, mypy (42 files), compileall, and diff check passed. Repo-wide Ruff format still reports only the same three inherited files.
- Latest no-write live dry run failed with `GitHubTransportError`; no GitHub writes occurred. Fresh GPT-6.2-Sol re-review is pending. Phase 5 remains open; do not generate the acceptance artifact or change milestone `passes` until the full suite and live dry run pass and review is accepted.

### 2026-12-26 - Publisher recovery remediation and integrated verification

- Completed durable pre-write target recording and recovery for pending/final GitHub comments. Recovery preserves unresolved POST uncertainty, retires exact known comment IDs even when pagination omits them, blocks unsafe duplicate POST retries, and safely retries final intents that were persisted before dispatch.
- Added crash/restart regressions covering process exit before write, ambiguous POST across restarts, omitted exact target IDs, late stale PASS updates, and dry-run report preservation. The integrated Phase 5 delivery set passed (`143 passed in 21.31s`).
- Full `python -m pytest -q -p no:cacheprovider`: exit 0 (`734 passed, 2 skipped in 263.33s`). `ruff check src/specoracle/delivery tests/test_delivery_worker.py`: exit 0. Touched-file `ruff format --check`: exit 0 (`7 files already formatted`). `python -m mypy src`: exit 0 (`42 source files`). `python -m compileall -q src`: exit 0. `git diff --check`: exit 0 (existing LF/CRLF warnings only).
- Independent GPT-6.2-Sol review is in progress. The live no-write demo dry run previously failed twice with `GitHubTransportError`; under the existing stop-after-two policy it was not retried. No GitHub write or acceptance artifact was produced. Phase 5 remains open; do not change milestone `passes` until live dry-run acceptance, review acceptance, and artifact generation are complete.

### 2026-12-26 - Final Phase 5 local verification

- `python -m pytest -q -p no:cacheprovider`: exit 0 (`742 passed, 2 skipped in 225.45s`). Focused Phase 5 delivery tests: exit 0 (`151 passed in 29.53s`).
- `python -m ruff check src tests`, touched-file `ruff format --check`, `python -m mypy src` (42 files), `python -m compileall -q src`, and `git diff --check`: all exit 0. Final GPT-6.2-Sol review found no P1/P2 blockers in the reviewed publisher/restart paths.
- Live no-write dry run failed twice with `GitHubTransportError`; no GitHub write occurred and it was not retried. Acceptance artifact is still absent, so Phase 5 remains open pending a successful live dry run and artifact generation. No milestone `passes` change, commit, or push was made.

### 2026-12-26 - Phase 5 live no-write dry run

- `python -m evals.phase5_github_delivery --dry-run` exited 0 against live PR #8 refs with no GitHub writes. It reported WARN because one changed-line mutant survived: changing `>=` to `>` at the inclusive age-18 boundary. The weak PR suite omits age 18; generated specification tests are separate from mutation checks.
- Detailed evidence: `artifacts/phase-5-github-delivery-dry-run.md`. Phase 5 remains open; no milestone `passes` field was changed.

### 2026-12-26 - Phase 5 mutation gate fixed and rerun

- Generated specification tests now run alongside PR tests during mutation scoring. The age-18 inclusive-boundary mutant is killed.
- Live no-write PR #8 dry run passed: `killed=1; survived=0; errors=0; timeouts=0; unrun=0`; evidence is `artifacts/phase-5-github-delivery-dry-run.md`.
- Full suite passed (`750 passed, 2 skipped`); Ruff lint, touched formatting, mypy (43 files), compileall and diff check passed. Repo-wide Ruff format retains three inherited findings. No GitHub writes occurred.

### 2026-12-26 - Phase 6 adapters and verification

- Implemented strict WSGI and SQLite plan types, isolated sandbox runners, fail-closed PASS/FAIL/INCOMPLETE classification, and bounded adapter evidence rendering.
- Docker acceptance passed for good and labeled-bug API/database fixtures and SQLite isolation after success and failure.
- Full suite: `766 passed, 2 skipped`; Ruff lint, touched formatting, mypy (47 files), compileall and diff check passed. Repo-wide format check reports only the three inherited files documented in handoff.
- Independent review remains pending; no milestone `passes`, commit or push changed.

### 2026-12-26 - Phase 6 integrated CLI and review

- Added `specoracle check-adapter` with validated plan dispatch and adapter Markdown reports; mismatch markers distinguish behavior failures from app/setup errors.
- Independent review findings were addressed and rechecked. Full suite passed (`768 passed, 2 skipped`); Ruff lint, mypy, compileall and diff check passed. Repo format check retains only the three documented inherited findings.
- Phase 6 implementation is ready for branch push and merge to `origin/main`; no milestone `passes` fields were changed.

### 2026-12-26 - Stage 1 public proof-of-need study

- Created the Stage 1 spec and tasks on `product/stage-1-proof-of-need`. GPT-6 Luna low supplied the independent public-data collection task (GitHub API rate limit prevented its unauthenticated collector; the lead then used the connected GitHub public-data integration) and the human form/rubric. No model-assisted labels were used.
- Captured a 765-row candidate frame across 10 repositories, then selected 50 PRs by stable SHA-256 ranking (five per repository). All 50 have verified public URLs, merge/create dates, changed paths, additions and deletions; 8 have an explicit issue URL and 18 include a changed test path.
- Added a local deterministic selector, schema/date/uniqueness checks, tests and a collection method. After independent review fixes, `python -B -m pytest -q -p no:cacheprovider tests/test_stage1_collection.py` passed (8 tests); the CLI selection replay matched all 50 sample base-field rows. No PR code was run.
- No human annotations, three-row rubric calibration, or team feedback were completed. Stage 1 analysis recommends revise; testability prevalence and product demand remain unknown. Candidate-frame truncation (six repos at the 100-result cap) and purposive repo selection limit generalization.
- GPT-6.2-Sol medium reviews found and documented issues in reproduction safety, issue URL normalization/scope, category counts, frame coverage disclosure, setup-code boundaries, documentation direction/path, and full-branch whitespace. Fixes are applied; the final recheck found no findings. The 8 focused tests, CLI help, repo-wide Ruff lint and format checks (103 files), and full branch diff check pass. The branch was pushed and fast-forwarded into `origin/main` at `4f077fc19e15ebea3c5dcce90cdab87134775563`; the study's actual recommendation is revise. No roadmap milestone `passes` field was changed.

### 2026-12-26 - Stage 2 implementation and verification

- Implemented committed PR change inventory/classification, `specoracle scope`, two-sided change coverage, PR-wide status aggregation, report path protection, and the approved GitHub demo workflow status/exit mapping. Stage 1 remains `revise`; no existing milestone `passes` field changed.
- Full verification: `python -m pytest -q -p no:cacheprovider --tb=short` exited 0 (`830 passed, 18 skipped in 157.05s`); focused inventory/scope/check/local/report tests exited 0 (`97 passed, 2 skipped`); `ruff check src tests`, `ruff format --check src tests` (108 files), `python -m mypy src` (49 files), `python -m compileall -q src`, and `git diff --check` exited 0.
- GPT-6.2-Sol medium recheck findings about cyclic-symlink report refresh, unreproduced property failures, ineligible linked targets, Python symlink extraction, and per-path coverage reporting were fixed. Fresh independent recheck is pending. The branch is not committed or pushed yet; no PR or merge has been created.

### 2026-12-26 - Stage 2 review fixes and full verification

- Fixed linked-target result attribution, metadata-only rename/mode patch reconciliation, and timeout handling for selected Git blobs. Added regressions for each finding and kept a reproduced linked mismatch at `FAIL` while displaying per-path target results.
- Focused Stage 2 tests exited 0 (`89 passed, 2 skipped`). Full suite `python -m pytest -q -p no:cacheprovider --tb=short` exited 0 (`835 passed, 18 skipped in 95.75s`). `ruff check src tests`, `ruff format --check src tests` (108 files), `python -m mypy src` (49 files), `python -m compileall -q src`, and `git diff --check` exited 0.
- A fresh GPT-6.2-Sol medium independent review is running. Stage 2 is committed locally but is not pushed pending review; no PR or merge exists. No existing milestone `passes` field changed.

### 2026-12-26 - Stage 2 final review remediation

- Fixed three new GPT-6.2-Sol medium findings: incomplete target execution can no longer be masked by a linked failure; report evidence now matches exact Git paths only; and multiple patch blocks for a regular-file-to-symlink type change are reconciled without losing coverage mapping for another selected file.
- Regression coverage exercises a selected mutation timeout alongside a linked mismatch, colliding suffix paths (`shipping.py` vs `case/shipping.py`), and a committed regular-file-to-symlink change alongside a selected Python modification. Targeted regressions exited 0 (`7 passed`).
- Full suite after these fixes and the selected-target headline correction: `python -B -m pytest -q -p no:cacheprovider --tb=short` exited 0 (`839 passed, 18 skipped in 210.35s`). Ruff lint/format, mypy (49 files), compileall, and diff check exited 0. The fresh GPT-6.2-Sol medium re-review run hit its usage limit before returning a review; no replacement model was used. The PR is open and not yet merged; no milestone `passes` field changed.

### 2026-12-27 - Stage 3 implementation and verification

- Implemented per-callable plan generation and evidence, realistic multi-file evaluation fixtures, deterministic repeat checking, mutation outcome accounting, and documentation on `product/stage-3-real-python-functions` (`c690dac`). Stage 1 remains `revise`; no existing milestone `passes` fields changed.
- Full suite passed: `866 passed, 2 skipped in 515.55s`. An earlier run had one unrelated Git subprocess timeout; its isolated rerun passed. The final full rerun passed.
- Focused Stage 3 tests passed (`7 passed in 211.53s`); evaluator repeat check was identical. Ruff lint and format (190 files), mypy (49 files), compileall, and diff check passed.
- A fresh GPT-6.2-Sol medium review is in progress. PR #11 was merged into `main` at `497180f`.

### 2026-12-27 - Stage 4 workflow verification

- Added the trusted-base GitHub Actions demo path and installation guide. Same-repository pull requests targeting `main` are evaluated; fork pull requests get a tokenless NOT CHECKED summary. Manual dispatch was removed after review showed an in-workflow guard cannot secure a workflow loaded from the selected dispatch branch.
- GPT-6.2-Sol medium found and the branch fixed trusted-input, setup-failure reporting, trigger-documentation, and three test-guard issues. Commit `6ba5594` asserts the exact fork condition, empty fork permissions, and setup reporter condition on the named step.
- `python -B -m pytest -q -p no:cacheprovider`: exit 0, 897 passed, 2 skipped in 798.87s. Stage 4 focused tests: exit 0, 15 passed. Ruff lint/format, mypy (49 files), compileall, diff check, and YAML parsing passed. A separate read-only verification found no remaining P1/P2 issue in the reviewed guard tests.
- S4-03 remains pending: two clean-synthetic CLI attempts failed during Git revision resolution, so the path was not retried under the repository's two-attempt rule. `actionlint` is unavailable and no hosted workflow run was available before this workflow reached `main`.
- PR #14 merged the Stage 4 implementation into `main`. S4-03 first-user acceptance remains pending; implementation and real-user acceptance are distinct. No existing milestone `passes` fields changed.

### 2026-12-27 - Stage 5 pilot kit readiness

- The user approved the Stage 5 pilot-kit spec: `docs/specs/stage-5-pilot.md`. S5-01/S5-02/S5-03 deliverables are complete under `docs/pilot/stage-5/`; task files record kit readiness, not pilot outcome.
- The kit requires active opt-in before collection, stops collection on withdrawal, honors raw-row deletion requests, and allows only a separately consented non-attributable opt-out aggregate to remain. The 3–5 team cohort is not promised anonymous; small aggregate cells are suppressed.
- Count unit is one `pull_request_target` workflow attempt per Actions run for opened/synchronized/reopened PRs to main. Per period, attempts reconcile to PASS/WARN/FAIL/INCOMPLETE/NOT CHECKED plus missing report. Weeks 1–3 use check-ins; week 4 is captured once in exit review.
- Gate: C = teams completing all four weeks, K = four-week completers with an explicit week-four enabled/disabled state, E = four-week completers explicitly enabled at week four. Early withdrawals are attrition and excluded from C/K/E. Not evaluated unless C>=3 and K>=3; then met only when 3*E>=2*C. Unknown week-four states remain in C, not K or E.
- Initial GPT-6.3-Astra review identified gate-denominator, onboarding-count reconciliation, accidental-content removal, check-in, and no-telemetry documentation gaps. Follow-up review found an ambiguity between the first onboarding attempt and first eligible run; `first_run_outcome` now means the first eligible same-repository `main` PR attempt, while fork/out-of-target attempts remain in aggregate counters. Fresh GPT-6.3-Astra re-review of `e027598` found no P1/P2 and confirmed S5-01 through S5-03 kit acceptance.
- Pilot-kit verification on 2026-12-27: Ruff lint, Ruff format check (191 files), mypy (49 files), compileall, `git show --check`, and `git diff --check` exited 0 before the latest documentation-only fixes; latest `git diff --check` and the focused manual validation exited 0. The manual validator confirmed all 7 Markdown files' local links resolve, the tracker has 62 unique non-identifying columns, and the attempt and check-in denominators are explicit.
- Real-world Stage 5 outcome remains pending user recruitment and a four-week pilot with 3–5 teams. No pilot results are claimed and no existing milestone `passes` fields changed.
