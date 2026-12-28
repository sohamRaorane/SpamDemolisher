"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .sandbox import DEFAULT_IMAGE, SandboxLimits, SandboxResult, run_sandbox


class ProjectRunError(ValueError):
    """A committed project snapshot cannot be prepared safely."""


@dataclass(frozen=True)
class ProjectRun:
    """Reproducibility metadata and the project's sandbox result."""

    revision: str
    image: str
    image_digest: str | None
    python_version: str
    command: tuple[str, ...]
    lockfile: str
    limits: SandboxLimits
    status: str
    reason: str | None
    result: SandboxResult | None


def _git(repo: Path, *args: str) -> bytes:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectRunError(f"git command failed: {args[0]}") from exc
    if completed.returncode:
        raise ProjectRunError(
            f"git {args[0]} failed: {completed.stderr.decode(errors='replace').strip()}"
        )
    return completed.stdout


def _revision(repo: Path, revision: str) -> str:
    if not revision or revision.startswith("-"):
        raise ProjectRunError("revision must identify a committed Git tree")
    return (
        _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    )


def _tree(repo: Path, revision: str) -> dict[str, bytes]:
    entries = _git(repo, "ls-tree", "-rz", "--full-tree", revision).split(b"\0")
    files: dict[str, bytes] = {}
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, blob = metadata.decode("ascii").split()
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if kind == "commit":
            raise ProjectRunError("submodules are unsupported in project snapshots")
        if kind != "blob":
            continue
        if mode == "120000":
            raise ProjectRunError(f"symlink is unsupported in project snapshot: {path}")
        if mode not in {"100644", "100755"}:
            raise ProjectRunError(f"unsupported Git file mode for {path}")
        files[path] = _git(repo, "cat-file", "blob", blob)
    return files


def _run_digest(image: str, docker_executable: str) -> str | None:
    from .sandbox import _resolve_image_id

    return _resolve_image_id(image, docker_executable)


def run_project_tests(
    repo: Path,
    revision: str,
    *,
    command: Sequence[str],
    trusted_revision: str,
    lockfile: str,
    image: str = DEFAULT_IMAGE,
    python_version: str = "3.12",
    limits: SandboxLimits = SandboxLimits(
        timeout_seconds=600, cpus=2, memory="2g", pids=256
    ),
    docker_executable: str = "docker",
) -> ProjectRun:
    """Run the whole project test command from a pinned committed snapshot.

    The image and dependency lock come from ``trusted_revision``. A PR that
    changes either lock content or the named lock file returns INCOMPLETE.
    Installation is intentionally absent: the reviewer-prepared image must
    already contain the project's locked test dependencies.
    """
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise ProjectRunError("project test command must be non-empty strings")
    repo_path = Path(repo).resolve(strict=True)
    commit = _revision(repo_path, revision)
    trusted = _revision(repo_path, trusted_revision)
    files = _tree(repo_path, commit)
    trusted_files = _tree(repo_path, trusted)
    if lockfile not in trusted_files or lockfile not in files:
        return ProjectRun(
            commit,
            image,
            _run_digest(image, docker_executable),
            python_version,
            tuple(command),
            lockfile,
            limits,
            "INCOMPLETE",
            "trusted dependency lock is missing",
            None,
        )
    if files[lockfile] != trusted_files[lockfile]:
        return ProjectRun(
            commit,
            image,
            _run_digest(image, docker_executable),
            python_version,
            tuple(command),
            lockfile,
            limits,
            "INCOMPLETE",
            "dependency lock changed; reviewer approval required",
            None,
        )
    digest = _run_digest(image, docker_executable)
    if digest is None:
        return ProjectRun(
            commit,
            image,
            None,
            python_version,
            tuple(command),
            lockfile,
            limits,
            "INCOMPLETE",
            "image is unavailable or has no resolvable digest",
            None,
        )
    with tempfile.TemporaryDirectory(prefix="specoracle-project-") as temporary:
        root = Path(temporary)
        sources: dict[str, Path] = {}
        for path, content in files.items():
            target = root.joinpath(*path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            sources[path] = target
        result = run_sandbox(
            command,
            files=sources,
            source_root=root,
            image=digest,
            limits=limits,
            docker_executable=docker_executable,
        )
    if result.timed_out:
        status, reason = "INCOMPLETE", "project test command timed out"
    elif result.stdout_truncated or result.stderr_truncated:
        status, reason = "INCOMPLETE", "project test output was truncated"
    elif result.cleanup_error:
        status, reason = "INCOMPLETE", "sandbox cleanup failed"
    elif result.exit_code == 0:
        status, reason = "PASS", None
    else:
        status, reason = "FAIL", "project test command failed"
    return ProjectRun(
        commit,
        image,
        digest,
        python_version,
        tuple(command),
        lockfile,
        limits,
        status,
        reason,
        result,
    )
