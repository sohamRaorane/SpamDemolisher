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
import json
import math
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace as dataclass_replace
from pathlib import Path
from typing import IO

DEFAULT_IMAGE = "python:3.12-slim"
CONTAINER_USER = "65534:65534"
MAX_OUTPUT_BYTES = 64 * 1024
MAX_OUTPUT_LIMIT_BYTES = 8 * 1024 * 1024

_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_TMPFS_SIZE_RE = re.compile(r"^([1-9][0-9]*)([kKmMgG])$")
_WINDOWS_RESERVED_NAMES = {
    "AUX",
    "CON",
    "CONIN$",
    "CONOUT$",
    "NUL",
    "PRN",
}
_WINDOWS_DEVICE_SUFFIX_RE = re.compile(r"^(?:COM|LPT)(?:[1-9]|[¹²³])$")
_WINDOWS_INVALID_COMPONENT_RE = re.compile(r'[<>"*?|]')
_WINDOWS_SHORT_NAME_RE = re.compile(r"~[1-9](?:\.|$)", re.IGNORECASE)
_CLEARED_PROXY_VARIABLES = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "FTP_PROXY",
    "NO_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "ftp_proxy",
    "no_proxy",
    "all_proxy",
)
_MIN_TMPFS_SIZE_BYTES = 1024 * 1024
_MAX_TMPFS_SIZE_BYTES = 1024 * 1024 * 1024
_MIB = 1024 * 1024
_PAGE = 4096
_PROJECT_RUNTIME_MEMORY_BYTES = 256 * _MIB
MAX_STAGED_FILES = 10_000
MAX_STAGED_TOTAL_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
_STREAM_CHUNK_SIZE = 8192
_CLEANUP_ATTEMPTS = 5
_CLEANUP_RETRY_SECONDS = 0.1
_PROCESS_WAIT_SECONDS = 10.0
_STREAM_JOIN_SECONDS = 5.0
_STREAM_POLL_SECONDS = 0.05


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


def _parse_memory_size(value: str) -> int:
    match = re.fullmatch(r"([1-9][0-9]*)([kKmMgG])", value)
    if match is None:
        raise SandboxError("memory must be an integer followed by k, m, or g")
    return int(match.group(1)) * 1024 ** ("kmg".index(match.group(2).lower()) + 1)


def _validate_memory_limit(value: str) -> str:
    _parse_memory_size(value)
    return value


def _snapshot_resource_sizes(file_sizes: Collection[int]) -> tuple[int, int]:
    """Return charged snapshot bytes and the bounded /snapshot tmpfs size."""
    if any(type(size) is not int or size < 0 for size in file_sizes):
        raise SandboxError("staged file sizes must be non-negative integers")
    rounded = sum(((size + _PAGE - 1) // _PAGE) * _PAGE for size in file_sizes)
    required = max(64 * _MIB, math.ceil(5 * rounded / 4) + 16 * _MIB)
    tmpfs = ((required + _MIB - 1) // _MIB) * _MIB
    return rounded, tmpfs


def project_limits(
    limits: "SandboxLimits", file_sizes: Collection[int]
) -> "SandboxLimits":
    """Return limits sized for a staged snapshot, or reject unsafe resource needs."""
    rounded_snapshot, tmpfs_bytes = _snapshot_resource_sizes(file_sizes)
    if tmpfs_bytes > _MAX_TMPFS_SIZE_BYTES:
        raise SandboxError("snapshot tmpfs requirement exceeds 1 GiB")
    if _parse_memory_size(limits.memory) < tmpfs_bytes + _PROJECT_RUNTIME_MEMORY_BYTES:
        raise SandboxError(
            "memory limit cannot cover tmpfs and 256 MiB runtime allowance"
        )
    return dataclass_replace(limits, tmpfs_size=f"{tmpfs_bytes // _MIB}m")


@dataclass(frozen=True)
class SandboxLimits:
    """Host and container resource limits for one sandbox run."""

    timeout_seconds: float = 30.0
    cpus: float = 0.5
    memory: str = "256m"
    pids: int = 64
    tmpfs_size: str = "64m"
    output_bytes: int = MAX_OUTPUT_BYTES

    def __post_init__(self) -> None:
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise SandboxError("timeout_seconds must be finite and positive")
        if self.cpus <= 0:
            raise SandboxError("cpus must be positive")
        _validate_memory_limit(self.memory)
        _validate_tmpfs_size(self.tmpfs_size)
        if self.pids < 1:
            raise SandboxError("pids limit must be at least 1")
        if (
            type(self.output_bytes) is not int
            or not 1 <= self.output_bytes <= MAX_OUTPUT_LIMIT_BYTES
        ):
            raise SandboxError(
                "output_bytes must be a positive integer no greater than 8 MiB"
            )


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
    stdout_truncated: bool = False
    stderr_truncated: bool = False


def _resolve_docker_executable(executable: str) -> str:
    if executable != "docker" or shutil.which(executable) is not None:
        return executable
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidate = (
            Path(local_app_data)
            / "Programs"
            / "DockerDesktop"
            / "resources"
            / "bin"
            / "docker.exe"
        )
        if candidate.is_file():
            return str(candidate)
    return executable


def _resolve_image_id(image: str, docker_executable: str = "docker") -> str | None:
    """Resolve an installed image reference to the immutable local image ID."""
    if re.fullmatch(r"sha256:[0-9a-f]{64}", image) is not None:
        return image
    executable = _resolve_docker_executable(docker_executable)
    try:
        result = subprocess.run(
            [executable, "image", "inspect", "--format", "{{.Id}}", image],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = result.stdout.strip()
    if result.returncode != 0 or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None:
        return None
    return value


def _new_container_name() -> str:
    return f"specoracle-sandbox-{secrets.token_hex(8)}"


def _validate_staged_path(raw: str) -> Path:
    """Return a safe relative destination path, or raise."""
    if not raw or raw in (".", ".."):
        raise SandboxError(f"invalid staged path: {raw!r}")
    if any(ord(char) < 32 or ord(char) == 127 for char in raw):
        raise SandboxError(f"staged path contains control characters: {raw!r}")
    if raw.startswith("/") or "\\" in raw or ":" in raw:
        raise SandboxError(f"staged path must be a relative POSIX path: {raw!r}")
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise SandboxError(f"invalid staged path: {raw!r}")
    for part in parts:
        if part.endswith((".", " ")) or _WINDOWS_INVALID_COMPONENT_RE.search(part):
            raise SandboxError(f"invalid staged path component: {part!r}")
        device_name = part.split(".", 1)[0].rstrip(" .").upper()
        if (
            device_name in _WINDOWS_RESERVED_NAMES
            or _WINDOWS_DEVICE_SUFFIX_RE.fullmatch(device_name)
        ):
            raise SandboxError(f"reserved Windows device name in staged path: {part!r}")
        if _WINDOWS_SHORT_NAME_RE.search(part):
            raise SandboxError(f"staged path aliases an existing destination: {part!r}")
    return Path(*parts)


def _resolve_staged_source(
    source: Path, source_root: Path, trusted_root: Path | None = None
) -> Path:
    """Return a regular file under *source_root*, rejecting symlinks."""
    source_path = Path(source)
    if source_path.is_symlink():
        raise SandboxError(f"staged source must not be a symlink: {source_path}")
    lexical_root = Path(os.path.abspath(source_root))
    source_abs = Path(os.path.abspath(source_path))
    try:
        relative = source_abs.relative_to(lexical_root)
    except ValueError as exc:
        raise SandboxError(
            f"staged source is outside the trusted source root: {source_path}"
        ) from exc
    if not relative.parts:
        raise SandboxError(f"staged source is not a readable file: {source_path}")
    current = lexical_root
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
    resolved_root = trusted_root or lexical_root.resolve(strict=True)
    if not resolved.is_relative_to(resolved_root):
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
    executable_files: Collection[str] = (),
) -> None:
    """Copy *files* into *stage_root* with container-readable permissions."""
    executable_set = set(executable_files)
    if len(executable_set) != len(executable_files) or not executable_set.issubset(
        files
    ):
        raise SandboxError("executable_files must name unique staged files")
    resolved_sources = _validate_staging_request(files, source_root)
    os.chmod(stage_root, 0o755)
    created_directories: dict[tuple[str, ...], tuple[str, ...]] = {}
    for target, _ in resolved_sources:
        for part_count in range(1, len(target.parts)):
            directory_parts = target.parts[:part_count]
            directory_key = tuple(part.casefold() for part in directory_parts)
            if directory_key in created_directories:
                continue
            directory = stage_root.joinpath(*directory_parts)
            directory.mkdir()
            os.chmod(directory, 0o755)
            created_directories[directory_key] = directory_parts
        destination = stage_root / target
        destination.touch(exist_ok=False)
    for target, source_path in resolved_sources:
        destination = stage_root / target
        shutil.copyfile(source_path, destination)
        os.chmod(destination, 0o755 if target.as_posix() in executable_set else 0o644)


def _mode_restoring_launcher(*, readonly_snapshot: bool = False) -> str:
    """Return trusted container bootstrap code that restores Git file modes.

    In readonly mode this trusted bootstrap creates a root-owned read-only
    snapshot and writable scratch, then drops privileges before project code.
    """
    code = """import json, os, shutil, sys, tempfile
from pathlib import Path, PurePosixPath

source = Path('/work')
manifest_data = json.loads((source / '__specoracle__' / 'mode-manifest.json').read_text(encoding='utf-8'))
# A legacy manifest can also contain files named 'files' and 'source_roots'.
if isinstance(manifest_data.get('files'), dict):
    manifest = manifest_data['files']
    source_roots = manifest_data['source_roots']
    if not isinstance(source_roots, list) or any(not isinstance(root, str) for root in source_roots):
        raise ValueError('invalid staged source roots')
else:
    manifest = manifest_data
    source_roots = []
writable_dirs = manifest_data.get('writable_dirs', []) if isinstance(manifest_data.get('files'), dict) else []
target = Path(tempfile.mkdtemp(prefix='specoracle-project-', dir='/snapshot'))
try:
    for relative, executable in manifest.items():
        path = PurePosixPath(relative)
        if path.is_absolute() or any(part in {'', '.', '..'} for part in path.parts):
            raise ValueError('invalid staged path')
        source_path = source.joinpath(*path.parts)
        target_path = target.joinpath(*path.parts)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target_path)
        os.chmod(target_path, 0o755 if executable else 0o644)
    different = [relative for relative, executable in manifest.items()
                 if bool(target.joinpath(*PurePosixPath(relative).parts).stat().st_mode & 0o111) != executable]
    if different:
        raise OSError('restored file modes did not match the committed manifest')
    if READONLY_SNAPSHOT:
        for path in sorted(target.rglob('*'), key=lambda item: len(item.parts), reverse=True):
            os.chmod(path, 0o555 if path.is_dir() else (0o555 if path.stat().st_mode & 0o111 else 0o444))
            os.chown(path, 0, 0)
        for name in writable_dirs:
            if not name or '/' in name or name in {'.', '..', '__specoracle__'}:
                raise ValueError('invalid writable directory')
            directory = target / name
            directory.mkdir()
            # Allow the isolated test user to write without granting CAP_CHOWN.
            directory.chmod(0o777)
        os.chmod(target, 0o555)
        os.chown(target, 0, 0)
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
        scratch = Path('/tmp/specoracle-scratch')
        scratch.mkdir(mode=0o700)
    os.chdir(target)
    environment = os.environ.copy()
    for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'FTP_PROXY', 'NO_PROXY', 'ALL_PROXY',
                 'http_proxy', 'https_proxy', 'ftp_proxy', 'no_proxy', 'all_proxy'):
        environment.pop(name, None)
    import_paths = [str(target / root) for root in source_roots]
    environment['PYTHONPATH'] = os.pathsep.join(import_paths + [str(target)])
    if READONLY_SNAPSHOT:
        environment['TMPDIR'] = '/tmp/specoracle-scratch'
    os.execvpe(sys.argv[1], sys.argv[1:], environment)
except SystemExit:
    raise
except Exception as exc:
    print('sandbox snapshot preparation failed: ' + str(exc), file=sys.stderr)
    shutil.rmtree(target, ignore_errors=True)
    raise SystemExit(125)
"""
    return code.replace("READONLY_SNAPSHOT", repr(readonly_snapshot))


def _validate_staging_request(
    files: Mapping[str, Path],
    source_root: Path | None,
    *,
    max_files: int = MAX_STAGED_FILES,
    max_total_bytes: int = MAX_STAGED_TOTAL_BYTES,
) -> list[tuple[Path, Path]]:
    """Validate all destinations, sources, and bounds without creating host files."""
    if not files:
        return []
    if len(files) > max_files:
        raise SandboxError(f"staged file count exceeds limit ({max_files})")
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

    targets: list[Path] = []
    target_keys: list[tuple[str, ...]] = []
    directory_spellings: dict[tuple[str, ...], tuple[str, ...]] = {}
    for raw_target in files:
        target = _validate_staged_path(raw_target)
        target_key = tuple(part.casefold() for part in target.parts)
        if target_key in target_keys:
            raise SandboxError(f"duplicate staged path: {raw_target!r}")
        if any(
            target_key[: len(prior)] == prior or prior[: len(target_key)] == target_key
            for prior in target_keys
        ):
            raise SandboxError(
                f"staged paths have a file/directory conflict: {raw_target!r}"
            )
        targets.append(target)
        target_keys.append(target_key)
        for count in range(1, len(target.parts)):
            spelling = target.parts[:count]
            key = tuple(part.casefold() for part in spelling)
            prior = directory_spellings.setdefault(key, spelling)
            if prior != spelling:
                raise SandboxError(
                    f"staged paths use inconsistent directory spelling: {raw_target!r}"
                )

    resolved_sources: list[tuple[Path, Path]] = []
    total_bytes = 0
    for target, source in zip(targets, files.values(), strict=True):
        resolved = _resolve_staged_source(Path(source), Path(source_root), trusted_root)
        try:
            total_bytes += resolved.stat().st_size
        except OSError as exc:
            raise SandboxError(
                f"staged source is not a readable file: {source}"
            ) from exc
        if total_bytes > max_total_bytes:
            raise SandboxError(
                f"staged aggregate size exceeds limit ({max_total_bytes} bytes)"
            )
        resolved_sources.append((target, resolved))
    return resolved_sources


def build_docker_command(
    *,
    image: str,
    command: Sequence[str],
    stage_dir: Path,
    container_name: str,
    limits: SandboxLimits,
    docker_executable: str = "docker",
    allow_executable_tmpfs: bool = False,
) -> tuple[str, ...]:
    """Build the exact non-root ``docker run`` argument vector.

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
    identity_options = ("--user", CONTAINER_USER)
    return (
        docker_executable,
        "run",
        "--rm",
        "--name",
        container_name,
        "--log-driver",
        "none",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        *identity_options,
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
        "--tmpfs",
        f"/snapshot:rw,exec,nosuid,nodev,size={tmpfs_size}",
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
        *(item for name in _CLEARED_PROXY_VARIABLES for item in ("--env", f"{name}=")),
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
        self.error: str | None = None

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

    def text(self, *, errors: str = "replace") -> str:
        omitted = self._total - len(self._head) - len(self._tail)
        if omitted > 0:
            marker = f"\n... [{omitted} bytes omitted] ...\n".encode()
            data = bytes(self._head) + marker + bytes(self._tail)
        else:
            data = bytes(self._head) + bytes(self._tail)
        return data.decode("utf-8", errors=errors)

    @property
    def truncated(self) -> bool:
        return self._total > self._head_limit + self._tail_limit


def _stream_readable(stream: IO[bytes]) -> bool:
    """Check for pipe data without blocking on an inherited writer."""
    descriptor = stream.fileno()
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        available = ctypes.c_ulong()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        peek_named_pipe = kernel32.PeekNamedPipe
        peek_named_pipe.argtypes = (
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.c_void_p,
        )
        peek_named_pipe.restype = ctypes.c_int
        readable = peek_named_pipe(
            ctypes.c_void_p(msvcrt.get_osfhandle(descriptor)),
            None,
            0,
            None,
            ctypes.byref(available),
            None,
        )
        if not readable:
            error_code = ctypes.get_last_error()
            if error_code == 109:
                raise EOFError
            raise OSError(error_code, ctypes.FormatError(error_code))
        return available.value > 0
    import select

    poller = getattr(select, "poll")()
    poll_events = getattr(select, "POLLIN")
    poll_events |= getattr(select, "POLLHUP") | getattr(select, "POLLERR")
    poller.register(descriptor, poll_events)
    return bool(poller.poll(0))


def _drain_stream(
    stream: IO[bytes], capture: _BoundedCapture, cancel: threading.Event
) -> None:
    try:
        descriptor = stream.fileno()
        while not cancel.is_set():
            if not _stream_readable(stream):
                cancel.wait(_STREAM_POLL_SECONDS)
                continue
            chunk = os.read(descriptor, _STREAM_CHUNK_SIZE)
            if not chunk:
                break
            capture.feed(chunk)
    except EOFError:
        pass
    except (AttributeError, OSError, ValueError) as exc:
        # Small in-memory stream doubles used by unit tests have no descriptor.
        if not hasattr(stream, "fileno"):
            try:
                while not cancel.is_set():
                    chunk = stream.read(_STREAM_CHUNK_SIZE)
                    if not chunk:
                        break
                    capture.feed(chunk)
            except (OSError, ValueError):
                pass
        elif not cancel.is_set():
            capture.error = str(exc)
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _stop_process(process: subprocess.Popen[bytes]) -> str | None:
    try:
        process.kill()
    except ProcessLookupError:
        kill_error = None
    except OSError as exc:
        kill_error = f"failed to kill docker process: {exc}"
    else:
        kill_error = None
    try:
        process.wait(timeout=_PROCESS_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        return "docker process did not exit after kill"
    except OSError as exc:
        return f"failed to reap docker process: {exc}"
    return kill_error


def _finish_streams(
    threads: Sequence[threading.Thread], cancel: threading.Event
) -> bool:
    for thread in threads:
        if getattr(thread, "ident", None) is not None:
            thread.join(timeout=_STREAM_JOIN_SECONDS)
    still_running = any(
        thread.is_alive()
        for thread in threads
        if getattr(thread, "ident", None) is not None
    )
    if still_running:
        cancel.set()
        for thread in threads:
            if getattr(thread, "ident", None) is not None:
                thread.join(timeout=_STREAM_JOIN_SECONDS)
    return any(
        thread.is_alive()
        for thread in threads
        if getattr(thread, "ident", None) is not None
    )


def _close_streams(streams: Sequence[IO[bytes]]) -> None:
    for stream in streams:
        try:
            stream.close()
        except OSError:
            pass


def _force_remove_without_output(
    docker_executable: str, container_name: str
) -> str | None:
    """Retry removal without capture files when temporary storage is unavailable."""
    error: str | None = None
    for attempt in range(_CLEANUP_ATTEMPTS):
        try:
            process = subprocess.Popen(
                [docker_executable, "rm", "-f", container_name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            error = str(exc)
        else:
            try:
                return_code = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process_error = _stop_process(process)
                if process_error:
                    return process_error
                error = "docker rm did not exit within 10 seconds"
            except OSError as exc:
                process_error = _stop_process(process)
                return process_error or f"failed waiting for docker rm: {exc}"
            else:
                error = None if return_code == 0 else f"docker rm exited {return_code}"
        if attempt + 1 < _CLEANUP_ATTEMPTS:
            time.sleep(_CLEANUP_RETRY_SECONDS)
    return error


def _force_remove(
    docker_executable: str,
    container_name: str,
    max_output_bytes: int = MAX_OUTPUT_BYTES,
) -> str | None:
    """Force-remove a container, retrying delayed creation after CLI exit."""
    stdout_file: IO[bytes] | None = None
    stderr_file: IO[bytes] | None = None
    try:
        stdout_file = tempfile.TemporaryFile()
        stderr_file = tempfile.TemporaryFile()
    except OSError:
        _close_streams(
            tuple(stream for stream in (stdout_file, stderr_file) if stream is not None)
        )
        return _force_remove_without_output(docker_executable, container_name)

    if stdout_file is None or stderr_file is None:
        _close_streams(
            tuple(stream for stream in (stdout_file, stderr_file) if stream is not None)
        )
        return _force_remove_without_output(docker_executable, container_name)

    error: str | None = None
    try:
        for attempt in range(_CLEANUP_ATTEMPTS):
            stdout_file.seek(0)
            stdout_file.truncate(0)
            stderr_file.seek(0)
            stderr_file.truncate(0)
            try:
                process = subprocess.Popen(
                    [docker_executable, "rm", "-f", container_name],
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                )
            except OSError as exc:
                error = str(exc)
            else:
                try:
                    return_code = process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process_error = _stop_process(process)
                    if process_error:
                        return process_error
                    error = "docker rm did not exit within 10 seconds"
                except OSError as exc:
                    process_error = _stop_process(process)
                    return process_error or f"failed waiting for docker rm: {exc}"
                else:
                    stdout_file.seek(0)
                    stdout_bytes = stdout_file.read(max_output_bytes + 1)
                    stderr_file.seek(0)
                    stderr_bytes = stderr_file.read(max_output_bytes + 1)
                    if (
                        len(stdout_bytes) > max_output_bytes
                        or len(stderr_bytes) > max_output_bytes
                    ):
                        error = "docker rm output exceeded the capture limit"
                    else:
                        output = (
                            stdout_bytes.decode("utf-8", errors="replace")
                            + "\n"
                            + stderr_bytes.decode("utf-8", errors="replace")
                        )
                        if "No such container" in output:
                            error = None
                            if attempt + 1 < _CLEANUP_ATTEMPTS:
                                time.sleep(_CLEANUP_RETRY_SECONDS)
                                continue
                            return None
                        if return_code == 0:
                            return None
                        error = output.strip() or f"docker rm exited {return_code}"
            if attempt + 1 < _CLEANUP_ATTEMPTS:
                time.sleep(_CLEANUP_RETRY_SECONDS)
        return error
    except OSError:
        return _force_remove_without_output(docker_executable, container_name)
    finally:
        _close_streams((stdout_file, stderr_file))


def _execute(
    argv: tuple[str, ...],
    timeout_seconds: float,
    container_name: str,
    docker_executable: str,
    strict_stdout: bool = False,
    output_bytes: int = MAX_OUTPUT_BYTES,
) -> SandboxResult:
    started = time.monotonic()
    stdout_capture = _BoundedCapture(output_bytes)
    stderr_capture = _BoundedCapture(output_bytes)
    cancel_readers = threading.Event()
    streams: list[IO[bytes]] = []
    threads: list[threading.Thread] = []
    timed_out = False
    cleanup_error: str | None = None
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

    try:
        stdout_stream = process.stdout
        stderr_stream = process.stderr
        if stdout_stream is not None:
            streams.append(stdout_stream)
        if stderr_stream is not None:
            streams.append(stderr_stream)
        if stdout_stream is None or stderr_stream is None:
            raise SandboxError("failed to capture docker executable output")
        threads.extend(
            (
                threading.Thread(
                    target=_drain_stream,
                    args=(stdout_stream, stdout_capture, cancel_readers),
                    daemon=True,
                ),
                threading.Thread(
                    target=_drain_stream,
                    args=(stderr_stream, stderr_capture, cancel_readers),
                    daemon=True,
                ),
            )
        )
        for thread in threads:
            thread.start()
    except BaseException as exc:
        errors = [
            error
            for error in (
                _stop_process(process),
                _force_remove(docker_executable, container_name, output_bytes),
            )
            if error
        ]
        cancel_readers.set()
        if _finish_streams(threads, cancel_readers):
            errors.append("output reader threads did not stop")
        _close_streams(streams)
        if not isinstance(exc, Exception):
            for error in errors:
                exc.add_note(f"Sandbox cleanup failed: {error}")
            raise
        if isinstance(exc, SandboxError):
            if errors:
                raise SandboxError(
                    f"{exc}; cleanup failed: {'; '.join(errors)}"
                ) from exc
            raise
        message = "failed to start docker output reader"
        if errors:
            message = f"{message}; cleanup failed: {'; '.join(errors)}"
        raise SandboxError(message) from exc
    try:
        try:
            process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            errors = [
                error
                for error in (
                    _stop_process(process),
                    _force_remove(docker_executable, container_name, output_bytes),
                )
                if error
            ]
            if errors:
                cleanup_error = "; ".join(errors)
        if _finish_streams(threads, cancel_readers):
            cleanup_error = "; ".join(
                error
                for error in (cleanup_error, "output reader threads did not stop")
                if error
            )
        reader_errors = [
            capture.error
            for capture in (stdout_capture, stderr_capture)
            if capture.error
        ]
        if reader_errors:
            cleanup_error = "; ".join(
                error for error in (cleanup_error, *reader_errors) if error
            )
        _close_streams(streams)
    except BaseException as exc:
        for cleanup_issue in (
            _stop_process(process),
            _force_remove(docker_executable, container_name, output_bytes),
        ):
            if cleanup_issue:
                exc.add_note(f"Sandbox cleanup failed: {cleanup_issue}")
        cancel_readers.set()
        if _finish_streams(threads, cancel_readers):
            exc.add_note("Sandbox output readers did not stop")
        _close_streams(streams)
        raise

    duration = time.monotonic() - started
    return SandboxResult(
        exit_code=None if timed_out else process.returncode,
        timed_out=timed_out,
        stdout=stdout_capture.text(errors="strict" if strict_stdout else "replace"),
        stderr=stderr_capture.text(),
        duration_seconds=duration,
        container_name=container_name,
        cleanup_error=cleanup_error,
        stdout_truncated=stdout_capture.truncated,
        stderr_truncated=stderr_capture.truncated,
    )


def run_sandbox(
    command: Sequence[str],
    *,
    files: Mapping[str, Path] | None = None,
    executable_files: Collection[str] | None = None,
    source_root: Path | None = None,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
    strict_stdout: bool = False,
) -> SandboxResult:
    """Run a command using the shared non-root sandbox API."""
    return _run_sandbox_impl(
        command,
        files=files,
        executable_files=executable_files,
        source_root=source_root,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
        readonly_snapshot=False,
        strict_stdout=strict_stdout,
    )


def _validate_writable_dirs(names: tuple[str, ...], files: Mapping[str, Path]) -> None:
    occupied = {path.split("/", 1)[0].casefold() for path in files}
    occupied.add("__specoracle__")
    if not isinstance(names, tuple):
        raise SandboxError("expected a tuple of writable directories")
    for name in names:
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,254}", name)
            or name.casefold() in occupied
        ):
            raise SandboxError(f"invalid or conflicting writable directory: {name!r}")
        _validate_staged_path(name)
        occupied.add(name.casefold())


def _run_sandbox_with_readonly_snapshot(
    command: Sequence[str],
    *,
    files: Mapping[str, Path],
    executable_files: Collection[str],
    source_root: Path,
    image: str,
    limits: SandboxLimits,
    docker_executable: str,
    source_roots: Sequence[str] = (),
    writable_dirs: tuple[str, ...] = (),
) -> SandboxResult:
    """Run project code after this module installs its trusted root launcher."""
    if not files:
        raise SandboxError("readonly snapshot requires a mode manifest")
    return _run_sandbox_impl(
        command,
        files=files,
        executable_files=executable_files,
        source_root=source_root,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
        readonly_snapshot=True,
        source_roots=source_roots,
        writable_dirs=writable_dirs,
    )


def _run_sandbox_impl(
    command: Sequence[str],
    *,
    files: Mapping[str, Path] | None = None,
    executable_files: Collection[str] | None = None,
    source_root: Path | None = None,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
    readonly_snapshot: bool = False,
    strict_stdout: bool = False,
    source_roots: Sequence[str] = (),
    writable_dirs: tuple[str, ...] = (),
) -> SandboxResult:
    """Stage *files* and run *command* inside a restricted container.

    ``files`` maps container-relative paths (for example ``impl.py``) to
    host files under *source_root*. Symlinks and paths outside that
    trusted root are rejected. The staged copies are the only host data
    visible to the container.
    """
    docker_executable = _resolve_docker_executable(docker_executable)
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise SandboxError("command must be a non-empty sequence of strings")

    # Validate all container names and the entire source set before creating
    # the host staging directory. Invalid package paths must have no host-side
    # filesystem effects.
    _validate_staging_request(files or {}, source_root)

    stage_root = Path(tempfile.mkdtemp(prefix="specoracle-stage-")).resolve()
    try:
        deadline = time.monotonic() + limits.timeout_seconds
        expected_executable_files = (
            executable_files if executable_files is not None else ()
        )
        _stage_files(stage_root, files or {}, source_root, expected_executable_files)
        executable_set = set(expected_executable_files)
        run_command = tuple(command)
        if (executable_files is not None or readonly_snapshot) and files:
            manifest_name = "__specoracle__/mode-manifest.json"
            if any(path.casefold() == manifest_name.casefold() for path in files):
                raise SandboxError("staged files collide with the mode manifest")
            manifest = {path: path in executable_set for path in files}
            if readonly_snapshot and (source_roots or writable_dirs):
                _validate_writable_dirs(writable_dirs, files)
                for root in source_roots:
                    _validate_staged_path(root)
                manifest_value: object = {
                    "files": manifest,
                    "source_roots": list(source_roots),
                    **({"writable_dirs": list(writable_dirs)} if writable_dirs else {}),
                }
            else:
                manifest_value = manifest
            manifest_bytes = json.dumps(manifest_value, separators=(",", ":")).encode(
                "utf-8"
            )
            if len(manifest_bytes) > MAX_MANIFEST_BYTES:
                raise SandboxError(
                    f"mode manifest exceeds size limit ({MAX_MANIFEST_BYTES} bytes)"
                )
            manifest_path = stage_root / manifest_name
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_bytes(manifest_bytes)
            run_command = (
                "python",
                "-I",
                "-S",
                "-c",
                _mode_restoring_launcher(readonly_snapshot=readonly_snapshot),
                *command,
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SandboxError("sandbox timeout expired during staging")
        container_name = _new_container_name()
        argv = build_docker_command(
            image=image,
            command=run_command,
            stage_dir=stage_root,
            container_name=container_name,
            limits=limits,
            docker_executable=docker_executable,
            allow_executable_tmpfs=bool(executable_set),
        )
        if readonly_snapshot:
            user_index = argv.index("--user")
            argv = (
                *argv[:user_index],
                "--user",
                "0",
                "--cap-add",
                "SETUID",
                "--cap-add",
                "SETGID",
                *argv[user_index + 2 :],
            )
        return _execute(
            argv,
            remaining,
            container_name,
            docker_executable,
            strict_stdout,
            limits.output_bytes,
        )
    finally:
        primary = sys.exception()
        try:
            shutil.rmtree(stage_root)
        except OSError as exc:
            if primary is None:
                raise SandboxError(f"Sandbox staging cleanup failed: {exc}") from exc
            primary.add_note(f"Sandbox staging cleanup failed: {exc}")
