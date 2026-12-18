"""Run untrusted Python inside a locked-down Docker container.

The Docker CLI is driven through ``subprocess`` so the project needs no
SDK dependency. A fresh staging directory is populated with copies of
the requested source and test files and mounted read-only at ``/work``.
The container gets no network, no capabilities, a read-only root, a
non-root user, resource caps and temporary writable space. Nothing else
from the host is mounted, in particular not the Docker socket or any
credential file.

A host-enforced wall-clock timeout kills the Docker CLI, then
force-removes the container by name after the CLI has exited, so a
delayed container creation cannot leak. The staging directory is
deleted last. Captured output is kept in bounded head and tail
excerpts so a noisy run cannot exhaust host memory.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

DEFAULT_IMAGE = "python:3.12-slim"
CONTAINER_USER = "65534:65534"
MAX_OUTPUT_BYTES = 64 * 1024

_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_TMPFS_SIZE_RE = re.compile(r"^([1-9][0-9]*)([kKmMgG])$")
_MIN_TMPFS_SIZE_BYTES = 1024 * 1024
_MAX_TMPFS_SIZE_BYTES = 1024 * 1024 * 1024
_STREAM_CHUNK_SIZE = 8192
_CLEANUP_ATTEMPTS = 5
_CLEANUP_RETRY_SECONDS = 0.1
_PROCESS_WAIT_SECONDS = 10.0
_STREAM_JOIN_SECONDS = 5.0


class SandboxError(RuntimeError):
    """Raised when a sandbox request is invalid or Docker cannot run it."""


def _validate_tmpfs_size(value: str) -> str:
    """Accept integer sizes from 1 MiB through 1 GiB."""
    match = _TMPFS_SIZE_RE.fullmatch(value)
    if match is None:
        raise SandboxError("tmpfs_size must be an integer followed by k, m, or g")
    amount = int(match.group(1))
    unit = match.group(2).lower()
    size_bytes = amount * (1024 ** ("kmg".index(unit) + 1))
    if not _MIN_TMPFS_SIZE_BYTES <= size_bytes <= _MAX_TMPFS_SIZE_BYTES:
        raise SandboxError("tmpfs_size must be between 1m and 1g")
    return value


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
        _validate_tmpfs_size(self.tmpfs_size)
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


def _resolve_staged_source(source: Path, source_root: Path) -> Path:
    """Return a regular file under *source_root*, rejecting symlinks."""
    source_path = Path(source)
    if source_path.is_symlink():
        raise SandboxError(f"staged source must not be a symlink: {source_path}")
    source_abs = Path(os.path.abspath(source_path))
    try:
        relative = source_abs.relative_to(source_root)
    except ValueError as exc:
        raise SandboxError(
            f"staged source is outside the trusted source root: {source_path}"
        ) from exc
    if not relative.parts:
        raise SandboxError(f"staged source is not a readable file: {source_path}")
    current = source_root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise SandboxError(
                f"staged source path must not contain symlinks: {source_path}"
            )
    try:
        resolved = source_abs.resolve(strict=True)
    except OSError as exc:
        raise SandboxError(
            f"staged source is not a readable file: {source_path}"
        ) from exc
    if not resolved.is_relative_to(source_root):
        raise SandboxError(
            f"staged source escapes the trusted source root: {source_path}"
        )
    if not resolved.is_file():
        raise SandboxError(f"staged source is not a readable file: {source_path}")
    return resolved


def _stage_files(
    stage_root: Path,
    files: Mapping[str, Path],
    source_root: Path | None,
) -> None:
    """Copy *files* into *stage_root* with container-readable permissions."""
    os.chmod(stage_root, 0o755)
    if not files:
        return
    if source_root is None:
        raise SandboxError("a trusted source_root is required to stage files")
    try:
        trusted_root = Path(source_root).resolve(strict=True)
    except OSError as exc:
        raise SandboxError(
            f"trusted source root is not accessible: {source_root}"
        ) from exc
    if not trusted_root.is_dir():
        raise SandboxError(f"trusted source root is not a directory: {source_root}")

    for raw_target, source in files.items():
        target = _validate_staged_path(raw_target)
        source_path = _resolve_staged_source(Path(source), trusted_root)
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
    tmpfs_size = _validate_tmpfs_size(limits.tmpfs_size)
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

    tmpfs_options = f"rw,noexec,nosuid,nodev,size={tmpfs_size}"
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


class _BoundedCapture:
    """Keep only bounded head and tail excerpts of one output stream."""

    def __init__(self, max_bytes: int = MAX_OUTPUT_BYTES) -> None:
        self._head = bytearray()
        self._tail = bytearray()
        self._head_limit = max_bytes // 2
        self._tail_limit = max_bytes - self._head_limit
        self._total = 0

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        self._total += len(chunk)
        head_room = self._head_limit - len(self._head)
        if head_room > 0:
            self._head.extend(chunk[:head_room])
            chunk = chunk[head_room:]
        if chunk:
            self._tail.extend(chunk)
            overflow = len(self._tail) - self._tail_limit
            if overflow > 0:
                del self._tail[:overflow]

    def text(self) -> str:
        omitted = self._total - len(self._head) - len(self._tail)
        if omitted > 0:
            marker = f"\n... [{omitted} bytes omitted] ...\n".encode()
            data = bytes(self._head) + marker + bytes(self._tail)
        else:
            data = bytes(self._head) + bytes(self._tail)
        return data.decode("utf-8", errors="replace")


def _drain_stream(stream: IO[bytes], capture: _BoundedCapture) -> None:
    read = getattr(stream, "read1", stream.read)
    try:
        while True:
            chunk = read(_STREAM_CHUNK_SIZE)
            if not chunk:
                break
            capture.feed(chunk)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    try:
        process.kill()
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=_PROCESS_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        pass


def _finish_streams(threads: Sequence[threading.Thread]) -> None:
    for thread in threads:
        thread.join(timeout=_STREAM_JOIN_SECONDS)


def _force_remove(docker_executable: str, container_name: str) -> str | None:
    """Force-remove a container, retrying delayed creation after CLI exit."""
    error: str | None = None
    for attempt in range(_CLEANUP_ATTEMPTS):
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
            error = str(exc)
        else:
            output = f"{completed.stdout}\n{completed.stderr}"
            if completed.returncode == 0:
                return None
            if "No such container" in output:
                error = None
                if attempt + 1 < _CLEANUP_ATTEMPTS:
                    time.sleep(_CLEANUP_RETRY_SECONDS)
                    continue
                return None
            error = output.strip() or f"docker rm exited {completed.returncode}"
        if attempt + 1 < _CLEANUP_ATTEMPTS:
            time.sleep(_CLEANUP_RETRY_SECONDS)
    return error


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
        )
    except OSError as exc:
        raise SandboxError(
            f"failed to launch docker executable {docker_executable!r}: {exc}"
        ) from exc

    stdout_capture = _BoundedCapture()
    stderr_capture = _BoundedCapture()
    stdout_stream = process.stdout
    stderr_stream = process.stderr
    if stdout_stream is None or stderr_stream is None:
        _stop_process(process)
        raise SandboxError("failed to capture docker executable output")
    threads = [
        threading.Thread(
            target=_drain_stream,
            args=(stdout_stream, stdout_capture),
            daemon=True,
        ),
        threading.Thread(
            target=_drain_stream,
            args=(stderr_stream, stderr_capture),
            daemon=True,
        ),
    ]
    for thread in threads:
        thread.start()

    timed_out = False
    cleanup_error: str | None = None
    try:
        try:
            process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _stop_process(process)
            cleanup_error = _force_remove(docker_executable, container_name)
        _finish_streams(threads)
    except BaseException:
        _stop_process(process)
        _force_remove(docker_executable, container_name)
        _finish_streams(threads)
        raise

    duration = time.monotonic() - started
    return SandboxResult(
        exit_code=None if timed_out else process.returncode,
        timed_out=timed_out,
        stdout=stdout_capture.text(),
        stderr=stderr_capture.text(),
        duration_seconds=duration,
        container_name=container_name,
        cleanup_error=cleanup_error,
    )


def run_sandbox(
    command: Sequence[str],
    *,
    files: Mapping[str, Path] | None = None,
    source_root: Path | None = None,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Stage *files* and run *command* inside a restricted container.

    ``files`` maps container-relative paths (for example ``impl.py``) to
    host files under *source_root*. Symlinks and paths outside that
    trusted root are rejected. The staged copies are the only host data
    visible to the container.
    """
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise SandboxError("command must be a non-empty sequence of strings")

    stage_root = Path(tempfile.mkdtemp(prefix="specoracle-stage-")).resolve()
    try:
        _stage_files(stage_root, files or {}, source_root)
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
