# Real-PR readiness Phase 2 implementation status

**Status: partial implementation; acceptance gate not met.** This branch adds a
committed-tree snapshot runner and tests its local safety and reporting
behavior. It does not claim Phase 2 accepted.

## Implemented

- Resolves exact committed Git revisions and stages every regular file from a
  revision, including package context, tests, fixtures, and `conftest.py`.
- Rejects symlinks and submodules rather than following them outside the
  snapshot.
- Compares a named dependency file against a trusted base revision and returns
  `INCOMPLETE` if it is missing or changed.
- Requires the caller to identify an independently approved ancestor revision
  and attest that the reviewer-prepared image was built from that lockfile's
  SHA-256 digest. Both the trusted revision and lock digest are retained in
  run metadata. The attestation is an explicit caller trust boundary; this
  runner does not inspect image build provenance.
- Validates snapshot paths against Windows-safe sandbox rules and rejects
  case-folded aliases, directory spelling conflicts, and file/directory
  collisions before writing the snapshot.
- Runs the supplied project command through the existing restricted Docker
  sandbox, pinned to the locally resolved immutable image ID.
- Returns `INCOMPLETE` for timeout, output truncation, or cleanup failure; a
  nonzero project test exit is `FAIL`.
- Carries revision, image reference and digest, dependency lock digest,
  trusted revision, Python version, command, resource limits, status, and
  sandbox result as run metadata. Python version is recorded as requested and
  marked unverified; interpreter verification remains open.
- Maps Docker setup/execution errors and missing exit statuses to `INCOMPLETE`.

The runner assumes a reviewer-prepared image already contains the project's
test dependencies. It does not build that image or install dependencies.

## HTTPX #4002 gate

The pinned commits are `e347fb5e93b91f7cf63a575f595f33db8d90fe20` (base) and
`2710ee095137b83f1c81cd9d25d1b05e8f14f479` (head), with Python 3.12.3 and
`chardet==5.2.0` as stated in
[`httpx-4002-independent-evidence.md`](httpx-4002-independent-evidence.md).
Both source commits were fetched read-only for inspection. Their `pyproject.toml`
and `requirements.txt` are unchanged, and neither tree contains a Dockerfile or
dependency lock. `requirements.txt` explicitly says package dependencies are
not pinned; the direct project dependencies in `pyproject.toml` also include
ranges. There is no approved reproducible image to run here, so neither HTTPX
test suite was run in Docker. Image preparation, import-origin verification
inside the container, and matching the reported 874/914 counts remain
acceptance blockers. No results from the independent host run are relabelled as
SpecOracle results.

## Verification

- `$env:PYTHONPATH='src'; python -B -m pytest -q -p no:cacheprovider tests/test_project_runs.py` —
  exit 0, 15 passed after independent-review fixes, including timeout, output
  truncation, cleanup failure, and missing-exit-status classifications.
- `python -m ruff check src/specoracle/verify/project_runs.py src/specoracle/verify/__init__.py tests/test_project_runs.py`
  — exit 0.
- `python -m mypy src/specoracle/verify/project_runs.py` — exit 0.
- `python -m compileall -q src/specoracle/verify/project_runs.py` — exit 0.
- `git diff --check` — exit 0.
- `docker version --format '{{.Server.Version}}'` — exit 0, server 29.10.2.
- `docker image inspect --format '{{.Id}}' python:3.12-slim` — exit 0,
  `sha256:d497f3e5689c500c07dd6c13dee73cd21ed4da604e09ecd99059843c09ab8cd6`.
- `docker compose ps` — exit 1 because this worktree has no Compose file; this
  is not a project test result.

Implementation and review fixes are committed locally on `phase/2-reproducible-project-runs`. No push, merge, or milestone pass update was performed.
