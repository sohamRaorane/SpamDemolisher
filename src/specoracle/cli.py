"""Fail-closed command for the labeled boundary evaluation."""

from __future__ import annotations

import argparse
import ctypes

import ast
import hashlib
import json
import os
import secrets
import re
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from .extract import (
    ExtractError,
    PublicFunction,
    extract_changes,
    parse_public_functions,
)
from .generate.cache import PlanCache
from .generate.compiler import (
    COMPILER_IDENTITY,
    CompiledTests,
    _plan_arguments,
    compile_plan_tests,
)
from .generate.generator import generate_plan
from .generate.ollama import OllamaProvider
from .generate.plan import (
    ExactExamplesPlan,
    ExceptionPlan,
    IntervalPlan,
    MultipleArgumentsPlan,
    PlanValidationError,
    StructuredTestPlan,
    TestPlan,
    parse_plan_json,
)
from .generate.provider import ProviderError
from .harness.coordinator import StageResult, VerificationResult, run_verification
from .harness.limits import ReviewBudget
from .report import (
    CheckResult,
    render_adapter_markdown,
    render_compare_error,
    render_compare_markdown,
    render_pr_markdown,
    render_markdown,
)
from .requirements import (
    ChangedCallable,
    RequirementCoverage,
    RequirementEvidence,
    assess_requirement_coverage,
    build_requirement_coverage,
    parse_requirement_clauses,
    parse_requirement_map,
)
from .verify.boundary_witness import BoundaryWitnessResult, run_boundary_witness
from .verify.adapter_plans import SqlitePlan, WsgiPlan, parse_adapter_plan
from .verify.adapter_result import (
    AdapterOutcome,
    AdapterStatus,
    classify_adapter_result,
)
from .verify.api_adapter import run_wsgi_plan
from .verify.database_adapter import run_sqlite_plan
from .verify.compare import compare_revisions
from .verify.pr_preflight import preflight
from .verify.project_runs import (
    run_differential,
    _image_lock_digest,
    MAX_LOCKFILE_BYTES,
)
from .verify.mutation_runner import MutationReport, evaluate_mutants
from .verify.sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    _resolve_image_id,
    SandboxLimits,
    run_sandbox,
)
from .verify.staging import (
    StagedSources,
    flat_sources,
    module_index,
    validate_package_sources,
    validate_standalone_source,
)

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CASE = _ROOT / "evals" / "cases" / "boundary_eligibility"
_MAX_TICKET_CHARS = 12_000
_MAX_TICKET_BYTES = _MAX_TICKET_CHARS * 4
_MAX_PLAN_CHARS = 65_536
_MAX_PLAN_BYTES = _MAX_PLAN_CHARS * 4


def _git_environment() -> dict[str, str]:
    """Make CLI Git reads independent from inherited repository selection."""
    environment = os.environ.copy()
    for name in (
        "GIT_CONFIG",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_GRAFT_FILE",
        "GIT_LITERAL_PATHSPECS",
        "GIT_GLOB_PATHSPECS",
        "GIT_NOGLOB_PATHSPECS",
        "GIT_ICASE_PATHSPECS",
        "GIT_DIFF_OPTS",
    ):
        environment.pop(name, None)
    for name in tuple(environment):
        if name.startswith("GIT_CONFIG_KEY_") or name.startswith("GIT_CONFIG_VALUE_"):
            environment.pop(name, None)
    environment["GIT_NO_REPLACE_OBJECTS"] = "1"
    return environment


def _head_blob(repo: Path, head: str, relative_path: str) -> str:
    result = subprocess.run(
        ["git", "show", f"{head}:{relative_path}"],
        cwd=repo,
        env=_git_environment(),
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError(f"head snapshot does not contain {relative_path}")
    return result.stdout.decode("utf-8", errors="strict")


def _head_has_path(repo: Path, head: str, relative_path: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{head}:{relative_path}"],
        cwd=repo,
        env=_git_environment(),
        capture_output=True,
        check=False,
        timeout=30,
    )
    return result.returncode == 0


def _head_tree_paths(repo: Path, head: str, root: str) -> tuple[str, ...]:
    result = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", head, "--", root],
        cwd=repo,
        env=_git_environment(),
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError(f"could not list committed package tree: {root}")
    return tuple(
        line
        for line in result.stdout.decode("utf-8", errors="strict").splitlines()
        if line
    )


def _package_root_for(repo: Path, head: str, relative_path: str) -> str | None:
    directory = relative_path.split("/")[:-1]
    if not directory:
        return None
    root: str | None = None
    index = len(directory)
    while index > 0:
        prefix = "/".join(directory[:index])
        if _head_has_path(repo, head, f"{prefix}/__init__.py"):
            root = prefix
            index -= 1
        else:
            break
    return root


_TARGET_SUPPORT_REASON = (
    "SpecOracle only evaluates public top-level synchronous functions "
    "matching the approved plan"
)


def _class_methods(
    class_node: ast.ClassDef,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    methods: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for item in class_node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.append(item)
        elif isinstance(item, ast.ClassDef):
            methods.extend(_class_methods(item))
    return methods


def _matching_classes(
    body: Sequence[ast.stmt], path: Sequence[str]
) -> list[ast.ClassDef]:
    if not path:
        return []
    matches: list[ast.ClassDef] = []
    for node in body:
        if isinstance(node, ast.ClassDef) and node.name == path[0]:
            if len(path) == 1:
                matches.append(node)
            else:
                matches.extend(_matching_classes(node.body, path[1:]))
    return matches


def _collect_target_defs(
    node: ast.AST,
    target: str,
    scope: tuple[tuple[str, str], ...],
    out: list[
        tuple[ast.FunctionDef | ast.AsyncFunctionDef, tuple[tuple[str, str], ...]]
    ],
) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            _collect_target_defs(child, target, (*scope, ("class", child.name)), out)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if child.name == target:
                out.append((child, scope))
            _collect_target_defs(child, target, (*scope, ("func", child.name)), out)
        else:
            _collect_target_defs(child, target, scope, out)


def _first_offending_parameter(signature: str, plan: TestPlan) -> str:
    try:
        parsed = ast.parse(f"{signature}\n    pass\n")
    except SyntaxError:
        return "signature"
    if len(parsed.body) != 1 or not isinstance(parsed.body[0], ast.FunctionDef):
        return "signature"
    function = parsed.body[0]
    positional = function.args.posonlyargs + function.args.args
    required_positional_count = len(positional) - len(function.args.defaults)
    required_positional = positional[:required_positional_count]
    required_keyword_only = [
        argument
        for argument, default in zip(
            function.args.kwonlyargs, function.args.kw_defaults, strict=True
        )
        if default is None
    ]
    accepted = {arg.arg for arg in function.args.posonlyargs}
    accepted.update(arg.arg for arg in function.args.args)
    accepted.update(arg.arg for arg in function.args.kwonlyargs)
    plan_args_ordered = _plan_arguments(plan)
    plan_args = set(plan_args_ordered)
    for name in plan_args_ordered:
        if name not in accepted:
            return name
    posonly_names = {arg.arg for arg in function.args.posonlyargs}
    for arg in function.args.posonlyargs:
        if arg.arg in plan_args or arg in required_positional:
            return arg.arg
    for arg in required_positional:
        if arg.arg not in plan_args and arg.arg not in posonly_names:
            return arg.arg
    for arg in required_keyword_only:
        if arg.arg not in plan_args:
            return arg.arg
    return "signature"


def _target_rejection_reason(
    *,
    source: str,
    relative_path: str,
    target: str,
    label: str,
    plan: TestPlan,
) -> str | None:
    try:
        tree = ast.parse(source, filename=relative_path)
    except SyntaxError as exc:
        line = exc.lineno or 1
        return (
            f"{label} cannot be classified: head snapshot {relative_path} "
            f"has a syntax error at line {line} [SYNTAX_ERROR({line})]; "
            f"{_TARGET_SUPPORT_REASON}"
        )

    parts = target.split(".")
    leaf = parts[-1]
    class_path = parts[:-1]
    if class_path:
        methods = [
            (".".join(class_path), method)
            for class_node in _matching_classes(tree.body, class_path)
            for method in class_node.body
            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
            and method.name == leaf
        ]
        if not methods:
            return (
                f"{label} is absent from the head snapshot ({relative_path}) [ABSENT]; "
                f"{_TARGET_SUPPORT_REASON}"
            )
        classes = ", ".join(dict.fromkeys(name for name, _ in methods))
        return (
            f"{label} is a method on class {classes} and unsupported in the head snapshot "
            f"({relative_path}) [METHOD]; {_TARGET_SUPPORT_REASON}"
        )

    matches: list[
        tuple[ast.FunctionDef | ast.AsyncFunctionDef, tuple[tuple[str, str], ...]]
    ] = []
    _collect_target_defs(tree, leaf, (), matches)
    matches.sort(key=lambda item: (item[0].lineno, item[0].col_offset))
    if not matches:
        return (
            f"{label} is absent from the head snapshot ({relative_path}) [ABSENT]; "
            f"{_TARGET_SUPPORT_REASON}"
        )

    module_matches = [(node, scope) for node, scope in matches if not scope]
    nested_matches = [(node, scope) for node, scope in matches if scope]
    if not module_matches:
        _, earliest_scope = nested_matches[0]
        if earliest_scope[-1][0] == "class":
            classes = ", ".join(
                dict.fromkeys(
                    scope[-1][1]
                    for _, scope in nested_matches
                    if scope[-1][0] == "class"
                )
            )
            return (
                f"{label} is a method on class {classes} and unsupported in the head "
                f"snapshot ({relative_path}) [METHOD]; {_TARGET_SUPPORT_REASON}"
            )
        enclosing_func = earliest_scope[-1][1]
        return (
            f"{label} is nested inside function '{enclosing_func}' and unsupported "
            f"in the head snapshot ({relative_path}) [NESTED]; {_TARGET_SUPPORT_REASON}"
        )

    if len(module_matches) > 1:
        lines = ", ".join(str(node.lineno) for node, _ in module_matches)
        return (
            f"{label} is ambiguous in the head snapshot "
            f"({relative_path}: {len(module_matches)} top-level definitions at lines {lines}) "
            f"[AMBIGUOUS]; {_TARGET_SUPPORT_REASON}"
        )

    top_node = module_matches[0][0]
    if top_node.name.startswith("_"):
        return (
            f"{label} is private (leading '_') and unsupported in the head snapshot "
            f"({relative_path}) [PRIVATE]; {_TARGET_SUPPORT_REASON}"
        )
    if isinstance(top_node, ast.AsyncFunctionDef):
        return (
            f"{label} is an async function and unsupported in the head snapshot "
            f"({relative_path}) [ASYNC]; {_TARGET_SUPPORT_REASON}"
        )

    interfaces = parse_public_functions(source, relative_path)
    matching = [item for item in interfaces if item.name == target]
    if len(matching) != 1:
        return (
            f"{label} cannot be resolved in the head snapshot ({relative_path}) [ABSENT]; "
            f"{_TARGET_SUPPORT_REASON}"
        )
    try:
        compile_plan_tests(plan, approved_interface=matching[0], module_name="impl")
    except PlanValidationError as exc:
        param = _first_offending_parameter(matching[0].signature, plan)
        return (
            f"{label} has an unsupported signature for the approved plan "
            f"({matching[0].signature}: {exc}) [UNSUPPORTED_SIGNATURE({param})]; "
            f"{_TARGET_SUPPORT_REASON}"
        )
    return None


def _resolve_target_interface(
    *,
    repo: Path,
    head: str,
    relative_path: str,
    source: str,
    target: str,
    label: str,
    plan: TestPlan,
) -> PublicFunction:
    if source != _head_blob(repo, head, relative_path):
        raise ValueError(
            f"target source does not match the exact committed head snapshot: {relative_path}"
        )
    rejection = _target_rejection_reason(
        source=source,
        relative_path=relative_path,
        target=target,
        label=label,
        plan=plan,
    )
    if rejection is not None:
        raise ValueError(rejection)
    interfaces = parse_public_functions(source, relative_path)
    matching = [item for item in interfaces if item.name == target]
    if len(matching) != 1:
        raise ValueError(
            f"{label} cannot be resolved in the head snapshot ({relative_path}); "
            f"{_TARGET_SUPPORT_REASON}"
        )
    return matching[0]


def _build_staged_sources(
    repo: Path, head: str, relative_path: str, source: str
) -> StagedSources:
    package_root = _package_root_for(repo, head, relative_path)
    if package_root is None:
        validate_standalone_source(source)
        return flat_sources(source)
    parent = package_root.rpartition("/")[0]
    files: dict[str, str] = {}
    for path in _head_tree_paths(repo, head, package_root):
        if not path.endswith(".py"):
            continue
        key = path[len(parent) + 1 :] if parent else path
        files[key] = _head_blob(repo, head, path)
    target_key = relative_path[len(parent) + 1 :] if parent else relative_path
    if target_key not in files:
        raise ValueError(
            f"package layout does not contain the implementation: {relative_path}"
        )
    if files[target_key] != source:
        raise ValueError("package staging source does not match the head snapshot")
    reserved = {
        "test_spec.py",
        "pr_tests.py",
        "specoracle_pytest_plugin.py",
        "specoracle_mutation_plugin.py",
        "witness_harness.py",
    }
    collisions = sorted(reserved & set(files))
    if collisions:
        raise ValueError(
            "staged package collides with generated harness file: "
            + ", ".join(collisions)
        )
    validate_package_sources(files)
    modules = module_index(files)
    module = next((name for name, path in modules.items() if path == target_key), None)
    if module is None:
        raise ValueError("package layout does not identify the target module")
    return StagedSources(
        module=module,
        target_path=target_key,
        files=tuple(sorted(files.items())),
        layout="package",
    )


def _repository_input(repo: Path, case_dir: Path, filename: str) -> tuple[Path, str]:
    """Return a lexical worktree path and its requested Git-relative path."""
    path = Path(os.path.abspath(case_dir / filename))
    try:
        relative_path = path.relative_to(repo).as_posix()
    except ValueError as exc:
        raise ValueError("case input paths must be inside the repository") from exc
    return path, relative_path


def _resolve_commit(repo: Path, ref: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=repo,
        env=_git_environment(),
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError(f"head ref does not resolve to a commit: {ref}")
    return result.stdout.decode("ascii", errors="strict").strip()


def _resolve_git_root(cwd: Path) -> Path:
    """Resolve the actual Git working tree top-level directory."""
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        env=_git_environment(),
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError("local mode must be run inside a Git working tree")
    raw_root = result.stdout.decode("utf-8", errors="strict").strip()
    if not raw_root:
        raise ValueError("could not determine Git working tree root")
    return Path(raw_root).resolve(strict=True)


def _reviewer_path_pair(raw_path: str, *, base_dir: Path) -> tuple[Path, Path]:
    """Return normalized lexical and resolved paths for a reviewer input."""
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    lexical = Path(os.path.abspath(candidate))
    resolved = candidate.resolve(strict=True)
    return lexical, resolved


def _is_path_redirect(path: Path) -> bool:
    """Detect symbolic links and Windows reparse points without following them."""
    try:
        entry = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return stat.S_ISLNK(entry.st_mode) or bool(
        getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _has_checkout_redirect(candidate: Path, roots: tuple[Path, Path]) -> bool:
    # Inspect raw prefixes before abspath can collapse a link followed by "..".
    for component in (*reversed(candidate.parents), candidate):
        lexical = Path(os.path.abspath(component))
        if any(lexical.is_relative_to(root) for root in roots) and _is_path_redirect(
            component
        ):
            return True
    return False


def _read_reviewer_file(
    repo: Path,
    raw_path: str,
    *,
    max_bytes: int,
    max_chars: int,
    label: str,
    base_dir: Path | None = None,
) -> str:
    """Read a regular UTF-8 reviewer file outside the checkout."""
    if type(raw_path) is not str or not raw_path.strip():
        raise ValueError(f"{label} path must be non-empty")
    repo_lexical = Path(os.path.abspath(repo))
    repo_real = repo.resolve(strict=True)
    anchor = Path(os.path.abspath(base_dir if base_dir is not None else repo))
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = anchor / candidate
    lexical = Path(os.path.abspath(candidate))
    if lexical.is_relative_to(repo_lexical) or lexical.is_relative_to(repo_real):
        raise ValueError(f"{label} must be outside the evaluated checkout")
    if _has_checkout_redirect(candidate, (repo_lexical, repo_real)):
        raise ValueError(f"{label} must not traverse a checkout-controlled link")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"{label} does not exist: {raw_path}") from exc
    if resolved.is_relative_to(repo_real) or resolved.is_relative_to(repo_lexical):
        raise ValueError(f"{label} must be outside the evaluated checkout")
    try:
        file_stat = resolved.stat()
    except OSError as exc:
        raise ValueError(f"{label} cannot be inspected: {raw_path}") from exc
    if not stat.S_ISREG(file_stat.st_mode):
        raise ValueError(f"{label} must be a regular file")
    with resolved.open("rb") as handle:
        raw = handle.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"{label} exceeds size limit")
    text = raw.decode("utf-8", errors="strict")
    if len(text) > max_chars:
        raise ValueError(f"{label} exceeds character limit")
    if not text.strip():
        raise ValueError(f"{label} must be non-empty")
    return text


def _validate_local_report_path(
    *,
    repo: Path,
    raw_report: str,
    base_dir: Path,
    protected_paths: Sequence[tuple[Path, Path]],
    forbid_inside_repo: bool = False,
) -> Path:
    """Validate local-mode report destination without following leaf symlinks."""
    if type(raw_report) is not str or not raw_report.strip():
        raise ValueError("report path must be non-empty")
    repo_lexical = Path(os.path.abspath(repo))
    repo_real = repo.resolve(strict=True)
    protected_roots = [repo_lexical, repo_real]
    if forbid_inside_repo:
        git_env = _git_environment()
        common_result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_real),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            env=git_env,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if common_result.returncode != 0:
            raise ValueError("could not determine the common Git directory")
        common_dir = Path(
            common_result.stdout.decode("utf-8", errors="strict").strip()
        ).resolve(strict=True)
        protected_roots.append(common_dir)

    candidate = Path(raw_report)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    lexical = Path(os.path.abspath(candidate))

    if _is_path_redirect(lexical):
        raise ValueError("report path must not be a symlink or junction")

    if _has_checkout_redirect(candidate, (repo_lexical, repo_real)):
        raise ValueError(
            "report path must not traverse a symlink or junction inside the evaluated checkout"
        )

    if os.path.lexists(lexical):
        try:
            entry_stat = os.lstat(lexical)
        except OSError as exc:
            raise ValueError(f"report path cannot be inspected: {raw_report}") from exc
        if not stat.S_ISREG(entry_stat.st_mode):
            raise ValueError("report path must be a regular file")

    try:
        parent_resolved = lexical.parent.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ValueError("report path parent cannot be resolved safely") from exc
    resolved = parent_resolved / lexical.name

    if forbid_inside_repo and any(
        path.is_relative_to(root)
        for path in (lexical, resolved)
        for root in protected_roots
    ):
        raise ValueError("report path must be outside the evaluated checkout")

    for protected_lexical, protected_resolved in protected_paths:
        if lexical == protected_lexical or resolved == protected_resolved:
            raise ValueError("report path must not alias a trusted reviewer input file")
        for existing in (lexical, resolved):
            if os.path.lexists(existing) and os.path.lexists(protected_resolved):
                try:
                    if os.path.samefile(existing, protected_resolved):
                        raise ValueError(
                            "report path must not alias a trusted reviewer input file"
                        )
                except OSError as exc:
                    raise ValueError(
                        f"report path cannot be compared to reviewer input: {raw_report}"
                    ) from exc

    return resolved


def _write_local_report_atomic(
    *,
    repo: Path,
    raw_report: str,
    content: str,
    base_dir: Path,
    protected_paths: Sequence[tuple[Path, Path]],
    forbid_inside_repo: bool = False,
) -> Path:
    """Write a report through a directory handle anchored to its validated parent."""
    target = _validate_local_report_path(
        repo=repo,
        raw_report=raw_report,
        base_dir=base_dir,
        protected_paths=protected_paths,
        forbid_inside_repo=forbid_inside_repo,
    )
    _create_report_parent(target.parent)
    target = _validate_local_report_path(
        repo=repo,
        raw_report=raw_report,
        base_dir=base_dir,
        protected_paths=protected_paths,
        forbid_inside_repo=forbid_inside_repo,
    )
    if os.name == "nt":
        locks = _lock_windows_directory_chain(target.parent)
        try:
            current = _validate_local_report_path(
                repo=repo,
                raw_report=raw_report,
                base_dir=base_dir,
                protected_paths=protected_paths,
                forbid_inside_repo=forbid_inside_repo,
            )
            if current.parent != target.parent:
                raise ValueError("report directory changed during validation")
            _write_report_windows_locked(target.parent, target.name, content, locks)
        finally:
            _close_windows_directory_chain(locks)
        return target

    parent_fd = _open_posix_directory_chain(target.parent)
    tmp_name = f".specoracle-report-{secrets.token_hex(16)}.tmp"
    file_fd: int | None = None
    try:
        file_fd = os.open(
            tmp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
            dir_fd=parent_fd,
        )
        encoded = content.encode("utf-8")
        offset = 0
        while offset < len(encoded):
            offset += os.write(file_fd, encoded[offset:])
        os.fsync(file_fd)
        os.close(file_fd)
        file_fd = None
        os.replace(
            tmp_name,
            target.name,
            src_dir_fd=parent_fd,
            dst_dir_fd=parent_fd,
        )
        os.fsync(parent_fd)
    finally:
        if file_fd is not None:
            os.close(file_fd)
        try:
            os.unlink(tmp_name, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
        finally:
            os.close(parent_fd)
    return target


def _open_posix_directory_chain(parent: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    parts = parent.parts
    if not parts or not parent.is_absolute():
        raise ValueError("report directory must be absolute")
    fd = os.open(parts[0], flags)
    try:
        for component in parts[1:]:
            next_fd = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except OSError as exc:
        os.close(fd)
        raise ValueError("report directory could not be anchored") from exc


def _lock_windows_directory_chain(parent: Path) -> list[int]:
    handles: list[int] = []
    current = Path(parent.anchor)
    try:
        if not parent.parts[1:]:
            # The anchor is also the destination directory for a root report.
            handle = _open_windows_directory_handle(current, 0x80 | 0x01 | 0x02)
            handles.append(handle)
            _validate_windows_directory_handle(handle)
            return handles

        root_handle = _open_windows_directory_handle(current, 0x80)
        handles.append(root_handle)
        _validate_windows_directory_handle(root_handle)
        for index, component in enumerate(parent.parts[1:]):
            access = 0x80  # FILE_READ_ATTRIBUTES
            if index == len(parent.parts[1:]) - 1:
                access |= 0x01 | 0x02  # list and add children
            is_destination = index == len(parent.parts[1:]) - 1
            try:
                handle = _open_windows_directory_relative(
                    handles[-1], component, access, share_delete=not is_destination
                )
            except OSError as exc:
                if "0xC0000034" not in str(exc) and exc.errno != 2:
                    raise
                try:
                    _create_windows_directory_relative(handles[-1], component)
                except OSError as create_exc:
                    if "0xC0000035" not in str(create_exc) and create_exc.errno != 183:
                        raise
                handle = _open_windows_directory_relative(
                    handles[-1], component, access, share_delete=not is_destination
                )
            handles.append(handle)
            _validate_windows_directory_handle(handle)
            current /= component
        return handles
    except (OSError, ValueError):
        _close_windows_directory_chain(handles)
        raise


def _open_windows_directory_handle(path: Path, access: int) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(
        str(path),
        access,
        0x01 | 0x02 | 0x04,
        None,
        3,
        0x02000000 | 0x00200000,
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), "could not lock report directory")
    return handle


class _WindowsDirectoryOpenError(OSError):
    def __init__(self, status: int, component: str, share_delete: bool) -> None:
        self.ntstatus = status & 0xFFFFFFFF
        super().__init__(
            f"NtOpenFile(report directory component {component!r}) failed with "
            f"NTSTATUS 0x{self.ntstatus:08X}, share_delete={share_delete}"
        )


def _open_windows_directory_relative(
    parent_handle: int, component: str, access: int, *, share_delete: bool = True
) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Open a child directory using its parent's held NT handle."""
    from ctypes import wintypes

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", wintypes.LPWSTR),
        ]

    class OBJECT_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.ULONG),
            ("RootDirectory", wintypes.HANDLE),
            ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
            ("Attributes", wintypes.ULONG),
            ("SecurityDescriptor", wintypes.LPVOID),
            ("SecurityQualityOfService", wintypes.LPVOID),
        ]

    name_buffer = ctypes.create_unicode_buffer(component)
    encoded_component = component.encode("utf-16-le")
    name = UNICODE_STRING(
        len(encoded_component),
        len(encoded_component),
        ctypes.cast(name_buffer, wintypes.LPWSTR),
    )
    attributes = OBJECT_ATTRIBUTES(
        ctypes.sizeof(OBJECT_ATTRIBUTES),
        parent_handle,
        ctypes.pointer(name),
        0x40,
        None,
        None,
    )
    io_status = ctypes.create_string_buffer(16)
    handle = wintypes.HANDLE()
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtOpenFile.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.ULONG,
        ctypes.POINTER(OBJECT_ATTRIBUTES),
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
    ]
    ntdll.NtOpenFile.restype = wintypes.LONG
    share_access = 0x01 | 0x02 | (0x04 if share_delete else 0)
    status = ntdll.NtOpenFile(
        ctypes.byref(handle),
        access | 0x00100000,
        ctypes.byref(attributes),
        io_status,
        share_access,
        0x01 | 0x20 | 0x00200000,
    )
    if status < 0:
        raise _WindowsDirectoryOpenError(status, component, share_delete)
    if handle.value is None:
        raise OSError("NtOpenFile(report directory) returned no handle")
    return int(handle.value)


def _validate_windows_directory_handle(handle: int) -> None:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    from ctypes import wintypes

    class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [("dwFileAttributes", wintypes.DWORD), ("_rest", ctypes.c_byte * 48)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(BY_HANDLE_FILE_INFORMATION),
    ]
    kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    info = BY_HANDLE_FILE_INFORMATION()
    if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise OSError(ctypes.get_last_error(), "could not inspect report directory")
    if not info.dwFileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY:
        raise ValueError("report path component is not a directory")
    if info.dwFileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("report directory must not traverse a reparse point")


def _close_windows_directory_chain(handles: Sequence[int]) -> None:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    if os.name != "nt":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for handle in reversed(handles):
        kernel32.CloseHandle(handle)


def _create_report_parent(parent: Path) -> None:
    """Create a report directory chain without path-based Windows mkdir races."""
    if os.name != "nt":
        parent.mkdir(parents=True, exist_ok=True)
        return
    handles = _lock_windows_directory_chain(parent)
    _close_windows_directory_chain(handles)


def _create_windows_directory_relative(parent_handle: int, component: str) -> None:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Create a single child directory relative to an already-held parent."""
    from ctypes import wintypes

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", wintypes.LPWSTR),
        ]

    class OBJECT_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.ULONG),
            ("RootDirectory", wintypes.HANDLE),
            ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
            ("Attributes", wintypes.ULONG),
            ("SecurityDescriptor", wintypes.LPVOID),
            ("SecurityQualityOfService", wintypes.LPVOID),
        ]

    name_buffer = ctypes.create_unicode_buffer(component)
    encoded = component.encode("utf-16-le")
    name = UNICODE_STRING(
        len(encoded), len(encoded), ctypes.cast(name_buffer, wintypes.LPWSTR)
    )
    attributes = OBJECT_ATTRIBUTES(
        ctypes.sizeof(OBJECT_ATTRIBUTES),
        parent_handle,
        ctypes.pointer(name),
        0x40,
        None,
        None,
    )
    io_status = ctypes.create_string_buffer(16)
    handle = wintypes.HANDLE()
    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    ntdll.NtCreateFile.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.ULONG,
        ctypes.POINTER(OBJECT_ATTRIBUTES),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    ntdll.NtCreateFile.restype = wintypes.LONG
    status = ntdll.NtCreateFile(
        ctypes.byref(handle),
        0x00100002,
        ctypes.byref(attributes),
        ctypes.byref(io_status),
        None,
        0x10,
        0x7,
        2,
        0x00200000 | 0x00000001,  # FILE_OPEN_REPARSE_POINT | FILE_DIRECTORY_FILE
        None,
        0,
    )
    if status < 0:
        raise OSError(
            f"NtCreateFile(directory) failed with NTSTATUS 0x{status & 0xFFFFFFFF:08X}"
        )
    if handle.value is not None:
        _close_windows_directory_chain((int(handle.value),))


def _windows_path_is_reparse_point(path: Path) -> bool:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Return whether a path is a reparse point without Python 3.12 APIs."""
    try:
        attributes = path.lstat().st_file_attributes
    except FileNotFoundError:
        return False
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _windows_directory_identity(handle: int) -> tuple[int, int]:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Return volume serial and file index for an open Windows directory."""
    from ctypes import wintypes

    class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", wintypes.FILETIME),
            ("ftLastAccessTime", wintypes.FILETIME),
            ("ftLastWriteTime", wintypes.FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(BY_HANDLE_FILE_INFORMATION),
    ]
    kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    info = BY_HANDLE_FILE_INFORMATION()
    if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise OSError(ctypes.get_last_error(), "could not inspect report directory")
    file_index = (info.nFileIndexHigh << 32) | info.nFileIndexLow
    return info.dwVolumeSerialNumber, file_index


def _write_report_windows_locked(
    parent: Path, filename: str, content: str, locks: Sequence[int]
) -> None:
    """Atomically write relative to the validated, held Windows directory handle."""
    root_handle = locks[-1]
    temporary_name = f".specoracle-report-{secrets.token_hex(16)}.tmp"
    temporary_handle: int | None = None
    created_handle: int | None = None
    cleanup_temporary = False
    primary_error: BaseException | None = None
    file_fd: int | None = None
    try:
        temporary_handle = _create_windows_file_relative(root_handle, temporary_name)
        created_handle = temporary_handle
        cleanup_temporary = True
        file_fd = _open_windows_os_handle(temporary_handle)
        temporary_handle = None  # ownership transferred to the CRT descriptor
        encoded = content.encode("utf-8")
        offset = 0
        while offset < len(encoded):
            offset += _write_windows_report_chunk(file_fd, encoded[offset:])
        os.fsync(file_fd)
        _rename_windows_file_relative(
            _windows_os_handle(file_fd), root_handle, filename
        )
        cleanup_temporary = False
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        if created_handle is not None and cleanup_temporary:
            # The CRT owns this handle until close. Avoid another fallible lookup.
            try:
                _delete_windows_file_handle(created_handle)
            except OSError as cleanup_error:
                if primary_error is not None:
                    primary_error.add_note(
                        f"temporary report cleanup failed: {cleanup_error}"
                    )
                else:
                    raise
        if temporary_handle is not None:
            _close_windows_directory_chain((temporary_handle,))
        if file_fd is not None:
            try:
                os.close(file_fd)
            except OSError as close_error:
                if primary_error is None:
                    raise
                primary_error.add_note(f"temporary report close failed: {close_error}")


def _write_windows_report_chunk(file_fd: int, chunk: bytes) -> int:
    return os.write(file_fd, chunk)


def _create_windows_file_relative(root_handle: int, name: str) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Create a new file using an NT relative open rooted at a held directory."""
    from ctypes import wintypes

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", wintypes.LPWSTR),
        ]

    class OBJECT_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.ULONG),
            ("RootDirectory", wintypes.HANDLE),
            ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
            ("Attributes", wintypes.ULONG),
            ("SecurityDescriptor", wintypes.LPVOID),
            ("SecurityQualityOfService", wintypes.LPVOID),
        ]

    encoded_name = name.encode("utf-16-le")
    buffer = ctypes.create_unicode_buffer(name)
    object_name = UNICODE_STRING(
        len(encoded_name),
        max(len(encoded_name) + 2, ctypes.sizeof(buffer)),
        ctypes.cast(buffer, wintypes.LPWSTR),
    )
    attributes = OBJECT_ATTRIBUTES(
        ctypes.sizeof(OBJECT_ATTRIBUTES),
        root_handle,
        ctypes.pointer(object_name),
        0x40,
        None,
        None,
    )
    io_status = ctypes.create_string_buffer(16)
    handle = wintypes.HANDLE()
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtCreateFile.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.ULONG,
        ctypes.POINTER(OBJECT_ATTRIBUTES),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.c_void_p,
        wintypes.ULONG,
    ]
    ntdll.NtCreateFile.restype = wintypes.LONG
    status = ntdll.NtCreateFile(
        ctypes.byref(handle),
        0x00110083,  # Include DELETE so the temporary file can be renamed.
        ctypes.byref(attributes),
        ctypes.byref(io_status),
        None,
        0x80,
        0x1,  # Share reads, but block writes and deletes until publication.
        2,
        0x20 | 0x00200000,
        None,
        0,
    )
    if status < 0:
        raise OSError(f"NtCreateFile failed with NTSTATUS 0x{status & 0xFFFFFFFF:08X}")
    if handle.value is None:
        raise OSError("NtCreateFile succeeded without returning a file handle")
    return int(handle.value)


def _delete_windows_file_handle(handle: int) -> None:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Delete the temporary file represented by its original open handle."""
    from ctypes import wintypes

    class IO_STATUS_BLOCK(ctypes.Structure):
        _fields_ = [("Status", wintypes.LONG), ("Information", ctypes.c_size_t)]

    io_status = IO_STATUS_BLOCK()
    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    delete = wintypes.BOOLEAN(1)
    ntdll.NtSetInformationFile.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(IO_STATUS_BLOCK),
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
    ]
    ntdll.NtSetInformationFile.restype = wintypes.LONG
    status = ntdll.NtSetInformationFile(
        handle,
        ctypes.byref(io_status),
        ctypes.byref(delete),
        ctypes.sizeof(delete),
        13,
    )
    if status < 0:
        raise OSError(
            f"NtSetInformationFile(FileDispositionInformation) failed with NTSTATUS 0x{status & 0xFFFFFFFF:08X}"
        )


def _open_windows_os_handle(handle: int) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    import msvcrt

    return msvcrt.open_osfhandle(handle, os.O_WRONLY)


def _windows_os_handle(file_fd: int) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    import msvcrt

    return msvcrt.get_osfhandle(file_fd)


def _rename_windows_file_relative(
    file_handle: int, root_handle: int, name: str
) -> None:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Replace a report name relative to the held directory, without path lookup."""
    from ctypes import wintypes

    class FILE_RENAME_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("ReplaceIfExists", wintypes.BOOLEAN),
            ("RootDirectory", wintypes.HANDLE),
            ("FileNameLength", wintypes.ULONG),
            ("FileName", wintypes.WCHAR * 1),
        ]

    class IO_STATUS_BLOCK(ctypes.Structure):
        _fields_ = [
            ("Status", wintypes.LONG),
            ("Information", ctypes.c_size_t),
        ]

    encoded_name = name.encode("utf-16-le")
    size = max(
        FILE_RENAME_INFORMATION.FileName.offset + len(encoded_name),
        ctypes.sizeof(FILE_RENAME_INFORMATION),
    )
    info = ctypes.create_string_buffer(size)
    rename = ctypes.cast(info, ctypes.POINTER(FILE_RENAME_INFORMATION)).contents
    rename.ReplaceIfExists = 1
    rename.RootDirectory = root_handle
    rename.FileNameLength = len(encoded_name)
    ctypes.memmove(
        ctypes.addressof(info) + FILE_RENAME_INFORMATION.FileName.offset,
        encoded_name,
        len(encoded_name),
    )
    io_status = IO_STATUS_BLOCK()
    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    ntdll.NtSetInformationFile.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(IO_STATUS_BLOCK),
        ctypes.c_void_p,
        wintypes.ULONG,
        wintypes.ULONG,
    ]
    ntdll.NtSetInformationFile.restype = wintypes.LONG
    status = ntdll.NtSetInformationFile(
        file_handle,
        ctypes.byref(io_status),
        info,
        size,
        10,  # FileRenameInformation
    )
    if status < 0:
        raise OSError(
            f"NtSetInformationFile(FileRenameInformation) failed with "
            f"NTSTATUS 0x{status & 0xFFFFFFFF:08X}"
        )


def _open_windows_directory_for_identity(path: Path) -> int:
    if sys.platform != "win32":
        raise OSError("Windows native operation is only available on Windows")
    """Open a directory handle for a one-shot identity comparison."""
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(
        str(path), 0x80, 0x01 | 0x02 | 0x04, None, 3, 0x02000000 | 0x00200000, None
    )
    if handle == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), "could not open report directory")
    return handle


def _validate_cache_directory(*, repo: Path, raw_path: str, base_dir: Path) -> Path:
    """Return a reviewer-owned plan cache directory outside the checkout."""
    if type(raw_path) is not str or not raw_path.strip():
        raise ValueError("plan cache directory must be non-empty")
    repo_lexical = Path(os.path.abspath(repo))
    repo_real = repo.resolve(strict=True)
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    lexical = Path(os.path.abspath(candidate))
    if lexical.is_relative_to(repo_lexical) or lexical.is_relative_to(repo_real):
        raise ValueError("plan cache directory must be outside the evaluated checkout")
    if _has_checkout_redirect(candidate, (repo_lexical, repo_real)):
        raise ValueError(
            "plan cache directory must not traverse a checkout-controlled link"
        )
    if lexical.exists():
        try:
            resolved = lexical.resolve(strict=True)
        except OSError as exc:
            raise ValueError("plan cache directory cannot be inspected") from exc
        if resolved.is_relative_to(repo_real) or resolved.is_relative_to(repo_lexical):
            raise ValueError(
                "plan cache directory must be outside the evaluated checkout"
            )
        if not resolved.is_dir():
            raise ValueError("plan cache path must be a directory")
        return resolved
    return lexical


def _repository_cache_directory(repo: Path, directory: Path) -> Path:
    """Namespace a shared reviewer cache by the evaluated checkout identity."""
    identity = str(repo.resolve(strict=True)).casefold().encode("utf-8")
    namespace = hashlib.sha256(identity).hexdigest()
    return directory / namespace


def _sha256_text(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def _plan_to_json(plan: TestPlan) -> str:
    """Serialize a validated v1 or v2 plan in canonical JSON."""
    if type(plan) is StructuredTestPlan:
        data: dict[str, object] = {
            "version": 1,
            "target": plan.target,
            "criterion": plan.criterion,
            "input": {
                "kind": "integer_range",
                "argument": plan.input_strategy.argument,
                "minimum": plan.input_strategy.minimum,
                "maximum": plan.input_strategy.maximum,
            },
            "assertion": {
                "kind": "true_at_or_above",
                "argument": plan.assertion.argument,
                "threshold": plan.assertion.threshold,
            },
        }
    elif type(plan) is ExactExamplesPlan:
        data = {
            "version": 2,
            "target": plan.target,
            "criterion": plan.criterion,
            "family": "exact_examples",
            "argument": plan.argument,
            "examples": [
                {"value": item.value, "expected": item.expected}
                for item in plan.examples
            ],
        }
    elif type(plan) is ExceptionPlan:
        data = {
            "version": 2,
            "target": plan.target,
            "criterion": plan.criterion,
            "family": "expected_exceptions",
            "argument": plan.argument,
            "cases": [
                (
                    {"value": item.value, "expected": item.expected}
                    if item.raises is None
                    else {"value": item.value, "raises": item.raises}
                )
                for item in plan.cases
            ],
        }
    elif type(plan) is IntervalPlan:
        data = {
            "version": 2,
            "target": plan.target,
            "criterion": plan.criterion,
            "family": "intervals",
            "argument": plan.argument,
            "minimum": plan.minimum,
            "maximum": plan.maximum,
            "true_minimum": plan.true_minimum,
            "true_maximum": plan.true_maximum,
        }
    else:
        if type(plan) is not MultipleArgumentsPlan:
            raise PlanValidationError(
                "an exactly validated structured plan is required"
            )
        data = {
            "version": 2,
            "target": plan.target,
            "criterion": plan.criterion,
            "family": "multiple_arguments",
            "arguments": [
                {
                    "argument": item.argument,
                    "minimum": item.minimum,
                    "maximum": item.maximum,
                }
                for item in plan.arguments
            ],
            "assertion": {
                "kind": "true_when_all_at_or_above",
                "thresholds": {
                    item.argument: threshold
                    for item, threshold in zip(
                        plan.arguments, plan.thresholds, strict=True
                    )
                },
            },
        }
    return json.dumps(data, indent=2, ensure_ascii=True)


def _validate_candidate_against_approved(
    candidate: TestPlan,
    approved: TestPlan,
) -> str | None:
    """Confirm candidate target, family, argument, assertion, and bounds."""
    if type(candidate) is not type(approved):
        return "candidate plan family does not match approved plan"
    if type(approved) is not StructuredTestPlan:
        if candidate != approved:
            return "candidate plan does not match approved plan"
        return None
    assert type(candidate) is StructuredTestPlan
    if candidate.target != approved.target:
        return "candidate target does not match approved plan"
    if candidate.input_strategy.argument != approved.input_strategy.argument:
        return "candidate argument does not match approved plan"
    if candidate.assertion != approved.assertion:
        return "candidate assertion does not match approved plan"
    if (
        candidate.input_strategy.minimum < approved.input_strategy.minimum
        or candidate.input_strategy.maximum > approved.input_strategy.maximum
    ):
        return "candidate sampling bounds exceed approved plan bounds"
    return None


def _verify_one_target(
    *,
    repo: Path,
    head: str,
    relative_path: str,
    source: str,
    interface: PublicFunction,
    changed_lines: set[int],
    test_source: str,
    plan: TestPlan,
    image: str,
    timeout: float,
    budget: ReviewBudget,
    accepted_local_interface: object | None,
) -> tuple[CompiledTests, VerificationResult]:
    staged = _build_staged_sources(repo, head, relative_path, source)
    compiled = compile_plan_tests(
        plan, approved_interface=interface, module_name=staged.module
    )
    verification = run_verification(
        source=source,
        test_source=test_source,
        generated=compiled.source,
        plan=plan,
        changed_lines=changed_lines,
        image=image,
        timeout=timeout,
        run_sandbox=run_sandbox,
        evaluate_mutants=evaluate_mutants,
        run_boundary_witness=run_boundary_witness,
        accepted_local_interface=accepted_local_interface,  # type: ignore[arg-type]
        budget=budget,
        expected_tests=compiled.expected_tests,
        staged=staged,
    )
    return compiled, verification


def _linked_execution_targets(
    coverage: RequirementCoverage, plan: TestPlan, primary_identifier: str
) -> tuple[ChangedCallable, ...]:
    targets: list[ChangedCallable] = []
    seen = {primary_identifier}
    for clause in coverage.clause_coverages:
        for item in clause.linked:
            if item.identifier in seen:
                continue
            if item.qualified_name != plan.target:
                continue
            seen.add(item.identifier)
            targets.append(item)
    return tuple(targets)


def _resolve_linked_target(
    repo: Path,
    head: str,
    extraction: object,
    target: ChangedCallable,
    plan: TestPlan,
) -> tuple[str, PublicFunction, set[int]]:
    source = _head_blob(repo, head, target.path)
    changed_lines_map = getattr(extraction, "changed_lines", {})
    changed_lines = set(changed_lines_map.get(target.path, ()))
    interface = _resolve_target_interface(
        repo=repo,
        head=head,
        relative_path=target.path,
        source=source,
        target=target.qualified_name,
        label=f"linked callable {target.identifier}",
        plan=plan,
    )
    if not changed_lines:
        raise ValueError(
            f"head diff contains no changed lines for linked callable {target.identifier}"
        )
    return source, interface, changed_lines


def _combine_verifications(
    executions: list[tuple[str, VerificationResult]],
) -> tuple[VerificationResult, tuple[BoundaryWitnessResult, ...]]:
    if len(executions) == 1:
        return executions[0][1], ()
    property_complete = all(
        verification.property_check.complete for _, verification in executions
    )
    values = [verification.property_check.evidence for _, verification in executions]
    if all(value is True for value in values):
        property_evidence: bool | None = True
    elif any(value is False for value in values):
        property_evidence = False
    else:
        property_evidence = None
    property_limitations = tuple(
        f"{identifier}: {detail}"
        for identifier, verification in executions
        for detail in verification.property_check.limitations
    )
    property_stage = StageResult[bool](
        property_evidence, property_complete, property_limitations
    )

    mutation_complete = True
    mutation_limitations: list[str] = []
    merged_outcomes = []
    baseline = None
    baseline_errors: list[str] = []
    reports: list[MutationReport] = []
    unrun = 0
    reasons: list[str] = []
    all_mutation_evidence_complete = True
    for identifier, verification in executions:
        if (
            not verification.mutation.complete
            or type(verification.mutation.evidence) is not MutationReport
        ):
            all_mutation_evidence_complete = False
        if not verification.mutation.complete:
            mutation_complete = False
        mutation_limitations.extend(
            f"{identifier}: {detail}" for detail in verification.mutation.limitations
        )
        report = verification.mutation.evidence
        if type(report) is not MutationReport:
            continue
        reports.append(report)
        if baseline is None and report.baseline is not None:
            baseline = report.baseline
        if report.baseline_error:
            baseline_errors.append(f"{identifier}: {report.baseline_error}")
        for outcome in report.outcomes:
            merged_outcomes.append(
                outcome
                if outcome.target is not None
                else replace(outcome, target=identifier)
            )
        unrun += report.unrun
        if report.incomplete_reason:
            reasons.append(f"{identifier}: {report.incomplete_reason}")
    if reports:
        baseline_missing = any(report.baseline is None for report in reports)
        baseline_error = "; ".join(baseline_errors)
        if baseline_missing:
            baseline_error = (
                f"{baseline_error}; missing baseline for one or more targets"
                if baseline_error
                else "missing baseline for one or more targets"
            )
        killed = sum(item.status == "killed" for item in merged_outcomes)
        survived = sum(item.status == "survived" for item in merged_outcomes)
        resolved = killed + survived
        if resolved:
            score: float | None = killed / resolved
        elif all_mutation_evidence_complete:
            scores = [report.score for report in reports]
            score = 1.0 if scores and all(value == 1.0 for value in scores) else None
        else:
            score = None
            reasons.append(
                "mutation evidence is missing or incomplete for one or more targets"
            )
        merged_report = MutationReport(
            baseline,
            baseline_error or None,
            tuple(merged_outcomes),
            unrun,
            score,
            "; ".join(reasons) or None,
        )
    else:
        merged_report = None
    mutation_stage = StageResult[MutationReport](
        merged_report, mutation_complete, tuple(mutation_limitations)
    )

    witness_entries = [
        (identifier, verification.witness)
        for identifier, verification in executions
        if verification.witness is not None
    ]
    if not witness_entries:
        witness_stage = None
        extra_witnesses: tuple[BoundaryWitnessResult, ...] = ()
    else:
        witness_complete = all(stage.complete for _, stage in witness_entries)
        witness_limitations = tuple(
            f"{identifier}: {detail}"
            for identifier, stage in witness_entries
            for detail in stage.limitations
        )
        first_evidence = next(
            (
                stage.evidence
                for _, stage in witness_entries
                if stage.evidence is not None
            ),
            None,
        )
        witness_stage = StageResult[BoundaryWitnessResult](
            first_evidence, witness_complete, witness_limitations
        )
        extra_witnesses = tuple(
            stage.evidence
            for _, stage in witness_entries[1:]
            if stage.evidence is not None
        )
    return (
        VerificationResult(property_stage, mutation_stage, witness_stage),
        extra_witnesses,
    )


def _execution_outcomes(
    executions: list[tuple[str, VerificationResult]],
) -> dict[str, str]:
    outcomes: dict[str, str] = {}
    for identifier, verification in executions:
        witness = verification.witness.evidence if verification.witness else None
        if verification.property_check.evidence is False or (
            witness is not None and witness.has_confirmed_mismatch
        ):
            outcomes[identifier] = "failed"
        elif (
            not verification.checks_complete
            or verification.property_check.evidence is None
        ):
            outcomes[identifier] = "incomplete"
        else:
            outcomes[identifier] = "passed"
    return outcomes


def _requirement_evidence(
    coverage: RequirementCoverage | None,
    outcomes: dict[str, str] | None = None,
    *,
    primary_identifier: str,
    criterion: str | None = None,
) -> RequirementEvidence | None:
    if coverage is None:
        return None
    return assess_requirement_coverage(
        coverage,
        executed_outcomes=outcomes
        if outcomes is not None
        else {primary_identifier: "incomplete"},
        evidenced_requirement_ids=(
            frozenset(
                clause.clause.requirement_id
                for clause in coverage.clause_coverages
                if criterion is not None and criterion in clause.clause.text
            )
            if criterion is not None
            else frozenset()
        ),
    )


_MAX_EXECUTION_TARGETS = 20


def _execute_targets(
    *,
    repo: Path,
    head: str,
    extraction: object,
    coverage: RequirementCoverage | None,
    plan: TestPlan,
    primary_identifier: str,
    primary_path: str,
    primary_source: str,
    primary_interface: PublicFunction,
    primary_changed_lines: set[int],
    test_source: str,
    image: str,
    timeout: float,
    budget: ReviewBudget,
    accepted_local_interface: object | None,
) -> list[tuple[str, CompiledTests, VerificationResult]]:
    targets: list[tuple[ChangedCallable, str, PublicFunction, set[int]]] = []
    if coverage is not None:
        for linked in _linked_execution_targets(coverage, plan, primary_identifier):
            source, interface, changed_lines = _resolve_linked_target(
                repo, head, extraction, linked, plan
            )
            targets.append((linked, source, interface, changed_lines))
    if len(targets) + 1 > _MAX_EXECUTION_TARGETS:
        raise ValueError("requirement map links too many execution targets")
    # Resolve and compile every target before the first sandbox invocation so
    # malformed late targets cannot leave a partial multi-target review.
    preflight: list[tuple[str, str, PublicFunction]] = [
        (primary_path, primary_source, primary_interface)
    ] + [(target.path, source, interface) for target, source, interface, _ in targets]
    for relative_path, source, interface in preflight:
        staged = _build_staged_sources(repo, head, relative_path, source)
        compile_plan_tests(
            plan, approved_interface=interface, module_name=staged.module
        )
    results: list[tuple[str, CompiledTests, VerificationResult]] = []
    all_targets = [
        (
            primary_identifier,
            primary_path,
            primary_source,
            primary_interface,
            primary_changed_lines,
        )
    ] + [
        (target.identifier, target.path, source, interface, changed_lines)
        for target, source, interface, changed_lines in targets
    ]
    for identifier, relative_path, source, interface, changed_lines in all_targets:
        staged = _build_staged_sources(repo, head, relative_path, source)
        compiled = compile_plan_tests(
            plan, approved_interface=interface, module_name=staged.module
        )
        try:
            _, verification = _verify_one_target(
                repo=repo,
                head=head,
                relative_path=relative_path,
                source=source,
                interface=interface,
                changed_lines=changed_lines,
                test_source=test_source,
                plan=plan,
                image=image,
                timeout=timeout,
                budget=budget,
                accepted_local_interface=accepted_local_interface,
            )
        except (SandboxError, ValueError, OSError, RuntimeError) as exc:
            reason = f"target execution could not be completed: {type(exc).__name__}"
            verification = VerificationResult(
                StageResult[bool](None, False, (reason,)),
                StageResult[MutationReport](None, False, (reason,)),
                None,
            )
        results.append((identifier, compiled, verification))
    return results


def _resolve_mode(args: argparse.Namespace) -> str:
    """Validate CLI flag combinations and return legacy, local_live, or local_replay."""
    local_ticket = getattr(args, "local_ticket", None)
    approved_plan = getattr(args, "approved_plan", None)
    replay_approved = bool(getattr(args, "replay_approved_plan", False))
    local_model = getattr(args, "local_model", None)
    plan_cache_dir = getattr(args, "plan_cache_dir", None)
    requirement_map = getattr(args, "requirement_map", None)

    if (
        local_ticket is None
        and approved_plan is None
        and not replay_approved
        and local_model is None
        and plan_cache_dir is None
        and requirement_map is None
    ):
        return "legacy"

    if requirement_map is not None and (
        type(requirement_map) is not str or not requirement_map.strip()
    ):
        raise ValueError("--requirement-map must be a non-empty path")

    if plan_cache_dir is not None:
        if type(plan_cache_dir) is not str or not plan_cache_dir.strip():
            raise ValueError("--plan-cache-dir must be a non-empty path")
        if replay_approved:
            raise ValueError("--plan-cache-dir is only allowed in live local mode")

    if local_model is not None:
        if type(local_model) is not str or not local_model.strip():
            raise ValueError("--local-model must be a non-empty string")
        if replay_approved:
            raise ValueError("--local-model is only allowed in live local mode")
        if not local_ticket or not approved_plan:
            raise ValueError(
                "--local-model requires --local-ticket and --approved-plan"
            )

    if not local_ticket or not approved_plan:
        raise ValueError("local mode requires both --local-ticket and --approved-plan")
    return "local_replay" if replay_approved else "local_live"


def _run_check(args: argparse.Namespace) -> tuple[CheckResult, int]:
    started = time.monotonic()
    mode = _resolve_mode(args)
    budget = None if mode == "legacy" else ReviewBudget()
    cwd = Path.cwd().resolve()
    repo = cwd if mode == "legacy" else _resolve_git_root(cwd)
    case_dir = Path(args.case_dir)
    if not case_dir.is_absolute():
        case_dir = cwd / case_dir
    case_dir = Path(os.path.abspath(case_dir))

    implementation, relative_implementation = _repository_input(
        repo, case_dir, args.implementation
    )
    _, relative_tests = _repository_input(repo, case_dir, args.tests)

    if mode == "legacy":
        _, relative_ticket = _repository_input(repo, case_dir, args.ticket)
        _, relative_plan = _repository_input(repo, case_dir, args.plan)
        head_sha = _resolve_commit(repo, args.head)
        if not _head_has_path(repo, head_sha, relative_implementation):
            raise ValueError(
                f"target {args.target!r} is absent from the head snapshot "
                f"({relative_implementation}); {_TARGET_SUPPORT_REASON}"
            )
        source = _head_blob(repo, head_sha, relative_implementation)
        ticket = _head_blob(repo, head_sha, relative_ticket)
        test_source = _head_blob(repo, head_sha, relative_tests)
        plan_source = _head_blob(repo, head_sha, relative_plan)
        extraction = extract_changes(
            base_ref=args.base, head_ref=head_sha, ticket_text=ticket, repo=repo
        )
        changed_lines = set(extraction.changed_lines.get(relative_implementation, ()))
        plan = parse_plan_json(plan_source)
        interface = _resolve_target_interface(
            repo=repo,
            head=head_sha,
            relative_path=relative_implementation,
            source=source,
            target=args.target,
            label=f"target {args.target!r}",
            plan=plan,
        )
        if not changed_lines:
            raise ValueError("head diff contains no changed implementation lines")
        if plan.criterion not in ticket:
            raise PlanValidationError("plan criterion is not an exact ticket substring")
        staged = _build_staged_sources(repo, head_sha, relative_implementation, source)
        compiled = compile_plan_tests(
            plan, approved_interface=interface, module_name=staged.module
        )
        verification = run_verification(
            source=source,
            test_source=test_source,
            generated=compiled.source,
            plan=plan,
            changed_lines=changed_lines,
            image=args.image,
            timeout=args.timeout,
            run_sandbox=run_sandbox,
            evaluate_mutants=evaluate_mutants,
            run_boundary_witness=run_boundary_witness,
            expected_tests=compiled.expected_tests,
            staged=staged,
        )
        result = CheckResult(
            head=extraction.head_sha or args.head,
            ticket=ticket,
            ticket_source="pr-controlled-head-commit",
            plan_source="pr-controlled-head-commit",
            mutation=verification.mutation.evidence,
            limitations=verification.limitations,
            checks_complete=verification.checks_complete,
            implementation=implementation.name,
            spec_passed=verification.property_check.evidence,
            stage_states=verification.stage_states,
            generation_mode="replay",
            elapsed_seconds=time.monotonic() - started,
        )
        return result, verification.exit_code

    # Local reviewer mode: read source/tests from committed SHAs only, ignore head ticket/plan.
    assert budget is not None
    ticket = _read_reviewer_file(
        repo,
        args.local_ticket,
        max_bytes=_MAX_TICKET_BYTES,
        max_chars=_MAX_TICKET_CHARS,
        label="local ticket",
        base_dir=cwd,
    )
    approved_plan_source = _read_reviewer_file(
        repo,
        args.approved_plan,
        max_bytes=_MAX_PLAN_BYTES,
        max_chars=_MAX_PLAN_CHARS,
        label="approved plan",
        base_dir=cwd,
    )
    requirement_map_source = getattr(args, "requirement_map", None)
    protected_paths: tuple[tuple[Path, Path], ...] = (
        _reviewer_path_pair(args.local_ticket, base_dir=cwd),
        _reviewer_path_pair(args.approved_plan, base_dir=cwd),
    )
    if requirement_map_source is not None:
        protected_paths = (
            *protected_paths,
            _reviewer_path_pair(requirement_map_source, base_dir=cwd),
        )
    _validate_local_report_path(
        repo=repo,
        raw_report=args.report,
        base_dir=cwd,
        protected_paths=protected_paths,
    )
    ticket_digest = f"sha256:{hashlib.sha256(ticket.encode('utf-8')).hexdigest()}"
    base_sha = _resolve_commit(repo, args.base)
    head_sha = _resolve_commit(repo, args.head)
    if not _head_has_path(repo, head_sha, relative_implementation):
        raise ValueError(
            f"target {args.target!r} is absent from the head snapshot "
            f"({relative_implementation}); {_TARGET_SUPPORT_REASON}"
        )
    source = _head_blob(repo, head_sha, relative_implementation)
    test_source = _head_blob(repo, head_sha, relative_tests)
    extraction = extract_changes(
        base_ref=base_sha, head_ref=head_sha, ticket_text=ticket, repo=repo
    )
    changed_lines = set(extraction.changed_lines.get(relative_implementation, ()))
    approved_plan = parse_plan_json(approved_plan_source)
    interface = _resolve_target_interface(
        repo=repo,
        head=head_sha,
        relative_path=relative_implementation,
        source=source,
        target=args.target,
        label=f"target {args.target!r}",
        plan=approved_plan,
    )
    if not changed_lines:
        raise ValueError("head diff contains no changed implementation lines")
    primary_identifier = f"{relative_implementation}::{interface.name}"
    requirement_coverage: RequirementCoverage | None = None
    if requirement_map_source is not None:
        requirement_map_text = _read_reviewer_file(
            repo,
            requirement_map_source,
            max_bytes=_MAX_PLAN_BYTES,
            max_chars=_MAX_PLAN_CHARS,
            label="requirement map",
            base_dir=cwd,
        )
        requirement_coverage = build_requirement_coverage(
            parse_requirement_clauses(ticket),
            tuple(
                ChangedCallable.from_public_function(item)
                for item in extraction.functions
            ),
            parse_requirement_map(requirement_map_text),
        )
    requirement_evidence = _requirement_evidence(
        requirement_coverage,
        primary_identifier=primary_identifier,
        criterion=approved_plan.criterion,
    )
    if approved_plan.criterion not in ticket:
        raise PlanValidationError(
            "approved plan criterion is not an exact ticket substring"
        )
    staged = _build_staged_sources(repo, head_sha, relative_implementation, source)
    compile_plan_tests(
        approved_plan, approved_interface=interface, module_name=staged.module
    )

    if mode == "local_replay":
        accepted_plan = approved_plan
        target_results = _execute_targets(
            repo=repo,
            head=head_sha,
            extraction=extraction,
            coverage=requirement_coverage,
            plan=accepted_plan,
            primary_identifier=primary_identifier,
            primary_path=relative_implementation,
            primary_source=source,
            primary_interface=interface,
            primary_changed_lines=changed_lines,
            test_source=test_source,
            image=args.image,
            timeout=args.timeout,
            budget=budget,
            accepted_local_interface=interface,
        )
        primary_compiled = target_results[0][1]
        executions = [
            (identifier, verification)
            for identifier, _compiled, verification in target_results
        ]
        verification, extra_witnesses = _combine_verifications(executions)
        outcomes = _execution_outcomes(executions)
        requirement_evidence = _requirement_evidence(
            requirement_coverage,
            outcomes,
            primary_identifier=primary_identifier,
            criterion=accepted_plan.criterion,
        )
        checks_complete = verification.checks_complete
        limitations = verification.limitations
        exit_code = 0 if all(item.exit_code == 0 for _, item in executions) else 1
        if requirement_evidence is not None and not requirement_evidence.complete:
            checks_complete = False
            limitations = limitations + requirement_evidence.limitations
            exit_code = 1
        accepted_plan_json = _plan_to_json(accepted_plan)
        result = CheckResult(
            head=head_sha,
            base=base_sha,
            ticket=ticket,
            ticket_digest=ticket_digest,
            ticket_source="local-reviewer-file",
            plan_source="approved-plan-replay",
            accepted_plan_json=accepted_plan_json,
            outcome_reason="replayed",
            attempt_count=0,
            mutation=verification.mutation.evidence,
            limitations=limitations,
            checks_complete=checks_complete,
            implementation=implementation.name,
            spec_passed=verification.property_check.evidence,
            generation_mode="replay",
            elapsed_seconds=time.monotonic() - started,
            boundary_witness=verification.witness.evidence
            if verification.witness
            else None,
            extra_boundary_witnesses=extra_witnesses,
            compiler=COMPILER_IDENTITY,
            image=args.image,
            plan_digest=_sha256_text(accepted_plan_json),
            generated_digest=_sha256_text(primary_compiled.source),
            requirement_evidence=requirement_evidence,
            stage_states=verification.stage_states,
        )
        return result, exit_code

    # Live local mode: one bounded generation attempt, optional plan reuse, no remote fallback.
    local_model = getattr(args, "local_model", None)
    provider = (
        OllamaProvider(model=local_model)
        if local_model is not None
        else OllamaProvider()
    )
    provider.budget = budget
    cache: PlanCache | None = None
    model_revision: str | None = None
    plan_cache_dir = getattr(args, "plan_cache_dir", None)
    if plan_cache_dir is not None:
        cache = PlanCache(
            _repository_cache_directory(
                repo,
                _validate_cache_directory(
                    repo=repo, raw_path=plan_cache_dir, base_dir=cwd
                ),
            )
        )
        resolve_identity = getattr(provider, "resolve_identity", None)
        if callable(resolve_identity):
            try:
                model_revision = resolve_identity()
            except ProviderError:
                return (
                    CheckResult(
                        head=head_sha,
                        base=base_sha,
                        ticket=ticket,
                        ticket_digest=ticket_digest,
                        ticket_source="local-reviewer-file",
                        plan_source="local-model",
                        outcome_reason="provider_error",
                        mutation=None,
                        limitations=(
                            "local model provider unavailable or failed (provider_error)",
                        ),
                        checks_complete=False,
                        implementation=implementation.name,
                        spec_passed=None,
                        generation_mode="live",
                        elapsed_seconds=time.monotonic() - started,
                        compiler=COMPILER_IDENTITY,
                        image=args.image,
                        requirement_evidence=requirement_evidence,
                    ),
                    1,
                )
    outcome = generate_plan(
        ticket,
        interface,
        provider,
        max_attempts=1,
        cache=cache,
        model=local_model,
        model_revision=model_revision,
    )
    if outcome.disposition != "success" or outcome.plan is None:
        reason = outcome.disposition
        if reason == "provider_error":
            detail = "local model provider unavailable or failed (provider_error)"
        elif reason == "context_overflow":
            detail = outcome.diagnostic or "local context size limit exceeded"
        elif reason == "budget_exhausted":
            detail = outcome.diagnostic or "local review budget exhausted"
        elif reason == "unsupported":
            detail = "local model reported ticket unsupported by plan schema v1 (unsupported)"
        elif reason == "invalid":
            detail = "local model response failed plan validation (invalid)"
        else:
            detail = f"local model generation incomplete ({reason})"
        return (
            CheckResult(
                head=head_sha,
                base=base_sha,
                ticket=ticket,
                ticket_digest=ticket_digest,
                ticket_source="local-reviewer-file",
                plan_source="local-model",
                outcome_reason=reason,
                resolved_model=outcome.resolved_model,
                attempt_count=outcome.attempt_count,
                mutation=None,
                limitations=(detail,),
                checks_complete=False,
                implementation=implementation.name,
                spec_passed=None,
                generation_mode="live",
                generation_usage=outcome.usage,
                elapsed_seconds=time.monotonic() - started,
                compiler=COMPILER_IDENTITY,
                image=args.image,
                requirement_evidence=requirement_evidence,
            ),
            1,
        )

    mismatch = _validate_candidate_against_approved(outcome.plan, approved_plan)
    if mismatch is not None:
        return (
            CheckResult(
                head=head_sha,
                base=base_sha,
                ticket=ticket,
                ticket_digest=ticket_digest,
                ticket_source="local-reviewer-file",
                plan_source="local-model",
                outcome_reason="unconfirmed",
                resolved_model=outcome.resolved_model,
                attempt_count=outcome.attempt_count,
                mutation=None,
                limitations=(
                    f"generated plan was unconfirmed: {mismatch} (unconfirmed)",
                ),
                checks_complete=False,
                implementation=implementation.name,
                spec_passed=None,
                generation_mode="live",
                generation_usage=outcome.usage,
                elapsed_seconds=time.monotonic() - started,
                compiler=COMPILER_IDENTITY,
                image=args.image,
                requirement_evidence=requirement_evidence,
            ),
            1,
        )

    accepted_plan = outcome.plan
    target_results = _execute_targets(
        repo=repo,
        head=head_sha,
        extraction=extraction,
        coverage=requirement_coverage,
        plan=accepted_plan,
        primary_identifier=primary_identifier,
        primary_path=relative_implementation,
        primary_source=source,
        primary_interface=interface,
        primary_changed_lines=changed_lines,
        test_source=test_source,
        image=args.image,
        timeout=args.timeout,
        budget=budget,
        accepted_local_interface=interface,
    )
    primary_compiled = target_results[0][1]
    executions = [
        (identifier, verification)
        for identifier, _compiled, verification in target_results
    ]
    verification, extra_witnesses = _combine_verifications(executions)
    outcomes = _execution_outcomes(executions)
    requirement_evidence = _requirement_evidence(
        requirement_coverage,
        outcomes,
        primary_identifier=primary_identifier,
        criterion=accepted_plan.criterion,
    )
    checks_complete = verification.checks_complete
    limitations = verification.limitations
    exit_code = 0 if all(item.exit_code == 0 for _, item in executions) else 1
    if requirement_evidence is not None and not requirement_evidence.complete:
        checks_complete = False
        limitations = limitations + requirement_evidence.limitations
        exit_code = 1
    accepted_plan_json = _plan_to_json(accepted_plan)
    result = CheckResult(
        head=head_sha,
        base=base_sha,
        ticket=ticket,
        ticket_digest=ticket_digest,
        ticket_source="local-reviewer-file",
        plan_source="local-model-confirmed",
        accepted_plan_json=accepted_plan_json,
        outcome_reason="confirmed",
        resolved_model=outcome.resolved_model,
        attempt_count=outcome.attempt_count,
        mutation=verification.mutation.evidence,
        limitations=limitations,
        checks_complete=checks_complete,
        implementation=implementation.name,
        spec_passed=verification.property_check.evidence,
        generation_mode="live",
        generation_usage=outcome.usage,
        elapsed_seconds=time.monotonic() - started,
        boundary_witness=verification.witness.evidence
        if verification.witness
        else None,
        extra_boundary_witnesses=extra_witnesses,
        compiler=COMPILER_IDENTITY,
        image=args.image,
        plan_digest=_sha256_text(accepted_plan_json),
        generated_digest=_sha256_text(primary_compiled.source),
        requirement_evidence=requirement_evidence,
        stage_states=verification.stage_states,
    )
    return result, exit_code


def _report_write_failure(message: str, exc: Exception) -> int:
    hint = " Try running SpecOracle in WSL2." if sys.platform == "win32" else ""
    print(f"{message}: {exc}{hint}", file=sys.stderr)
    return 2


def _run_adapter_check(args: argparse.Namespace) -> int:
    """Run a strict WSGI or SQLite plan and always write an evidence report."""
    report_path = Path(args.report).resolve()
    outcome: AdapterOutcome | None = None
    kind = "unknown"
    reason: str | None = None
    image_id: str | None = None
    try:
        plan_path = Path(args.plan).resolve(strict=True)
        if not plan_path.is_file() or plan_path.stat().st_size > _MAX_PLAN_BYTES:
            raise ValueError("adapter plan must be a file within the 262144-byte limit")
        plan = parse_adapter_plan(plan_path.read_text(encoding="utf-8"))
        kind = "wsgi" if isinstance(plan, WsgiPlan) else "sqlite"
        if isinstance(plan, WsgiPlan) and not args.app:
            raise ValueError("--app is required for a WSGI plan")
        if isinstance(plan, SqlitePlan) and args.app:
            raise ValueError("--app is not supported for a SQLite plan")
        image_id = _resolve_image_id(args.image)
        if image_id is None:
            raise ValueError("Docker image identity could not be resolved")
        limits = SandboxLimits(timeout_seconds=args.timeout)
        if isinstance(plan, WsgiPlan):
            result = run_wsgi_plan(
                app_path=Path(args.app),
                plan=plan,
                image=image_id,
                limits=limits,
            )
            outcome = classify_adapter_result(
                result,
                marker="SPECORACLE_WSGI:passed",
                mismatch_marker="SPECORACLE_WSGI:mismatch",
            )
        else:
            result = run_sqlite_plan(plan=plan, image=image_id, limits=limits)
            outcome = classify_adapter_result(
                result,
                marker="SPECORACLE_SQLITE:passed",
                mismatch_marker="SPECORACLE_SQLITE:mismatch",
            )
    except (OSError, UnicodeError, ValueError, SandboxError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
    report = render_adapter_markdown(
        outcome,
        adapter_kind=kind,
        reason=reason,
        image=args.image,
        image_id=image_id,
    )
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
    except OSError as exc:
        return _report_write_failure(
            "specoracle adapter report could not be written", exc
        )
    if outcome is None:
        print(f"INCOMPLETE: see {report_path}", file=sys.stderr)
        return 2
    if outcome.status is AdapterStatus.PASS:
        print(f"COMPLETE: report written to {report_path}")
        return 0
    if outcome.status is AdapterStatus.FAIL:
        print(f"CHECK FAILED: see {report_path}", file=sys.stderr)
        return 1
    print(f"INCOMPLETE: see {report_path}", file=sys.stderr)
    return 1


def _run_compare(args: argparse.Namespace) -> int:
    """Run the bounded deterministic comparison and always write a report."""
    cwd = Path.cwd().resolve()
    report_path: Path | None = None
    base, head = args.base, args.head
    protected: tuple[tuple[Path, Path], ...] = ()
    try:
        repo = _resolve_git_root(cwd)
        raw_harness = Path(args.harness)
        if not raw_harness.is_absolute():
            raw_harness = cwd / raw_harness
        harness_lexical_candidate = Path(os.path.abspath(raw_harness))
        protected = (
            (
                harness_lexical_candidate,
                harness_lexical_candidate.resolve(strict=False),
            ),
        )
        report_path = _validate_local_report_path(
            repo=repo,
            raw_report=args.report,
            base_dir=cwd,
            protected_paths=protected,
            forbid_inside_repo=True,
        )
        harness_lexical, harness_path = _reviewer_path_pair(args.harness, base_dir=cwd)
        repo_lexical = Path(os.path.abspath(repo))
        repo_real = repo.resolve(strict=True)
        if harness_lexical.is_relative_to(repo_lexical) or harness_path.is_relative_to(
            repo_real
        ):
            raise ValueError("reviewer harness must be outside the evaluated checkout")
        protected = ((harness_lexical, harness_path),)
        report_path = _validate_local_report_path(
            repo=repo,
            raw_report=args.report,
            base_dir=cwd,
            protected_paths=protected,
            forbid_inside_repo=True,
        )
        if report_path.is_relative_to(repo):
            report_path = None
            raise ValueError("comparison report must be outside the evaluated checkout")
        if not harness_path.is_file() or harness_path.stat().st_size > 64 * 1024:
            raise ValueError(
                "reviewer harness must be a regular file no larger than 64 KiB"
            )
        limits = SandboxLimits(timeout_seconds=args.timeout, memory="2g")
        result = compare_revisions(
            repo,
            base,
            head,
            harness_lexical,
            args.image,
            args.seed,
            limits,
            tuple(args.expected_import),
            source_roots=tuple(args.source_root),
        )
        report = render_compare_markdown(result)
        status = result.status
    except (
        OSError,
        UnicodeError,
        ValueError,
        subprocess.SubprocessError,
        SandboxError,
    ) as exc:
        reason = f"{type(exc).__name__}: {exc}"
        report = render_compare_error(base=base, head=head, reason=reason)
        status = "INCOMPLETE"
    if report_path is None:
        print(
            "specoracle compare incomplete: report path could not be validated",
            file=sys.stderr,
        )
        return 2
    try:
        repo = _resolve_git_root(cwd)
        report_path = _write_local_report_atomic(
            repo=repo,
            raw_report=args.report,
            content=report,
            base_dir=cwd,
            protected_paths=protected,
            forbid_inside_repo=True,
        )
    except (OSError, ValueError) as exc:
        return _report_write_failure(
            "specoracle compare report could not be written", exc
        )
    if status == "NO DIFFERENCE OBSERVED":
        print(f"COMPLETE: report written to {report_path}")
        return 0
    if status == "DIFFERENT":
        print(f"BEHAVIOR DIFFERENCE: see {report_path}", file=sys.stderr)
        return 1
    print(f"INCOMPLETE: see {report_path}", file=sys.stderr)
    return 2


_PR_EXITS = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2, "WARN": 3, "NOT CHECKED": 4}
_PR_ERRORS = (
    OSError,
    ValueError,
    subprocess.SubprocessError,
    SandboxError,
    KeyboardInterrupt,
)


def _pr_input(path: Path, repo: Path, limit: int) -> str:
    # The report validator also excludes the shared Git directory.
    _validate_local_report_path(
        repo=repo,
        raw_report=str(path),
        base_dir=Path.cwd(),
        protected_paths=(),
        forbid_inside_repo=True,
    )
    if not path.is_file():
        raise ValueError(f"Reviewer input must be a regular file: {path}")
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if not content or len(content) > limit:
        raise ValueError(f"Reviewer input is empty or too large: {path}")
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _run_pr(args: argparse.Namespace) -> int:
    from .verify.expectations import (
        parse_expectations,
        evaluate,
        MAX_EXPECTATIONS_BYTES,
    )

    rules = None
    cwd = Path.cwd()
    try:
        repo = _resolve_git_root(cwd / args.repo)
        paths = [cwd / args.lock]
        if args.harness is not None:
            paths.append(cwd / args.harness)
        if args.expectations is not None:
            paths.append(cwd / args.expectations)
        for path in [*paths, cwd / args.report]:
            if any(_is_path_redirect(part) for part in (path, *path.parents)):
                raise ValueError(
                    "Reviewer inputs and output cannot traverse links or junctions"
                )
        protected = tuple(
            (Path(os.path.abspath(p)), p.resolve(strict=False)) for p in paths
        )
        output = _validate_local_report_path(
            repo=repo,
            raw_report=args.report,
            base_dir=cwd,
            protected_paths=protected,
            forbid_inside_repo=True,
        )
    except _PR_ERRORS as exc:
        print("INCOMPLETE")
        print(f"Cannot validate PR paths: {exc}", file=sys.stderr)
        return 2
    status = "NOT CHECKED"
    reason = "Only trusted authors in the same repository are supported."
    effective = image = lock_digest = None
    changed: tuple[str, ...] = ()
    notes: list[str] = []
    replay: list[str] = []
    run = None
    comparison = None
    try:
        if args.trusted_author and not args.fork:
            if (
                args.approve_dependencies is not None
                and args.approve_dependencies != args.head
            ):
                raise ValueError("Dependency approval must match the full head SHA")
            plan = preflight(
                repo,
                args.base,
                args.head,
                args.approved_base,
                approved_head=args.approve_dependencies,
            )
            effective, changed = plan.effective_base, plan.changed
            notes.extend(plan.notes)
            if plan.status:
                status, reason = plan.status, plan.reason
            else:
                if not effective:
                    raise ValueError("No approved base revision")
                lock = protected[0][1]
                lock_digest = _pr_input(lock, repo, MAX_LOCKFILE_BYTES)
                harness = protected[1][1] if args.harness is not None else None
                harness_digest = _pr_input(harness, repo, 65536) if harness else None
                if args.expectations is not None:
                    if not harness_digest:
                        raise ValueError("--expectations requires --harness")
                    rule_path = protected[-1][1]
                    digest = _pr_input(rule_path, repo, MAX_EXPECTATIONS_BYTES)
                    with rule_path.open("rb") as stream:
                        raw = stream.read(MAX_EXPECTATIONS_BYTES + 1)
                    if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
                        raise ValueError("Expectations changed during review")
                    rules = parse_expectations(raw, harness_digest)
                    notes.append("Expectations digest: " + digest)
                if not re.fullmatch(
                    r"(?:[^\s@-][^\s@]*@)?sha256:[0-9a-f]{64}", args.image
                ):
                    raise ValueError("Provide an immutable Docker image ID or digest")
                image = _resolve_image_id(args.image)
                if not image or _image_lock_digest(image, "docker") != lock_digest:
                    raise ValueError(
                        "Docker image unavailable or its lock label does not match the reviewed lock"
                    )
                imports = tuple(args.expected_import)
                roots = tuple(args.source_root)
                replay = [
                    "specoracle",
                    "pr",
                    "--repo",
                    str(repo),
                    "--base",
                    args.base,
                    "--head",
                    args.head,
                    "--image",
                    image,
                    "--lock",
                    str(lock),
                    "--python",
                    args.python,
                    "--test-path",
                    args.test_path,
                    "--trusted-author",
                    "--report",
                    str(output),
                ]
                if effective != args.base:
                    replay.extend(["--approved-base", effective])
                if args.approve_dependencies:
                    replay.extend(["--approve-dependencies", args.approve_dependencies])
                    notes.append(
                        "The reviewer approved one shared environment for both revisions. Separate installs were not tested."
                    )
                for directory in args.writable_dir:
                    replay.extend(["--writable-dir", directory])
                if args.writable_dir:
                    notes.append(
                        "Pytest received temporary directories: "
                        + ", ".join(args.writable_dir)
                    )
                for name in imports:
                    replay.extend(["--expected-import", name])
                for root in roots:
                    replay.extend(["--source-root", root])
                if harness:
                    replay.extend(["--harness", str(harness), "--seed", str(args.seed)])
                if rules:
                    replay.extend(["--expectations", str(protected[-1][1])])
                run = run_differential(
                    repo,
                    effective,
                    args.head,
                    image=image,
                    external_lockfile=lock,
                    expected_lock_digest=lock_digest,
                    expected_imports=imports,
                    source_roots=roots,
                    test_path=args.test_path,
                    approved_head=args.approve_dependencies,
                    writable_dirs=tuple(args.writable_dir),
                    python_version=args.python,
                )
                status = run.result.status
                reason = {
                    "PASS": "No regression was observed in the tests that ran.",
                    "FAIL": "A new failure repeated in all three runs.",
                    "WARN": "Test coverage or expectations changed. Review the warnings.",
                    "INCOMPLETE": "Some required evidence was unavailable.",
                }[status]
                if harness and (status != "INCOMPLETE" or run.allow_independent_trace):
                    comparison = compare_revisions(
                        repo,
                        effective,
                        args.head,
                        harness,
                        image,
                        args.seed,
                        run.limits,
                        imports,
                        source_roots=roots,
                        expected_harness_digest=harness_digest,
                    )
                    if rules:
                        rule_status, messages = evaluate(rules, comparison)
                        notes.extend(messages)
                        if (
                            rule_status == "FAIL"
                            and status != "FAIL"
                            or (
                                status not in ("FAIL", "INCOMPLETE")
                                and rule_status != "PASS"
                            )
                        ):
                            status = rule_status
                            reason = {
                                "FAIL": "The head repeatedly violated a reviewer rule that the base met.",
                                "WARN": "A reviewer rule was already violated on base.",
                                "INCOMPLETE": "Reviewer expectations could not be verified.",
                            }[status]
                    if (
                        comparison.status == "DIFFERENT"
                        and status == "PASS"
                        and not rules
                    ):
                        status, reason = (
                            "WARN",
                            "The reviewer harness observed different behavior.",
                        )
                    elif comparison.status == "INCOMPLETE" and status != "FAIL":
                        status, reason = (
                            "INCOMPLETE",
                            "The reviewer harness could not finish.",
                        )
                elif harness:
                    notes.append(
                        "Harness skipped because the project run was incomplete."
                    )
    except _PR_ERRORS as exc:
        detail = (
            "Check interrupted." if isinstance(exc, KeyboardInterrupt) else str(exc)
        )
        notes.extend(getattr(exc, "__notes__", ()))
        if status == "FAIL":
            notes.append("Additional check incomplete: " + detail)
        else:
            status, reason = "INCOMPLETE", detail
    print(status)
    try:
        report = render_pr_markdown(
            status=status,
            reason=reason,
            base=args.base,
            head=args.head,
            effective_base=effective,
            changed=changed,
            run=run,
            comparison=comparison,
            replay=tuple(replay),
            notes=tuple(notes),
            image_digest=image,
            lock_digest=lock_digest,
        )
        _write_local_report_atomic(
            repo=repo,
            raw_report=args.report,
            content=report,
            base_dir=cwd,
            protected_paths=protected,
            forbid_inside_repo=True,
        )
    except _PR_ERRORS as exc:
        print(
            f"Cannot publish PR report: {exc}"
            + (" Try WSL2." if os.name == "nt" else ""),
            file=sys.stderr,
        )
        return 2
    return _PR_EXITS[status]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="specoracle")
    subparsers = parser.add_subparsers(dest="command", required=True)
    pr = subparsers.add_parser(
        "pr",
        help="Compare tests for a trusted same-repository Python PR",
        allow_abbrev=False,
    )
    pr.add_argument("--repo", default=".")
    for option in ("base", "head", "image", "lock", "report"):
        pr.add_argument("--" + option, required=True)
    pr.add_argument(
        "--trusted-author",
        action="store_true",
        help="Confirm trusted authorship and same-repository origin",
    )
    pr.add_argument(
        "--fork", action="store_true", help="Mark a known fork as unsupported"
    )
    pr.add_argument(
        "--approved-base",
        help="Explicitly approve a divergent history's merge base SHA",
    )
    pr.add_argument("--python", default="3.12")
    pr.add_argument(
        "--approve-dependencies",
        metavar="HEAD_SHA",
        help="Use the reviewed lock and image for both revisions after reviewing dependency changes at this exact head.",
    )
    pr.add_argument(
        "--writable-dir",
        action="append",
        default=[],
        metavar="NAME",
        help="Give pytest an empty temporary top-level directory for runtime files. Repeat for each directory.",
    )
    pr.add_argument("--test-path", default="tests")
    pr.add_argument("--expected-import", action="append", required=True)
    pr.add_argument("--source-root", action="append", default=[])
    pr.add_argument("--harness")
    pr.add_argument("--expectations", help="Reviewer JSON rules bound to --harness")
    pr.add_argument("--seed", type=int, default=0)
    adapter_check = subparsers.add_parser(
        "check-adapter", help="run a validated WSGI or SQLite adapter plan"
    )
    adapter_check.add_argument(
        "--plan", required=True, help="version 1 adapter plan JSON"
    )
    adapter_check.add_argument(
        "--app", help="Python file containing the named WSGI app"
    )
    adapter_check.add_argument("--image", default=DEFAULT_IMAGE)
    adapter_check.add_argument("--timeout", type=float, default=30.0)
    adapter_check.add_argument("--report", required=True)
    compare = subparsers.add_parser(
        "compare", help="compare bounded behavior across Git revisions"
    )
    compare.add_argument("--base", required=True, help="exact base Git revision")
    compare.add_argument("--head", required=True, help="exact head Git revision")
    compare.add_argument(
        "--harness", required=True, help="reviewer-owned Python harness"
    )
    compare.add_argument(
        "--image", required=True, help="prebuilt immutable sandbox image"
    )
    compare.add_argument(
        "--report", required=True, help="report path outside the checkout"
    )
    compare.add_argument(
        "--seed", type=int, default=0, help="deterministic harness seed"
    )
    compare.add_argument(
        "--timeout", type=float, default=60.0, help="per-run timeout in seconds"
    )
    compare.add_argument(
        "--expected-import",
        action="append",
        default=[],
        required=True,
        help="module that must import from the staged revision",
    )
    compare.add_argument(
        "--source-root",
        action="append",
        default=[],
        help="staged source root (for example src); inferred for conventional src layouts",
    )
    check = subparsers.add_parser("check", help="run the boundary evaluation")
    check.add_argument("--base", required=True, help="base Git ref")
    check.add_argument("--head", required=True, help="head Git ref")
    check.add_argument("--case-dir", default=str(_DEFAULT_CASE))
    check.add_argument("--ticket", default="ticket.md")
    check.add_argument("--plan", default="spec_plan.json")
    check.add_argument("--implementation", default="good_impl.py")
    check.add_argument("--tests", default="pr_tests.py")
    check.add_argument("--target", default="is_eligible")
    check.add_argument("--image", default=DEFAULT_IMAGE)
    check.add_argument("--timeout", type=float, default=30.0)
    check.add_argument(
        "--local-ticket",
        default=None,
        help="reviewer-owned ticket file outside evaluated checkout",
    )
    check.add_argument(
        "--approved-plan",
        default=None,
        help="reviewer-owned approved v1 plan JSON outside evaluated checkout",
    )
    check.add_argument(
        "--replay-approved-plan",
        action="store_true",
        help="replay --approved-plan without calling the local model",
    )
    check.add_argument(
        "--local-model",
        default=None,
        help="explicit local Ollama model name (live local mode only)",
    )
    check.add_argument(
        "--plan-cache-dir",
        default=None,
        help="optional plan cache directory outside the checkout (live local mode only)",
    )
    check.add_argument(
        "--requirement-map",
        default=None,
        help="reviewer-owned clause-to-callable mapping JSON outside the checkout",
    )
    check.add_argument("--report", required=True, help="Markdown report path")
    args = parser.parse_args(argv)
    if args.command == "pr":
        return _run_pr(args)
    if args.command == "check-adapter":
        return _run_adapter_check(args)
    if args.command == "compare":
        return _run_compare(args)
    try:
        mode = _resolve_mode(args)
        # Validate reviewer-owned inputs before probing Docker. Invalid local
        # paths are argument errors and must not be hidden by an unavailable
        # sandbox image.
        cwd = Path.cwd().resolve()
        repo = _resolve_git_root(cwd) if mode != "legacy" else None
        protected: tuple[tuple[Path, Path], ...] = ()
        if mode != "legacy":
            protected = (
                _reviewer_path_pair(args.local_ticket, base_dir=cwd),
                _reviewer_path_pair(args.approved_plan, base_dir=cwd),
            )
            if getattr(args, "requirement_map", None) is not None:
                protected = (
                    *protected,
                    _reviewer_path_pair(args.requirement_map, base_dir=cwd),
                )
            assert repo is not None
            _read_reviewer_file(
                repo,
                args.local_ticket,
                max_bytes=_MAX_TICKET_BYTES,
                max_chars=_MAX_TICKET_CHARS,
                label="local ticket",
                base_dir=cwd,
            )
            _read_reviewer_file(
                repo,
                args.approved_plan,
                max_bytes=_MAX_PLAN_BYTES,
                max_chars=_MAX_PLAN_CHARS,
                label="approved plan",
                base_dir=cwd,
            )
            if getattr(args, "requirement_map", None) is not None:
                _read_reviewer_file(
                    repo,
                    args.requirement_map,
                    max_bytes=_MAX_PLAN_BYTES,
                    max_chars=_MAX_PLAN_CHARS,
                    label="requirement map",
                    base_dir=cwd,
                )
        requested_image = args.image
        image_id = _resolve_image_id(requested_image)
        if image_id is None:
            if mode != "legacy":
                assert repo is not None
                approved_ticket = _read_reviewer_file(
                    repo,
                    args.local_ticket,
                    max_bytes=_MAX_TICKET_BYTES,
                    max_chars=_MAX_TICKET_CHARS,
                    label="local ticket",
                    base_dir=cwd,
                )
            else:
                legacy_case_dir = Path(args.case_dir)
                if not legacy_case_dir.is_absolute():
                    legacy_case_dir = cwd / legacy_case_dir
                legacy_case_dir = Path(os.path.abspath(legacy_case_dir))
                _, relative_ticket = _repository_input(
                    cwd, legacy_case_dir, args.ticket
                )
                head_sha = _resolve_commit(cwd, args.head)
                approved_ticket = _head_blob(cwd, head_sha, relative_ticket)
            result = CheckResult(
                head=args.head,
                ticket=approved_ticket,
                mutation=None,
                limitations=(
                    "Docker image identity could not be resolved; no sandbox stage was run",
                ),
                checks_complete=False,
                image=requested_image,
                stage_states=(
                    ("property", "pending"),
                    ("property", "incomplete"),
                    ("mutation", "pending"),
                    ("mutation", "incomplete"),
                    ("witness", "not_applicable"),
                ),
            )
            exit_code = 1
        else:
            args.image = image_id
            result, exit_code = _run_check(args)
            result = replace(result, image=requested_image, image_id=image_id)
        report = render_markdown(result)
        try:
            if mode == "legacy":
                report_path = Path(args.report).resolve()
                report_path.parent.mkdir(parents=True, exist_ok=True)
                report_path.write_text(report, encoding="utf-8")
            else:
                assert repo is not None
                _write_local_report_atomic(
                    repo=repo,
                    raw_report=args.report,
                    content=report,
                    base_dir=cwd,
                    protected_paths=protected,
                )
        except (OSError, ValueError) as exc:
            return _report_write_failure("specoracle check incomplete", exc)
    except (
        OSError,
        ValueError,
        UnicodeError,
        subprocess.SubprocessError,
        ExtractError,
        PlanValidationError,
        SandboxError,
    ) as exc:
        print(f"specoracle check incomplete: {exc}", file=sys.stderr)
        return 2
    if not result.checks_complete and not result.has_confirmed_mismatch:
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
    elif exit_code != 0:
        print(f"CHECK FAILED: see {args.report}", file=sys.stderr)
    else:
        print(f"COMPLETE: report written to {args.report}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
