from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from specoracle.extract import snapshot
from specoracle.extract.snapshot import SnapshotError, git_env, read_snapshot
from specoracle.verify import compare, project_runs


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
    ).strip()


def _commit(repo: Path, message: str = "snapshot") -> str:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=T",
            "-c",
            "user.email=t@invalid",
            "commit",
            "-qm",
            message,
        ],
        check=True,
    )
    return _git(repo, "rev-parse", "HEAD")


def _commit_index(repo: Path, message: str) -> str:
    """Commit the current index without restaging filesystem paths."""
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=T",
            "-c",
            "user.email=t@invalid",
            "commit",
            "-qm",
            message,
        ],
        check=True,
    )
    return _git(repo, "rev-parse", "HEAD")


def _repo(path: Path, files: dict[str, bytes]) -> tuple[Path, str]:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return path, _commit(path)


def test_reads_empty_and_nested_blobs(tmp_path: Path) -> None:
    repo, revision = _repo(tmp_path / "repo", {"nested/file": b"", "run": b"script"})
    snapshot = read_snapshot(repo, revision)
    assert snapshot.files == {"nested/file": b"", "run": b"script"}
    assert snapshot.unsupported == ()


def test_rejects_missing_revision(tmp_path: Path) -> None:
    repo, _ = _repo(tmp_path / "repo", {"file": b"x"})
    with pytest.raises(SnapshotError):
        read_snapshot(repo, "0" * 40)


def test_git_reader_kills_process_when_stdout_read_would_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = _repo(tmp_path / "repo", {"file": b"x"})
    real_popen = subprocess.Popen

    def hanging_popen(*_args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        return real_popen(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            **kwargs,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(snapshot.subprocess, "Popen", hanging_popen)
    monkeypatch.setattr(snapshot, "_GIT_TIMEOUT_SECONDS", 0.05)
    started = time.monotonic()
    with pytest.raises(SnapshotError, match="deadline"):
        snapshot._default_git_read_bounded(repo, "ls-tree", max_bytes=100)
    assert time.monotonic() - started < 2


def test_git_reader_stops_output_at_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = _repo(tmp_path / "repo", {"file": b"x"})
    real_popen = subprocess.Popen

    def noisy_popen(*_args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        return real_popen(
            [
                sys.executable,
                "-c",
                "import sys,time; sys.stdout.buffer.write(b'x'*65536); "
                "sys.stdout.flush(); time.sleep(5)",
            ],
            **kwargs,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(snapshot.subprocess, "Popen", noisy_popen)
    monkeypatch.setattr(snapshot, "_GIT_TIMEOUT_SECONDS", 1)
    started = time.monotonic()
    with pytest.raises(SnapshotError, match="byte limit"):
        snapshot._default_git_read_bounded(repo, "ls-tree", max_bytes=10)
    assert time.monotonic() - started < 2


def test_reports_symlink_as_unsupported_without_traceback(tmp_path: Path) -> None:
    repo, _ = _repo(tmp_path / "repo", {"target.py": b"x = 1\n"})
    blob = _git(repo, "hash-object", "-w", "--stdin")
    # Build a tree containing a 120000 symlink entry directly in Git index.
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "update-index",
            "--add",
            "--cacheinfo",
            f"120000,{blob},link.py",
        ],
        check=True,
    )
    revision = _commit_index(repo, "add symlink")
    # Note: hash-object with empty stdin gives empty blob; ensure it's valid.
    snapshot = read_snapshot(repo, revision)
    assert snapshot.unsupported == (("link.py", "120000", "symlink"),)
    assert snapshot.files == {}

    with pytest.raises(project_runs.ProjectRunError, match="symlink"):
        project_runs._tree(repo, revision)
    with pytest.raises(compare.CompareError, match="symlink"):
        compare._tree_entries(repo, revision)


def test_reports_submodule_as_unsupported(tmp_path: Path) -> None:
    sub_repo, sub_rev = _repo(tmp_path / "sub", {"mod.py": b"x = 1\n"})
    repo, _ = _repo(tmp_path / "repo", {"app.py": b"y = 2\n"})
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "update-index",
            "--add",
            "--cacheinfo",
            f"160000,{sub_rev},vendor/sub",
        ],
        check=True,
    )
    revision = _commit_index(repo, "add submodule")

    snapshot = read_snapshot(repo, revision)
    assert snapshot.unsupported == (("vendor/sub", "160000", "submodule"),)
    assert snapshot.files == {}
    assert sub_repo.exists()


def test_rejects_shallow_clone_missing_base(tmp_path: Path) -> None:
    origin, base_rev = _repo(tmp_path / "origin", {"a.py": b"x = 1\n"})
    (origin / "a.py").write_bytes(b"x = 2\n")
    _commit(origin, "second")

    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "--depth=1", f"file://{origin.as_posix()}", str(shallow)],
        check=True,
    )
    with pytest.raises(SnapshotError):
        read_snapshot(shallow, base_rev)


def test_rejects_non_utf8_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, revision = _repo(tmp_path / "repo", {"a.py": b"x = 1\n"})
    bad_listing = b"100644 blob " + b"a" * 40 + b" 1\tbad\xff.py\0"

    def fake_reader(_repo: Path, *args: str, **_kwargs: object) -> bytes:
        if args[0] == "rev-parse":
            return revision.encode("ascii")
        return bad_listing

    with pytest.raises(SnapshotError):
        read_snapshot(repo, revision, git_reader=fake_reader)


def test_rejects_case_collision_and_file_directory_conflict(
    tmp_path: Path,
) -> None:
    repo, _ = _repo(tmp_path / "repo1", {"a.py": b"1"})
    blob = _git(repo, "rev-parse", "HEAD:a.py")
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "update-index",
            "--add",
            "--cacheinfo",
            f"100644,{blob},A.py",
        ],
        check=True,
    )
    case_rev = _commit_index(repo, "case collision")
    with pytest.raises(SnapshotError, match="alias"):
        read_snapshot(repo, case_rev)

    repo2, revision = _repo(tmp_path / "repo2", {"pkg": b"file"})
    blob2 = _git(repo2, "rev-parse", f"{revision}:pkg")
    listing = (
        f"100644 blob {blob2} 4\tpkg\0".encode()
        + f"100644 blob {blob2} 4\tpkg/mod.py\0".encode()
    )

    def conflicting_reader(_repo: Path, *args: str, **_kwargs: object) -> bytes:
        return revision.encode("ascii") if args[0] == "rev-parse" else listing

    with pytest.raises(SnapshotError, match="conflicts with a directory"):
        read_snapshot(repo2, revision, git_reader=conflicting_reader)


def test_enforces_exact_file_and_byte_limits(tmp_path: Path) -> None:
    repo, rev = _repo(
        tmp_path / "repo",
        {"a.py": b"1234", "b.py": b"5678"},
    )
    assert read_snapshot(repo, rev, max_files=2, max_total_bytes=8).files == {
        "a.py": b"1234",
        "b.py": b"5678",
    }
    with pytest.raises(SnapshotError, match="file limit"):
        read_snapshot(repo, rev, max_files=1, max_total_bytes=8)
    with pytest.raises(SnapshotError, match="byte limit"):
        read_snapshot(repo, rev, max_files=2, max_total_bytes=7)


def test_ignores_hostile_git_environment_and_global_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hostile_cfg = tmp_path / "hostile.gitconfig"
    hostile_cfg.write_text(
        "[core]\n\tquotePath = true\n[alias]\n\tls-tree = !false\n", encoding="utf-8"
    )
    repo, rev = _repo(tmp_path / "repo", {"ok.py": b"x = 1\n"})
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(hostile_cfg))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "wrong-git-dir"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "wrong-tree"))

    env = git_env()
    assert env["GIT_CONFIG_GLOBAL"] == os.devnull
    assert "GIT_DIR" not in env
    assert "GIT_WORK_TREE" not in env

    assert read_snapshot(repo, rev).files == {"ok.py": b"x = 1\n"}


def test_both_callers_enforce_the_same_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, rev = _repo(tmp_path / "repo", {"a.py": b"1234", "b.py": b"5678"})
    with pytest.raises(project_runs.ProjectRunError, match="file limit"):
        project_runs._tree(repo, rev, max_files=1)
    with pytest.raises(compare.CompareError, match="file limit"):
        compare._tree_entries(repo, rev, max_files=1)
