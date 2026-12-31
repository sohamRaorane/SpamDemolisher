"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import ctypes
import json
import os
import queue
import re
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Sequence

from .differential import DifferentialResult, RunObservation
from .source_layout import _module_path
from .sandbox import (
    DEFAULT_IMAGE,
    MAX_MANIFEST_BYTES,
    MAX_STAGED_TOTAL_BYTES,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    project_limits,
    _validate_staged_path,
    _run_sandbox_with_readonly_snapshot as run_sandbox,
)
from .dependency_views import (
    DependencyViewError,
    project_dependency_view,
    pytest_config_changed,
)
from .source_layout import (
    SourceLayoutError,
    import_failure_reason,
    is_expected_module_origin as _is_expected_module_origin,
    normalize_source_roots,
    resolve_source_roots,
)
from ..extract.snapshot import (
    MAX_LS_TREE_BYTES,
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_TOTAL_BYTES,
    SnapshotError,
    git_env as _git_environment,
    read_snapshot,
    validate_snapshot_paths,
)


class ProjectRunError(ValueError):
    """A committed project snapshot cannot be prepared safely."""


def _normalize_source_roots(source_roots: Sequence[str]) -> tuple[str, ...]:
    try:
        return normalize_source_roots(source_roots)
    except SourceLayoutError as exc:
        raise ProjectRunError(str(exc)) from exc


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
        "pylock.toml",
        "requirements.txt",
        "requirements.lock",
        "requirements.in",
        "manifest.in",
    }
)
_MANIFEST_NAME_RE = re.compile(
    r"^(?:requirements.*\.(?:txt|in)|constraints.*\.(?:txt|in)|pylock(?:\..*)?\.toml|conda(?:[._-].*)?\.ya?ml|environment(?:[._-].*)?\.ya?ml)$",
    re.IGNORECASE,
)
_PIP_COMMENT_RE = re.compile(r"(^|\s+)#.*$")
_PIP_ENCODING_RE = re.compile(rb"coding[:=]\s*([-\w.]+)")
_PIP_LONG_OPTIONS = {
    "--requirement": True,
    "--constraint": True,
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
    "--hash": True,
    "--config-settings": True,
}
_PIP_SHORT_VALUE_OPTIONS = ("-i", "-e", "-f", "-C", "-r", "-c")


def _selected_lock_format(content: bytes) -> str | None:
    """Identify a selected lock format from logical dependency directives."""
    try:
        meaningful = _pip_logical_lines(content)
    except (LookupError, UnicodeError, ProjectRunError):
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
    if not line.startswith(("-", "$", "'", '"')):
        return bool(
            re.match(
                r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[^\]]+\])?\s*(?:===|==|~=|!=|<=|>=|<|>|@|;|$)",
                line,
            )
            or re.match(r"^(?:https?|git\+https?|git\+ssh)://\S+$", line)
            or line.startswith(("./", "../", "file:", "git+", "hg+", "svn+", "bzr+"))
        )
    try:
        _classify_pip_line(line)
        return True
    except (ProjectRunError, ValueError):
        return False


def _classify_pip_line(line: str) -> list[tuple[str, str]]:
    """Validate one pip logical line and return effective local includes."""
    if not line.startswith(("-", "$", "'", '"')):
        return []
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        raise ProjectRunError("dependency line cannot be verified") from exc
    return _pip_include_references(tokens)


def _pip_include_references(tokens: Sequence[str]) -> list[tuple[str, str]]:
    """Consume each operand once and return pip's effective include."""
    if not tokens:
        raise ProjectRunError("dependency option cannot be verified")
    requirement = constraint = None
    editable = False
    options = iter(tokens)
    for token in options:
        if token.startswith("--"):
            name, equals, value = token.partition("=")
            if name not in _PIP_LONG_OPTIONS:
                matches = [
                    known for known in _PIP_LONG_OPTIONS if known.startswith(name)
                ]
                if len(matches) != 1:
                    raise ProjectRunError("dependency option cannot be verified")
                name = matches[0]
            if not _PIP_LONG_OPTIONS[name]:
                if equals:
                    raise ProjectRunError("dependency option cannot be verified")
                continue
            if not equals:
                value = next(options, "")
        else:
            name = token[:2]
            if name not in _PIP_SHORT_VALUE_OPTIONS:
                raise ProjectRunError("dependency option cannot be verified")
            value = token[2:] or next(options, "")
        if not value:
            raise ProjectRunError("dependency option cannot be verified")
        if name in {"-e", "--editable"}:
            editable = True
        elif name in {"-r", "--requirement", "-c", "--constraint"}:
            if "$" in value or "%" in value:
                raise ProjectRunError("dependency include cannot be verified")
            if name in {"-r", "--requirement"}:
                requirement = requirement or value
            else:
                constraint = constraint or value
    if editable:
        return []
    if requirement:
        return [("requirement", requirement)]
    if constraint:
        return [("constraint", constraint)]
    return []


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
    observation: RunObservation | None = None
    diagnostics: tuple[str, ...] = ()
    phase_rejected: bool = False


def _git(repo: Path, *args: str) -> bytes:
    return _git_read_bounded(repo, *args, max_bytes=64 * 1024)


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


def _tree(
    repo: Path,
    revision: str,
    executable_paths: set[str] | None = None,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> dict[str, bytes]:
    try:
        snapshot = read_snapshot(
            repo,
            revision,
            max_files=max_files,
            max_total_bytes=max_total_bytes,
            max_listing_bytes=max_listing_bytes,
            git_reader=_git_read_bounded,
        )
    except SnapshotError as exc:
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


def _root_dependency_inputs(files: dict[str, bytes]) -> set[str]:
    """Return dependency manifests and locks declared at the snapshot root."""
    return {
        path
        for path in files
        if _is_dependency_manifest(path)
        and (
            "/" not in path
            or (
                path.partition("/")[0].casefold() in {"requirements", "constraints"}
                and path.split("/", 2)[1].rsplit(".", 1)[0].casefold()
                not in {"docs", "examples"}
            )
        )
    }


def _dependency_drift(
    trusted_files: dict[str, bytes],
    head_files: dict[str, bytes],
    *,
    selected_lock: Sequence[str] = (),
) -> tuple[str, ...]:
    """Compare semantic root manifests and byte-exact selected pip closure."""
    root_paths = _root_dependency_inputs(trusted_files) | _root_dependency_inputs(
        head_files
    )
    watched = set(root_paths)
    root_pip_trusted = tuple(
        sorted(
            path
            for path in _root_dependency_inputs(trusted_files)
            if _is_pip_input(path)
        )
    )
    root_pip_head = tuple(
        sorted(
            path for path in _root_dependency_inputs(head_files) if _is_pip_input(path)
        )
    )
    raw_closure: set[str] = set()
    raw_closure |= _dependency_inputs(trusted_files, root_pip_trusted)
    raw_closure |= _dependency_inputs(head_files, root_pip_head)
    watched |= raw_closure
    if selected_lock:
        raw_closure |= _dependency_inputs(trusted_files, selected_lock)
        raw_closure |= _dependency_inputs(head_files, selected_lock)
        watched |= raw_closure

    changed: list[str] = []
    for path in sorted(watched):
        project_view = path in root_paths and path not in raw_closure
        before = None
        after = None
        if path in trusted_files:
            before = (
                project_dependency_view(path, trusted_files[path])
                if project_view
                else trusted_files[path]
            )
        if path in head_files:
            after = (
                project_dependency_view(path, head_files[path])
                if project_view
                else head_files[path]
            )
        if before != after:
            changed.append(path)
    return tuple(changed)


def _dependency_inputs(
    files: dict[str, bytes], extra_pip_inputs: Sequence[str] | None = None
) -> set[str]:
    """Return the bounded closure of selected pip requirement inputs."""
    selected = set(extra_pip_inputs or ())
    all_roots = (
        selected
        if extra_pip_inputs is not None
        else {p for p in files if _is_dependency_manifest(p)}
    )
    roots = {p for p in all_roots if _is_pip_input(p) or p in selected}
    found: set[str] = set(all_roots - roots)
    complete: set[str] = set()
    active: set[str] = set()
    total_bytes = 0
    active_order: list[str] = []
    # (path, exiting), with active_order detecting cycles and retaining diagnostics.
    stack: list[tuple[str, bool]] = [(p, False) for p in sorted(roots, reverse=True)]
    while stack:
        current, exiting = stack.pop()
        if exiting:
            active.remove(current)
            active_order.pop()
            complete.add(current)
            continue
        if current in complete:
            continue
        if current in active:
            raise ProjectRunError(
                "dependency include cycle: " + " -> ".join((*active_order, current))
            )
        if current not in files:
            raise ProjectRunError(
                "dependency include is missing from snapshot: "
                + " -> ".join((*active_order, current))
            )
        content = files[current]
        total_bytes += len(content)
        if total_bytes > MAX_SNAPSHOT_TOTAL_BYTES:
            raise ProjectRunError("dependency closure exceeds parser byte limit")
        try:
            lines = _pip_logical_lines(content)
        except (LookupError, UnicodeError, ProjectRunError) as exc:
            raise ProjectRunError(
                f"dependency manifest cannot be parsed: {current}: {exc}"
            ) from exc
        found.add(current)
        active.add(current)
        active_order.append(current)
        stack.append((current, True))
        children: list[str] = []
        for line in lines:
            try:
                refs = _classify_pip_line(line)
            except ProjectRunError as exc:
                raise ProjectRunError(
                    f"dependency include cannot be verified: {current}"
                ) from exc
            if not refs:
                continue
            _, reference = refs[0]
            if (
                "\\" in reference
                or "\x00" in reference
                or "://" in reference
                or reference.startswith(("/", "~"))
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
            try:
                child = _validate_staged_path("/".join(parts)).as_posix()
            except SandboxError as exc:
                raise ProjectRunError(
                    f"dependency include cannot be verified: {current}"
                ) from exc
            children.append(child)
        for child in reversed(children):
            if child not in complete:
                stack.append((child, False))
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


def _validate_snapshot_paths(paths: Sequence[str]) -> None:
    try:
        validate_snapshot_paths(paths)
    except SnapshotError as exc:
        raise ProjectRunError(str(exc)) from exc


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
    if isinstance(value, str):
        value = value.removeprefix("sha256:")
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
    _normalize_source_roots(source_roots)
    return (
        "import json,pathlib,platform,sys\n"
        f"_names={names!r}\n"
        f"_paths=frozenset({tuple(files)!r})\n"
        "_roots_path=pathlib.Path(__file__).resolve().with_name('source-roots.json')\n"
        "_roots=json.loads(_roots_path.read_text(encoding='utf-8')) if _roots_path.exists() else []\n"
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


@dataclass(frozen=True)
class _Attempt:
    side: str
    index: int
    test_path: str


# Probe the trusted interpreter before enabling the staged PYTHONPATH.
_START_PYTEST = """
import importlib.util, os, sys
args = [sys.executable, '-P', '-m', 'pytest']
if importlib.util.find_spec('xdist'):
    args.extend(['-n', '0'])
if importlib.util.find_spec('pytest_randomly'):
    args.extend(['-p', 'no:randomly'])
os.environ['PYTHONHASHSEED'] = '0'
os.execv(sys.executable, args + sys.argv[1:])
"""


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
        timeout_seconds=600,
        cpus=2,
        memory="2g",
        pids=256,
        output_bytes=8 * 1024 * 1024,
    ),
    docker_executable: str = "docker",
    approved_head: str | None = None,
    writable_dirs: tuple[str, ...] = (),
    _attempt: _Attempt | None = None,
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
    - Committed files stay read-only. Explicit writable directories start
      empty in each fresh container and cannot overlap staged content.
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
    try:
        files = _tree(repo_path, commit, executable_paths)
    except ProjectRunError as exc:
        if "__specoracle__" not in str(exc):
            raise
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
    base_modes: set[str] = set()
    trusted_files = (
        _tree(repo_path, trusted, base_modes)
        if _attempt and _attempt.side == "X"
        else _tree(repo_path, trusted)
    )
    diagnostics: list[str] = []
    if pytest_config_changed(trusted_files, files):
        diagnostics.append("pytest configuration changed")
    nonblocking_manifest_changes = tuple(
        path
        for path in sorted(trusted_files.keys() | files.keys())
        if _is_dependency_manifest(path)
        and (
            path.partition("/")[0].casefold() in {"docs", "examples"}
            or (
                path.partition("/")[0].casefold() in {"requirements", "constraints"}
                and path.split("/", 2)[1].rsplit(".", 1)[0].casefold()
                in {"docs", "examples"}
            )
        )
        and trusted_files.get(path) != files.get(path)
    )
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
            "; ".join((*diagnostics, reason)),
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
    selected_pip_lock = (
        (lockfile,)
        if external_bytes is None and lockfile is not None and selected_format == "pip"
        else ()
    )
    try:
        changed_manifests = _dependency_drift(
            trusted_files, files, selected_lock=selected_pip_lock
        )
    except (DependencyViewError, ProjectRunError, UnicodeError) as exc:
        return incomplete(f"dependency inputs could not be verified: {exc}")
    nonblocking_paths = tuple(
        path for path in nonblocking_manifest_changes if path not in changed_manifests
    )
    if nonblocking_paths:
        diagnostics.append(
            "other dependency manifests changed but are not watched: "
            + ", ".join(nonblocking_paths[:10])
        )
    if changed_manifests:
        if (
            approved_head != commit
            or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit)
            or external_lockfile is None
            or Path(external_lockfile).resolve().is_relative_to(repo_path)
        ):
            return incomplete(f"dependency manifest changed: {changed_manifests[0]}")
        diagnostics.append(f"Dependency changes approved for {commit}")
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
            has_local_include = any(_classify_pip_line(line) for line in external_lines)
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
    if (
        external_bytes is None
        and lockfile is not None
        and selected_pip_lock
        and _dependency_inputs(trusted_files, selected_pip_lock) != {lockfile}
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
    try:
        if expected_imports:
            normalized_roots = resolve_source_roots(
                expected_imports, tuple(files), normalized_roots
            )
    except SourceLayoutError as exc:
        return incomplete(f"project source layout could not be verified: {exc}", digest)
    nonce = secrets.token_hex(16)
    if _attempt is not None:
        from . import pytest_evidence
        from .cross_snapshot import cross_snapshot

        if _attempt.side == "X":
            production = {
                path
                for name in expected_imports
                if (path := _module_path(name, files, normalized_roots))
            }
            files, modes = cross_snapshot(
                trusted_files,
                files,
                base_modes,
                executable_paths,
                _attempt.test_path,
                production,
            )
            executable_paths = set(modes)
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
            plugin_bytes = (
                pytest_evidence.plugin(nonce, tuple(expected_imports))
                if _attempt
                else _pytest_evidence_plugin(
                    expected_imports, files, source_roots=normalized_roots
                )
            ).encode("utf-8")
            source_roots_path = "__specoracle__/source-roots.json"
            source_roots_bytes = json.dumps(
                list(normalized_roots), separators=(",", ":")
            ).encode("utf-8")
            staged_files = {
                **files,
                plugin_path: plugin_bytes,
                source_roots_path: source_roots_bytes,
            }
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
            roots_source = root.joinpath(*source_roots_path.split("/"))
            roots_source.write_bytes(source_roots_bytes)
            sources[source_roots_path] = roots_source
            run_command = (
                command[0],
                "-P",
                *command[1:3],
                "-p",
                "__specoracle__.project_run_evidence",
                # Prevent root-level tests from putting the checkout ahead of src.
                *(("--import-mode=append",) if normalized_roots else ()),
                *command[3:],
            )
            if _attempt:
                run_command = ("python", "-I", "-c", _START_PYTEST, *run_command[4:])
            effective_limits = project_limits(
                limits, [len(content) for content in staged_files.values()]
            )
            result = run_sandbox(
                run_command,
                files=sources,
                source_root=root,
                image=digest,
                limits=effective_limits,
                docker_executable=docker_executable,
                executable_files=executable_paths,
                source_roots=normalized_roots,
                writable_dirs=writable_dirs,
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
    if _attempt:
        try:
            evidence = pytest_evidence.decode(result.stdout, nonce, result.exit_code)
            if not _python_version_matches(python_version, evidence.python_version):
                raise ProjectRunError("sandbox Python version mismatch")
            syntax = evidence.syntax_path
            if syntax and (syntax not in files or not syntax.endswith(".py")):
                raise ProjectRunError("syntax failure outside staged Python source")
            if evidence.collection_error and not syntax and _attempt.side != "X":
                raise ProjectRunError(
                    "unverified collection failure: " + evidence.collection_error
                )
            origins = dict(evidence.origins)
            if set(origins) - set(expected_imports):
                raise ProjectRunError("unexpected import origin")
            for name in expected_imports:
                expected = _module_path(name, files, normalized_roots)
                if (
                    name not in origins
                    and syntax
                    and syntax == expected
                    and evidence.collection_error
                ):
                    continue
                if not expected or origins.get(name) != expected:
                    raise ProjectRunError(f"missing or invalid staged import: {name}")
        except ValueError as exc:
            return replace(
                incomplete(
                    f"invalid pytest evidence ({_attempt.side} attempt {_attempt.index}): {exc}",
                    digest,
                    result,
                ),
                phase_rejected=isinstance(exc, pytest_evidence.PhaseSequenceError)
                and _python_version_matches(python_version, exc.version)
                and bool(expected_imports)
                and exc.origins
                == {
                    name: _module_path(name, files, normalized_roots)
                    for name in expected_imports
                },
            )
        environment = sha256(
            repr(
                (
                    digest,
                    lock_digest,
                    evidence.python_version,
                    run_command,
                    normalized_roots,
                    writable_dirs,
                    effective_limits,
                )
            ).encode()
        ).hexdigest()
        observation = RunObservation(
            tests=evidence.tests,
            collection_error=evidence.collection_error,
            failure_ids=evidence.failure_ids,
            deselected=evidence.deselected,
            executed=evidence.executed,
            side=_attempt.side,
            attempt=_attempt.index,
            source_sha=commit,
            test_sha=trusted if _attempt.side == "X" else commit,
            environment_digest=environment,
            origins=evidence.origins,
            python_version=evidence.python_version,
        )
        return replace(
            incomplete(
                "process-reported evidence requires trusted comparison", digest, result
            ),
            observation=observation,
            diagnostics=tuple(diagnostics),
            limits=effective_limits,
            import_origins=evidence.origins,
            python_version=evidence.python_version,
        )
    named_import_failure = import_failure_reason(result.stderr + "\n" + result.stdout)
    if named_import_failure is not None:
        return incomplete(named_import_failure, digest, result)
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
    reason = "; ".join(
        (
            *diagnostics,
            "pytest runtime marker is process-reported by project-controlled code; "
            "independent provenance is unavailable",
        )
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
        effective_limits,
        status,
        reason,
        result,
    )


@dataclass(frozen=True)
class DifferentialReport:
    result: DifferentialResult
    observations: tuple[RunObservation, ...]
    diagnostics: tuple[str, ...]
    image_digest: str | None
    lock_digest: str | None
    limits: SandboxLimits
    command: tuple[str, ...]
    allow_independent_trace: bool = False


def run_differential(
    repo: Path,
    base: str,
    head: str,
    *,
    image: str,
    external_lockfile: Path,
    expected_lock_digest: str | None = None,
    expected_imports: Sequence[str],
    source_roots: Sequence[str] = (),
    test_path: str = "tests",
    python_version: str = "3.12",
    limits: SandboxLimits = SandboxLimits(
        timeout_seconds=600, cpus=2, memory="2g", pids=256, output_bytes=8 * 1024 * 1024
    ),
    docker_executable: str = "docker",
    approved_head: str | None = None,
    writable_dirs: tuple[str, ...] = (),
) -> DifferentialReport:
    """Compare a trusted author's committed suites using fresh sandbox attempts."""
    from .cross_snapshot import CrossUnavailable
    from .differential import needs_reruns, reduce_differential

    command = ("python", "-m", "pytest", "-q", test_path)
    observations: list[RunObservation] = []
    diagnostics: list[str] = []
    digest = lock_digest = None
    effective = limits
    try:
        if not all(
            re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha) for sha in (base, head)
        ):
            raise ProjectRunError("full commit SHAs are required")
        if (
            test_path.startswith(("-", "@"))
            or _validate_staged_path(test_path).as_posix() != test_path
        ):
            raise ProjectRunError("invalid test selection")
        if (
            isinstance(expected_imports, str)
            or not expected_imports
            or any(
                not all(p.isidentifier() for p in name.split("."))
                for name in expected_imports
            )
            or len(set(expected_imports)) != len(expected_imports)
        ):
            raise ProjectRunError("unique expected imports required")
        if external_lockfile.is_symlink() or external_lockfile.resolve().is_relative_to(
            repo.resolve()
        ):
            raise ProjectRunError("reviewer lock must be outside the project")
        with external_lockfile.open("rb") as stream:
            data = stream.read(MAX_LOCKFILE_BYTES + 1)
        if len(data) > MAX_LOCKFILE_BYTES:
            raise ProjectRunError("reviewer lock exceeds size limit")
        lock_digest = "sha256:" + sha256(data).hexdigest()
        if expected_lock_digest is not None and lock_digest != expected_lock_digest:
            raise ProjectRunError("reviewer lock changed after preflight")
        digest = _run_digest(image, docker_executable)
        if not digest:
            raise ProjectRunError("reviewer image unavailable")
    except (OSError, ValueError, SandboxError) as error:
        invalid = RunObservation(incomplete_reason=str(error))
        return DifferentialReport(
            reduce_differential(invalid, invalid),
            (),
            (),
            digest,
            lock_digest,
            limits,
            command,
        )
    trace_checks: list[bool] = []
    pinned_image = digest

    def observe(side: str, index: int = 0) -> RunObservation:
        nonlocal effective
        source = base if side == "B" else head
        missing = RunObservation(
            side=side,
            attempt=index,
            source_sha=source,
            test_sha=head if side == "H" else base,
        )
        try:
            run = run_project_tests(
                repo,
                source,
                command=command,
                trusted_revision=base,
                image=pinned_image,
                external_lockfile=external_lockfile,
                image_lock_digest=lock_digest,
                expected_imports=expected_imports,
                source_roots=source_roots,
                python_version=python_version,
                limits=limits,
                docker_executable=docker_executable,
                approved_head=approved_head if side != "B" else None,
                writable_dirs=writable_dirs,
                _attempt=_Attempt(side, index, test_path),
            )
            trace_checks.append(
                run.phase_rejected
                or bool(run.observation and not run.observation.incomplete_reason)
            )
            diagnostics.extend(run.diagnostics)
            obs = run.observation or replace(
                missing, incomplete_reason=run.reason or "missing evidence"
            )
            if not observations:
                effective = run.limits
            elif (
                run.observation
                and observations[0].environment_digest != obs.environment_digest
            ):
                obs = replace(
                    obs, incomplete_reason="environment changed between attempts"
                )
        except CrossUnavailable as exc:
            obs = replace(missing, collection_error=f"cross unavailable: {exc}")
        except (ValueError, OSError, SandboxError) as exc:
            obs = replace(missing, incomplete_reason=str(exc))
        observations.append(obs)
        return obs

    b = observe("B")
    h = observe("H")
    x = observe("X")
    repeats = (
        tuple((observe("B", i), observe("H", i)) for i in (1, 2))
        if needs_reruns(b, h)
        else ()
    )
    decision = reduce_differential(b, h, x, reruns=repeats)
    if "pytest configuration changed" in diagnostics:
        decision = replace(
            decision,
            status="WARN" if decision.status == "PASS" else decision.status,
            warnings=(*decision.warnings, "test configuration changed"),
        )
    return DifferentialReport(
        decision,
        tuple(observations),
        tuple(dict.fromkeys(diagnostics)),
        digest,
        lock_digest,
        effective,
        command,
        len(trace_checks) == len(observations)
        and all(trace_checks)
        and any(
            o.incomplete_reason and "PHASE_SEQUENCE " in o.incomplete_reason
            for o in observations
        ),
    )
