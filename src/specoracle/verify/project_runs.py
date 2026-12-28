"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import json
import os
import queue
import re
import shlex
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Sequence

from .sandbox import (
    DEFAULT_IMAGE,
    MAX_MANIFEST_BYTES,
    MAX_STAGED_FILES,
    MAX_STAGED_TOTAL_BYTES,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    _validate_staged_path,
    run_sandbox,
)


class ProjectRunError(ValueError):
    """A committed project snapshot cannot be prepared safely."""


MAX_SNAPSHOT_FILES = MAX_STAGED_FILES - 1
MAX_SNAPSHOT_TOTAL_BYTES = MAX_STAGED_TOTAL_BYTES
MAX_LS_TREE_BYTES = 16 * 1024 * 1024
MAX_LOCKFILE_BYTES = 1 * 1024 * 1024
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
        "requirements.in",
        "manifest.in",
    }
)
_MANIFEST_NAME_RE = re.compile(
    r"^(?:requirements.*\.(?:txt|in)|constraints.*\.(?:txt|in)|conda(?:[._-].*)?\.ya?ml|environment(?:[._-].*)?\.ya?ml)$",
    re.IGNORECASE,
)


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
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            timeout=60,
            env=_git_environment(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectRunError(f"git command failed: {args[0]}") from exc
    if completed.returncode:
        raise ProjectRunError(
            f"git {args[0]} failed: {completed.stderr.decode(errors='replace').strip()}"
        )
    return completed.stdout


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


def _abort_process(proc: subprocess.Popen[bytes]) -> None:
    _kill_process_tree(proc)


def _start_git_guards(
    proc: subprocess.Popen[bytes], timeout_seconds: float = 60
) -> tuple[threading.Timer, threading.Event, bytearray, threading.Thread | None]:
    timed_out = threading.Event()
    stderr_bytes = bytearray()

    def kill_at_deadline() -> None:
        timed_out.set()
        _kill_process_tree(proc)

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
) -> bytes:
    if max_bytes < 0:
        raise ProjectRunError(
            limit_message or f"git output exceeds byte limit ({max_bytes})"
        )
    try:
        if os.name == "nt":
            proc = subprocess.Popen(
                ["git", "-C", str(repo), *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_git_environment(),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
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
    timer, timed_out, stderr_bytes, stderr_thread = _start_git_guards(proc)
    messages: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=1)

    def drain_stdout() -> None:
        try:
            while chunk := stdout.read(65536):
                messages.put(("chunk", chunk))
            messages.put(("done", b""))
        except OSError as exc:
            messages.put(("error", exc))

    stdout_thread = threading.Thread(target=drain_stdout, daemon=True)
    stdout_thread.start()
    chunks: list[bytes] = []
    total = 0
    deadline = time.monotonic() + 60
    try:
        while True:
            remaining_time = deadline - time.monotonic()
            if remaining_time <= 0:
                _kill_process_tree(proc)
                raise ProjectRunError(
                    f"git command failed: {args[0]} (deadline exceeded)"
                )
            try:
                kind, value = messages.get(timeout=remaining_time)
            except queue.Empty as exc:
                _kill_process_tree(proc)
                raise ProjectRunError(
                    f"git command failed: {args[0]} (deadline exceeded)"
                ) from exc
            if kind == "done":
                break
            if kind == "error":
                _kill_process_tree(proc)
                if isinstance(value, BaseException):
                    raise ProjectRunError(f"git command failed: {args[0]}") from value
                raise ProjectRunError(f"git command failed: {args[0]}")
            chunk = value
            assert isinstance(chunk, bytes)
            total += len(chunk)
            if total > max_bytes:
                _abort_process(proc)
                raise ProjectRunError(
                    limit_message or f"git output exceeds byte limit ({max_bytes})"
                )
            chunks.append(chunk)
        returncode = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
    except (OSError, subprocess.TimeoutExpired) as exc:
        _kill_process_tree(proc)
        raise ProjectRunError(f"git command failed: {args[0]}") from exc
    finally:
        timer.cancel()
        if not stdout_thread.is_alive():
            stdout.close()
        if stderr_thread is not None:
            stderr_thread.join(timeout=1)
        stderr_stream = getattr(proc, "stderr", None)
        if stderr_stream is not None:
            stderr_stream.close()
    if timed_out.is_set():
        raise ProjectRunError(f"git command failed: {args[0]} (deadline exceeded)")
    if returncode:
        detail = stderr_bytes.decode(errors="replace").strip()
        raise ProjectRunError(f"git {args[0]} failed: {detail}")
    return b"".join(chunks)


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Stop Git and descendants that may keep its output pipes open."""
    pid = getattr(proc, "pid", None)
    if os.name == "nt":
        if pid is not None and proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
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
    listing_bytes = 0
    buffer = bytearray()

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

    try:
        command = ["git", "-C", str(repo), "ls-tree", "-rzl", "--full-tree", revision]
        if os.name == "nt":
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_git_environment(),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        else:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=_git_environment(),
                start_new_session=True,
            )
    except OSError as exc:
        raise ProjectRunError("git command failed: ls-tree") from exc
    assert proc.stdout is not None
    timer, timed_out, stderr_bytes, stderr_thread = _start_git_guards(proc)
    try:
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            listing_bytes += len(chunk)
            if listing_bytes > max_listing_bytes:
                _abort_process(proc)
                raise ProjectRunError(
                    f"project snapshot listing exceeds byte limit ({max_listing_bytes})"
                )
            buffer.extend(chunk)
            while True:
                sep = buffer.find(b"\0")
                if sep == -1:
                    break
                entry = bytes(buffer[:sep])
                del buffer[: sep + 1]
                try:
                    handle_entry(entry)
                except ProjectRunError:
                    _abort_process(proc)
                    raise
        if buffer:
            _abort_process(proc)
            raise ProjectRunError("git ls-tree returned an unterminated entry")
        returncode = proc.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        _abort_process(proc)
        raise ProjectRunError("git command failed: ls-tree") from exc
    finally:
        timer.cancel()
        proc.stdout.close()
        if stderr_thread is not None:
            stderr_thread.join(timeout=1)
        stderr_stream = getattr(proc, "stderr", None)
        if stderr_stream is not None:
            stderr_stream.close()
    if timed_out.is_set():
        raise ProjectRunError("git command failed: ls-tree (deadline exceeded)")
    if returncode:
        detail = stderr_bytes.decode(errors="replace").strip()
        raise ProjectRunError(f"git ls-tree failed: {detail}")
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
    pending = _list_tree_entries(
        repo,
        revision,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
        max_listing_bytes=max_listing_bytes,
    )
    files: dict[str, bytes] = {}
    actual_bytes = 0
    limit_message = f"project snapshot exceeds byte limit ({max_total_bytes})"
    for mode, blob, path in pending:
        remaining = max_total_bytes - actual_bytes
        content = _git_read_bounded(
            repo,
            "cat-file",
            "blob",
            blob,
            max_bytes=remaining,
            limit_message=limit_message,
        )
        actual_bytes += len(content)
        if actual_bytes > max_total_bytes:
            raise ProjectRunError(limit_message)
        if mode == "100755" and executable_paths is not None:
            executable_paths.add(path)
        files[path] = content
    return files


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


def _dependency_inputs(files: dict[str, bytes]) -> set[str]:
    """Include direct requirement/constraint files referenced by known inputs."""
    found = {path for path in files if _is_dependency_manifest(path)}
    pending = list(found)
    while pending:
        current = pending.pop()
        if current not in files:
            continue
        for raw_line in files[current].decode("utf-8", errors="strict").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                tokens = shlex.split(line, comments=True, posix=True)
            except ValueError as exc:
                raise ProjectRunError(
                    f"dependency manifest cannot be parsed: {current}"
                ) from exc
            if not tokens:
                continue
            option = tokens[0]
            reference: str | None = None
            if option in {"-r", "--requirement", "-c", "--constraint"}:
                if len(tokens) != 2:
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
                reference = tokens[1]
            elif option.startswith(("-r=", "--requirement=", "-c=", "--constraint=")):
                reference = option.split("=", 1)[1]
                if len(tokens) != 1:
                    raise ProjectRunError(
                        f"dependency include cannot be verified: {current}"
                    )
            elif option.startswith(("-r", "-c")) and len(option) > 2:
                reference = option[2:]
            if reference is None:
                continue
            if (
                not reference
                or "\\" in reference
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
            if normalized not in found:
                found.add(normalized)
                pending.append(normalized)
    return found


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
    completed = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, revision],
        capture_output=True,
        check=False,
        timeout=60,
        env=_git_environment(),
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
    try:
        manifests = sorted(
            _dependency_inputs(trusted_files) | _dependency_inputs(files)
        )
    except (ProjectRunError, UnicodeError) as exc:
        return incomplete(f"dependency inputs could not be verified: {exc}")
    for manifest in manifests:
        in_trusted = manifest in trusted_files
        in_head = manifest in files
        if in_trusted != in_head:
            return incomplete(f"dependency manifest presence changed: {manifest}")
        if in_trusted and trusted_files[manifest] != files[manifest]:
            return incomplete(f"dependency manifest changed: {manifest}")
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
    if result.exit_code == 0:
        status, reason = "PASS", None
    else:
        status, reason = "FAIL", "project test command failed"
    return ProjectRun(
        commit,
        trusted,
        image,
        digest,
        lock_digest,
        actual_python_version,
        True,
        tuple(command),
        selected_lockfile,
        import_origins,
        limits,
        status,
        reason,
        result,
    )
