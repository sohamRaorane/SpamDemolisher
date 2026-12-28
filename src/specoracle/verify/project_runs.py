"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Sequence

from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    _validate_staged_path,
    run_sandbox,
)


class ProjectRunError(ValueError):
    """A committed project snapshot cannot be prepared safely."""


@dataclass(frozen=True)
class ProjectRun:
    """Reproducibility metadata and the project's sandbox result."""

    revision: str
    trusted_revision: str
    image: str
    image_digest: str | None
    lockfile_digest: str | None
    python_version: str
    python_version_verified: bool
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


def _validate_snapshot_paths(paths: Sequence[str]) -> None:
    destinations: dict[tuple[str, ...], tuple[str, ...]] = {}
    directory_spellings: dict[tuple[str, ...], tuple[str, ...]] = {}
    for raw_path in paths:
        try:
            _validate_staged_path(raw_path)
        except SandboxError as exc:
            raise ProjectRunError(str(exc)) from exc
        parts = tuple(raw_path.split("/"))
        folded = tuple(part.casefold() for part in parts)
        if folded in destinations:
            raise ProjectRunError(f"snapshot paths alias on Windows: {raw_path}")
        destinations[folded] = parts
        for count in range(1, len(parts)):
            folded_directory = folded[:count]
            spelling = parts[:count]
            previous = directory_spellings.get(folded_directory)
            if previous is not None and previous != spelling:
                raise ProjectRunError(
                    f"snapshot directories have inconsistent case: {raw_path}"
                )
            directory_spellings[folded_directory] = spelling
    folded_paths = tuple(destinations)
    for path in folded_paths:
        if any(
            len(other) > len(path) and other[: len(path)] == path
            for other in folded_paths
        ):
            raise ProjectRunError("snapshot file conflicts with a directory on Windows")


def _is_ancestor(repo: Path, ancestor: str, revision: str) -> bool:
    completed = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, revision],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if completed.returncode == 0:
        return True
    if completed.returncode == 1:
        return False
    raise ProjectRunError(
        f"git merge-base failed: {completed.stderr.decode(errors='replace').strip()}"
    )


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
    image_lock_digest: str,
    image: str = DEFAULT_IMAGE,
    python_version: str = "3.12",
    limits: SandboxLimits = SandboxLimits(
        timeout_seconds=600, cpus=2, memory="2g", pids=256
    ),
    docker_executable: str = "docker",
) -> ProjectRun:
    """Run the whole project test command from a pinned committed snapshot.

    ``trusted_revision`` must be the independently approved base commit. The
    caller attests that the reviewer-prepared image was built with the lock
    file at that base; its digest is supplied as ``image_lock_digest`` and is
    checked against the committed lock bytes. A PR that changes the lock is
    INCOMPLETE. Installation is intentionally absent.
    """
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise ProjectRunError("project test command must be non-empty strings")
    repo_path = Path(repo).resolve(strict=True)
    commit = _revision(repo_path, revision)
    trusted = _revision(repo_path, trusted_revision)
    if not _is_ancestor(repo_path, trusted, commit):
        raise ProjectRunError("trusted revision must be an ancestor of the project revision")
    files = _tree(repo_path, commit)
    trusted_files = _tree(repo_path, trusted)
    _validate_snapshot_paths(tuple(files))
    lock_digest = (
        f"sha256:{sha256(trusted_files[lockfile]).hexdigest()}"
        if lockfile in trusted_files
        else None
    )

    def incomplete(reason: str, digest: str | None = None) -> ProjectRun:
        return ProjectRun(
            commit,
            trusted,
            image,
            digest,
            lock_digest,
            python_version,
            False,
            tuple(command),
            lockfile,
            limits,
            "INCOMPLETE",
            reason,
            None,
        )

    if lockfile not in trusted_files or lockfile not in files:
        return incomplete("trusted dependency lock is missing")
    if image_lock_digest != lock_digest:
        return incomplete("reviewer image does not attest to the trusted dependency lock")
    if files[lockfile] != trusted_files[lockfile]:
        return incomplete("dependency lock changed; reviewer approval required")
    try:
        digest = _run_digest(image, docker_executable)
    except SandboxError as exc:
        return incomplete(f"Docker image identity could not be resolved: {exc}")
    if digest is None:
        return incomplete("image is unavailable or has no resolvable digest")
    with tempfile.TemporaryDirectory(prefix="specoracle-project-") as temporary:
        root = Path(temporary)
        sources: dict[str, Path] = {}
        for path, content in files.items():
            target = root.joinpath(*_validate_staged_path(path).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            sources[path] = target
        try:
            result = run_sandbox(
                command,
                files=sources,
                source_root=root,
                image=digest,
                limits=limits,
                docker_executable=docker_executable,
            )
        except SandboxError as exc:
            return incomplete(f"sandbox setup or execution failed: {exc}", digest)
    if result.timed_out:
        status, reason = "INCOMPLETE", "project test command timed out"
    elif result.stdout_truncated or result.stderr_truncated:
        status, reason = "INCOMPLETE", "project test output was truncated"
    elif result.cleanup_error:
        status, reason = "INCOMPLETE", "sandbox cleanup failed"
    elif result.exit_code is None:
        status, reason = "INCOMPLETE", "sandbox returned no test exit status"
    elif result.exit_code == 0:
        status, reason = "PASS", None
    else:
        status, reason = "FAIL", "project test command failed"
    return ProjectRun(
        commit,
        trusted,
        image,
        digest,
        lock_digest,
        python_version,
        False,
        tuple(command),
        lockfile,
        limits,
        status,
        reason,
        result,
    )
