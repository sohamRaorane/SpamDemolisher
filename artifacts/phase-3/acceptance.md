# Phase 3 deterministic comparison acceptance

Status: **prior implementation, fresh Docker comparison, and planted-defect evidence recorded; current review remediation is implemented locally and awaits independent re-review** (with shared-process harness limitation recorded honestly). The latest review identified additional deterministic-number, transport, Git, and report-path concerns. The findings and current local verification are recorded at the end of this artifact.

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
