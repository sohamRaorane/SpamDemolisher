from __future__ import annotations

import os
import subprocess
import sys
import threading
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from specoracle.verify.project_runs import ProjectRunError, run_project_tests
from specoracle.verify.sandbox import SandboxLimits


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
    assert result.status == "INCOMPLETE", result.reason
    assert "process-reported" in (result.reason or "")
    assert result.revision == revision
    assert observed["command"] == (
        "python",
        "-P",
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
        "__specoracle__/source-roots.json",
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
    assert result.status == "INCOMPLETE"
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is False


def test_project_run_keeps_conda_lockfile_out_of_pip_include_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_contents = "- name: zlib\n  version: 1.3.1\n"
    revision = _repo(
        tmp_path / "repo",
        {
            "conda-lock.yml": lock_contents,
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    digest = _lock_digest(lock_contents)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "c" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda *_args, **_kwargs: _sandbox_result(stdout=_runtime_evidence()),
    )

    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="conda-lock.yml",
        image_lock_digest=digest,
        expected_imports=("pkg",),
        python_version="3.12.3",
    )

    assert result.status == "INCOMPLETE"
    assert "no verified transitive traversal" in (result.reason or "")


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


def test_revision_and_ancestry_checks_use_bounded_git_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    calls: list[tuple[str, ...]] = []

    def fake_read(_repo, *args, max_bytes, returncode_out=None, **_kwargs):
        calls.append(tuple(args))
        if args[0] == "merge-base" and returncode_out is not None:
            returncode_out.append(1)
            return b""
        return b"a" * 40

    monkeypatch.setattr(project_runs, "_git_read_bounded", fake_read)

    assert project_runs._revision(tmp_path, "HEAD") == "a" * 40
    assert not project_runs._is_ancestor(tmp_path, "base", "head")
    assert calls[0][0] == "rev-parse"
    assert calls[1][:3] == ("merge-base", "--is-ancestor", "base")


def test_git_deadline_kills_descendant_holding_stdout_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    real_popen = subprocess.Popen

    def fake_git(args, *popen_args, **popen_kwargs):
        if args[0] == "git":
            args = [
                sys.executable,
                "-c",
                "import subprocess,sys; "
                "subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'])",
            ]
        return real_popen(args, *popen_args, **popen_kwargs)

    monkeypatch.setattr(project_runs.subprocess, "Popen", fake_git)
    start_guards = project_runs._start_git_guards

    def short_guard(proc, timeout_seconds=60, windows_job=None):
        return start_guards(proc, timeout_seconds=0.3, windows_job=windows_job)

    monkeypatch.setattr(project_runs, "_start_git_guards", short_guard)
    with pytest.raises(ProjectRunError, match="deadline exceeded"):
        project_runs._git_read_bounded(tmp_path, "rev-parse", "HEAD", max_bytes=1024)


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups only")
def test_git_success_kills_descendant_holding_stderr_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    real_popen = subprocess.Popen
    stderr_threads: list[threading.Thread | None] = []

    def fake_git(args, *popen_args, **popen_kwargs):
        if args[0] == "git":
            args = [
                sys.executable,
                "-c",
                "import subprocess,sys; "
                "subprocess.Popen([sys.executable,'-c',sys.argv[1]], "
                "stdout=subprocess.DEVNULL); print('done')",
                "import time; time.sleep(10)",
            ]
        return real_popen(args, *popen_args, **popen_kwargs)

    monkeypatch.setattr(project_runs.subprocess, "Popen", fake_git)
    start_guards = project_runs._start_git_guards

    def capture_stderr_thread(*args, **kwargs):
        result = start_guards(*args, **kwargs)
        stderr_threads.append(result[3])
        return result

    monkeypatch.setattr(project_runs, "_start_git_guards", capture_stderr_thread)

    assert (
        project_runs._git_read_bounded(tmp_path, "rev-parse", "HEAD", max_bytes=1024)
        == b"done\n"
    )
    assert stderr_threads and stderr_threads[0] is not None
    assert not stderr_threads[0].is_alive()


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups only")
def test_git_success_kills_descendant_with_redirected_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    real_popen = subprocess.Popen
    marker = tmp_path / "descendant-finished"

    def fake_git(args, *popen_args, **popen_kwargs):
        if args[0] == "git":
            args = [
                sys.executable,
                "-c",
                "import subprocess,sys; "
                "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]], "
                "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); print('done')",
                "import pathlib,sys,time; time.sleep(.5); "
                "pathlib.Path(sys.argv[1]).write_text('alive')",
                str(marker),
            ]
        return real_popen(args, *popen_args, **popen_kwargs)

    monkeypatch.setattr(project_runs.subprocess, "Popen", fake_git)
    assert (
        project_runs._git_read_bounded(tmp_path, "rev-parse", "HEAD", max_bytes=1024)
        == b"done\n"
    )

    import time

    time.sleep(0.7)
    assert not marker.exists()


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
        (
            {
                "exit_code": 2,
                "stdout": "ModuleNotFoundError: No module named 'pkg._version'\n",
            },
            "missing generated _version.py",
        ),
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


@pytest.mark.parametrize(
    ("changed_path", "content", "note"),
    [
        (
            "docs/requirements.txt",
            "not a pip line\n",
            "docs/requirements.txt",
        ),
        (
            "requirements/docs.txt",
            "also not a pip line\n",
            "requirements/docs.txt",
        ),
        (
            "pyproject.toml",
            "[project]\nname='sample'\n[tool.pytest.ini_options]\naddopts='-q'\n",
            "pytest configuration changed",
        ),
    ],
)
def test_project_run_reports_nonblocking_manifest_and_test_config_notes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed_path: str,
    content: str,
    note: str,
) -> None:
    repo = tmp_path / "repo"
    trusted = _evidence_repo(repo)
    target = repo / changed_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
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
            "change-noted-input",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "a" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest", lambda *_: digest
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda _command, **_kwargs: _sandbox_result(
            stdout=_runtime_evidence("pkg/__init__.py")
        ),
    )

    result = run_project_tests(
        repo,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert note in (result.reason or "")
    assert result.result is not None
    assert "dependency manifest changed:" not in (result.reason or "")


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


def test_snapshot_reader_rejects_missing_nul_entry_separator(
    tmp_path: Path,
) -> None:
    from specoracle.extract.snapshot import SnapshotError, read_snapshot

    revision = "a" * 40

    def fake_read(_repo, *args, **_kwargs):
        return revision.encode() if args[0] == "rev-parse" else b"bad"

    with pytest.raises(SnapshotError, match="unterminated entry"):
        read_snapshot(tmp_path, revision, git_reader=fake_read)


def test_source_roots_rejects_a_bare_string() -> None:
    from specoracle.verify.project_runs import _normalize_source_roots

    with pytest.raises(ProjectRunError, match="sequence of paths"):
        _normalize_source_roots("src")


@pytest.mark.parametrize(
    ("directive", "target"),
    [
        ("-r deps.in", "deps.in"),
        ("-rdeps.in", "deps.in"),
        ("--requirement deps.in", "deps.in"),
        ("--requirement=deps.in", "deps.in"),
        ("-c deps.in", "deps.in"),
        ("-cdeps.in", "deps.in"),
        ("--constraint deps.in", "deps.in"),
        ("--constraint=deps.in", "deps.in"),
        ("-rfoo=bar.txt", "foo=bar.txt"),
        ("-r=deps.in", "=deps.in"),
        ("-c=deps.in", "=deps.in"),
    ],
)
def test_pip_requirement_grammar_table(directive: str, target: str) -> None:
    from specoracle.verify.project_runs import (
        _classify_pip_line,
        _dependency_inputs,
        _selected_lock_format,
    )

    assert _selected_lock_format(directive.encode()) == "pip"
    assert _classify_pip_line(directive) == [
        (
            "requirement"
            if directive.startswith(("-r", "--requirement"))
            else "constraint",
            target,
        )
    ]
    files = {
        "requirements.txt": (directive + "\n").encode(),
        target: b"pytest==8.4.1\n",
    }
    assert _dependency_inputs(files) == set(files)


@pytest.mark.parametrize(
    "directive",
    [
        "--requirement=",
        "--requirement= -r a",
        "--constraint=",
        "--r a",
        "-r",
        "-c",
        "-e",
        "--",
        "--unknown",
        "--pre=x",
        "--g=x",
        "--global-option=compile",
        "$OPTION a",
        '-r ""',
        '-r "missing',
    ],
)
def test_pip_invalid_directives_fail_detection_and_traversal(directive: str) -> None:
    from specoracle.verify.project_runs import _dependency_inputs, _selected_lock_format

    assert _selected_lock_format(directive.encode()) is None
    with pytest.raises(ProjectRunError, match="cannot be verified"):
        _dependency_inputs({"requirements.txt": directive.encode()})


@pytest.mark.parametrize(
    "content",
    [
        b"-e .",
        b"--editable=. -r unused",
        b"-e. -c unused",
        b'pytest==8; python_version >= "3.10"',
        b"pytest==8 \\\n    --hash=sha256:abcd",
        b"\xef\xbb\xbf-e .",
        "-e .".encode("utf-16"),
    ],
)
def test_pip_non_include_lines(content: bytes) -> None:
    from specoracle.verify.project_runs import (
        _classify_pip_line,
        _pip_logical_lines,
        _selected_lock_format,
        _dependency_inputs,
    )

    assert _selected_lock_format(content) == "pip"
    (line,) = _pip_logical_lines(content)
    assert _classify_pip_line(line) == []
    assert _dependency_inputs({"ci.requirements": content}, ("ci.requirements",)) == {
        "ci.requirements"
    }


@pytest.mark.parametrize(
    "line", ["./vendor/sample", "git+https://example.invalid/org/repo.git"]
)
def test_pip_plain_requirement_lines_are_not_shlexed_or_rejected(line: str) -> None:
    from specoracle.verify.project_runs import _classify_pip_line, _dependency_inputs

    assert _classify_pip_line(line) == []
    assert _dependency_inputs({"requirements.txt": f"{line}\n".encode()}) == {
        "requirements.txt"
    }


def test_selected_pip_lock_accepts_mixed_package_and_local_requirements() -> None:
    from specoracle.verify.project_runs import _selected_lock_format

    assert _selected_lock_format(b"pytest==8.4.1\n./vendor/sample\n") == "pip"


def test_pip_cycle_reports_parent_chain() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {"requirements.txt": b"-ra", "a": b"-cb", "b": b"-ra"}
    with pytest.raises(ProjectRunError, match="requirements.txt -> a -> b -> a"):
        _dependency_inputs(files)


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


def test_dependency_inputs_strips_bom_from_pip_files() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"\xef\xbb\xbf-r team/ci.in\n",
        "team/ci.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/ci.in"}


def test_dependency_inputs_accepts_pip_continuation_lines() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": (
            b"brotli==1.2.1 \\\n"
            b"    --hash=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \\\n"
            b"    --hash=sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\n"
            b"-r \\\n"
            b"    team/ci.in\n"
        ),
        "team/ci.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/ci.in"}


def test_dependency_inputs_matches_pip_comment_and_continuation_handling() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": (b"# generated input \\\n-r team/de\\\nps.in\n"),
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


def test_dependency_inputs_finds_options_after_index_and_preserves_hash_path() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"--no-index -r team/deps#ci.in # generated comment\n",
        "team/deps#ci.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps#ci.in"}


def test_dependency_inputs_skips_other_pip_option_values() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"--find-links -r -r runtime.pip\n",
        "-r": b"pytest==8.4.1\n",
        "runtime.pip": b"pytest==9.0\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "runtime.pip"}


def test_dependency_inputs_prefers_exact_long_option_before_abbreviations() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    assert _dependency_inputs({"requirements.txt": b"--pre\n"}) == {"requirements.txt"}


def test_dependency_inputs_does_not_shell_parse_direct_reference_url() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"sample @ https://example.invalid/releases/it's-a-wheel.whl\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt"}


def test_dependency_inputs_allows_environment_placeholder_in_direct_reference() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"sample @ https://${PACKAGE_HOST}/sample.whl\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt"}


def test_dependency_inputs_accepts_pip_release_and_hash_directives() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": (
            b"--no-require-hashes\n--all-releases :all:\n--only-final=:none:\n"
        ),
    }

    assert _dependency_inputs(files) == {"requirements.txt"}


@pytest.mark.parametrize("option", ["--all-releases", "--only-final"])
def test_dependency_inputs_requires_values_for_pip_release_directives(
    option: str,
) -> None:
    from specoracle.verify.project_runs import ProjectRunError, _dependency_inputs

    with pytest.raises(ProjectRunError, match="dependency include cannot be verified"):
        _dependency_inputs({"requirements.txt": f"{option}\n".encode()})


@pytest.mark.parametrize(
    ("manifest", "included"),
    [
        (b"-r runtime.pip -r unused.pip\n", "runtime.pip"),
        (b"-c constraints.pip -c unused.pip\n", "constraints.pip"),
        (
            b"-c unused.pip -r runtime.pip -r another-unused.pip\n",
            "runtime.pip",
        ),
    ],
)
def test_dependency_inputs_follows_only_pip_effective_include(
    manifest: bytes, included: str
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": manifest,
        included: b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", included}


@pytest.mark.parametrize(
    "manifest",
    [
        b"pytest==8.4.1 -r unused.pip\n",
        b"-e . -r unused.pip\n",
        b"--no-index -e . -r unused.pip\n",
    ],
)
def test_dependency_inputs_ignores_includes_after_requirement_line(
    manifest: bytes,
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {"requirements.txt": manifest}

    assert _dependency_inputs(files) == {"requirements.txt"}


def test_dependency_inputs_matches_pip_comment_after_continued_include() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"-r team/deps.in\\\n# generated input\n",
        "team/deps.in": b"pytest==8.4.1\n",
        "team/deps.in#generated": b"pytest==9.0\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


def test_dependency_inputs_finds_pip_long_option_abbreviation() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"--no-index --requirem team/deps.in\n",
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


@pytest.mark.parametrize("option", ["--requirem", "--cons"])
def test_dependency_inputs_finds_abbreviated_include_after_options(option: str) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    include = f"{option} team/deps.in"
    files = {
        "requirements.txt": f"--no-index --find-links wheelhouse {include}\n".encode(),
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


@pytest.mark.parametrize("option", ["--cons", "--const", "--constr"])
def test_dependency_inputs_finds_pip_constraint_abbreviations(option: str) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": f"{option} team/deps.in\n".encode(),
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


@pytest.mark.parametrize(
    ("option", "referenced"),
    [("-r=team/deps.in", "=team/deps.in"), ("-c=team/deps.in", "=team/deps.in")],
)
def test_dependency_inputs_preserves_equals_in_short_option_path(
    option: str, referenced: str
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": f"{option}\n".encode(),
        referenced: b"pytest==8.4.1\n",
        "team/deps.in": b"pytest==9.0\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", referenced}


@pytest.mark.parametrize(
    "reference",
    ["team/deps-${PYTHONUNBUFFERED}.in", "team/deps-%PYTHONUNBUFFERED%.in"],
)
def test_dependency_inputs_rejects_environment_expansion(
    reference: str,
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": f"-r {reference}\n".encode(),
        "team/deps-${PYTHONUNBUFFERED}.in": b"pytest==8.4.1\n",
        "team/deps-%PYTHONUNBUFFERED%.in": b"pytest==8.4.1\n",
        "team/deps-1.in": b"pytest==9.0\n",
    }

    with pytest.raises(ProjectRunError, match="dependency include cannot be verified"):
        _dependency_inputs(files)


def test_dependency_inputs_rejects_expansion_before_include_detection() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"${INCLUDE_OPTION} team/deps.in\n",
        "team/deps.in": b"pytest==8.4.1\n",
    }

    with pytest.raises(ProjectRunError, match="dependency include cannot be verified"):
        _dependency_inputs(files)


def test_dependency_inputs_honors_pip_encoding_declaration() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"# coding: latin-1\n-r team/caf\xe9.in\n",
        "team/caf\xe9.in": b"pytest==8.4.1\n",
        "team/caf\xc3\xa9.in": b"pytest==9.0\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/caf\xe9.in"}


def test_dependency_inputs_honors_utf16_bom() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": "-r team/deps.in\n".encode("utf-16"),
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


def test_dependency_inputs_recognizes_requirements_lock() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.lock": b"-r deps/runtime.pip\n",
        "deps/runtime.pip": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {
        "requirements.lock",
        "deps/runtime.pip",
    }


def test_dependency_inputs_traverses_nested_includes_from_selected_extensionless_lock() -> (
    None
):
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "deps/ci": b"-r runtime.pip\n",
        "deps/runtime.pip": b"-c constraints/base\n",
        "deps/constraints/base": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files, ("deps/ci",)) == {
        "deps/ci",
        "deps/runtime.pip",
        "deps/constraints/base",
    }


def test_dependency_inputs_traverses_nested_includes_through_ci_lock() -> None:
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {
        "deps/requirements.ci": b"-r runtime.pip\n",
        "deps/runtime.pip": b"-c constraints/base\n",
        "deps/constraints/base": b"pytest==8.4.1\n",
    }

    assert _selected_lock_format(files["deps/requirements.ci"]) == "pip"
    assert _dependency_inputs(files, ("deps/requirements.ci",)) == {
        "deps/requirements.ci",
        "deps/runtime.pip",
        "deps/constraints/base",
    }


def test_dependency_inputs_traverses_nested_includes_through_selected_req_file() -> (
    None
):
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {
        "deps/ci.req": b"-r runtime.pip\n",
        "deps/runtime.pip": b"-c constraints/base.req\n",
        "deps/constraints/base.req": b"pytest==8.4.1\n",
    }

    assert _selected_lock_format(files["deps/ci.req"]) == "pip"
    assert _dependency_inputs(files, ("deps/ci.req",)) == {
        "deps/ci.req",
        "deps/runtime.pip",
        "deps/constraints/base.req",
    }


def test_selected_ci_requirements_traverses_suffixless_nested_pip_includes() -> None:
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {
        "deps/ci.requirements": b"-r runtime\n",
        "deps/runtime": b"-c constraints/base\n",
        "deps/constraints/base": b"pytest==8.4.1\n",
    }

    assert _selected_lock_format(files["deps/ci.requirements"]) == "pip"
    assert _dependency_inputs(files, ("deps/ci.requirements",)) == set(files)


def test_selected_custom_pip_lock_with_no_index_traverses_includes() -> None:
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {
        "deps/ci.req": b"--no-index\n-r runtime.pip\n",
        "deps/runtime.pip": b"pytest==8.4.1\n",
    }

    assert _selected_lock_format(files["deps/ci.req"]) == "pip"
    assert _dependency_inputs(files, ("deps/ci.req",)) == set(files)


@pytest.mark.parametrize(
    ("lock", "included"),
    [
        (b"-r runtime.pip\n", "deps/runtime.pip"),
        (b"--requirem runtime.pip\n", "deps/runtime.pip"),
    ],
)
def test_selected_pip_lock_classification_reuses_include_syntax(
    lock: bytes, included: str
) -> None:
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {"deps/ci.req": lock, included: b"pytest==8.4.1\n"}
    assert _selected_lock_format(lock) == "pip"
    assert _dependency_inputs(files, ("deps/ci.req",)) == set(files)


@pytest.mark.parametrize(
    "lock",
    [
        b"--edit=git+https://${PACKAGE_HOST}/org/repo.git#egg=sample\n",
        b"https://example.invalid/packages/sample.whl\n",
    ],
)
def test_selected_pip_lock_classifies_editable_and_bare_url_lines(lock: bytes) -> None:
    from specoracle.verify.project_runs import (
        _dependency_inputs,
        _selected_lock_format,
    )

    files = {"deps/ci.req": lock}
    assert _selected_lock_format(lock) == "pip"
    assert _dependency_inputs(files, ("deps/ci.req",)) == set(files)


def test_selected_lock_format_is_incomplete_when_contents_are_ambiguous() -> None:
    from specoracle.verify.project_runs import _selected_lock_format

    assert _selected_lock_format(b"custom lock metadata\n") is None
    assert _selected_lock_format(b"- name: zlib\n  version: 1.3.1\n") == "other"


@pytest.mark.parametrize(
    "editable",
    [
        b"-e git+https://${PACKAGE_HOST}/org/repo.git#egg=sample\n",
        b"--editable=git+https://${PACKAGE_HOST}/org/repo.git#egg=sample\n",
        b"--edit=git+https://${PACKAGE_HOST}/org/repo.git#egg=sample\n",
        b"-egit+https://${PACKAGE_HOST}/org/repo.git#egg=sample\n",
        b'"--edit=git+https://${PACKAGE_HOST}/org/repo.git#egg=sample"\n',
        b'"--editable=git+https://${PACKAGE_HOST}/org/repo.git#egg=sample"\n',
    ],
)
def test_dependency_inputs_allows_placeholder_in_editable_vcs_requirement(
    editable: bytes,
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {"requirements.txt": editable}

    assert _dependency_inputs(files) == {"requirements.txt"}


def test_dependency_inputs_allows_placeholder_in_index_url() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"--index-url https://${PACKAGE_HOST}/simple\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt"}


def test_dependency_inputs_gives_utf8_bom_precedence_over_encoding_declaration() -> (
    None
):
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": (
            b"\xef\xbb\xbf# generated\n# coding: latin-1\n-r team/caf\xc3\xa9.in\n"
        ),
        "team/caf\xe9.in": b"pytest==8.4.1\n",
        "team/caf\xc3\xa9.in": b"pytest==9.0\n",
    }

    utf8_path = b"team/caf\xc3\xa9.in".decode("utf-8")
    latin1_path = b"team/caf\xc3\xa9.in".decode("latin-1")
    assert utf8_path != latin1_path
    assert _dependency_inputs(files) == {"requirements.txt", utf8_path}


@pytest.mark.parametrize(
    "option", ["-r", "--requirement", "-c", "--constraint", "--requirem", "--const"]
)
def test_dependency_inputs_accepts_include_filename_starting_with_dash(
    option: str,
) -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": f"{option} -deps.in\n".encode(),
        "-deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "-deps.in"}


def test_dependency_inputs_strips_all_continuation_backslashes_like_pip() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "requirements.txt": b"-" + b"\\" * 3 + b"\nr team/deps.in\n",
        "team/deps.in": b"pytest==8.4.1\n",
    }

    assert _dependency_inputs(files) == {"requirements.txt", "team/deps.in"}


def test_project_run_blocks_drift_in_pip_continued_include(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    trusted = _repo(
        repo,
        {
            "requirements.txt": "\\\\-r team/deps.in\\\n",
            "team/deps.in": "pytest==8.4.1\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): assert True\n",
        },
    )
    (repo / "team/deps.in").write_text("pytest==8.4.2\n", encoding="utf-8")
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
            "change-included-dependency",
        ],
        check=True,
    )
    head = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"pytest==8.4.1\n")
    digest = _lock_bytes_digest(external)
    image_calls: list[str] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest",
        lambda *_: image_calls.append("image"),
    )

    result = run_project_tests(
        repo,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        external_lockfile=external,
        image_lock_digest=digest,
    )

    assert result.status == "INCOMPLETE"
    assert result.reason == "dependency manifest changed: team/deps.in"
    assert image_calls == []


def test_project_run_blocks_drift_in_selected_custom_pip_lock_include(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    lock_contents = "-r runtime.pip\n"
    trusted = _repo(
        repo,
        {
            "deps/conda-ci.txt": lock_contents,
            "deps/runtime.pip": "pytest==8.4.1\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_core.py": "def test_ok(): assert True\n",
        },
    )
    (repo / "deps/runtime.pip").write_text("pytest==8.4.2\n", encoding="utf-8")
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
            "change nested dependency input",
        ],
        check=True,
    )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    result = run_project_tests(
        repo,
        head,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=trusted,
        lockfile="deps/conda-ci.txt",
        image_lock_digest=_lock_digest(lock_contents),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert result.reason == "dependency manifest changed: deps/runtime.pip"


def test_dependency_inputs_does_not_parse_non_pip_manifest_text() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    files = {
        "pyproject.toml": b'[project]\ndescription = "multi\nline"\n',
    }

    assert _dependency_inputs(files) == {"pyproject.toml"}


def test_dependency_drift_ignores_tooling_and_nested_docs_manifests() -> None:
    from specoracle.verify.project_runs import _dependency_drift

    trusted = {
        "pyproject.toml": b"[project]\ndependencies=['requests>=2']\n[tool.ruff]\nline-length=88\n",
        "docs/requirements.txt": b"this is intentionally not a pip line\n",
    }
    head = {
        "pyproject.toml": b"[project]\ndependencies=['requests>=2']\n[tool.ruff]\nline-length=100\n",
        "docs/requirements.txt": b"still intentionally invalid\n",
    }

    assert _dependency_drift(trusted, head) == ()


def test_dependency_drift_detects_new_semantic_dependency_fields() -> None:
    from specoracle.verify.project_runs import _dependency_drift

    trusted = {"pyproject.toml": b"[project]\ndependencies=['requests>=2']\n"}
    head = {
        "pyproject.toml": b"[project]\ndependencies=['requests>=2', 'httpx>=0.27']\n"
    }

    assert _dependency_drift(trusted, head) == ("pyproject.toml",)


def test_dependency_drift_detects_setup_cfg_dependency_fields() -> None:
    from specoracle.verify.project_runs import _dependency_drift

    trusted = {"setup.cfg": b"[options]\ninstall_requires =\n    requests>=2\n"}
    head = {
        "setup.cfg": b"[options]\ninstall_requires =\n    requests>=2\n    httpx>=0.27\n"
    }

    assert _dependency_drift(trusted, head) == ("setup.cfg",)


def test_dependency_drift_checks_pylock_and_byte_exact_selected_closure() -> None:
    from specoracle.verify.project_runs import _dependency_drift

    assert _dependency_drift({"pylock.toml": b"one"}, {"pylock.toml": b"two"}) == (
        "pylock.toml",
    )
    trusted = {
        "requirements.txt": b"-r nested/setup.cfg\n",
        "nested/setup.cfg": b"# old comment\n",
    }
    head = {
        "requirements.txt": b"-r nested/setup.cfg\n",
        "nested/setup.cfg": b"# new comment\n",
    }
    assert _dependency_drift(trusted, head, selected_lock=("requirements.txt",)) == (
        "nested/setup.cfg",
    )
    included_docs_base = {
        "requirements.txt": b"-r docs/requirements.txt\n",
        "docs/requirements.txt": b"pytest==8.4.1\n",
    }
    included_docs_head = {
        "requirements.txt": b"-r docs/requirements.txt\n",
        "docs/requirements.txt": b"pytest==8.4.2\n",
    }
    assert _dependency_drift(
        included_docs_base,
        included_docs_head,
        selected_lock=("requirements.txt",),
    ) == ("docs/requirements.txt",)


def test_dependency_inputs_rejects_missing_include() -> None:
    from specoracle.verify.project_runs import _dependency_inputs

    with pytest.raises(ProjectRunError, match="missing from snapshot"):
        _dependency_inputs({"requirements.txt": b"-r team/ci.in\n"})


@pytest.mark.parametrize(
    ("limit_name", "limit", "content", "message"),
    [
        ("MAX_DEPENDENCY_PARSE_BYTES", 8, b"pytest==8.4.1\n", "byte limit"),
        ("MAX_DEPENDENCY_LINES", 1, b"pytest==8.4.1\n-r next.in\n", "line limit"),
    ],
)
def test_dependency_parser_has_host_byte_and_line_budgets(
    monkeypatch: pytest.MonkeyPatch,
    limit_name: str,
    limit: int,
    content: bytes,
    message: str,
) -> None:
    from specoracle.verify import project_runs

    monkeypatch.setattr(project_runs, limit_name, limit)
    with pytest.raises(ProjectRunError, match=message):
        project_runs._pip_logical_lines(content)


def test_root_lock_with_transitive_include_fails_without_closure_attestation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_text = "-r runtime.lock\n"
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": lock_text,
            "runtime.lock": "pytest==8.4.1\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_pkg.py": "def test_pkg(): pass\n",
        },
    )
    image_calls: list[str] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest",
        lambda *_: image_calls.append("image"),
    )

    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest(lock_text),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "transitive dependency closure is not attested" in (result.reason or "")
    assert image_calls == []


def test_selected_lock_closure_ignores_unrelated_repository_manifests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_text = "pytest==8.4.1\n"
    revision = _repo(
        tmp_path / "repo",
        {
            "requirements.lock": lock_text,
            "requirements-dev.txt": "-r dev.in\n",
            "dev.in": "pytest==8.4.2\n",
            "pkg/__init__.py": "value = 1\n",
            "tests/test_pkg.py": "def test_pkg(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "a" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._image_lock_digest",
        lambda *_: _lock_digest(lock_text),
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda *_args, **_kwargs: SimpleNamespace(
            exit_code=0,
            timed_out=False,
            stdout=_runtime_evidence(),
            stderr="",
            duration_seconds=0.1,
            container_name="test",
            cleanup_error=None,
            stdout_truncated=False,
            stderr_truncated=False,
        ),
    )

    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest(lock_text),
        expected_imports=("pkg",),
    )

    assert result.status == "INCOMPLETE"
    assert "transitive dependency closure is not attested" not in (result.reason or "")
    assert "process-reported" in (result.reason or "")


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

    assert result.status == "INCOMPLETE", result.reason
    assert result.lockfile_digest == digest
    assert result.import_origins == (("pkg", "pkg/__init__.py"),)
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is False
    assert len(calls) == 1


def test_external_lock_rejects_abbreviated_include_after_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    revision = _evidence_repo(repo)
    external = tmp_path / "reviewer.lock"
    external.write_bytes(b"--no-index --requirem deps.in\n")
    calls: list[str] = []
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: calls.append("image")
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
    assert "local includes outside its attested bytes" in (result.reason or "")
    assert calls == []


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

    assert result.status == "INCOMPLETE", result.reason
    assert result.python_version == "3.12.3"
    assert result.python_version_verified is False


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

    listing = (
        b"100644 blob " + b"a" * 40 + b" 4\ta.py\0"
        b"100644 blob " + b"b" * 40 + b" 4\tb.py\0"
    )
    cat_file_calls: list[tuple[str, ...]] = []

    revision = "a" * 40

    def fake_read(_repo, *args, **_kwargs):
        if args[0] == "rev-parse":
            return revision.encode()
        if args[0] == "ls-tree":
            return listing
        cat_file_calls.append(args)
        return b"pass"

    monkeypatch.setattr(project_runs, "_git_read_bounded", fake_read)

    with pytest.raises(ProjectRunError, match="file limit"):
        project_runs._tree(tmp_path, revision, max_files=1)
    assert cat_file_calls == []


def test_tree_rejects_declared_byte_limit_before_reading_blobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    listing = (
        b"100644 blob " + b"a" * 40 + b" 6\ta.py\0"
        b"100644 blob " + b"b" * 40 + b" 6\tb.py\0"
    )
    cat_file_calls: list[tuple[str, ...]] = []
    revision = "a" * 40

    def fake_read(_repo, *args, **_kwargs):
        if args[0] == "rev-parse":
            return revision.encode()
        if args[0] == "ls-tree":
            return listing
        cat_file_calls.append(args)
        return b"123456"

    monkeypatch.setattr(project_runs, "_git_read_bounded", fake_read)

    with pytest.raises(ProjectRunError, match="byte limit"):
        project_runs._tree(tmp_path, revision, max_total_bytes=10)
    assert cat_file_calls == []


def test_tree_aborts_ls_tree_when_listing_exceeds_byte_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.extract.snapshot import SnapshotError
    from specoracle.verify import project_runs

    revision = "a" * 40
    listing = (
        b"100644 blob " + b"b" * 40 + b" 1\ta.py\0"
        b"100644 blob " + b"c" * 40 + b" 1\tb.py\0"
    )

    def fake_read(_repo, *args, **kwargs):
        if args[0] == "rev-parse":
            return revision.encode()
        if len(listing) > kwargs["max_bytes"]:
            raise SnapshotError(kwargs["limit_message"])
        return listing

    monkeypatch.setattr(project_runs, "_git_read_bounded", fake_read)

    with pytest.raises(ProjectRunError, match="listing exceeds byte limit"):
        project_runs._tree(tmp_path, revision, max_listing_bytes=40)


def test_tree_rejects_cat_file_blob_size_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify import project_runs

    repo = tmp_path / "repo"
    revision = _repo(repo, {"a.py": "0123456789abcdef"})
    oid = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", f"{revision}:a.py"], text=True
    ).strip()
    listing = f"100644 blob {oid} 4\ta.py\0".encode()

    def fake_read(_repo, *args, **_kwargs):
        return revision.encode() if args[0] == "rev-parse" else listing

    monkeypatch.setattr(project_runs, "_git_read_bounded", fake_read)
    with pytest.raises(ProjectRunError, match="batch header mismatch"):
        project_runs._tree(repo, revision, max_total_bytes=10)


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
    ("manifest", "content"),
    [
        ("setup.cfg", "[options]\ninstall_requires = changed-package>=2\n"),
        ("requirements-dev.txt", "changed-package>=2\n"),
        ("requirements/test.txt", "changed-package>=2\n"),
        ("constraints-ci.txt", "changed-package>=2\n"),
        ("requirementsdev.txt", "changed-package>=2\n"),
        ("MANIFEST.in", "include changed-package\n"),
        ("poetry.lock", "changed-package = '2'\n"),
    ],
)
def test_project_run_blocks_additional_dependency_manifest_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: str, content: str
) -> None:
    repo = tmp_path / "repo"
    trusted = _evidence_repo(repo)
    target = repo / manifest
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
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


def test_source_roots_infer_src_layout_and_accept_explicit_override(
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
    captured_roots: list[tuple[str, ...]] = []
    captured_commands: list[tuple[str, ...]] = []
    captured_limits: list[SandboxLimits] = []
    captured_plugin: list[str] = []

    def run(_command, **kwargs):
        captured_roots.append(tuple(kwargs.get("source_roots", ())))
        captured_commands.append(tuple(_command))
        captured_limits.append(kwargs["limits"])
        captured_plugin.append(
            kwargs["files"]["__specoracle__/project_run_evidence.py"].read_text()
        )
        return _sandbox_result(stdout=_runtime_evidence("src/pkg/__init__.py"))

    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", run)

    inferred = run_project_tests(
        repo,
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        external_lockfile=external,
        image_lock_digest=digest,
        expected_imports=("pkg",),
    )
    assert inferred.status == "INCOMPLETE", inferred.reason
    assert inferred.import_origins == (("pkg", "src/pkg/__init__.py"),)
    assert captured_roots[-1] == ("src",)
    assert captured_commands[-1][:4] == ("python", "-P", "-m", "pytest")
    assert "--import-mode=append" in captured_commands[-1]
    assert captured_limits[-1].output_bytes == 8 * 1024 * 1024
    assert captured_limits[-1].tmpfs_size == "64m"
    assert "_roots_path" in captured_plugin[-1]
    assert "_roots=('src',)" not in captured_plugin[-1]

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
    assert accepted.status == "INCOMPLETE", accepted.reason
    assert accepted.import_origins == (("pkg", "src/pkg/__init__.py"),)
    assert captured_roots[-1] == ("src",)
    assert "--import-mode=append" in captured_commands[-1]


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
            "INCOMPLETE",
            "pytest runtime marker is process-reported by project-controlled code; independent provenance is unavailable",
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


def test_approved_drift_still_checks_image_label(tmp_path, monkeypatch):
    from specoracle.verify import project_runs

    repo = tmp_path / "repo"
    head = _repo(repo, {"requirements.txt": "pytest==8.4.1\n", "pkg.py": "x = 1"})
    lock = tmp_path / "reviewer.lock"
    lock.write_bytes(b"pytest==8.4.1\n")
    monkeypatch.setattr(project_runs, "_run_digest", lambda *_: "sha256:" + "a" * 64)
    monkeypatch.setattr(project_runs, "_image_lock_digest", lambda *_: None)
    for approval, reason in [
        (head[:8], "dependency manifest changed"),
        (head, "Docker image label"),
    ]:
        run = run_project_tests(
            repo,
            head,
            trusted_revision="HEAD~1",
            command=("python", "-m", "pytest"),
            approved_head=approval,
            external_lockfile=lock,
            image_lock_digest=_lock_bytes_digest(lock),
            expected_imports=("pkg",),
        )
        assert run.status == "INCOMPLETE"
        assert reason in run.reason
