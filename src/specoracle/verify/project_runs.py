"""Reproduce a project's own tests from committed Git snapshots."""

from __future__ import annotations

import json
import re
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


MAX_SNAPSHOT_FILES = 10_000
MAX_SNAPSHOT_TOTAL_BYTES = 64 * 1024 * 1024
MAX_LOCKFILE_BYTES = 1 * 1024 * 1024
_MAJOR_MINOR_RE = re.compile(r"^\d+\.\d+$")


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


def _python_version_matches(expected: str, actual: str) -> bool:
    """Compare an expected Python version pin against a runtime version string.

    A ``major.minor`` specifier (such as the default ``"3.12"``) matches that
    exact value or any ``major.minor.*`` patch/prerelease version. A more
    specific pin (such as ``"3.12.3"``) requires an exact match.
    """
    if _MAJOR_MINOR_RE.fullmatch(expected) is not None:
        return actual == expected or actual.startswith(f"{expected}.")
    return actual == expected


def _tree(
    repo: Path,
    revision: str,
    executable_paths: set[str] | None = None,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
) -> dict[str, bytes]:
    entries = _git(repo, "ls-tree", "-rzl", "--full-tree", revision).split(b"\0")
    pending: list[tuple[str, str, str]] = []
    file_count = 0
    declared_bytes = 0
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        fields = metadata.decode("ascii").split()
        if len(fields) != 4:
            raise ProjectRunError("unexpected git ls-tree entry format")
        mode, kind, blob, raw_size = fields
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if kind == "commit":
            raise ProjectRunError("submodules are unsupported in project snapshots")
        if kind != "blob":
            continue
        if mode == "120000":
            raise ProjectRunError(f"symlink is unsupported in project snapshot: {path}")
        if mode not in {"100644", "100755"}:
            raise ProjectRunError(f"unsupported Git file mode for {path}")
        if not raw_size.isdigit():
            raise ProjectRunError(f"invalid Git blob size for {path}")
        blob_size = int(raw_size)
        file_count += 1
        if file_count > max_files:
            raise ProjectRunError(f"project snapshot exceeds file limit ({max_files})")
        declared_bytes += blob_size
        if declared_bytes > max_total_bytes:
            raise ProjectRunError(
                f"project snapshot exceeds byte limit ({max_total_bytes})"
            )
        pending.append((mode, blob, path))

    files: dict[str, bytes] = {}
    actual_bytes = 0
    for mode, blob, path in pending:
        content = _git(repo, "cat-file", "blob", blob)
        actual_bytes += len(content)
        if actual_bytes > max_total_bytes:
            raise ProjectRunError(
                f"project snapshot exceeds byte limit ({max_total_bytes})"
            )
        if mode == "100755" and executable_paths is not None:
            executable_paths.add(path)
        files[path] = content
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
    expected_imports: Sequence[str], files: dict[str, bytes]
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
    return (
        "import importlib,json,pathlib,platform,sys\n"
        f"_names={names!r}\n"
        f"_paths=frozenset({tuple(files)!r})\n"
        f"_marker={_EVIDENCE_MARKER!r}\n"
        "_executed=0\n"
        "def pytest_runtest_logreport(report):\n"
        " global _executed\n"
        " if report.when=='call': _executed+=1\n"
        "def pytest_sessionfinish(session, exitstatus):\n"
        " root=pathlib.Path.cwd().resolve(); found=[]\n"
        " for name in _names:\n"
        "  module=importlib.import_module(name); origin=getattr(module,'__file__',None)\n"
        "  if not origin: raise RuntimeError('module has no file origin: '+name)\n"
        "  rel=pathlib.Path(origin).resolve().relative_to(root).as_posix()\n"
        "  base=name.replace('.','/')\n"
        "  if rel not in _paths or not (rel==base+'.py' or rel==base+'/__init__.py' or rel.startswith(base+'/')): raise RuntimeError('wrong import origin: '+name+'='+rel)\n"
        "  found.append([name,rel])\n"
        " data={'imports':found,'python_version':platform.python_version(),'executed_tests':_executed}\n"
        " sys.__stdout__.write('\\n'+_marker+json.dumps(data,separators=(',',':'))+'\\n'); sys.__stdout__.flush()\n"
    )


def _read_pytest_evidence(
    stdout: str, expected_imports: Sequence[str], files: dict[str, bytes]
) -> tuple[tuple[tuple[str, str], ...], str]:
    """Parse process-reported runtime evidence emitted by pytest stdout."""
    matches = [
        line[len(_EVIDENCE_MARKER) :]
        for line in stdout.splitlines()
        if line.startswith(_EVIDENCE_MARKER)
    ]
    if len(matches) != 1:
        raise ProjectRunError("pytest process did not emit unique runtime evidence")
    try:
        raw = json.loads(matches[0])
    except (json.JSONDecodeError, RecursionError, UnicodeError) as exc:
        raise ProjectRunError(
            "pytest process emitted invalid runtime evidence"
        ) from exc
    if type(raw) is not dict or set(raw) != {
        "imports",
        "python_version",
        "executed_tests",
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
        module_path = name.replace(".", "/")
        if origin not in files or not (
            origin == module_path + ".py"
            or origin == module_path + "/__init__.py"
            or origin.startswith(module_path + "/")
        ):
            raise ProjectRunError("pytest process reported an import outside snapshot")
    version = raw["python_version"]
    if type(version) is not str or not version:
        raise ProjectRunError("pytest process emitted invalid Python version")
    executed_tests = raw["executed_tests"]
    if type(executed_tests) is not int or executed_tests < 0:
        raise ProjectRunError("pytest process emitted invalid executed-test count")
    if executed_tests == 0:
        raise ProjectRunError("pytest process executed no tests")
    return origins, version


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
    for manifest in ("pyproject.toml", "requirements.txt"):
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
    with tempfile.TemporaryDirectory(prefix="specoracle-project-") as temporary:
        root = Path(temporary)
        sources: dict[str, Path] = {}
        for path, content in files.items():
            target = root.joinpath(*_validate_staged_path(path).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            sources[path] = target
        plugin_path = "__specoracle__/project_run_evidence.py"
        result: SandboxResult | None = None
        try:
            plugin_source = root / plugin_path
            plugin_source.parent.mkdir(parents=True, exist_ok=True)
            plugin_source.write_text(
                _pytest_evidence_plugin(expected_imports, files), encoding="utf-8"
            )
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
            import_origins, actual_python_version = _read_pytest_evidence(
                result.stdout, expected_imports, files
            )
            version_verified = True
            if not _python_version_matches(python_version, actual_python_version):
                return incomplete(
                    f"sandbox Python version mismatch: expected {python_version}, got {actual_python_version}",
                    digest,
                )
        except (SandboxError, ProjectRunError) as exc:
            return incomplete(
                f"sandbox setup or execution failed: {exc}", digest, result
            )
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
    elif result.exit_code in {2, 3, 4, 5, 125, 126, 127, 137, 143}:
        status, reason = (
            "INCOMPLETE",
            "test collection or sandbox execution did not complete",
        )
    else:
        status, reason = "FAIL", "project test command failed"
    return ProjectRun(
        commit,
        trusted,
        image,
        digest,
        lock_digest,
        actual_python_version if version_verified else python_version,
        version_verified,
        tuple(command),
        selected_lockfile,
        import_origins,
        limits,
        status,
        reason,
        result,
    )
