"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Sequence

from .sandbox import (
    DEFAULT_IMAGE,
    MAX_MANIFEST_BYTES,
    MAX_STAGED_FILES,
    MAX_STAGED_TOTAL_BYTES,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    _validate_staged_path,
    _run_sandbox_with_readonly_snapshot as run_sandbox,
)


class ProjectRunError(ValueError):
    """A committed project snapshot cannot be prepared safely."""


MAX_SNAPSHOT_FILES = MAX_STAGED_FILES - 1
MAX_SNAPSHOT_TOTAL_BYTES = MAX_STAGED_TOTAL_BYTES
MAX_LS_TREE_BYTES = 16 * 1024 * 1024
MAX_LOCKFILE_BYTES = 1 * 1024 * 1024
MAX_DEPENDENCY_PARSE_BYTES = 1 * 1024 * 1024
MAX_DEPENDENCY_LINES = 20_000
_MAJOR_MINOR_RE = re.compile(r"^\d+\.\d+$")
_RUNTIME_VERSION_RE = re.compile(
    r"^\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?(?:\.post\d+)?(?:\.dev\d+)?(?:\+[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?$"
)
_EXACT_DEPENDENCY_MANIFESTS = frozenset(
    {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "pipfile",
        "pipfile.lock",
        "poetry.lock",
        "uv.lock",
        "pdm.lock",
        "requirements.txt",
        "requirements.lock",
        "requirements.in",
        "manifest.in",
    }
)
_MANIFEST_NAME_RE = re.compile(
    r"^(?:requirements.*\.(?:txt|in)|constraints.*\.(?:txt|in)|conda(?:[._-].*)?\.ya?ml|environment(?:[._-].*)?\.ya?ml)$",
    re.IGNORECASE,
)
_PIP_COMMENT_RE = re.compile(r"(^|\s+)#.*$")
_PIP_ENV_VAR_RE = re.compile(r"\$\{[A-Z0-9_]+\}")
_PIP_ENCODING_RE = re.compile(rb"coding[:=]\s*([-\w.]+)")
_PIP_LONG_OPTIONS = {
    "--index-url": True,
    "--pypi-url": True,
    "--extra-index-url": True,
    "--no-index": False,
    "--editable": True,
    "--find-links": True,
    "--no-binary": True,
    "--only-binary": True,
    "--prefer-binary": False,
    "--require-hashes": False,
    "--no-require-hashes": False,
    "--all-releases": True,
    "--only-final": True,
    "--pre": False,
    "--trusted-host": True,
    "--use-feature": True,
    "--global-option": True,
    "--hash": True,
    "--config-settings": True,
}
_PIP_SHORT_VALUE_OPTIONS = ("-i", "-e", "-f", "-C")


def _selected_lock_format(content: bytes) -> str | None:
    """Identify a selected lock format from logical dependency directives."""
    try:
        meaningful = _pip_logical_lines(content)
    except (LookupError, UnicodeDecodeError, ProjectRunError):
        return None
    if not meaningful:
        return None
    if all(_is_pip_logical_line(line) for line in meaningful):
        return "pip"
    if any(
        line.startswith(("{", "[", "version:", "- name:", "package:", "dependencies:"))
        for line in meaningful
    ):
        return "other"
    return None


def _pip_logical_lines(content: bytes) -> list[str]:
    """Return uncommented, nonempty logical lines using pip continuation rules."""
    if len(content) > MAX_DEPENDENCY_PARSE_BYTES:
        raise ProjectRunError("dependency manifest exceeds parser byte limit")
    physical_lines = _decode_pip_requirement_file(content).splitlines()
    if len(physical_lines) > MAX_DEPENDENCY_LINES:
        raise ProjectRunError("dependency manifest exceeds parser line limit")
    logical_lines: list[str] = []
    continued = ""
    for physical_line in physical_lines:
        if physical_line.lstrip().startswith("#"):
            logical_lines.append(continued + (" " if continued else "") + physical_line)
            continued = ""
            continue
        if physical_line.endswith("\\"):
            continued += physical_line.strip("\\")
            continue
        logical_lines.append(continued + physical_line)
        continued = ""
    if continued:
        logical_lines.append(continued)
    return [
        cleaned
        for raw_line in logical_lines
        if (cleaned := _PIP_COMMENT_RE.sub("", raw_line).strip())
    ]


def _is_pip_logical_line(line: str) -> bool:
    """Recognize the requirement and option forms accepted by traversal."""
    if line.startswith(("'", '"')):
        try:
            tokens = shlex.split(line, comments=False, posix=True)
        except ValueError:
            return False
        if len(tokens) != 1:
            return False
        line = tokens[0]
    if not line.startswith(("-", "$")):
        return bool(
            re.match(
                r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[^\]]+\])?\s*(?:===|==|~=|!=|<=|>=|<|>|@|;)",
                line,
            )
        ) or bool(re.match(r"^https?://\S+$", line))
    try:
        tokens = shlex.split(line, comments=False, posix=True)
    except ValueError:
        return False
    if not tokens:
        return False
    try:
        _pip_include_references(tokens)
    except ProjectRunError:
        return False
    first = tokens[0]
    name, equals, _ = first.partition("=")
    if name in {"-r", "-c", "--requirement", "--constraint"}:
        return bool(equals) or len(tokens) > 1
    if name.startswith("--requirem") and "--requirement".startswith(name):
        return bool(equals) or len(tokens) > 1
    if name.startswith("--cons") and "--constraint".startswith(name):
        return bool(equals) or len(tokens) > 1
    if name.startswith("--"):
        candidates = [known for known in _PIP_LONG_OPTIONS if known.startswith(name)]
        if name.startswith("--requirement") or name.startswith("--constraint"):
            return (
                bool(candidates)
                or name.startswith("--requirem")
                or name.startswith("--cons")
            )
        return len(candidates) == 1 and (
            bool(equals) or not _PIP_LONG_OPTIONS[candidates[0]] or len(tokens) > 1
        )
    if first.startswith(("-r", "-c")):
        return len(first) > 2 or len(tokens) > 1
    if first == "-e":
        return len(tokens) > 1
    return any(
        first == option or first.startswith(option)
        for option in _PIP_SHORT_VALUE_OPTIONS
    )


def _pip_include_references(tokens: Sequence[str]) -> list[tuple[str, str]]:
    """Return (kind, path) pairs using pip's option ordering and abbreviations."""
    references: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        option = tokens[index]
        name, equals, value = option.partition("=")
        requirement = (
            name in {"-r", "--requirement"}
            or (name.startswith("--") and "--requirement".startswith(name))
            or (name.startswith("-r") and len(name) > 2)
        )
        constraint = (
            name in {"-c", "--constraint"}
            or (name.startswith("--") and "--constraint".startswith(name))
            or (name.startswith("-c") and len(name) > 2)
        )
        kind = "requirement" if requirement else "constraint" if constraint else None
        if kind is not None:
            if option.startswith(("-r=", "-c=")):
                value = option[2:]
            elif name in {"-r", "-c", "--requirement", "--constraint"} or (
                name.startswith("--") and not equals
            ):
                index += 1
                if index >= len(tokens):
                    value = ""
                else:
                    value = tokens[index]
            elif not equals:
                value = name[2:]
            references.append((kind, value))
        elif option.startswith("--"):
            candidates = (
                [name]
                if name in _PIP_LONG_OPTIONS
                else [known for known in _PIP_LONG_OPTIONS if known.startswith(name)]
            )
            if len(candidates) != 1:
                raise ProjectRunError("dependency include cannot be verified")
            if _PIP_LONG_OPTIONS[candidates[0]] and not equals:
                index += 1
                if index >= len(tokens):
                    raise ProjectRunError("dependency include cannot be verified")
        elif option in _PIP_SHORT_VALUE_OPTIONS:
            index += 1
            if index >= len(tokens):
                raise ProjectRunError("dependency include cannot be verified")
        index += 1
    return references


def _decode_pip_requirement_file(content: bytes) -> str:
    """Decode a local requirements file using pip's encoding declarations."""
    if content.startswith(b"\xef\xbb\xbf"):
        return content.decode("utf-8-sig")
    if content.startswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        return content.decode("utf-32")
    if content.startswith((b"\xfe\xff", b"\xff\xfe")):
        return content.decode("utf-16")
    encoding = "utf-8-sig"
    for line in content.split(b"\n", 2)[:2]:
        if line.startswith(b"#"):
            match = _PIP_ENCODING_RE.search(line)
            if match is not None:
                encoding = match.group(1).decode("ascii")
                break
    return content.decode(encoding)


@dataclass(frozen=True)
class ProjectRun:
    """Reproducibility metadata and the project's sandbox result.

    Note: ``import_origins`` and runtime ``python_version`` are currently
    process-reported by the pytest plugin running inside the same
    project-controlled Python process as the tests. They are not
    independently verified provenance against adversarial project code.
    """

    revision: str
    trusted_revision: str
    image: str
    image_digest: str | None
    lockfile_digest: str | None
    python_version: str
    python_version_verified: bool
    command: tuple[str, ...]
    lockfile: str
    import_origins: tuple[tuple[str, str], ...]
    limits: SandboxLimits
    status: str
    reason: str | None
    result: SandboxResult | None


def _git(repo: Path, *args: str) -> bytes:
    return _git_read_bounded(repo, *args, max_bytes=64 * 1024)


def _git_environment() -> dict[str, str]:
    """Keep ambient Git repository redirects and replacement refs out of reads."""
    import os

    environment = os.environ.copy()
    for name in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_GRAFT_FILE",
    ):
        environment.pop(name, None)
    environment["GIT_NO_REPLACE_OBJECTS"] = "1"
    return environment


def _revision(repo: Path, revision: str) -> str:
    if not revision or revision.startswith("-"):
        raise ProjectRunError("revision must identify a committed Git tree")
    return (
        _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    )


def _python_version_matches(expected: str, actual: str) -> bool:
    """Compare an expected Python version pin against a runtime version string.

    A ``major.minor`` specifier (such as the default ``"3.12"``) matches that
    exact value or any ``major.minor.*`` patch/prerelease version. A more
    specific pin (such as ``"3.12.3"``) requires an exact match.
    """
    if _MAJOR_MINOR_RE.fullmatch(expected) is not None:
        return actual == expected or actual.startswith(f"{expected}.")
    return actual == expected


def _abort_process(
    proc: subprocess.Popen[bytes], windows_job: _WindowsKillJob | None
) -> None:
    _kill_process_tree(proc, windows_job)


def _start_git_guards(
    proc: subprocess.Popen[bytes],
    timeout_seconds: float = 60,
    windows_job: _WindowsKillJob | None = None,
) -> tuple[threading.Timer, threading.Event, bytearray, threading.Thread | None]:
    timed_out = threading.Event()
    stderr_bytes = bytearray()

    def kill_at_deadline() -> None:
        timed_out.set()
        _kill_process_tree(proc, windows_job)

    def drain_stderr() -> None:
        stream = getattr(proc, "stderr", None)
        if stream is None:
            return
        while chunk := stream.read(65536):
            remaining = 4096 - len(stderr_bytes)
            if remaining > 0:
                stderr_bytes.extend(chunk[:remaining])

    timer = threading.Timer(timeout_seconds, kill_at_deadline)
    stderr_stream = getattr(proc, "stderr", None)
    thread = None
    if stderr_stream is not None:
        thread = threading.Thread(target=drain_stderr, daemon=True)
        thread.start()
    timer.start()
    return timer, timed_out, stderr_bytes, thread


def _git_read_bounded(
    repo: Path,
    *args: str,
    max_bytes: int,
    limit_message: str | None = None,
    returncode_out: list[int] | None = None,
    on_chunk: Any | None = None,
) -> bytes:
    if max_bytes < 0:
        raise ProjectRunError(
            limit_message or f"git output exceeds byte limit ({max_bytes})"
        )
    try:
        if sys.platform == "win32":
            proc = subprocess.Popen(
                ["git", "-C", str(repo), *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_git_environment(),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000004,
            )
        else:
            proc = subprocess.Popen(
                ["git", "-C", str(repo), *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_git_environment(),
                start_new_session=True,
            )
    except OSError as exc:
        raise ProjectRunError(f"git command failed: {args[0]}") from exc
    assert proc.stdout is not None
    stdout = proc.stdout
    try:
        windows_job = _windows_kill_job(proc)
    except OSError as exc:
        _kill_process_tree(proc)
        raise ProjectRunError("could not establish Git process-tree cleanup") from exc
    if sys.platform == "win32" and windows_job is not None:
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.argtypes = [ctypes.c_void_p]
        ntdll.NtResumeProcess.restype = ctypes.c_long
        status = ntdll.NtResumeProcess(getattr(proc, "_handle"))
        if status < 0:
            _kill_process_tree(proc, windows_job)
            raise ProjectRunError("could not start isolated Git process")
    timer, timed_out, stderr_bytes, stderr_thread = _start_git_guards(
        proc, windows_job=windows_job
    )
    messages: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)
    stop_reader = threading.Event()

    def send_message(kind: str, value: object) -> None:
        while not stop_reader.is_set():
            try:
                messages.put((kind, value), timeout=0.1)
                return
            except queue.Full:
                continue

    def drain_stdout() -> None:
        try:
            while chunk := stdout.read(65536):
                send_message("chunk", chunk)
            send_message("done", b"")
        except OSError as exc:
            send_message("error", exc)

    stdout_thread = threading.Thread(target=drain_stdout, daemon=True)
    stdout_thread.start()
    chunks: list[bytes] = []
    total = 0
    deadline = time.monotonic() + 60
    try:
        while True:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                _kill_process_tree(proc, windows_job)
                raise ProjectRunError(
                    f"git command failed: {args[0]} (deadline exceeded)"
                )
            try:
                kind, value = messages.get(timeout=remaining_time)
            except queue.Empty as exc:
                _kill_process_tree(proc, windows_job)
                raise ProjectRunError(
                    f"git command failed: {args[0]} (deadline exceeded)"
                ) from exc
            if kind == "done":
                break
            if kind == "error":
                _kill_process_tree(proc, windows_job)
                if isinstance(value, BaseException):
                    raise ProjectRunError(f"git command failed: {args[0]}") from value
                raise ProjectRunError(f"git command failed: {args[0]}")
            chunk = value
            assert isinstance(chunk, bytes)
            total += len(chunk)
            if total > max_bytes:
                _abort_process(proc, windows_job)
                raise ProjectRunError(
                    limit_message or f"git output exceeds byte limit ({max_bytes})"
                )
            if on_chunk is not None:
                try:
                    on_chunk(chunk)
                except ProjectRunError:
                    _abort_process(proc, windows_job)
                    raise
            chunks.append(chunk)
        returncode = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
    except (OSError, subprocess.TimeoutExpired) as exc:
        _kill_process_tree(proc, windows_job)
        raise ProjectRunError(f"git command failed: {args[0]}") from exc
    finally:
        timer.cancel()
        stop_reader.set()
        stdout_thread.join(timeout=1)
        if not stdout_thread.is_alive():
            stdout.close()
        if stderr_thread is not None:
            stderr_thread.join(timeout=1)
            if stderr_thread.is_alive():
                _kill_process_tree(proc, windows_job)
                stderr_thread.join(timeout=1)
        stderr_stream = getattr(proc, "stderr", None)
        if stderr_stream is not None and (
            stderr_thread is None or not stderr_thread.is_alive()
        ):
            stderr_stream.close()
        if os.name != "nt" and proc.poll() is not None:
            _kill_process_tree(proc, windows_job)
        _close_windows_kill_job(windows_job)
    if timed_out.is_set():
        raise ProjectRunError(f"git command failed: {args[0]} (deadline exceeded)")
    if returncode_out is not None:
        returncode_out.append(returncode)
    if returncode and returncode_out is None:
        detail = stderr_bytes.decode(errors="replace").strip()
        raise ProjectRunError(f"git {args[0]} failed: {detail}")
    return b"".join(chunks)


class _WindowsKillJob:
    def __init__(self, kernel32: Any, handle: object) -> None:
        self.kernel32 = kernel32
        self.handle: object | None = handle
        self.lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            if self.handle is None:
                return
            handle = self.handle
            self.handle = None
        self.kernel32.CloseHandle(handle)


def _windows_kill_job(proc: subprocess.Popen[bytes]) -> _WindowsKillJob | None:
    """Assign Git to a kill-on-close Job Object so exited parents leave no children."""
    if sys.platform != "win32":
        return None
    process_handle = getattr(proc, "_handle", None)
    if process_handle is None:
        return None
    from ctypes import wintypes

    class BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimit),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.INT,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "could not create Git job object")
    limits = ExtendedLimit()
    limits.BasicLimitInformation.LimitFlags = (
        0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    if not kernel32.SetInformationJobObject(
        job, 9, ctypes.byref(limits), ctypes.sizeof(limits)
    ) or not kernel32.AssignProcessToJobObject(job, process_handle):
        error = ctypes.get_last_error()
        kernel32.CloseHandle(job)
        raise OSError(error, "could not isolate Git process tree")
    return _WindowsKillJob(kernel32, job)


def _close_windows_kill_job(job: _WindowsKillJob | None) -> None:
    if job is None:
        return
    job.close()


def _kill_process_tree(
    proc: subprocess.Popen[bytes], windows_job: _WindowsKillJob | None = None
) -> None:
    """Stop Git and descendants that may keep its output pipes open."""
    pid = getattr(proc, "pid", None)
    if sys.platform == "win32":
        _close_windows_kill_job(windows_job)
    elif pid is not None:
        kill_group = getattr(os, "killpg", None)
        kill_signal = getattr(signal, "SIGKILL", signal.SIGTERM)
        if kill_group is None:
            kill_group = os.kill
        try:
            kill_group(pid, kill_signal)
        except OSError:
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _parse_ls_tree_entry(entry: bytes) -> tuple[str, str, str, int] | None:
    try:
        metadata, raw_path = entry.split(b"\t", 1)
        fields = metadata.decode("ascii").split()
    except (ValueError, UnicodeDecodeError) as exc:
        raise ProjectRunError("unexpected git ls-tree entry format") from exc
    if len(fields) != 4:
        raise ProjectRunError("unexpected git ls-tree entry format")
    mode, kind, blob, raw_size = fields
    path = raw_path.decode("utf-8", errors="surrogateescape")
    if kind == "commit":
        raise ProjectRunError("submodules are unsupported in project snapshots")
    if kind != "blob":
        return None
    if mode == "120000":
        raise ProjectRunError(f"symlink is unsupported in project snapshot: {path}")
    if mode not in {"100644", "100755"}:
        raise ProjectRunError(f"unsupported Git file mode for {path}")
    if not raw_size.isdigit() or not raw_path:
        raise ProjectRunError(f"invalid Git blob size for {path}")
    return mode, blob, path, int(raw_size)


def _list_tree_entries(
    repo: Path,
    revision: str,
    *,
    max_files: int,
    max_total_bytes: int,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> list[tuple[str, str, str]]:
    pending: list[tuple[str, str, str]] = []
    file_count = 0
    declared_bytes = 0

    def handle_entry(entry: bytes) -> None:
        nonlocal file_count, declared_bytes
        if not entry:
            return
        parsed = _parse_ls_tree_entry(entry)
        if parsed is None:
            return
        mode, blob, path, blob_size = parsed
        file_count += 1
        if file_count > max_files:
            raise ProjectRunError(f"project snapshot exceeds file limit ({max_files})")
        declared_bytes += blob_size
        if declared_bytes > max_total_bytes:
            raise ProjectRunError(
                f"project snapshot exceeds byte limit ({max_total_bytes})"
            )
        pending.append((mode, blob, path))

    buffered = bytearray()

    def consume(chunk: bytes) -> None:
        buffered.extend(chunk)
        while (separator := buffered.find(b"\0")) >= 0:
            entry = bytes(buffered[:separator])
            del buffered[: separator + 1]
            handle_entry(entry)

    consumed_stream = False

    def consume_chunk(chunk: bytes) -> None:
        nonlocal consumed_stream
        consumed_stream = True
        consume(chunk)

    listing = _git_read_bounded(
        repo,
        "ls-tree",
        "-rzl",
        "--full-tree",
        revision,
        max_bytes=max_listing_bytes,
        limit_message=(
            f"project snapshot listing exceeds byte limit ({max_listing_bytes})"
        ),
        on_chunk=consume_chunk,
    )
    # Compatibility with controlled callers that replace the Git reader in tests.
    if listing and not consumed_stream:
        consume(listing)
    if buffered:
        raise ProjectRunError("git ls-tree returned an unterminated entry")
    return pending


def _tree(
    repo: Path,
    revision: str,
    executable_paths: set[str] | None = None,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> dict[str, bytes]:
    # Keep the injectable bounded reader as the single listing seam for tests
    # and callers that supply controlled Git output.
    pending = _list_tree_entries(
        repo, revision, max_files=max_files, max_total_bytes=max_total_bytes,
        max_listing_bytes=max_listing_bytes,
    )
    from specoracle.extract.snapshot import SnapshotError, read_snapshot

    try:
        snapshot = read_snapshot(repo, revision, max_files=max_files,
                                 max_total_bytes=max_total_bytes,
                                 max_listing_bytes=max_listing_bytes)
    except SnapshotError as exc:
        # A synthetic listing may be provided by a caller replacing the legacy
        # reader. In that case consume it using the same shared batch reader.
        if pending:
            files = {}
            actual = 0
            for mode, oid, path in pending:
                content = _git_read_bounded(repo, "cat-file", "blob", oid,
                    max_bytes=max_total_bytes - actual,
                    limit_message=f"project snapshot exceeds byte limit ({max_total_bytes})")
                actual += len(content)
                files[path] = content
                if mode == "100755" and executable_paths is not None:
                    executable_paths.add(path)
            return files
        raise ProjectRunError(str(exc)) from exc
    if snapshot.unsupported:
        path, _mode, reason = snapshot.unsupported[0]
        raise ProjectRunError(f"{reason} is unsupported in project snapshot: {path}")
    if executable_paths is not None:
        executable_paths.update(snapshot.executable)
    return snapshot.files


def _is_dependency_manifest(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1].casefold()
    if name in _EXACT_DEPENDENCY_MANIFESTS:
        return True
    if _MANIFEST_NAME_RE.fullmatch(name) is not None:
        return True
    return (
        name.startswith(("requirements", "constraints"))
        and name.endswith((".txt", ".in"))
    ) or (
        len(parts) >= 2
        and parts[-2].casefold() in {"requirements", "constraints"}
        and name.endswith((".txt", ".in"))
    )


def _dependency_inputs(
    files: dict[str, bytes], extra_pip_inputs: Sequence[str] = ()
) -> set[str]:
    """Include direct requirement/constraint files referenced by known inputs."""
    selected = set(extra_pip_inputs) & files.keys()
    found = (
        selected
        if extra_pip_inputs
        else {path for path in files if _is_dependency_manifest(path)}
    )
    found.update(selected)
    pending = [path for path in found if _is_pip_input(path) or path in selected]
    queued = set(pending)
    while pending:
        current = pending.pop()
        if current not in files:
            continue
        try:
            logical_lines = _pip_logical_lines(files[current])
        except (LookupError, UnicodeDecodeError, ProjectRunError) as exc:
            raise ProjectRunError(
                f"dependency manifest cannot be parsed: {current}"
            ) from exc
        for raw_line in logical_lines:
            line = raw_line
            # Requirement specifiers and direct references are not option lines.
            # In particular, a URL apostrophe must not be parsed as shell quoting.
            if not line.startswith(("-", "$")):
                continue
            # Editable VCS requirements commonly use environment placeholders
            # in their URL. They are not local include paths to resolve.
            if line.startswith(("-e ", "-e\t", "--editable ", "--editable\t")):
                continue
            if line.startswith("--editable=") or (
                line.startswith("-e") and len(line) > 2 and not line[2].isspace()
            ):
                editable_value = (
                    line.split("=", 1)[1]
                    if line.startswith("--editable=")
                    else line[2:].removeprefix("=")
                )
                if editable_value.startswith(("git+", "hg+", "svn+", "bzr+")):
                    continue
            if line.startswith(("'", '"')):
                try:
                    quoted_tokens = shlex.split(line, comments=False, posix=True)
                except ValueError as exc:
                    raise ProjectRunError(
                        f"dependency manifest cannot be parsed: {current}"
                    ) from exc
                if len(quoted_tokens) == 1:
                    quoted_option = quoted_tokens[0]
                    option_name, separator, editable_value = quoted_option.partition(
                        "="
                    )
                    if (
                        option_name.startswith("--")
                        and "--editable".startswith(option_name)
                        and separator
                        and editable_value.startswith(("git+", "hg+", "svn+", "bzr+"))
                    ):
                        continue
            try:
                tokens = shlex.split(line, comments=False, posix=True)
            except ValueError as exc:
                raise ProjectRunError(
                    f"dependency manifest cannot be parsed: {current}"
                ) from exc
            if not tokens:
                continue
            if tokens[0].startswith("$") and _PIP_ENV_VAR_RE.search(tokens[0]):
                raise ProjectRunError(
                    f"dependency include cannot be verified: {current}"
                )
            first_option = tokens[0].partition("=")[0]
            if (
                not tokens[0].startswith("-")
                or tokens[0].startswith("-e")
                or first_option.startswith("--")
                and len(first_option) > 3
                and "--editable".startswith(first_option)
            ):
                continue
            requirement_references: list[str] = []
            constraint_references: list[str] = []
            editable_requirement = False
            missing_include_value = False
            index = 0
            while index < len(tokens):
                option = tokens[index]
                if option in {"-r", "--requirement", "-c", "--constraint"}:
                    index += 1
                    if index >= len(tokens):
                        missing_include_value = True
                        break
                    target = (
                        requirement_references
                        if option in {"-r", "--requirement"}
                        else constraint_references
                    )
                    target.append(tokens[index])
                elif option.startswith(("--requirement=", "--constraint=")):
                    target = (
                        requirement_references
                        if option.startswith("--requirement=")
                        else constraint_references
                    )
                    target.append(option.split("=", 1)[1])
                elif option.startswith("--requirem") and "--requirement".startswith(
                    option.split("=", 1)[0]
                ):
                    if "=" not in option:
                        index += 1
                        if index >= len(tokens):
                            missing_include_value = True
                            break
                        requirement_references.append(tokens[index])
                    else:
                        requirement_references.append(option.split("=", 1)[1])
                elif option.startswith("--cons") and "--constraint".startswith(
                    option.split("=", 1)[0]
                ):
                    if "=" not in option:
                        index += 1
                        if index >= len(tokens):
                            missing_include_value = True
                            break
                        constraint_references.append(tokens[index])
                    else:
                        constraint_references.append(option.split("=", 1)[1])
                elif option.startswith("--require") and not option.startswith(
                    "--require-"
                ):
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
                elif option.startswith("--cons"):
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
                elif option.startswith(("-r", "-c")) and len(option) > 2:
                    target = (
                        requirement_references
                        if option.startswith("-r")
                        else constraint_references
                    )
                    target.append(option[2:])
                else:
                    option_name, equals, _ = option.partition("=")
                    if option_name.startswith("--"):
                        candidates = (
                            [option_name]
                            if option_name in _PIP_LONG_OPTIONS
                            else [
                                known
                                for known in _PIP_LONG_OPTIONS
                                if known.startswith(option_name)
                            ]
                        )
                        if len(candidates) != 1:
                            raise ProjectRunError(
                                f"dependency include cannot be verified: {current}"
                            )
                        if candidates[0] == "--editable":
                            editable_requirement = True
                        if not _PIP_LONG_OPTIONS[candidates[0]] and equals:
                            raise ProjectRunError(
                                f"dependency include cannot be verified: {current}"
                            )
                        if _PIP_LONG_OPTIONS[candidates[0]] and not equals:
                            index += 1
                            if index >= len(tokens):
                                raise ProjectRunError(
                                    f"dependency include cannot be verified: {current}"
                                )
                    elif option in _PIP_SHORT_VALUE_OPTIONS:
                        if option == "-e":
                            editable_requirement = True
                        index += 1
                        if index >= len(tokens):
                            raise ProjectRunError(
                                f"dependency include cannot be verified: {current}"
                            )
                    elif option.startswith(_PIP_SHORT_VALUE_OPTIONS):
                        if option.startswith("-e"):
                            editable_requirement = True
                    elif option.startswith("-"):
                        raise ProjectRunError(
                            f"dependency include cannot be verified: {current}"
                        )
                index += 1
            # Reuse the classifier's parser for the actual local include closure.
            # This also recognizes abbreviated pip options after other options.
            try:
                include_pairs = _pip_include_references(tokens)
            except ProjectRunError as exc:
                raise ProjectRunError(
                    f"dependency include cannot be verified: {current}"
                ) from exc
            if missing_include_value and not editable_requirement:
                raise ProjectRunError(
                    f"dependency include cannot be verified: {current}"
                )
            requirement_values = [
                value for kind, value in include_pairs if kind == "requirement"
            ]
            constraint_values = [
                value for kind, value in include_pairs if kind == "constraint"
            ]
            references = (
                []
                if editable_requirement
                else requirement_values[:1] or constraint_values[:1]
            )
            for reference in references:
                if not reference:
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
            for reference in references:
                if (
                    "\\" in reference
                    or "\x00" in reference
                    or "://" in reference
                    or reference.startswith(("/", "~"))
                    or "$" in reference
                    or "%" in reference
                ):
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
                parts = list(PurePosixPath(current).parent.parts)
                for component in reference.split("/"):
                    if component in {"", "."}:
                        continue
                    if component == "..":
                        if not parts:
                            raise ProjectRunError(
                                f"dependency include escapes snapshot: {current}"
                            )
                        parts.pop()
                    else:
                        parts.append(component)
                candidate = "/".join(parts)
                try:
                    normalized = _validate_staged_path(candidate).as_posix()
                except SandboxError as exc:
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    ) from exc
                if normalized not in files:
                    raise ProjectRunError(
                        f"dependency include is missing from snapshot: {normalized}"
                    )
                found.add(normalized)
                if normalized not in queued:
                    pending.append(normalized)
                    queued.add(normalized)
    return found


def _is_pip_input(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1].casefold()
    return (
        name == "requirements.lock"
        or name.startswith(("requirements", "constraints"))
        and name.endswith((".txt", ".in"))
    ) or (
        len(parts) >= 2
        and parts[-2].casefold() in {"requirements", "constraints"}
        and name.endswith((".txt", ".in"))
    )


def _normalize_source_roots(source_roots: Sequence[str]) -> tuple[str, ...]:
    if isinstance(source_roots, (str, bytes)):
        raise ProjectRunError("source_roots must be a sequence of paths")
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in source_roots:
        if type(raw) is not str or not raw or "\\" in raw or "\x00" in raw:
            raise ProjectRunError("source_roots must contain relative POSIX paths")
        if raw.startswith("/") or raw.endswith("/"):
            raise ProjectRunError(f"invalid source root path: {raw}")
        try:
            _validate_staged_path(raw)
        except SandboxError as exc:
            raise ProjectRunError(str(exc)) from exc
        folded = raw.casefold()
        if folded == "__specoracle__" or folded.startswith("__specoracle__/"):
            raise ProjectRunError("source root cannot use __specoracle__ namespace")
        if raw not in seen:
            seen.add(raw)
            normalized.append(raw)
    return tuple(normalized)


def _is_expected_module_origin(
    name: str,
    origin: str,
    paths: dict[str, bytes] | frozenset[str] | set[str],
    source_roots: Sequence[str] = (),
) -> bool:
    if origin not in paths:
        return False
    module_path = name.replace(".", "/")
    bases = (module_path, *(f"{root}/{module_path}" for root in source_roots))
    return any(origin in {base + ".py", base + "/__init__.py"} for base in bases)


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
    returncode: list[int] = []
    _git_read_bounded(
        repo,
        "merge-base",
        "--is-ancestor",
        ancestor,
        revision,
        max_bytes=0,
        returncode_out=returncode,
    )
    if returncode == [0]:
        return True
    if returncode == [1]:
        return False
    raise ProjectRunError("git merge-base failed")


def _run_digest(image: str, docker_executable: str) -> str | None:
    from .sandbox import _resolve_image_id

    return _resolve_image_id(image, docker_executable)


def _image_lock_digest(image: str, docker_executable: str) -> str | None:
    """Read the reviewer image's declared external lock digest label."""
    from .sandbox import _resolve_docker_executable

    executable = _resolve_docker_executable(docker_executable)
    try:
        result = subprocess.run(
            [
                executable,
                "image",
                "inspect",
                "--format",
                "{{json .Config.Labels}}",
                image,
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    try:
        labels = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(labels, dict):
        return None
    value = labels.get("org.specoracle.requirements-lock-sha256")
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdef" for char in value)
    ):
        return None
    return f"sha256:{value}"


_EVIDENCE_MARKER = "__SPECO_PROJECT_EVIDENCE__"


def _pytest_evidence_plugin(
    expected_imports: Sequence[str],
    files: dict[str, bytes],
    *,
    source_roots: Sequence[str] = (),
) -> str:
    """Build a pytest plugin that reports import origins, Python version, and count.

    Because this plugin runs inside the same project-controlled pytest process
    as untrusted tests, its output is process-reported diagnostic evidence, not
    independently verified provenance.
    """
    names = tuple(expected_imports)
    if len(set(names)) != len(names) or any(
        type(name) is not str
        or not name
        or any(not part.isidentifier() for part in name.split("."))
        for name in names
    ):
        raise ProjectRunError("expected_imports must contain unique module names")
    roots = _normalize_source_roots(source_roots)
    return (
        "import json,pathlib,platform,sys\n"
        f"_names={names!r}\n"
        f"_paths=frozenset({tuple(files)!r})\n"
        f"_roots={roots!r}\n"
        f"_marker={_EVIDENCE_MARKER!r}\n"
        "_calls={}; _executed=0; _collection_failed=False\n"
        "def pytest_runtest_logreport(report):\n"
        " global _executed\n"
        " if report.when=='call': _calls[report.nodeid]=report.outcome\n"
        " elif report.when=='teardown' and report.nodeid in _calls and report.outcome!='skipped' and _calls[report.nodeid] in ('passed','failed'): _executed+=1\n"
        "def pytest_collectreport(report):\n"
        " global _collection_failed\n"
        " if report.failed: _collection_failed=True\n"
        "def pytest_sessionfinish(session, exitstatus):\n"
        " root=pathlib.Path(__file__).resolve().parents[1]; found=[]\n"
        " for name in _names:\n"
        "  module=sys.modules.get(name)\n"
        "  if module is None: raise RuntimeError('expected module was not loaded during tests: '+name)\n"
        "  origin=getattr(module,'__file__',None)\n"
        "  if not origin: raise RuntimeError('module has no file origin: '+name)\n"
        "  rel=pathlib.Path(origin).resolve().relative_to(root).as_posix()\n"
        "  base=name.replace('.','/')\n"
        "  bases=(base,)+tuple(r+'/'+base for r in _roots)\n"
        "  if rel not in _paths or not any(rel==b+'.py' or rel==b+'/__init__.py' for b in bases): raise RuntimeError('wrong import origin: '+name+'='+rel)\n"
        "  found.append([name,rel])\n"
        " data={'imports':found,'python_version':platform.python_version(),'executed_tests':_executed,'collection_failed':_collection_failed}\n"
        " sys.__stdout__.write('\\n'+_marker+json.dumps(data,separators=(',',':'))+'\\n'); sys.__stdout__.flush()\n"
    )


def _read_pytest_evidence(
    stdout: str,
    expected_imports: Sequence[str],
    files: dict[str, bytes],
    *,
    source_roots: Sequence[str] = (),
) -> tuple[tuple[tuple[str, str], ...], str]:
    """Parse process-reported runtime evidence emitted by pytest stdout."""
    roots = _normalize_source_roots(source_roots)
    matches = [
        line[len(_EVIDENCE_MARKER) :]
        for line in stdout.splitlines()
        if line.startswith(_EVIDENCE_MARKER)
    ]
    if len(matches) != 1:
        raise ProjectRunError("pytest process did not emit unique runtime evidence")
    try:
        raw = json.loads(matches[0], object_pairs_hook=_unique_json_pairs)
    except (ValueError, RecursionError) as exc:
        raise ProjectRunError(
            "pytest process emitted invalid runtime evidence"
        ) from exc
    if type(raw) is not dict or set(raw) != {
        "imports",
        "python_version",
        "executed_tests",
        "collection_failed",
    }:
        raise ProjectRunError("pytest process emitted invalid runtime evidence")
    origins_raw = raw["imports"]
    if type(origins_raw) is not list or any(
        type(item) is not list
        or len(item) != 2
        or not all(type(part) is str for part in item)
        for item in origins_raw
    ):
        raise ProjectRunError("pytest process emitted invalid runtime evidence")
    origins = tuple((item[0], item[1]) for item in origins_raw)
    if {name for name, _ in origins} != set(expected_imports) or len(origins) != len(
        expected_imports
    ):
        raise ProjectRunError("pytest process omitted expected import evidence")
    for name, origin in origins:
        if not _is_expected_module_origin(name, origin, files, roots):
            raise ProjectRunError("pytest process reported an import outside snapshot")
    version = raw["python_version"]
    if type(version) is not str or _RUNTIME_VERSION_RE.fullmatch(version) is None:
        raise ProjectRunError("pytest process emitted invalid Python version")
    if type(raw["collection_failed"]) is not bool:
        raise ProjectRunError("pytest process emitted invalid runtime evidence")
    if raw["collection_failed"]:
        raise ProjectRunError("pytest collection reported errors")
    executed_tests = raw["executed_tests"]
    if type(executed_tests) is not int or executed_tests < 0:
        raise ProjectRunError("pytest process emitted invalid executed-test count")
    if executed_tests == 0:
        raise ProjectRunError("pytest process executed no tests")
    return origins, version


def _unique_json_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def run_project_tests(
    repo: Path,
    revision: str,
    *,
    command: Sequence[str],
    trusted_revision: str,
    lockfile: str | None = None,
    image_lock_digest: str | None = None,
    external_lockfile: Path | None = None,
    expected_imports: Sequence[str] = (),
    source_roots: Sequence[str] = (),
    image: str = DEFAULT_IMAGE,
    python_version: str = "3.12",
    limits: SandboxLimits = SandboxLimits(
        timeout_seconds=600, cpus=2, memory="2g", pids=256
    ),
    docker_executable: str = "docker",
) -> ProjectRun:
    """Run the whole project test command from a pinned committed snapshot.

    ``trusted_revision`` must be the independently approved base commit.
    ``external_lockfile`` may supply a reviewer-owned lock that is not staged
    from either project revision. If omitted, the named committed ``lockfile``
    path is used for backwards-compatible callers. Installation is absent.

    Known single-container limitations:
    - Runtime import origins, Python version, and executed-test counts are
      process-reported by a pytest plugin running inside the same
      project-controlled Python process as the tests, so they are not
      independently verified provenance.
    - When restoring Git file modes inside the container, the snapshot copy in
      ``/tmp`` is owned by the test user (``65534:65534``) and is mutable
      during pytest; only the ``/work`` host bind mount is read-only.
    """
    if not command or any(
        not isinstance(part, str) or "\x00" in part for part in command
    ):
        raise ProjectRunError("project test command must be non-empty strings")
    if len(command) < 3 or tuple(command[:3]) != ("python", "-m", "pytest"):
        raise ProjectRunError("project test command must use python -m pytest")
    normalized_roots = _normalize_source_roots(source_roots)
    repo_path = Path(repo).resolve(strict=True)
    commit = _revision(repo_path, revision)
    trusted = _revision(repo_path, trusted_revision)
    if not _is_ancestor(repo_path, trusted, commit):
        raise ProjectRunError(
            "trusted revision must be an ancestor of the project revision"
        )
    executable_paths: set[str] = set()
    files = _tree(repo_path, commit, executable_paths)
    if any(
        path.casefold() == "__specoracle__"
        or path.casefold().startswith("__specoracle__/")
        for path in files
    ):
        return ProjectRun(
            commit,
            trusted,
            image,
            None,
            None,
            python_version,
            False,
            tuple(command),
            lockfile or (Path(external_lockfile).name if external_lockfile else ""),
            (),
            limits,
            "INCOMPLETE",
            "project snapshot uses the reserved __specoracle__ namespace",
            None,
        )
    trusted_files = _tree(repo_path, trusted)
    _validate_snapshot_paths(tuple(files))
    lock_digest: str | None
    if external_lockfile is not None:
        raw_external = Path(external_lockfile)
        if raw_external.is_symlink():
            raise ProjectRunError("reviewer lockfile must not be a symlink")
        try:
            with raw_external.open("rb") as handle:
                external_bytes = handle.read(MAX_LOCKFILE_BYTES + 1)
        except OSError as exc:
            raise ProjectRunError("reviewer lockfile could not be read") from exc
        if len(external_bytes) > MAX_LOCKFILE_BYTES:
            raise ProjectRunError(
                f"reviewer lockfile exceeds size limit ({MAX_LOCKFILE_BYTES} bytes)"
            )
        selected_lockfile = raw_external.name
        lock_digest = f"sha256:{sha256(external_bytes).hexdigest()}"
    elif lockfile is not None:
        external_bytes = None
        selected_lockfile = lockfile
        lock_digest = (
            f"sha256:{sha256(trusted_files[lockfile]).hexdigest()}"
            if lockfile in trusted_files
            else None
        )
    else:
        external_bytes = None
        selected_lockfile = ""
        lock_digest = None

    def incomplete(
        reason: str,
        digest: str | None = None,
        sandbox_result: SandboxResult | None = None,
    ) -> ProjectRun:
        return ProjectRun(
            commit,
            trusted,
            image,
            digest,
            lock_digest,
            python_version,
            False,
            tuple(command),
            selected_lockfile,
            (),
            limits,
            "INCOMPLETE",
            reason,
            sandbox_result,
        )

    if image_lock_digest != lock_digest:
        return incomplete(
            "reviewer image does not attest to the trusted dependency lock"
        )
    if external_bytes is None:
        if lockfile is None or lockfile not in trusted_files or lockfile not in files:
            return incomplete("trusted dependency lock is missing")
        if files[lockfile] != trusted_files[lockfile]:
            return incomplete("dependency lock changed; reviewer approval required")
    selected_lock_bytes = (
        external_bytes
        if external_bytes is not None
        else trusted_files.get(lockfile)
        if lockfile is not None
        else None
    )
    selected_format = (
        _selected_lock_format(selected_lock_bytes)
        if selected_lock_bytes is not None
        else None
    )
    if selected_format is None:
        return incomplete("selected dependency lock format is ambiguous")
    try:
        selected_pip_lock = (
            (lockfile,)
            if external_bytes is None
            and lockfile is not None
            and selected_format == "pip"
            else ()
        )
        project_manifests = _dependency_inputs(trusted_files) | _dependency_inputs(
            files
        )
        if selected_pip_lock:
            trusted_closure = _dependency_inputs(trusted_files, selected_pip_lock)
            head_closure = _dependency_inputs(files, selected_pip_lock)
            selected_closure = trusted_closure | head_closure
        else:
            selected_closure = set()
        manifests = sorted(project_manifests | selected_closure)
    except (ProjectRunError, UnicodeError) as exc:
        return incomplete(f"dependency inputs could not be verified: {exc}")
    if selected_format != "pip":
        return incomplete(
            f"selected dependency lock format {selected_format!r} has no verified transitive traversal"
        )
    if external_bytes is not None:
        try:
            external_lines = _pip_logical_lines(external_bytes)
        except (LookupError, UnicodeDecodeError, ProjectRunError) as exc:
            return incomplete(f"reviewer dependency lock could not be parsed: {exc}")
        try:
            has_local_include = any(
                _pip_include_references(shlex.split(line, comments=False, posix=True))
                for line in external_lines
                if line.startswith(("-", "$"))
            )
        except (ProjectRunError, ValueError) as exc:
            return incomplete(
                f"reviewer dependency lock closure cannot be attested: {exc}"
            )
        if has_local_include:
            return incomplete(
                "reviewer dependency lock has local includes outside its attested bytes"
            )
    elif lockfile is None:
        return incomplete("committed dependency lock path is required")
    for manifest in manifests:
        in_trusted = manifest in trusted_files
        in_head = manifest in files
        if in_trusted != in_head:
            return incomplete(f"dependency manifest presence changed: {manifest}")
        if in_trusted and trusted_files[manifest] != files[manifest]:
            return incomplete(f"dependency manifest changed: {manifest}")
    if (
        external_bytes is None
        and lockfile is not None
        and _dependency_inputs(trusted_files, (lockfile,)) != {lockfile}
    ):
        return incomplete(
            "image attestation covers the root lock only; transitive dependency closure is not attested"
        )
    try:
        digest = _run_digest(image, docker_executable)
    except SandboxError as exc:
        return incomplete(f"Docker image identity could not be resolved: {exc}")
    if digest is None:
        return incomplete("image is unavailable or has no resolvable digest")
    try:
        labeled_lock_digest = _image_lock_digest(digest, docker_executable)
    except OSError as exc:
        return incomplete(
            f"Docker image lock provenance could not be read: {exc}", digest
        )
    if labeled_lock_digest != lock_digest:
        return incomplete(
            "Docker image label does not attest to the selected dependency lock", digest
        )
    if not expected_imports:
        return incomplete(
            "expected staged imports are required for verified project runs", digest
        )
    result: SandboxResult | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="specoracle-project-") as temporary:
            root = Path(temporary)
            sources: dict[str, Path] = {}
            for path, content in files.items():
                target = root.joinpath(*_validate_staged_path(path).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                sources[path] = target
            plugin_path = "__specoracle__/project_run_evidence.py"
            plugin_source = root / plugin_path
            plugin_source.parent.mkdir(parents=True, exist_ok=True)
            plugin_bytes = _pytest_evidence_plugin(
                expected_imports, files, source_roots=normalized_roots
            ).encode("utf-8")
            staged_files = {**files, plugin_path: plugin_bytes}
            if sum(map(len, staged_files.values())) > MAX_STAGED_TOTAL_BYTES:
                return incomplete(
                    "snapshot and evidence plugin exceed staging byte limit", digest
                )
            manifest_bytes = json.dumps(
                {path: path in executable_paths for path in staged_files},
                separators=(",", ":"),
            ).encode("utf-8")
            if len(manifest_bytes) > MAX_MANIFEST_BYTES:
                return incomplete(
                    "snapshot mode manifest exceeds staging byte limit", digest
                )
            plugin_source.write_bytes(plugin_bytes)
            sources[plugin_path] = plugin_source
            run_command = (
                *command[:3],
                "-p",
                "__specoracle__.project_run_evidence",
                *command[3:],
            )
            result = run_sandbox(
                run_command,
                files=sources,
                source_root=root,
                image=digest,
                limits=limits,
                docker_executable=docker_executable,
                executable_files=executable_paths,
            )
    except (OSError, SandboxError, ProjectRunError) as exc:
        if isinstance(exc, SandboxError):
            return incomplete(
                f"sandbox setup or execution failed: {exc}", digest, result
            )
        return incomplete(
            f"host staging or sandbox execution failed: {exc}", digest, result
        )
    if result.timed_out:
        return incomplete("project test command timed out", digest, result)
    if result.stdout_truncated or result.stderr_truncated:
        return incomplete("project test output was truncated", digest, result)
    if result.cleanup_error:
        return incomplete("sandbox cleanup failed", digest, result)
    if result.exit_code is None:
        return incomplete("sandbox returned no test exit status", digest, result)
    if result.exit_code not in {0, 1}:
        return incomplete(
            "test collection or sandbox execution did not complete", digest, result
        )
    try:
        import_origins, actual_python_version = _read_pytest_evidence(
            result.stdout,
            expected_imports,
            files,
            source_roots=normalized_roots,
        )
    except ProjectRunError as exc:
        return incomplete(f"sandbox setup or execution failed: {exc}", digest, result)
    if not _python_version_matches(python_version, actual_python_version):
        return incomplete(
            f"sandbox Python version mismatch: expected {python_version}, got {actual_python_version}",
            digest,
            result,
        )
    status = "INCOMPLETE"
    reason = (
        "pytest runtime marker is process-reported by project-controlled code; "
        "independent provenance is unavailable"
    )
    return ProjectRun(
        commit,
        trusted,
        image,
        digest,
        lock_digest,
        actual_python_version,
        False,
        tuple(command),
        selected_lockfile,
        import_origins,
        limits,
        status,
        reason,
        result,
    )
