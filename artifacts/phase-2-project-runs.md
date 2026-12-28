# Real-PR readiness Phase 2 implementation status

**Status: blocked pending gate security and test-evidence requirements.** The runner stages exact committed trees with host-side bounds, binds them to a trusted dependency lock and pinned image, and runs the project's own pytest command through the restricted sandbox. Two P2 findings from review are fixed and tested, while two single-container P1 trust-boundary limitations remain open and keep the Phase 2 acceptance gate blocked. Selected-file HTTPX base/head runs pass, while full-project runs expose network-required tests and a Click warning failure under the locked no-network image; the owner's 874/914 selection remains unknown.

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

## Known P1 limitations keeping the gate blocked

1. **Process-reported runtime evidence (not independently verified provenance):** `import_origins`, runtime `python_version`, and `executed_tests` are emitted on stdout by a pytest plugin running inside the same project-controlled Python process as untrusted tests. Project code running in that process could monkeypatch hooks or print a forged marker line. These checks catch accidental misconfiguration, zero executed tests, and version mismatches, but are not tamper-proof provenance against adversarial project code.
2. **Mutable tmpfs snapshot during pytest:** When mode restoration runs inside a single container as `65534:65534`, the copied snapshot under `/tmp` is owned by the same UID that runs pytest. Therefore, only the `/work` host bind mount is read-only; the copied snapshot in `/tmp` is mutable during test execution.

Neither limitation can be securely closed within the current single-container, single-UID (`65534:65534`, `--cap-drop ALL`, `no-new-privileges`) execution model.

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

All 5 P2 and 3 P3 findings from the GPT-6.2-Sol medium review were addressed in the working tree (uncommitted for final review). No push, merge, or milestone pass update was performed.
