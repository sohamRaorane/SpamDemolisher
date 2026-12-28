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
            "tests/conftest.py": "fixture = True\n",
            "tests/test_core.py": "def test_value(): assert True\n",
        },
    )
    observed: dict[str, object] = {}

    def fake_sandbox(command, *, files, source_root, image, limits, docker_executable):
        observed["command"] = tuple(command)
        observed["paths"] = set(files)
        observed["image"] = image
        observed["contents"] = {
            name: path.read_text(encoding="utf-8") for name, path in files.items()
        }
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
    monkeypatch.setattr("specoracle.verify.project_runs.run_sandbox", fake_sandbox)
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
    )
    assert result.status == "PASS"
    assert result.revision == revision
    assert observed["command"] == ("python", "-m", "pytest", "-q")
    assert observed["image"] == "sha256:" + "b" * 64
    assert observed["paths"] == {
        "requirements.lock",
        "pkg/__init__.py",
        "pkg/core.py",
        "tests/conftest.py",
        "tests/test_core.py",
    }
    assert observed["contents"]["pkg/__init__.py"] == "from .core import value\n"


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
        {"requirements.lock": "pytest==8.0\n", "tests/test_core.py": "def test_ok(): pass\n"},
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "c" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda *args, **kwargs: SimpleNamespace(
            exit_code=0,
            timed_out=False,
            stdout="",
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
        image_lock_digest=_lock_digest("pytest==8.0\n"),
    )
    assert result.trusted_revision == revision
    assert result.lockfile_digest == _lock_digest("pytest==8.0\n")
    assert result.python_version == "3.12"
    assert result.python_version_verified is False


def test_project_run_without_exit_status_is_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revision = _repo(
        tmp_path / "repo",
        {"requirements.lock": "pytest==8.0\n", "tests/test_core.py": "def test_ok(): pass\n"},
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "d" * 64
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs.run_sandbox",
        lambda *args, **kwargs: SimpleNamespace(
            exit_code=None,
            timed_out=False,
            stdout="",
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
        image_lock_digest=_lock_digest("pytest==8.0\n"),
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == "sandbox returned no test exit status"


def test_project_run_maps_sandbox_setup_error_to_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from specoracle.verify.sandbox import SandboxError

    revision = _repo(
        tmp_path / "repo",
        {"requirements.lock": "pytest==8.0\n", "tests/test_core.py": "def test_ok(): pass\n"},
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "e" * 64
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
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == "sandbox setup or execution failed: docker unavailable"
    assert result.image_digest == "sha256:" + "e" * 64


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"timed_out": True}, "project test command timed out"),
        ({"stdout_truncated": True}, "project test output was truncated"),
        ({"stderr_truncated": True}, "project test output was truncated"),
        ({"cleanup_error": "container cleanup failed"}, "sandbox cleanup failed"),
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
            "tests/test_core.py": "def test_ok(): pass\n",
        },
    )
    monkeypatch.setattr(
        "specoracle.verify.project_runs._run_digest", lambda *_: "sha256:" + "f" * 64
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
        lambda *args, **kwargs: SimpleNamespace(**result_data),
    )
    result = run_project_tests(
        tmp_path / "repo",
        revision,
        command=("python", "-m", "pytest", "-q"),
        trusted_revision=revision,
        lockfile="requirements.lock",
        image_lock_digest=_lock_digest("pytest==8.0\n"),
    )
    assert result.status == "INCOMPLETE"
    assert result.reason == reason
