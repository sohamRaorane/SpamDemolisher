# Real-PR readiness Phase 2 implementation status

**Status: acceptance remains blocked by process-reported runtime provenance.** The public sandbox APIs no longer expose a root-mode switch. The project snapshot path internally creates its mode manifest and trusted launcher, then runs project code as UID/GID 65534 against a root-owned read-only snapshot. Writable scratch is created after the privilege drop. The full HTTPX command remains non-clean because three tests require network access and one Click deprecation warning is treated as an error. The owner-reported 874/914 selection remains unknown.

## Implemented behavior

- Stages every regular file from a committed revision and rejects symlinks, submodules, Windows path aliases, and collisions with the reserved `__specoracle__` namespace.
- Streams `git ls-tree -rzl --full-tree` with a listing byte budget (`MAX_LS_TREE_BYTES=16 MiB`), file-count limit (`MAX_SNAPSHOT_FILES=10,000`), and declared aggregate-byte limit (`MAX_SNAPSHOT_TOTAL_BYTES=64 MiB`), aborting Git as soon as a limit is crossed. Bounds individual blob reads (`cat-file blob`) against the remaining byte budget before buffering. Also bounds `external_lockfile` reads (`MAX_LOCKFILE_BYTES=1 MiB`) and enforces staging/manifest limits in `sandbox.py` (`MAX_STAGED_FILES=10,000`, `MAX_STAGED_TOTAL_BYTES=64 MiB`, `MAX_MANIFEST_BYTES=4 MiB`).
- Requires a trusted ancestor revision and compares presence and bytes of common Python dependency manifests (`pyproject.toml`, `requirements.txt`, `requirements.in`, `requirements*.txt`/`*.in`, `requirements/*.txt`/`*.in`, `setup.py`, `setup.cfg`, `Pipfile`, `Pipfile.lock`, `poetry.lock`, `uv.lock`, `pdm.lock`, `conda*.yml`/`*.yaml`, `environment*.yml`/`*.yaml`) against that revision.
- Supports reviewer-owned external lock bytes, checks their SHA-256 against the resolved image's lock label, and records revision, image, lock, command, limits, Python version, module origins, status, and sandbox result.
- Compares `python_version` using `major.minor` matching when given a two-part specifier such as the default `"3.12"` (matching `"3.12.3"`, rejecting `"3.120.1"` and `"3.13.0"`), while still requiring exact matching for three-part pins such as `"3.12.3"`.
- The Dockerfile validates the installed lock bytes against its build digest and derives the image label from the same digest. `artifacts/phase-2/.gitattributes` pins the lock to LF across checkouts. The trailing blank line at the end of `artifacts/phase-2/Dockerfile` was removed (no image rebuild required for whitespace-only removal).
- Restricts accepted project commands to `python -m pytest`. A pytest plugin emits **process-reported** import origins, Python version, and executed-test count from the pytest process after tests. It counts only completed, non-skipped test calls (`outcome in ('passed', 'failed')`), does not auto-import missing expected modules (requires them in `sys.modules`), and checks resolved module origins against the snapshot root or reviewer-declared `source_roots` (optional, defaulting to `()`).
- Classifies sandbox failures (`timed_out`, `stdout_truncated`, `stderr_truncated`, `cleanup_error`, missing `exit_code`, and any `exit_code` not in `{0, 1}`) as `INCOMPLETE` **before** parsing the runtime evidence marker. Catches `ValueError` (including oversized JSON integers) and `RecursionError` when decoding the marker line and maps them to `INCOMPLETE`. Reserves `FAIL` strictly for pytest exit code `1` with valid runtime evidence and matching Python version. Retains `result` on Python version mismatch.
- Keeps the host bind mount (`/work`) read-only, then copies the snapshot into container tmpfs (`/tmp`), restores each committed Git mode and verifies it before launching pytest inside the same restricted container. No PR code runs before the mode check.

The Docker Desktop Windows bind mount exposes ordinary files as executable. The runner restores modes in its isolated no-exec tmpfs before executing the project command, so host mount mode behavior does not affect the committed snapshot. The mode restoration and execution share one container and one timeout budget.

## Known limitation keeping the gate blocked

1. **Process-reported runtime evidence (not independently verified provenance):** `import_origins`, runtime `python_version`, and `executed_tests` are emitted on stdout by a pytest plugin running inside the same project-controlled Python process as untrusted tests. Project code running in that process could monkeypatch hooks or print a forged marker line. These checks catch accidental misconfiguration, zero executed tests, and version mismatches, but are not tamper-proof provenance against adversarial project code.
The snapshot is made root-owned and read-only before project code starts. The public `run_sandbox` and `build_docker_command` functions do not accept a `readonly_snapshot` argument, so callers cannot request a root container command through the shared API. The internal project-snapshot runner always installs the mode manifest and trusted privilege-drop launcher before selecting the root bootstrap command.

## HTTPX #4002 gate

The pinned revisions are `e347fb5e93b91f7cf63a575f595f33db8d90fe20` (base) and `2710ee095137b83f1c81cd9d25d1b05e8f14f479` (head). See [`phase-2/httpx-test-selection.md`](phase-2/httpx-test-selection.md) and [`phase-2/httpx-image-build.md`](phase-2/httpx-image-build.md).

The mode-restored runner previously returned 149 base passes, 189 head passes, and 168 passes/21 expected optimization-specific failures for head tests against base implementation. All runs reported Python 3.12.3 and the staged `httpx` import (process-reported evidence; see P1 limitations above).

The full-project command previously returned 1,413 passed/4 failed/1 skipped for base, 1,453 passed/4 failed/1 skipped for head, and 1,432 passed/25 failed/1 skipped for the cross pairing. Three common failures require external network access, and one is a Click `DeprecationWarning` treated as an error. The cross pairing adds the 21 expected optimization-specific failures. The selected-file gate does not reproduce the owner's 874/914 totals because that report omitted its exact command and selection.

## Verification

- `$env:PYTHONPATH = 'src'; python -B -m pytest -q -rs -p no:cacheprovider tests/test_project_runs.py tests/test_sandbox.py` — exit 0, 137 passed, 1 skipped (POSIX-only high descriptor polling) in 127.87s.
- `python -m ruff check src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py tests/test_project_runs.py tests/test_sandbox.py` — exit 0.
- `python -m ruff format --check src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py tests/test_project_runs.py tests/test_sandbox.py` — exit 0 (after formatting `tests/test_project_runs.py`).
- `python -m mypy src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py` — exit 0 (2 source files).
- `python -m compileall -q src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py` — exit 0.
- `git diff --check` — exit 0 (LF/CRLF warnings only on working-copy files).
- Earlier Docker checks (only a trailing blank line was removed from `artifacts/phase-2/Dockerfile`; image rebuild not required): build succeeded, inspect confirmed the lock label, runtime reported Python 3.12.3, and the copied lock hash matched. HTTPX #4002 Docker runs were not re-run in this pass; the two P1 limitations and full-project failures remain open. No Phase 2 acceptance or milestone pass is claimed.


## 2026-12-28 final local verification

The latest Phase 2 code commit is `8af4205b602c236544e665c95aafa7158e872504` on `phase/2-reproducible-project-runs`. It adds normalized quoted and parent-relative dependency includes, rejects missing includes, clears `GIT_GRAFT_FILE`, validates the complete Python version string, bounds Git stdout reads with a deadline and process-group shutdown, maps host staging/cleanup errors to `INCOMPLETE`, and reserves capacity for the evidence plugin and mode manifest. Regression tests cover these behaviors. A fresh GPT-6.2-Sol medium re-review of this commit is pending.

- `$env:PYTHONPATH = 'src'; python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, **841 passed, 20 skipped** in 166.20s. Skips include Docker-dependent checks and POSIX-only cases.
- `$env:PYTHONPATH = 'src'; python -B -m pytest -q -rs -p no:cacheprovider tests/test_project_runs.py tests/test_cli_git_acceptance.py tests/test_phase3_gate.py` — exit 0, **81 passed, 2 skipped** in 68.56s. The two skips require Docker's Linux engine and acceptance image.
- `python -m ruff check src tests` — exit 0.
- `python -m ruff format --check src tests` — exit 0.
- `python -m mypy src` — exit 0, 48 source files.
- `python -m compileall -q src` — exit 0.
- `git diff --check` — exit 0.

The current commit still has no fresh HTTPX #4002 Docker replay. The previous selected-file and full-project results above are historical only. The two documented P1 trust-boundary limitations remain unresolved; the recorded external-network and Click failures and the unknown 874/914 selection remain open. Phase 2 acceptance therefore remains **blocked**, even though the local full suite passes. No push, merge, or milestone pass update was performed.


## 2026-12-28 fresh HTTPX Docker and integrated verification

The pinned source commits were fetched read-only from `encode/httpx`: base `e347fb5e93b91f7cf63a575f595f33db8d90fe20` and head `2710ee095137b83f1c81cd9d25d1b05e8f14f479`. The image was already available as `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`; its lock label and external lock both match `sha256:307b46f9ada7b203088146ae03131dcde98db763d6bae15329eccbf9b9acb539`. Runtime evidence reports Python 3.12.3 and `httpx` from `httpx/__init__.py`, with no truncated output.

Selected command: `python -m pytest -q -rs -p no:cacheprovider --tb=short tests/test_decoders.py tests/test_exceptions.py tests/models/test_responses.py`, run through `run_project_tests` with 600-second timeout, 2 CPUs, 2 GiB memory and 256 PIDs.

| Pairing | Revision | Result |
| --- | --- | --- |
| Base implementation / base tests | `e347fb5e93b91f7cf63a575f595f33db8d90fe20` | PASS, 149 passed |
| Head implementation / head tests | `2710ee095137b83f1c81cd9d25d1b05e8f14f479` | PASS, 189 passed |
| Base implementation blobs / head tests | `cf18e45d02272941eaa946645b0b3654c14e8cab` (local synthetic commit parented to head) | FAIL as expected, 168 passed and 21 optimization-specific failures |

Integrated repository verification on the current uncommitted Phase 2 branch: `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider` ? exit 0, **862 passed, 2 skipped** (POSIX-only). `ruff check src tests`, `ruff format --check src tests` (104 files), `mypy src` (48 files), `compileall -q src`, and `git diff --check` all exited 0.

These runs refresh reproducibility evidence only. The two documented P1 limitations remain: pytest provenance and executed-test evidence are process-reported by code under test, and the staged tmpfs snapshot is mutable during pytest. Phase 2 therefore remains blocked for real-PR acceptance. The full-project HTTPX command, owner selection, and independent review of the latest uncommitted fixes remain open. No push, merge or milestone pass update was performed.

## 2026-12-29 Astra P1/P2 remediation

The Phase 2 implementation now prepares the committed snapshot in a trusted root bootstrap, restores Git modes, makes the snapshot root-owned and non-writable before dropping to UID/GID 65534, and places writable temporary files on a separate no-exec `/tmp` tmpfs. The host `/work` staging mount remains read-only. Snapshot preparation and pytest remain within the same sandbox deadline.

The pytest marker is retained as diagnostic output only. Since it is emitted by project-controlled code in the pytest process, all completed runs now return **INCOMPLETE** with `python_version_verified=false`; reported imports, Python version, executed-test count, stdout, and stderr remain available for diagnosis. This deliberately blocks PASS/FAIL until independently verifiable provenance exists.

Selected lock classification uses the same pip-line grammar as include traversal. Unsupported lock formats and local includes outside the image-attested bytes return INCOMPLETE. For committed root locks, any dependency closure beyond the root lock returns INCOMPLETE because the image label attests only the root bytes. Dependency parsing is bounded to 1 MiB and 20,000 logical lines. `git ls-tree` processing now checks file and declared-byte limits while streaming and aborts Git immediately when a limit is crossed. The CLI Docker acceptance test skips when Docker or its image prerequisite is unavailable, rather than treating that environment as a passing acceptance run.

Verification on 2026-12-29:

- `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider tests/test_project_runs.py tests/test_sandbox.py tests/test_cli_git_acceptance.py` — exit 0, **216 passed, 3 skipped** (POSIX-only checks), 142.00s.
- `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider` — exit 0, **923 passed, 4 skipped** (POSIX-only checks), 564.10s.
- `python -m ruff check src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py tests/test_project_runs.py tests/test_sandbox.py tests/test_cli_git_acceptance.py` — exit 0.
- `python -m ruff format --check src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py tests/test_project_runs.py tests/test_sandbox.py tests/test_cli_git_acceptance.py` — exit 0.
- `python -m mypy src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py` — exit 0.
- `python -m compileall -q src/specoracle/verify/project_runs.py src/specoracle/verify/sandbox.py` — exit 0.
- `git diff --check` — exit 0 (Git reports configured LF-to-CRLF working-copy warnings).
- A standalone rerun of `tests/test_sandbox.py::test_timeout_reports_docker_process_reap_failure` passed (exit 0, 1 passed in 4.47s) after one 10 ms deadline-sensitive run failed during staging in the larger focused run.

The full local suite and Docker acceptance regression test pass, but Phase 2 project-run acceptance remains **BLOCKED**. Runtime provenance is process-reported, and a transitive lock closure cannot be claimed from a root-only image label. No milestone `passes` field was changed. No push, merge, or worktree deletion was performed.

## 2026-12-29 Sol follow-up implementation

The shared sandbox API no longer accepts caller-controlled `readonly_snapshot` or trust booleans. Direct callers cannot set the Docker user to root through either `run_sandbox` or `build_docker_command`; those calls reject the removed keyword during argument binding. The internal project snapshot runner couples root bootstrap selection to mode-manifest creation and the privilege-drop launcher. The launcher now drops to UID/GID 65534 before creating its writable scratch directory, so it does not need `CAP_CHOWN`.

Selected lock traversal uses one pip include parser for lock classification, local closure, and external-lock rejection. Include detection works after other options and with unambiguous abbreviated options. Project-wide dependency drift is still checked, while only includes reachable from the selected committed lock are treated as that lock's image-attested closure. If a selected committed lock includes another file, the run remains INCOMPLETE because the image label attests only the root lock bytes; an external lock containing local includes is also INCOMPLETE.

Fresh selected HTTPX #4002 Docker replay on the final public sandbox API used the pinned image `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`, lock digest `sha256:307b46f9ada7b203088146ae03131dcde98db763d6bae15329eccbf9b9acb539`, Python 3.12.3, 600 seconds, 2 CPUs, 2 GiB memory and 256 PIDs. The selected command was `python -m pytest -q -rs -p no:cacheprovider --tb=short tests/test_decoders.py tests/test_exceptions.py tests/models/test_responses.py`.

| Pairing | Pytest result | Runner status |
| --- | ---: | --- |
| Base/base (`e347fb5e93b91f7cf63a575f595f33db8d90fe20`) | 149 passed, 0 skipped | INCOMPLETE (runtime evidence is process-reported) |
| Head/head (`2710ee095137b83f1c81cd9d25d1b05e8f14f479`) | 189 passed, 0 skipped | INCOMPLETE (runtime evidence is process-reported) |
| Base implementation blobs with head tests (`ee34b791ed308cad0a21878dd9d2ecb3b6556463`) | 168 passed, 21 failed, 0 skipped | INCOMPLETE (expected cross-pair failures; runtime evidence is process-reported) |

All three runs completed in Docker without timeout, output truncation, or cleanup errors. They reported Python 3.12.3 and `httpx/__init__.py`, but those values remain process-reported and are not promoted to verified provenance. An earlier replay before the scratch-directory fix failed during sandbox setup with `Operation not permitted`; the current replay completed the actual pytest command after creating scratch as the dropped user.

Final local verification after the public sandbox API change: `$env:PYTHONPATH='src'; python -B -m pytest -q -rs -p no:cacheprovider` exited 0 (**928 passed, 4 skipped**, all POSIX-only, 348.74s). Five focused sandbox, project-run, external-lock, and CLI acceptance regressions passed. `ruff check src tests`, `ruff format --check src tests`, `mypy src` (48 files), `compileall -q src`, and `git diff --check` exited 0. Independent Sol re-review remains pending. No milestone pass, push, or merge was performed.
