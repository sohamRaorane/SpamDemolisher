from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specoracle.extract.snapshot import SnapshotError, read_snapshot


def _repo(path: Path, files: dict[str, bytes]) -> tuple[Path, str]:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.name=T", "-c", "user.email=t@invalid", "commit", "-qm", "snapshot"], check=True)
    revision = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
    return path, revision


def test_reads_empty_and_nested_blobs(tmp_path: Path) -> None:
    repo, revision = _repo(tmp_path / "repo", {"nested/file": b"", "run": b"script"})
    snapshot = read_snapshot(repo, revision)
    assert snapshot.files == {"nested/file": b"", "run": b"script"}


def test_rejects_missing_revision(tmp_path: Path) -> None:
    repo, _ = _repo(tmp_path / "repo", {"file": b"x"})
    with pytest.raises(SnapshotError):
        read_snapshot(repo, "0" * 40)
