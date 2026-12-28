from __future__ import annotations

import subprocess
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from specoracle.verify.project_runs import ProjectRunError, run_project_tests


def _lock_digest(content: str) -> str:
    return f"sha256:{sha256(content.encode()).hexdigest()}"


def _repo(path: Path, files: dict[str, str]) -> str:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "initial",
        ],
        check=True,
    )
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "snapshot",
        ],
        check=True,
    )
    return subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True
    ).strip()


def test_project_snapshot_carries_package_context_and_rejects_dependency_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trusted = _repo(
        tmp_path / "repo",
        {
            "pyproject.toml": "[tool.pytest]\n",
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "from .core import value\n",
            "pkg/core.py": "value = 1\n",
            "tests/test_core.py": "def test_value(): assert True\n",
        },
    )
    root = tmp_path / "repo"
    (root / "requirements.lock").write_text("pytest==9.0\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "requirements.lock"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "dependency-update",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "a" * 64
    )
    result = run_project_tests(
        root,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == "dependency lock changed; reviewer approval required"
    assert result.result is None


def test_project_run_passes_complete_committed_tree_to_restricted_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "from .core import value\n",
            "pkg/core.py": "value = 1\n",
            "scripts/test": "#!/bin/sh\nexit 0\n",
            "tests/conftest.py": "fixture = True\n",
            "tests/test_core.py": "def test_value(): assert True\n",
        },
    )
    observed: dict[str, object] = {}

    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path / "repo"),
            "update-index",
            "--chmod=+x",
            "scripts/test",
        ],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path / "repo"),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "mark-test-executable",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(tmp_path / "repo"), "rev-parse", "HEAD"], text=True
    ).strip()

    def fake_sandbox(command, **kwargs):
        files = kwargs["files"]
        observed["command"] = tuple(command)
        observed["paths"] = set(files)
        observed["image"] = kwargs["image"]
        observed["executable_files"] = kwargs.get("executable_files", frozenset())
        observed["contents"] = {
            name: path.read_text(encoding="utf-8") for name, path in files.items()
        }
        if "-p" in command:
            return SimpleNamespace(
                exit_code=0,
                timed_out=False,
                stdout=_runtime_evidence(),
                stderr="",
                duration_seconds=0.1,
                container_name="test",
                cleanup_error=None,
                stdout_truncated=False,
                stderr_truncated=False,
            )
        return SimpleNamespace(
            exit_code=0,
            timed_out=False,
            stdout="2 passed",
            stderr="",
            duration_seconds=0.1,
            container_name="test",
            cleanup_error=None,
            stdout_truncated=False,
            stderr_truncated=False,
        )

    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )
    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", fake_sandbox)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
        python_version="3.12.3",
    )
    assert result.status == "PASS", result.reason
    assert result.revision == revision
    assert observed["command"] == (
        "python",
        "-m",
        "pytest",
        "-p",
        "__specoracle__.project_run_evidence",
        "-q",
    )
    assert observed["image"] == "sha256:" + "b" * 64
    assert observed["paths"] == {
        "requirements.lock",
        "__specoracle__/project_run_evidence.py",
        "pkg/__init__.py",
        "pkg/core.py",
        "scripts/test",
        "tests/conftest.py",
        "tests/test_core.py",
    }
    assert observed["contents"]["pkg/__init__.py"] == "from .core import value\n"
    assert observed["executable_files"] == {"scripts/test"}


def test_project_run_requires_runtime_import_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_pkg.py": "def test_pkg(): pass\n",
        },
    )
    digest = _lock_digest("pytest==8.0\n")
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda command, **_kwargs: calls.append(tuple(command)),
    )

    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=digest,
    )

    assert result.status == "INCOMPLETE"
    assert "expected staged imports" in (result.reason or "")
    assert calls == []


def test_project_run_rejects_reserved_namespace_before_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "__specoracle__/fake.py": "value = 1\n",
        },
    )
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda command, **_kwargs: calls.append(tuple(command)),
    )

    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
    )

    assert result.status == "INCOMPLETE"
    assert "reserved __specoracle__ namespace" in (result.reason or "")
    assert calls == []


def test_project_snapshot_rejects_submodules_and_symlinks(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    revision = _repo(
        repo,
        {
            "requirements.lock": "pytest==8.0\n",
            "tests/test_x.py": "def test_x(): pass\n",
        },
    )
    link = repo / "link"
    link.symlink_to("tests/test_x.py")
    subprocess.run(["git", "-C", str(repo), "add", "link"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "symlink",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    with pytest.raises(ProjectRunError, match="symlink"):
        run_project_tests(
            repo,
            head,
            command=("python", "-m", "pytest"),
            trusted_revision=revision,
            lockfile="requirements.lock",
            image_lock_digest=_lock_digest("pytest==8.0\n"),
        )


@pytest.mark.parametrize(
    "paths",
    [
        ("CON",),
        ("requirements.txt:stream",),
        ("../outside.py",),
        ("Package/a.py", "package/b.py"),
        ("README", "readme/child.txt"),
    ],
)
def test_project_snapshot_rejects_windows_unsafe_or_ambiguous_paths(
    paths: tuple[str, ...],
) -> None:
    from specoracle.verify.project_runs import _validate_snapshot_paths

    with pytest.raises(ProjectRunError):
        _validate_snapshot_paths(paths)


def test_project_run_records_trusted_revision_and_lock_image_attestation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "c" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )

    def sandbox(command, **kwargs):
        if "-p" in command:
            return _sandbox_result(stdout=_runtime_evidence())
        return _sandbox_result()

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", sandbox)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
        python_version="3.12.3",
    )
    assert result.trusted_revision == revision
    assert result.lockfile_digest == _lock_digest("pytest==8.0\n")
    assert result.status == "PASS"
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is True


def test_project_run_without_exit_status_is_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "d" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )

    def sandbox(_command, **kwargs):
        return _sandbox_result(stdout=_runtime_evidence(), exit_code=None)

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", sandbox)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
        python_version="3.12.3",
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == "sandbox returned no test exit status"


def test_project_run_maps_sandbox_setup_error_to_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify.sandbox import SandboxError

    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "e" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )

    def unavailable(*args, **kwargs):
        raise SandboxError("docker unavailable")

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", unavailable)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
        python_version="3.12.3",
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == "sandbox setup or execution failed: docker unavailable"
    assert result.image_digest == "sha256:" + "e" * 64


def test_project_run_maps_host_snapshot_write_error_to_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(project_runs, "_run_digest", lambda *_: "sha256:" + "e" * 64)
    monkeypatch.setattr(
        project_runs,
        "_image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )
    original_write_bytes = Path.write_bytes

    def fail_staging_write(path: Path, data: bytes) -> int:
        if "specoracle-project-" in str(path):
            raise OSError("synthetic disk full")
        return original_write_bytes(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_staging_write)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
    )
    assert result.status == "INCOMPLETE"
    assert result.reason is not None and "synthetic disk full" in result.reason
    assert result.result is None


def test_git_environment_ignores_graft_file(monkeypatch: pytest.MonkeyPatch) -> None:
    from specoracle.verify.project_runs import _git_environment

    monkeypatch.setenv("GIT_GRAFT_FILE", "reviewer-controlled-grafts")

    assert "GIT_GRAFT_FILE" not in _git_environment()


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"timed_out": True}, "project test command timed out"),
        ({"stdout_truncated": True}, "project test output was truncated"),
        ({"stderr_truncated": True}, "project test output was truncated"),
        ({"cleanup_error": "container cleanup failed"}, "sandbox cleanup failed"),
        ({"exit_code": 5}, "test collection or sandbox execution did not complete"),
        ({"exit_code": 125}, "test collection or sandbox execution did not complete"),
        ({"exit_code": 126}, "test collection or sandbox execution did not complete"),
        ({"exit_code": 127}, "test collection or sandbox execution did not complete"),
        ({"exit_code": 137}, "test collection or sandbox execution did not complete"),
        ({"exit_code": 143}, "test collection or sandbox execution did not complete"),
    ],
)
def test_project_run_incomplete_for_missing_execution_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    reason: str,
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": "pytest==8.0\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "f" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==8.0\n"),
    )
    result_data: dict[str, object] = {
        "exit_code": 0,
        "timed_out": False,
        "stdout": _runtime_evidence(),
        "stderr": "",
        "duration_seconds": 0.1,
        "container_name": "test",
        "cleanup_error": None,
        "stdout_truncated": False,
        "stderr_truncated": False,
    }
    result_data.update(changes)

    def sandbox(_command, **kwargs):
        return SimpleNamespace(**result_data)

    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        sandbox,
    )
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
        expected_imports=("pkg",),
        python_version="3.12.3",
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == reason


def _evidence_repo(path: Path) -> str:
    return _repo(
        path,
        {
            "pyproject.toml": "[project]\nname='sample'\n",
            "requirements.txt": "pytest>=8\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_pkg.py": "def test_value(): assert True\n",
        },
    )


def _lock_bytes_digest(path: Path) -> str:
    return f"sha256:{sha256(path.read_bytes()).hexdigest()}"


def _sandbox_result(*, stdout: str = "1 passed", exit_code: int | None = 0):
    return SimpleNamespace(
        exit_code=exit_code,
        timed_out=False,
        stdout=stdout,
        stderr="",
        duration_seconds=0.1,
        container_name="test",
        cleanup_error=None,
        stdout_truncated=False,
        stderr_truncated=False,
    )


def _runtime_evidence(origin: str = "pkg/__init__.py", executed_tests: int = 1) -> str:
    return (
        '__SPECO_PROJECT_EVIDENCE__{"imports":[["pkg","'
        + origin
        + '"]],"python_version":"3.12.3","executed_tests":'
        + str(executed_tests)
        + ',"collection_failed":false}\n'
    )


def test_pytest_evidence_rejects_collection_without_executed_tests() -> None:
    from specoracle.verify.project_runs import _read_pytest_evidence

    with pytest.raises(ProjectRunError, match="executed no tests"):
        _read_pytest_evidence(
            _runtime_evidence(executed_tests=0),
            ("pkg",),
            {"pkg/__init__.py": b""},
        )


@pytest.mark.parametrize(
    "evidence",
    [
        '__SPECO_PROJECT_EVIDENCE__{"imports":[],"imports":[],"python_version":"3.12.3","executed_tests":1,"collection_failed":false}\n',
        '__SPECO_PROJECT_EVIDENCE__{"imports":[["pkg","pkg/__init__.py"]],"python_version":"3.12.\\ud800","executed_tests":1,"collection_failed":false}\n',
        '__SPECO_PROJECT_EVIDENCE__{"imports":[["pkg","pkg/__init__.py"]],"python_version":"3.12.3garbage","executed_tests":1,"collection_failed":false}\n',
    ],
)
def test_pytest_evidence_rejects_duplicate_keys_and_invalid_versions(
    evidence: str,
) -> None:
    from specoracle.verify.project_runs import _read_pytest_evidence

    with pytest.raises(
        ProjectRunError, match="invalid runtime evidence|invalid Python version"
    ):
        _read_pytest_evidence(evidence, ("pkg",), {"pkg/__init__.py": b""})


def test_snapshot_tree_parser_rejects_missing_nul_entry_separator() -> None:
    from specoracle.verify.project_runs import _parse_ls_tree_entry

    with pytest.raises(ProjectRunError, match="entry format"):
        _parse_ls_tree_entry(b"bad")


def test_source_roots_rejects_a_bare_string() -> None:
    from specoracle.verify.project_runs import _normalize_source_roots

    with pytest.raises(ProjectRunError, match="sequence of paths"):
        _normalize_source_roots("src")


def test_dependency_inputs_include_referenced_constraints() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"-c team/ci.in\npytest==8.4.1\n",
        "team/ci.in": b"-r nested/base.txt\n",
        "team/nested/base.txt": b"typing-extensions>=4\n",
    }

    assert _dependency_inputs(files) == {
        "requirements.txt",
        "team/ci.in",
        "team/nested/base.txt",
    }


def test_dependency_inputs_normalizes_quoted_parent_paths() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "team/requirements.txt": b'--requirement "../constraints/base.in"\n',
        "constraints/base.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {
        "team/requirements.txt",
        "constraints/base.in",
    }


def test_dependency_inputs_rejects_missing_include() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    with pytest.raises(ProjectRunError, match="missing from snapshot"):
        _dependency_inputs({"requirements.txt": b"-r team/ci.in\n"})


def test_runtime_evidence_starts_on_its_own_stdout_line() -> None:
    from specoracle.verify.project_runs import _pytest_evidence_plugin

    plugin = _pytest_evidence_plugin(("pkg",), {"pkg/__init__.py": b"value = 1\n"})

    assert "sys.__stdout__.write('\\n'+_marker" in plugin


def test_external_lock_and_expected_import_origin_are_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1 --hash=sha256:" + b"a" * 64 + b"\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    calls: list[tuple[str, ...]] = []

    def sandbox(command, **_kwargs):
        calls.append(tuple(command))
        if "-p" in command:
            return _sandbox_result(stdout=_runtime_evidence())
        return _sandbox_result()

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", sandbox)
    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
        python_version="3.12.3",
    )

    assert result.status == "PASS", result.reason
    assert result.lockfile_digest == digest
    assert result.import_origins == (("pkg", "pkg/__init__.py"),)
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is True
    assert len(calls) == 1


def test_external_lock_image_label_mismatch_blocks_test_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest("pytest==9.0\n"),
    )
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda command, **_kwargs: calls.append(tuple(command)),
    )

    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=_lock_bytes_digest(external),
    )

    assert result.status == "INCOMPLETE"
    assert "image label" in (result.reason or "")
    assert calls == []


@pytest.mark.parametrize("manifest", ["pyproject.toml", "requirements.txt"])
def test_project_run_blocks_changed_or_missing_dependency_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: str
) -> None:
    repo = tmp_path / "repo"
    trusted = _evidence_repo(repo)
    path = repo / manifest
    if manifest == "requirements.txt":
        path.unlink()
    else:
        path.write_text("[project]\nname='changed'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "manifest-change",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    calls: list[str] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: calls.append("image")
    )

    result = run_project_tests(
        repo,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        external_lockfile=external,
        image_lock_digest=_lock_bytes_digest(external),
    )

    assert result.status == "INCOMPLETE"
    assert "manifest" in (result.reason or "")
    assert calls == []


def test_project_run_rejects_import_origin_outside_staged_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    calls: list[tuple[str, ...]] = []

    def sandbox(command, **_kwargs):
        calls.append(tuple(command))
        return _sandbox_result(stdout=_runtime_evidence("site-packages/pkg.py"))

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", sandbox)
    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "outside snapshot" in (result.reason or "")
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("expected", "actual", "matches"),
    [
        ("3.12", "3.12.3", True),
        ("3.12", "3.12.0", True),
        ("3.12", "3.12", True),
        ("3.12", "3.120.1", False),
        ("3.12", "3.11.9", False),
        ("3.12", "3.13.0", False),
        ("3.12.3", "3.12.3", True),
        ("3.12.3", "3.12.4", False),
        ("3.12.3", "3.12", False),
        ("3.12.3", "3.12.30", False),
    ],
)
def test_python_version_matches_major_minor_and_exact_pins(
    expected: str, actual: str, matches: bool
) -> None:
    from specoracle.verify.project_runs import _python_version_matches

    assert _python_version_matches(expected, actual) is matches


def test_default_python_version_accepts_patch_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: _sandbox_result(stdout=_runtime_evidence()),
    )

    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )

    assert result.status == "PASS", result.reason
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is True


@pytest.mark.parametrize(
    ("expected", "reported"),
    [
        ("3.12", "3.13.0"),
        ("3.12", "3.120.1"),
        ("3.12.3", "3.12.4"),
    ],
)
def test_python_version_mismatch_returns_incomplete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    expected: str,
    reported: str,
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    evidence = _runtime_evidence().replace("3.12.3", reported)
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: _sandbox_result(stdout=evidence),
    )

    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
        python_version=expected,
    )

    assert result.status == "INCOMPLETE"
    assert "Python version mismatch" in (result.reason or "")
    assert result.python_version_verified is False
    assert result.result is not None


class _FakeStdout:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.closed = False

    def read(self, _size: int = -1) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)

    def close(self) -> None:
        self.closed = True


class _FakePopen:
    def __init__(self, chunks: list[bytes], returncode: int = 0) -> None:
        self.stdout = _FakeStdout(chunks)
        self._returncode = returncode
        self.killed = False
        self.waited = False

    def poll(self) -> int | None:
        return self._returncode if self.killed else None

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout: float | None = None) -> int:
        self.waited = True
        return self._returncode


def test_tree_rejects_file_count_over_limit_before_reading_blobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    fake_proc = _FakePopen(
        [
            b"100644 blob " + b"a" * 40 + b" 4\ta.py\0"
            b"100644 blob " + b"b" * 40 + b" 4\tb.py\0"
        ]
    )
    cat_file_calls: list[tuple[str, ...]] = []

    monkeypatch.setattr(
        project_runs.subprocess, "Popen", lambda *_args, **_kwargs: fake_proc
    )
    monkeypatch.setattr(
        project_runs,
        "_git_read_bounded",
        lambda _repo, *args, **_kwargs: (cat_file_calls.append(args), b"pass")[1],
    )

    with pytest.raises(ProjectRunError, match="file limit"):
        project_runs._tree(tmp_path, "HEAD", max_files=1)
    assert fake_proc.killed is True
    assert cat_file_calls == []


def test_tree_rejects_declared_byte_limit_before_reading_blobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    fake_proc = _FakePopen(
        [
            b"100644 blob " + b"a" * 40 + b" 6\ta.py\0"
            b"100644 blob " + b"b" * 40 + b" 6\tb.py\0"
        ]
    )
    cat_file_calls: list[tuple[str, ...]] = []

    monkeypatch.setattr(
        project_runs.subprocess, "Popen", lambda *_args, **_kwargs: fake_proc
    )
    monkeypatch.setattr(
        project_runs,
        "_git_read_bounded",
        lambda _repo, *args, **_kwargs: (cat_file_calls.append(args), b"123456")[1],
    )

    with pytest.raises(ProjectRunError, match="byte limit"):
        project_runs._tree(tmp_path, "HEAD", max_total_bytes=10)
    assert fake_proc.killed is True
    assert cat_file_calls == []


def test_tree_aborts_ls_tree_when_listing_exceeds_byte_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    fake_proc = _FakePopen(
        [
            b"100644 blob " + b"a" * 40 + b" 1\ta.py\0",
            b"100644 blob " + b"b" * 40 + b" 1\tb.py\0",
        ]
    )
    monkeypatch.setattr(
        project_runs.subprocess, "Popen", lambda *_args, **_kwargs: fake_proc
    )

    with pytest.raises(ProjectRunError, match="listing exceeds byte limit"):
        project_runs._tree(tmp_path, "HEAD", max_listing_bytes=40)
    assert fake_proc.killed is True


def test_tree_rejects_actual_byte_limit_when_blob_exceeds_declared_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    ls_proc = _FakePopen([b"100644 blob " + b"a" * 40 + b" 4\ta.py\0"])
    cat_proc = _FakePopen([b"0123456789abcdef"])
    procs = [ls_proc, cat_proc]

    monkeypatch.setattr(
        project_runs.subprocess, "Popen", lambda *_args, **_kwargs: procs.pop(0)
    )

    with pytest.raises(ProjectRunError, match="byte limit"):
        project_runs._tree(tmp_path, "HEAD", max_total_bytes=10)
    assert cat_proc.killed is True


def test_external_lockfile_over_size_limit_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"x" * 16)
    monkeypatch.setattr(project_runs, "MAX_LOCKFILE_BYTES", 8)

    with pytest.raises(ProjectRunError, match="size limit"):
        run_project_tests(
            repo,
            revision,
            command=("python", "-m", "pytest", "-q"),
            trusted_revision=revision,
            external_lockfile=external,
        )


def test_plugin_does_not_count_body_skipped_tests_as_executed(tmp_path: Path) -> None:
    import sys

    from specoracle.verify.project_runs import (
        _pytest_evidence_plugin,
        _read_pytest_evidence,
    )

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("value = 1\n", encoding="utf-8")
    (tmp_path / "test_skip.py").write_text(
        "import pkg, pytest\ndef test_skipped():\n    pytest.skip('skip in body')\n",
        encoding="utf-8",
    )
    plugin_dir = tmp_path / "__specoracle__"
    plugin_dir.mkdir()
    files = {
        "pkg/__init__.py": b"value = 1\n",
        "test_skip.py": b"",
    }
    (plugin_dir / "project_run_evidence.py").write_text(
        _pytest_evidence_plugin(("pkg",), files), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "__specoracle__.project_run_evidence",
            "-q",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    with pytest.raises(ProjectRunError, match="executed no tests"):
        _read_pytest_evidence(completed.stdout, ("pkg",), files)


def test_plugin_rejects_expected_module_never_loaded_during_tests(
    tmp_path: Path,
) -> None:
    import sys

    from specoracle.verify.project_runs import _pytest_evidence_plugin

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("value = 1\n", encoding="utf-8")
    (tmp_path / "test_unloaded.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    plugin_dir = tmp_path / "__specoracle__"
    plugin_dir.mkdir()
    files = {
        "pkg/__init__.py": b"value = 1\n",
        "test_unloaded.py": b"",
    }
    (plugin_dir / "project_run_evidence.py").write_text(
        _pytest_evidence_plugin(("pkg",), files), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "__specoracle__.project_run_evidence",
            "-q",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode != 0
    assert "__SPECO_PROJECT_EVIDENCE__" not in completed.stdout
    assert "expected module was not loaded during tests: pkg" in (
        completed.stdout + completed.stderr
    )


@pytest.mark.parametrize(
    "manifest",
    [
        "setup.cfg",
        "requirements-dev.txt",
        "requirements/test.txt",
        "constraints-ci.txt",
        "requirementsdev.txt",
        "MANIFEST.in",
        "poetry.lock",
    ],
)
def test_project_run_blocks_additional_dependency_manifest_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: str
) -> None:
    repo = tmp_path / "repo"
    trusted = _evidence_repo(repo)
    target = repo / manifest
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed = true\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "add-manifest",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    calls: list[str] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: calls.append("image")
    )

    result = run_project_tests(
        repo,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        external_lockfile=external,
        image_lock_digest=_lock_bytes_digest(external),
    )

    assert result.status == "INCOMPLETE"
    assert manifest in (result.reason or "")
    assert calls == []


def test_malformed_evidence_oversized_json_integer_returns_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    oversized = (
        '__SPECO_PROJECT_EVIDENCE__{"imports":[["pkg","pkg/__init__.py"]],'
        '"python_version":"3.12.3","executed_tests":'
        + ("9" * 5000)
        + ',"collection_failed":false}\n'
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: _sandbox_result(stdout=oversized),
    )

    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "invalid runtime evidence" in (result.reason or "")
    assert result.result is not None


def test_source_roots_allows_src_layout_imports_when_declared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _repo(
        repo,
        {
            "pyproject.toml": "[project]\nname='sample'\n",
            "src/pkg/__init__.py": "value = 1\n",
            "tests/test_pkg.py": "def test_value(): assert True\n",
        },
    )
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: _sandbox_result(
            stdout=_runtime_evidence("src/pkg/__init__.py")
        ),
    )

    rejected = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )
    assert rejected.status == "INCOMPLETE"
    assert "outside snapshot" in (rejected.reason or "")

    accepted = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
        source_roots=("src",),
    )
    assert accepted.status == "PASS", accepted.reason
    assert accepted.import_origins == (("pkg", "src/pkg/__init__.py"),)


@pytest.mark.parametrize(
    ("changes", "expected_status", "expected_reason"),
    [
        (
            {"timed_out": True, "stdout": ""},
            "INCOMPLETE",
            "project test command timed out",
        ),
        (
            {"stdout_truncated": True, "stdout": ""},
            "INCOMPLETE",
            "project test output was truncated",
        ),
        (
            {"cleanup_error": "rm failed", "stdout": ""},
            "INCOMPLETE",
            "sandbox cleanup failed",
        ),
        (
            {"exit_code": 2, "stdout": ""},
            "INCOMPLETE",
            "test collection or sandbox execution did not complete",
        ),
        (
            {"exit_code": 99, "stdout": ""},
            "INCOMPLETE",
            "test collection or sandbox execution did not complete",
        ),
        (
            {"exit_code": 1, "stdout": _runtime_evidence()},
            "FAIL",
            "project test command failed",
        ),
    ],
)
def test_sandbox_failure_classified_before_evidence_parsing_and_fail_reserved_for_exit_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    expected_status: str,
    expected_reason: str,
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "b" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    result_data: dict[str, object] = {
        "exit_code": 0,
        "timed_out": False,
        "stdout": "",
        "stderr": "",
        "duration_seconds": 0.1,
        "container_name": "test",
        "cleanup_error": None,
        "stdout_truncated": False,
        "stderr_truncated": False,
    }
    result_data.update(changes)
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: SimpleNamespace(**result_data),
    )

    result = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
        python_version="3.12.3",
    )

    assert result.status == expected_status
    assert result.reason == expected_reason
    assert result.result is not None
