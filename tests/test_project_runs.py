from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from specoracle.verify.project_runs import ProjectRunError, run_project_tests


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
        )
