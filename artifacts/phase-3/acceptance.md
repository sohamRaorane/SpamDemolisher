# Phase 3 deterministic comparison acceptance

## WP8 acceptance for 41b9eac3

**Both Docker checks passed.** The planted change was detected and its correction matched the base. HTTPX #4002 returned the same results on the 31 inputs checked. This does not establish that the whole PR behaves identically.

Candidate `41b9eac31e7f734cce4ce7b3e76849e1c97b4741` ran on Windows 11 (10.0.26300), host Python 3.12.3, Docker Engine 29.10.2 with Linux containers. The coordinator reported a clean independent review. No SpecOracle containers remained after the checks.

### HTTPX #4002

The [current comparison](httpx-comparison.md) records two base runs and two head runs, each with 31 cases. The two runs on each side had identical output digests. No case differed across revisions. Each run loaded `httpx/__init__.py` from its staged revision.

| Changed head lines | Count |
|---|---:|
| Reached by the harness | 134 |
| Executable, never reached | 485 |
| No executable bytecode | 222 |
| Total | 841 |

The 485 executable lines listed in the report need more test inputs. The other 222 lines include comments and blank lines. Reaching a line cannot establish that a test checked its result. The harness and project share a process, so the evidence applies only to trusted authors.

The CLI ran once from an external Git repository containing the two pinned commits fetched directly from `encode/httpx`. The harness came from the candidate's Git blob `429a066791d5bd688e8621cdd11b2957e42bcc12` (9,758 bytes). Its SHA-256 was `2482f61026b67676a476b8965cb09bba1b83448ae64301475220e47931e099cb`. The CLI exited 0. To replay, set SO to the trusted SpecOracle checkout and OUT to an external directory. Run from the HTTPX repository using a shell that preserves binary redirection.

```bash
git -C "$SO" show 41b9eac31e7f734cce4ce7b3e76849e1c97b4741:artifacts/phase-3/httpx-behavior-harness.py > "$OUT/harness.py"
specoracle compare --base e347fb5e93b91f7cf63a575f595f33db8d90fe20 \
  --head 2710ee095137b83f1c81cd9d25d1b05e8f14f479 \
  --image sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21 \
  --harness "$OUT/harness.py" --seed 4002 --expected-import httpx \
  --report "$OUT/httpx-comparison.md"
```

### Synthetic defect

`python -B -m pytest -q -rs tests/test_compare.py::test_planted_defect_and_corrected_revisions_in_docker` with a fresh external pytest base directory exited 0 (one passed). See the [planted and corrected revisions](planted-defect-docker-evidence.md).

---

## Historical runs before WP8

The following records refer to earlier versions of the reports. Their counts and input digests are superseded by the WP8 record above.

## HTTPX #4002 comparison

- Base: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- Head: `2710ee095137b83f1c81cd9d25d1b05e8f14f479`
- Rebuilt Phase 2 image: `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`
- Harness SHA-256 (current, after constructor-failure `exc.request` and unavailable response-state fix):
  - Windows CRLF working tree used for the recorded Docker run (10,090 bytes): `sha256:ce7a5f294b82064e51d73252aaf935b8b0d5b23ea2947f35af44f67db408b7e7`
  - Committed LF Git blob (`git show 286d921:artifacts/phase-3/httpx-behavior-harness.py`, 9,790 bytes): `sha256:f9269ce2740ea66bdff4b7f2dcd213e7f9e03b375ea4c27968cb057a6da35e56`
- Seed: `4002`
- Harness cases: 19 fixed plus 12 seeded, 31 total.
- Base result: 31 cases, two identical runs; output SHA-256 `sha256:fcb791c23cb698e53029ac4da1d5700b61dc25baaf3dc729ac0ed5522bc341be`.
- Head result: 31 cases, two identical runs; output SHA-256 `sha256:65d0303efc3e1e00904c78b2c40c4f555136df5a0737d35cb2bb75fd9581e7b8`.
- Verdict: **NO DIFFERENCE OBSERVED** for those inputs only; 707 changed head lines were not exercised.
- Report: [httpx-comparison.md](httpx-comparison.md) (regenerated against the current `sha256:ce7a5f29...` harness).
- The report includes the bounded input/output observation for each of the 31 cases and the effective sandbox limits (90-second timeout, 0.5 CPU, 256 MiB, 64 PIDs, 64 MiB temporary filesystems).

The result does not establish equivalence. Most changes in chunking, response overrides, line decoding, and request-context behavior were not exercised.

## Planted-defect Docker check

The updated comparator ran a reviewer-owned synthetic committed repository with a controlled public result change. It repeated each side twice and returned `DIFFERENT` for case `plant/charset` using the rebuilt image. See [planted-defect-docker-evidence.md](planted-defect-docker-evidence.md) for synthetic SHAs, harness digest, image ID, and run counts.

## Harness and trust boundary

- The harness is deterministic for a given seed and emits bounded JSON with unique case IDs.
- The harness uses in-memory HTTPX responses and makes no network requests or credential reads.
- On `httpx.Response(...)` constructor failure, the harness now inspects `exc.request` (when a request was passed) and records `status_code: None` and `is_closed: None` instead of fabricating response state or checking input `request is not None`.
- Changed-line validation now counts LF-delimited lines (matching Git and Python when no bare CR is present) and fails closed with `INCOMPLETE` when a changed `.py` file contains bare CR line endings whose mapping is ambiguous.
- The compare engine requires an expected import and rejects reviewer harness paths inside the evaluated checkout.
- The engine rejects committed snapshots that collide with its reserved `__specoracle__/` staging namespace.
- Repeat and cross-revision observations are compared using canonical JSON; harness output is bounded before parsing, and duplicate keys and malformed/deep JSON are rejected.
- CLI validation protects the reviewer harness before reading it, rejects harnesses inside the evaluated checkout, and prevents an error report from replacing the harness.
- The CLI requires at least one `--expected-import`; the example command in the repository README includes it.
- The harness and evaluated project still share a process. Hostile PR code could forge observations; this remains a security limitation.
- The report path must stay outside the evaluated checkout.

## Independent review state

- Prior GPT-6.2-Sol medium review reported three P2 findings: (1) ambiguous bare-CR/mixed line endings between Git changed lines and Python trace line numbers, (2) HTTPX harness constructor-failure branch inspecting input `request` and hardcoding response state, and (3) refreshing the final Docker report for the fixed-gzip harness.
- All three items are fixed and verified (fresh Docker report regenerated against `sha256:ce7a5f29...`).
- Final independent review found one P2/P3 bug: `_run_compare` in `src/specoracle/cli.py` passed resolved `harness_path` into `compare_revisions`, bypassing `raw_harness.is_symlink()`. Fixed to pass `harness_lexical`, with regression test `test_compare_cli_passes_unresolved_harness_path_to_compare_revisions` in `tests/test_cli_compare.py`.

## Verification

- Fresh HTTPX #4002 Docker comparison (`specoracle.cli compare` against `e347fb5e...`/`2710ee09...`, image `sha256:7d8d4077...`, harness `sha256:ce7a5f29...`, seed `4002`) — exit 0, `NO DIFFERENCE OBSERVED` across 31 cases (2 identical runs per side; 707 changed head lines not exercised).
- `PYTHONPATH=src python -B -m pytest -q -p no:cacheprovider tests/test_compare.py tests/test_cli_compare.py tests/test_cli_report.py tests/test_httpx_behavior_harness.py` — exit 0, 45 passed in 12.21s.
- `python -m ruff check` on the comparator, CLI, report, verify exports, and four focused test files — exit 0.
- `python -m ruff format --check` on the same 8 files — exit 0 (after formatting `tests/test_cli_compare.py`).
- `python -m mypy src/specoracle/verify/compare.py src/specoracle/cli.py src/specoracle/report.py` — exit 0, no issues in 3 source files.
- `python -m compileall -q src/specoracle/verify/compare.py src/specoracle/cli.py src/specoracle/report.py` — exit 0.
- `git diff --check` — exit 0.
- Planted-defect Docker check rerun against rebuilt image `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21` returned `DIFFERENT` on `plant/charset` with 2 runs per side.

## 2026-12-28 review remediation

The latest GPT-6.2-Sol medium re-check identified six P2 and six P3 findings. The local fixes cover the six P2 items: decimal canonicalization now equates `1.0` and `1.00` while distinguishing exponent-form `1e0` from integer `1`; compare stdout and Git diff text require strict UTF-8; Git diff algorithm and indent heuristic are pinned; replacement refs are disabled; compare reports are rejected under the worktree or common Git directory; and atomic report creation checks the report directory identity before replacement. Regression coverage was added for decimal behavior, replacement-ref disabling, common-Git-dir rejection, strict decoding, and directory identity changes.

Tractable P3 findings were also addressed: integer JSON tokens are bounded; Git changed-line mapping now batches all changed Python paths into one patch parse, binds hunks to the exact new path, handles file-to-directory transitions, and does not confuse added source beginning with `+++ ` for a file header; symlink-loop report paths fail closed; the CLI prints the path returned by the atomic writer; and this artifact plus the handoff no longer describe the current review as complete. The remaining P3 complexity concern is resolved by replacing per-path full-diff invocations with one changed-path query and one batched diff.

Focused verification after these changes: `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider tests/test_compare.py tests/test_cli_compare.py tests/test_sandbox.py tests/test_cli_report.py` — exit 0, 112 passed, 5 skipped (1 POSIX-only and 4 Docker unavailable). Ruff check and format, mypy on the three touched source modules, compileall on those modules, and `git diff --check` all exited 0. The historical Docker comparison and planted-defect evidence above were not rerun; the new changes still await independent review. Phase 3 must not be called complete until that review passes and the required acceptance evidence is refreshed if the reviewer requests it.
- Full test suite `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider` — exit 1, 822 passed, 2 skipped (POSIX-only), 1 transient failure (`subprocess.TimeoutExpired` on `git add .` in `tests/test_cli_local.py::test_local_live_rejects_bad_or_unconfirmed_plans_before_execution[candidate_override0-unconfirmed]`). Isolated rerun of that test exited 0 (1 passed in 5.86s).


## 2026-12-28 fresh verification

The refreshed HTTPX #4002 comparison uses the pinned base `e347fb5e93b91f7cf63a575f595f33db8d90fe20`, head `2710ee095137b83f1c81cd9d25d1b05e8f14f479`, image `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`, and copied reviewer-owned harness SHA-256 `sha256:72f608273da323d511878433e6afd51d1194a056de80c399d0ed0ca4d724ccae`. The report is regenerated in `httpx-comparison.md`: two deterministic 31-case base runs and two deterministic 31-case head runs, `NO DIFFERENCE OBSERVED` for these inputs only. The comparator continues to state that 707 changed head lines were not exercised. Earlier planted-defect Docker coverage is also exercised by the passing `tests/test_phase3_gate.py` acceptance tests in this verification run.

- Focused acceptance command `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider tests/test_compare.py tests/test_cli_compare.py tests/test_cli_report.py tests/test_httpx_behavior_harness.py tests/test_phase3_gate.py` ? exit 0, **67 passed, 1 skipped** (POSIX dirfd-only).
- Report CLI regressions after the Windows writer fallback: `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider tests/test_cli_compare.py tests/test_cli_report.py` ? exit 0, **25 passed, 1 skipped** (POSIX dirfd-only); Windows ordinary parent-rename lock regression ran and passed.
- Full repository suite `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider` ? exit 0, **840 passed, 3 skipped** (POSIX-only) in 223.13s.
- `ruff check` and `ruff format --check` on six changed Python files ? exit 0; mypy on the three touched source modules ? exit 0; compileall and `git diff --check` ? exit 0.

Independent GPT-6.2-Sol medium review still found a P2: path-based Windows `os.open`/`os.replace` can follow an in-place junction inserted after validation despite blocking ordinary parent renames. Two handle-relative rename attempts returned WinError 87 and were removed; the code remains functional but this path-swap security gate is not fixed. The harness and evaluated project also share a process and hostile evaluated code could forge observations. Phase 3 remains blocked and is not marked accepted. No push, merge, or milestone pass update was performed.

## 2026-12-29 Windows report-parent follow-up

The Windows writer now compares the directory identity held by its locked handle with a fresh path-opened handle before creating the temporary file, before replacement, and after replacement. A focused Windows regression supplies a handle to a different directory and verifies the writer rejects the mismatch without writing into either directory. This catches a changed path at the comparison points, but it does not close the check-to-use interval around path-based `os.open` and `os.replace`; a junction switch in that interval can still redirect an operation. No supported, verified handle-relative rename was found in this continuation, so the P2 race remains unresolved and acceptance stays blocked. The prior shared-process hostile-code limitation also remains.

- Focused report/comparator tests `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider tests/test_cli_report.py tests/test_cli_compare.py tests/test_compare.py` — exit 0, **55 passed, 1 skipped** (POSIX directory-handle test).
- Full suite `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, **825 passed, 19 skipped** in 136.92s. Docker-dependent cases skipped because the Docker engine or required images were unavailable; platform-specific POSIX cases also skipped.
- `python -m ruff check src/specoracle/cli.py tests/test_cli_report.py` — exit 0.
- `python -m ruff format --check src/specoracle/cli.py tests/test_cli_report.py` — exit 0.
- `python -m mypy src/specoracle/cli.py` — exit 0, no issues in 1 source file.
- `python -m compileall -q src/specoracle/cli.py tests/test_cli_report.py` — exit 0.
- `git diff --check` — exit 0.
- No fresh Phase 3 Docker replay or planted-defect gate was run because Docker was unavailable. No push, merge, or milestone pass update was performed.

## 2026-12-29 implementation follow-up

- Windows report-parent creation now walks each path component relative to held NT directory handles. It creates missing components through `NtCreateFile` relative to the current handle, then acquires the destination handle without path-based `mkdir`, absolute-path report creation, or directory-move fallback.
- Report publication creates the temporary file and renames it relative to the held destination handle. Failed publication attempts unlink the temporary entry relative to that same handle; cleanup errors are attached to the primary write error.
- Git boundary commands remove inherited `GIT_CONFIG*` injection variables. Comparator Git commands also clear replacement-ref overrides and set `GIT_NO_REPLACE_OBJECTS=1`.
- Snapshot staging checks each committed executable mode after materialization and fails `INCOMPLETE` when the host cannot preserve the mode.
- Added strict rejection of unsupported top-level `exception_type` in version 2 `expected_exceptions` plans.
- Windows rename information buffers now allocate at least the native structure size even for short destination names. Regression cases cover a short ASCII name and a Unicode name, checking both minimum buffer size and UTF-16 byte sizing.
- Added a reproducible Docker acceptance test in `tests/test_compare.py`: create committed base, planted, and corrected revisions, then assert a stable `DIFFERENT` result for the planted defect and `NO DIFFERENCE OBSERVED` for the corrected revision. This test was collected but skipped because the Docker engine was unavailable.
- Latest focused suite: `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider tests/test_compare.py tests/test_cli_compare.py tests/test_cli_report.py tests/test_httpx_behavior_harness.py tests/test_phase3_gate.py tests/test_plan.py` — exit 0, **108 passed, 1 skipped** (POSIX-only).
- Latest full suite: `PYTHONPATH=src python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, **855 passed, 4 skipped** (POSIX-only: directory handles, link traversal, execute bits, and high descriptor polling).
- `python -m ruff check` on the seven changed Python files — exit 0. `python -m ruff format --check` on those files — exit 0. `python -m mypy src/specoracle/cli.py src/specoracle/generate/plan.py src/specoracle/verify/compare.py` — exit 0. `python -m compileall -q` on changed Python files — exit 0. `git diff --check` — exit 0 (existing LF/CRLF warnings only).
- Docker CLI 29.10.2 is installed; `docker version` and `docker info` fail to connect to `npipe:////./pipe/dockerDesktopLinuxEngine` because the daemon pipe is missing. The fresh planted/corrected Docker acceptance test and refreshed HTTPX comparison remain unverified.
- The earlier Windows report-junction race is addressed by handle-relative acquisition, creation, temporary-file write, and rename. The real Windows report suite passed. Independent review of these changes remains required. Phase 3 stays open; do not mark the milestone accepted or update `passes`.

## 2026-12-29 latest Sol P2 remediation

- Missing Windows report parents are now created with `FILE_DIRECTORY_FILE`. A Windows-only CLI regression creates three absent parent levels and publishes a report through the real NT handle path; it skips when the process cannot acquire the required exclusive destination-directory handle. A separate native-call argument regression checks the directory-create option.
- Temporary report cleanup now marks the temporary file for deletion through the handle returned by its successful create. A failed create never triggers name-based cleanup, and cleanup failures remain attached to the original write error. Regressions cover both the collision/failure case and preservation of the primary write error.
- CLI Git environment sanitization now removes `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM`, matching the comparator's broader `GIT_CONFIG_*` cleanup. The CLI regression sets both variables.
- Focused requested regressions: `python -B -m pytest -q -rs -p no:cacheprovider --basetemp=.pytest-final tests/test_cli_compare.py -k "git_environment_removes_all or cleanup_failure or create_failure or directory_creation_requests_directory_file or creates_real_nested_missing_report_parents"` — exit 0, 4 passed, 1 skipped. The real nested-parent test skipped because this execution identity was denied the required exclusive handle (`NTSTATUS 0xC0000022`).
- The full Windows CLI file was attempted in both sandboxed and escalated runs. Each had 5 failures in existing report-writing cases, all at `NtOpenFile(... share_delete=False)` with `NTSTATUS 0xC0000022`; the environment denied the exclusive directory handle. No result is claimed for the full Windows CLI suite.
- Docker client and engine are available when accessed with elevated permissions. Image inspection returned `sha256:afd36a3b068ee1707e3b8840cf804f316a56560948d3a74cc04f8bef6f98afae`. `python -B -m pytest -q -rs -p no:cacheprovider tests/test_compare.py::test_planted_defect_and_corrected_revisions_in_docker` — exit 0, 1 passed in 56.77s. The wider fresh HTTPX #4002 comparison was not rerun.
- `ruff check src/specoracle/cli.py tests/test_cli_compare.py`, `ruff format --check src/specoracle/cli.py tests/test_cli_compare.py`, `python -m mypy src`, `python -m compileall -q src`, and `git diff --check` — all exit 0. Mypy checked 49 source files.
- Phase 3 remains open pending independent re-review and the fresh HTTPX comparison. Do not change milestone `passes`, push, or merge.
