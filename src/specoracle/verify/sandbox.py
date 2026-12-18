"""Run untrusted Python inside a locked-down Docker container.

The Docker CLI is driven through ``subprocess`` so the project needs no
SDK dependency. A fresh staging directory is populated with copies of
the requested source and test files and mounted read-only at ``/work``.
The container gets no network, no capabilities, a read-only root, a
non-root user, resource caps and temporary writable space. Nothing else
from the host is mounted, in particular not the Docker socket or any
credential file.

A host-enforced wall-clock timeout force-removes the container by name
before the staging directory is deleted, so a runaway loop cannot leak
either one.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_IMAGE = "python:3.12-slim"
CONTAINER_USER = "65534:65534"

_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class SandboxError(RuntimeError):
    """Raised when a sandbox request is invalid or Docker cannot run it."""


@dataclass(frozen=True)
class SandboxLimits:
    """Host and container resource limits for one sandbox run."""

    timeout_seconds: float = 30.0
    cpus: float = 0.5
    memory: str = "256m"
    pids: int = 64
    tmpfs_size: str = "64m"

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise SandboxError("timeout_seconds must be positive")
        if self.cpus <= 0:
            raise SandboxError("cpus must be positive")
        if not self.memory.strip():
            raise SandboxError("memory limit must not be empty")
        if not self.tmpfs_size.strip():
            raise SandboxError("tmpfs_size must not be empty")
        if self.pids < 1:
            raise SandboxError("pids limit must be at least 1")


@dataclass(frozen=True)
class SandboxResult:
    """Observed outcome of one sandbox invocation."""

    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    duration_seconds: float
    container_name: str
    cleanup_error: str | None = None


def _new_container_name() -> str:
    return f"specoracle-sandbox-{secrets.token_hex(8)}"


def _validate_staged_path(raw: str) -> Path:
    """Return a safe relative destination path, or raise."""
    if not raw or raw in (".", ".."):
        raise SandboxError(f"invalid staged path: {raw!r}")
    if raw.startswith("/") or "\\" in raw or ":" in raw:
        raise SandboxError(f"staged path must be a relative POSIX path: {raw!r}")
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise SandboxError(f"invalid staged path: {raw!r}")
    return Path(*parts)


def _stage_files(stage_root: Path, files: Mapping[str, Path]) -> None:
    """Copy *files* into *stage_root* with container-readable permissions."""
    os.chmod(stage_root, 0o755)
    for raw_target, source in files.items():
        target = _validate_staged_path(raw_target)
        source_path = Path(source)
        if not source_path.is_file():
            raise SandboxError(f"staged source is not a readable file: {source_path}")
        destination = stage_root / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        current = stage_root
        for part in destination.parent.relative_to(stage_root).parts:
            current = current / part
            os.chmod(current, 0o755)
        shutil.copyfile(source_path, destination)
        os.chmod(destination, 0o644)


def build_docker_command(
    *,
    image: str,
    command: Sequence[str],
    stage_dir: Path,
    container_name: str,
    limits: SandboxLimits,
    docker_executable: str = "docker",
) -> tuple[str, ...]:
    """Build the exact ``docker run`` argument vector.

    Only *stage_dir* is mounted, and only read-only. All environment
    values and mount targets are fixed constants so host credentials are
    never forwarded.
    """
    if not _IMAGE_RE.match(image):
        raise SandboxError(f"invalid container image: {image!r}")
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise SandboxError("container command must be a non-empty sequence of strings")
    if not _CONTAINER_NAME_RE.match(container_name):
        raise SandboxError(f"invalid container name: {container_name!r}")
    if not docker_executable or "\x00" in docker_executable:
        raise SandboxError("docker executable must be a non-empty string")
    stage_path = str(stage_dir)
    if any(char in stage_path for char in (",", "\n", "\r")):
        raise SandboxError("staging path contains characters unsupported by --mount")

    tmpfs_options = f"rw,noexec,nosuid,nodev,size={limits.tmpfs_size}"
    return (
        docker_executable,
        "run",
        "--rm",
        "--name",
        container_name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        CONTAINER_USER,
        "--cpus",
        f"{limits.cpus:g}",
        "--memory",
        limits.memory,
        "--memory-swap",
        limits.memory,
        "--pids-limit",
        str(limits.pids),
        "--tmpfs",
        f"/tmp:{tmpfs_options}",
        "--tmpfs",
        f"/var/tmp:{tmpfs_options}",
        "--mount",
        f"type=bind,source={stage_path},target=/work,readonly",
        "--workdir",
        "/work",
        "--env",
        "HOME=/tmp",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "TMPDIR=/tmp",
        "--env",
        "PYTHONUNBUFFERED=1",
        image,
        *command,
    )


def _force_remove(docker_executable: str, container_name: str) -> str | None:
    """Force-remove a container, returning a cleanup error if one occurred."""
    try:
        completed = subprocess.run(
            [docker_executable, "rm", "-f", container_name],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    output = f"{completed.stdout}\n{completed.stderr}"
    if completed.returncode == 0 or "No such container" in output:
        return None
    return output.strip() or f"docker rm exited {completed.returncode}"


def _execute(
    argv: tuple[str, ...],
    timeout_seconds: float,
    container_name: str,
    docker_executable: str,
) -> SandboxResult:
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        raise SandboxError(
            f"failed to launch docker executable {docker_executable!r}: {exc}"
        ) from exc

    timed_out = False
    cleanup_error: str | None = None
    try:
        try:
            stdout, stderr = process.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            cleanup_error = _force_remove(docker_executable, container_name)
            try:
                process.kill()
            except ProcessLookupError:
                pass
            stdout, stderr = process.communicate()
    except BaseException:
        _force_remove(docker_executable, container_name)
        try:
            process.kill()
        except ProcessLookupError:
            pass
        process.communicate()
        raise

    duration = time.monotonic() - started
    return SandboxResult(
        exit_code=None if timed_out else process.returncode,
        timed_out=timed_out,
        stdout=stdout,
        stderr=stderr,
        duration_seconds=duration,
        container_name=container_name,
        cleanup_error=cleanup_error,
    )


def run_sandbox(
    command: Sequence[str],
    *,
    files: Mapping[str, Path] | None = None,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Stage *files* and run *command* inside a restricted container.

    ``files`` maps container-relative paths (for example ``impl.py``) to
    host files. The staged copies are the only host data visible to the
    container.
    """
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise SandboxError("command must be a non-empty sequence of strings")

    stage_root = Path(tempfile.mkdtemp(prefix="specoracle-stage-")).resolve()
    try:
        _stage_files(stage_root, files or {})
        container_name = _new_container_name()
        argv = build_docker_command(
            image=image,
            command=command,
            stage_dir=stage_root,
            container_name=container_name,
            limits=limits,
            docker_executable=docker_executable,
        )
        return _execute(argv, limits.timeout_seconds, container_name, docker_executable)
    finally:
        shutil.rmtree(stage_root, ignore_errors=True)
