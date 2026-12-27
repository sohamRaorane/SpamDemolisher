"""Fail-closed command for the labeled boundary evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import cast

from .extract.changes import (
    ChangeInventory,
    ChangeInventoryError,
    ResolvedChangeRange,
    read_change_inventory,
    resolve_change_range,
)
from .extract.git_reader import _extract_changes_from_resolved_range
from .coverage import (
    PatchEvidenceError,
    assess_pr_decision,
    eligible_head_paths,
    hunk_ranges_fit_function,
    reconcile_patch,
)
from .extract import (
    ExtractError,
    PublicFunction,
    extract_changes,
    parse_public_functions,
)
from .generate.cache import PlanCache
from .generate.compiler import COMPILER_IDENTITY, CompiledTests, compile_plan_tests
from .generate.generator import generate_plan
from .generate.cost import UsageMetrics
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
    ScopeReport,
    render_adapter_markdown,
    render_markdown,
    render_scope_markdown,
    target_check_verdict,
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


def _head_blob(repo: Path, head: str, relative_path: str) -> str:
    result = subprocess.run(
        ["git", "show", f"{head}:{relative_path}"],
        cwd=repo,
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
        capture_output=True,
        check=False,
        timeout=30,
    )
    return result.returncode == 0


def _head_tree_paths(repo: Path, head: str, root: str) -> tuple[str, ...]:
    result = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", head, "--", root],
        cwd=repo,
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


def _reviewer_path_pair_allow_missing(
    raw_path: str, *, base_dir: Path
) -> tuple[Path, Path]:
    """Protect a reviewer path lexically and by any destination that resolves."""
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    lexical = Path(os.path.abspath(candidate))
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        resolved = lexical
    return lexical, resolved


def _path_pair(path: Path) -> tuple[Path, Path]:
    lexical = Path(os.path.abspath(path))
    try:
        resolved = lexical.resolve(strict=False)
    except (OSError, RuntimeError):
        # A committed symlink can be cyclic or otherwise unresolvable. Keep its
        # lexical identity protected so inventory can still report the object.
        resolved = lexical
    return lexical, resolved


def _git_bytes(repo: Path, *args: str) -> bytes:
    env = os.environ.copy()
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_COUNT"] = "0"
    for key in tuple(env):
        if key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            env.pop(key, None)
    for key in (
        "GIT_CONFIG_PARAMETERS",
        "GIT_EXTERNAL_DIFF",
        "GIT_DIFF_OPTS",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
    ):
        env.pop(key, None)
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            timeout=30,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Git report-path protection failed: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"Git report-path protection failed: {detail}")
    return completed.stdout


def _scope_protected_paths(
    repo: Path, revision: ResolvedChangeRange
) -> tuple[tuple[Path, Path], ...]:
    """Protect Git metadata and tracked inputs in the resolved range."""
    protected: list[tuple[Path, Path]] = [_path_pair(repo / ".git")]
    for option in ("--absolute-git-dir", "--git-common-dir"):
        raw = _git_bytes(repo, "rev-parse", option).decode("utf-8", errors="strict")
        raw = raw.removesuffix("\n").removesuffix("\r")
        git_path = Path(raw)
        if not git_path.is_absolute():
            git_path = repo / git_path
        if not git_path.is_dir():
            raise ValueError("Git metadata directory could not be protected")
        protected.append(_path_pair(git_path))

    for commit in {revision.base_sha, revision.head_sha, revision.merge_base_sha}:
        raw_paths = _git_bytes(
            repo, "ls-tree", "-r", "-z", "--name-only", "--full-tree", commit
        )
        fields = raw_paths.split(b"\x00")
        if fields and fields[-1] == b"":
            fields.pop()
        for raw_path in fields:
            if not raw_path:
                raise ValueError("Git returned an empty tracked path")
            text = raw_path.decode("utf-8", errors="surrogateescape")
            protected.append(_path_pair(repo / Path(text)))
    return tuple(protected)


def _is_path_redirect(path: Path) -> bool:
    """Detect symbolic links and Windows reparse points without following them."""
    try:
        entry = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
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
) -> Path:
    """Validate local-mode report destination without following leaf symlinks."""
    if type(raw_report) is not str or not raw_report.strip():
        raise ValueError("report path must be non-empty")
    repo_lexical = Path(os.path.abspath(repo))
    repo_real = repo.resolve(strict=True)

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

    parent_resolved = lexical.parent.resolve(strict=False)
    resolved = parent_resolved / lexical.name

    for protected_lexical, protected_resolved in protected_paths:
        if lexical == protected_lexical or resolved == protected_resolved:
            raise ValueError("report path must not alias a trusted reviewer input file")
        for candidate_path in (lexical, resolved):
            for protected_path in (protected_lexical, protected_resolved):
                if protected_path.is_dir() and (
                    candidate_path == protected_path
                    or candidate_path.is_relative_to(protected_path)
                ):
                    raise ValueError("report path must not target Git metadata")
        for existing in (lexical, resolved):
            if os.path.lexists(existing) and os.path.lexists(protected_resolved):
                if _is_path_redirect(existing) or _is_path_redirect(protected_resolved):
                    continue
                try:
                    if os.path.samefile(existing, protected_resolved):
                        raise ValueError(
                            "report path must not alias a trusted reviewer input file"
                        )
                except (OSError, RuntimeError) as exc:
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
) -> Path:
    """Write a local-mode report via temp file and atomic replace after checks."""
    target = _validate_local_report_path(
        repo=repo,
        raw_report=raw_report,
        base_dir=base_dir,
        protected_paths=protected_paths,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    # Re-validate after creating parent directories (not a formal TOCTOU proof).
    target = _validate_local_report_path(
        repo=repo,
        raw_report=raw_report,
        base_dir=base_dir,
        protected_paths=protected_paths,
    )
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=".specoracle-report-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return target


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


def _aggregate_generation_usage(usages: list[UsageMetrics]) -> UsageMetrics:
    """Report aggregate usage for every generation attempt in this review."""
    return UsageMetrics(
        input_tokens=(
            sum(cast(int, item.input_tokens) for item in usages)
            if usages and all(item.input_tokens is not None for item in usages)
            else None
        ),
        output_tokens=(
            sum(cast(int, item.output_tokens) for item in usages)
            if usages and all(item.output_tokens is not None for item in usages)
            else None
        ),
        cost_usd=(
            sum(
                (item.cost_usd for item in usages if item.cost_usd is not None),
                start=Decimal("0"),
            )
            if usages and all(item.cost_usd is not None for item in usages)
            else None
        ),
        latency_seconds=sum(item.latency_seconds for item in usages),
        cache_hit=bool(usages) and all(item.cache_hit for item in usages),
    )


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
    accepted_local_interface: PublicFunction | None,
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
        accepted_local_interface=accepted_local_interface,
        budget=budget,
        expected_tests=compiled.expected_tests,
        staged=staged,
    )
    return compiled, verification


def _linked_execution_targets(
    coverage: RequirementCoverage,
    primary_identifier: str,
    eligible_paths: frozenset[bytes] | None = None,
) -> tuple[ChangedCallable, ...]:
    targets: list[ChangedCallable] = []
    seen = {primary_identifier}
    for clause in coverage.clause_coverages:
        for item in clause.linked:
            if item.identifier in seen:
                continue
            if (
                eligible_paths is not None
                and item.path.encode("utf-8", errors="surrogateescape")
                not in eligible_paths
            ):
                continue
            seen.add(item.identifier)
            targets.append(item)
    return tuple(targets)


def _resolve_linked_target(
    repo: Path, head: str, extraction: object, target: ChangedCallable
) -> tuple[str, PublicFunction, set[int]]:
    source = _head_blob(repo, head, target.path)
    changed_lines_map = getattr(extraction, "changed_lines", {})
    file_changed_lines = set(changed_lines_map.get(target.path, ()))
    matching = [
        item
        for item in parse_public_functions(source, target.path)
        if item.name == target.qualified_name
    ]
    if len(matching) != 1:
        raise ValueError(
            "linked callable is absent or ambiguous in the head snapshot: "
            f"{target.identifier}"
        )
    interface = matching[0]
    changed_lines = {
        line
        for line in file_changed_lines
        if interface.line_start <= line <= interface.line_end
    }
    if not changed_lines and not _has_deleted_callable_lines(
        extraction, target.path, target.qualified_name
    ):
        raise ValueError(
            f"head diff contains no changed lines for linked callable {target.identifier}"
        )
    return source, interface, changed_lines


def _has_deleted_callable_lines(extraction: object, path: str, name: str) -> bool:
    deleted_ranges = getattr(extraction, "deleted_callable_ranges", {})
    if isinstance(deleted_ranges, dict) and deleted_ranges.get((path, name)):
        return True
    deleted_functions = getattr(extraction, "deleted_functions", ())
    return any(item.path == path and item.name == name for item in deleted_functions)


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
    for identifier, verification in executions:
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
        else:
            scores = [report.score for report in reports]
            score = 1.0 if scores and all(value == 1.0 for value in scores) else None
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
        if not verification.checks_complete:
            outcomes[identifier] = "incomplete"
        elif (
            verification.exit_code != 0
            or verification.property_check.evidence is not True
        ):
            outcomes[identifier] = "failed"
        else:
            outcomes[identifier] = "passed"
    return outcomes


def _execution_target_statuses(
    executions: list[tuple[str, VerificationResult]],
) -> tuple[tuple[str, str], ...]:
    statuses: list[tuple[str, str]] = []
    for identifier, verification in executions:
        witness = verification.witness.evidence if verification.witness else None
        evidence = CheckResult(
            head="target verification",
            ticket="target verification",
            mutation=verification.mutation.evidence,
            checks_complete=verification.checks_complete,
            spec_passed=verification.property_check.evidence,
            boundary_witness=witness,
        )
        statuses.append((identifier, target_check_verdict(evidence)))
    return tuple(statuses)


def _requirement_evidence(
    coverage: RequirementCoverage | None,
    outcomes: dict[str, str] | None = None,
    *,
    primary_identifier: str,
    criteria_by_target: Mapping[str, str] | None = None,
) -> RequirementEvidence | None:
    if coverage is None:
        return None
    criteria = criteria_by_target or {}
    evidenced_targets_by_requirement = (
        {
            clause.clause.requirement_id: frozenset(
                linked.identifier
                for linked in clause.linked
                if linked.identifier in criteria
                and criteria[linked.identifier] in clause.clause.text
            )
            for clause in coverage.clause_coverages
        }
        if criteria
        else None
    )
    return assess_requirement_coverage(
        coverage,
        executed_outcomes=outcomes
        if outcomes is not None
        else {primary_identifier: "incomplete"},
        evidenced_requirement_ids=(
            frozenset(
                identifier
                for identifier, targets in evidenced_targets_by_requirement.items()
                if targets
            )
            if evidenced_targets_by_requirement is not None
            else frozenset()
        ),
        evidenced_target_ids_by_requirement=evidenced_targets_by_requirement,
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
    eligible_paths: frozenset[bytes] | None = None,
    target_plans: dict[str, TestPlan] | None = None,
    generation_failures: dict[str, str] | None = None,
) -> list[tuple[str, CompiledTests | None, VerificationResult]]:
    if generation_failures is None:
        generation_failures = {}
    targets: list[
        tuple[ChangedCallable, str | None, PublicFunction | None, set[int] | None]
    ] = []
    if coverage is not None:
        for linked in _linked_execution_targets(
            coverage, primary_identifier, eligible_paths
        ):
            try:
                source, interface, changed_lines = _resolve_linked_target(
                    repo, head, extraction, linked
                )
            except (ExtractError, ValueError, OSError, RuntimeError) as exc:
                generation_failures[linked.identifier] = (
                    f"target resolution failed: {type(exc).__name__}"
                )
                targets.append((linked, None, None, None))
            else:
                targets.append((linked, source, interface, changed_lines))
    if len(targets) + 1 > _MAX_EXECUTION_TARGETS:
        raise ValueError("requirement map links too many execution targets")
    # Resolve and compile every target before the first sandbox invocation so
    # malformed late targets cannot leave a partial multi-target review.
    compiled_by_id: dict[str, CompiledTests] = {}
    target_contexts = [
        (primary_identifier, primary_path, primary_source, primary_interface)
    ] + [
        (target.identifier, target.path, source, interface)
        for target, source, interface, _ in targets
        if source is not None and interface is not None
    ]
    for identifier, relative_path, source, interface in target_contexts:
        if generation_failures and identifier in generation_failures:
            continue
        default_plan = (
            plan
            if identifier == primary_identifier
            else replace(plan, target=interface.name)
        )
        target_plan = (
            target_plans.get(identifier, default_plan)
            if target_plans is not None
            else default_plan
        )
        try:
            staged = _build_staged_sources(repo, head, relative_path, source)
            compiled_by_id[identifier] = compile_plan_tests(
                target_plan, approved_interface=interface, module_name=staged.module
            )
        except (
            ExtractError,
            PlanValidationError,
            ValueError,
            OSError,
            RuntimeError,
        ) as exc:
            generation_failures[identifier] = (
                f"target preflight failed: {type(exc).__name__}"
            )
    results: list[tuple[str, CompiledTests | None, VerificationResult]] = []
    all_targets: list[
        tuple[str, str, str | None, PublicFunction | None, set[int] | None]
    ] = [
        (
            primary_identifier,
            primary_path,
            primary_source,
            primary_interface,
            primary_changed_lines,
        )
    ] + [
        (
            linked_target.identifier,
            linked_target.path,
            maybe_source,
            maybe_interface,
            maybe_lines,
        )
        for linked_target, maybe_source, maybe_interface, maybe_lines in targets
    ]
    for (
        identifier,
        relative_path,
        maybe_source,
        maybe_interface,
        maybe_changed_lines,
    ) in all_targets:
        if generation_failures and identifier in generation_failures:
            reason = f"target preparation incomplete: {generation_failures[identifier]}"
            results.append(
                (
                    identifier,
                    None,
                    VerificationResult(
                        StageResult[bool](None, False, (reason,)),
                        StageResult[MutationReport](None, False, (reason,)),
                        None,
                    ),
                )
            )
            continue
        if (
            maybe_source is None
            or maybe_interface is None
            or maybe_changed_lines is None
        ):
            reason = "target setup could not be completed"
            results.append(
                (
                    identifier,
                    None,
                    VerificationResult(
                        StageResult[bool](None, False, (reason,)),
                        StageResult[MutationReport](None, False, (reason,)),
                        None,
                    ),
                )
            )
            continue
        source = maybe_source
        interface = maybe_interface
        changed_lines = maybe_changed_lines
        if identifier not in compiled_by_id:
            reason = "target preflight did not produce a compiled plan"
            results.append(
                (
                    identifier,
                    None,
                    VerificationResult(
                        StageResult[bool](None, False, (reason,)),
                        StageResult[MutationReport](None, False, (reason,)),
                        None,
                    ),
                )
            )
            continue
        target_plan = (
            target_plans.get(identifier, replace(plan, target=interface.name))
            if target_plans is not None
            else replace(plan, target=interface.name)
        )
        compiled = compiled_by_id[identifier]
        staged = _build_staged_sources(repo, head, relative_path, source)
        try:
            _, verification = _verify_one_target(
                repo=repo,
                head=head,
                relative_path=relative_path,
                source=source,
                interface=interface,
                changed_lines=changed_lines,
                test_source=test_source,
                plan=target_plan,
                image=image,
                timeout=timeout,
                budget=budget,
                accepted_local_interface=interface,
            )
        except (SandboxError, ValueError, OSError, RuntimeError) as exc:
            reason = f"target execution could not be completed: {type(exc).__name__}"
            verification = VerificationResult(
                StageResult[bool](None, False, (reason,)),
                StageResult[MutationReport](None, False, (reason,)),
                None,
            )
        if not changed_lines and _has_deleted_callable_lines(
            extraction, relative_path, interface.name
        ):
            mutation = verification.mutation
            reason = (
                "mutation evidence is incomplete because deleted callable lines "
                "have no head-side mutation line"
            )
            verification = replace(
                verification,
                mutation=StageResult[MutationReport](
                    mutation.evidence, False, mutation.limitations + (reason,)
                ),
            )
        results.append((identifier, compiled, verification))
    return results


def _approved_target_plan_paths(args: argparse.Namespace) -> dict[str, str]:
    raw_specs = getattr(args, "approved_target_plan", None)
    if raw_specs is None:
        return {}
    if type(raw_specs) is not list or any(type(item) is not str for item in raw_specs):
        raise ValueError("--approved-target-plan must use ID=PATH values")
    parsed: dict[str, str] = {}
    for raw in raw_specs:
        identifier, separator, path = raw.partition("=")
        if not separator or not identifier or not path.strip():
            raise ValueError("--approved-target-plan must use ID=PATH values")
        if identifier != identifier.strip():
            raise ValueError(
                "approved target identifiers cannot have surrounding whitespace"
            )
        if identifier in parsed:
            raise ValueError(f"duplicate approved target plan for {identifier}")
        parsed[identifier] = path
    return parsed


def _resolve_mode(args: argparse.Namespace) -> str:
    """Validate CLI flag combinations and return legacy, local_live, or local_replay."""
    local_ticket = getattr(args, "local_ticket", None)
    approved_plan = getattr(args, "approved_plan", None)
    replay_approved = bool(getattr(args, "replay_approved_plan", False))
    local_model = getattr(args, "local_model", None)
    plan_cache_dir = getattr(args, "plan_cache_dir", None)
    requirement_map = getattr(args, "requirement_map", None)
    approved_target_plan_paths = _approved_target_plan_paths(args)

    if (
        local_ticket is None
        and approved_plan is None
        and not replay_approved
        and local_model is None
        and plan_cache_dir is None
        and requirement_map is None
        and not approved_target_plan_paths
    ):
        return "legacy"

    if requirement_map is not None and (
        type(requirement_map) is not str or not requirement_map.strip()
    ):
        raise ValueError("--requirement-map must be a non-empty path")
    if approved_target_plan_paths and requirement_map is None:
        raise ValueError("--approved-target-plan requires --requirement-map")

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
        revision = getattr(args, "_stage2_revision", None)
        head_sha = (
            revision.head_sha
            if revision is not None
            else _resolve_commit(repo, args.head)
        )
        source = _head_blob(repo, head_sha, relative_implementation)
        ticket = _head_blob(repo, head_sha, relative_ticket)
        test_source = _head_blob(repo, head_sha, relative_tests)
        plan_source = _head_blob(repo, head_sha, relative_plan)
        if revision is None:
            extraction = extract_changes(
                base_ref=args.base, head_ref=head_sha, ticket_text=ticket, repo=repo
            )
        else:
            extraction = _extract_changes_from_resolved_range(
                repo,
                base_sha=revision.base_sha,
                head_sha=revision.head_sha,
                merge_base_sha=revision.merge_base_sha,
                ticket_text=ticket,
            )
        changed_lines = set(extraction.changed_lines.get(relative_implementation, ()))
        if not changed_lines:
            raise ValueError("head diff contains no changed implementation lines")
        interfaces = parse_public_functions(source, relative_implementation)
        matching = [item for item in interfaces if item.name == args.target]
        if len(matching) != 1:
            raise ValueError(
                "target interface is absent or ambiguous in the head snapshot"
            )
        interface = matching[0]
        plan = parse_plan_json(plan_source)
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
    approved_target_plan_paths = _approved_target_plan_paths(args)
    approved_target_plan_sources: dict[str, str] = {}
    target_plan_failures: dict[str, str] = {}
    for identifier, path in approved_target_plan_paths.items():
        try:
            approved_target_plan_sources[identifier] = _read_reviewer_file(
                repo,
                path,
                max_bytes=_MAX_PLAN_BYTES,
                max_chars=_MAX_PLAN_CHARS,
                label=f"approved target plan for {identifier}",
                base_dir=cwd,
            )
        except (OSError, RuntimeError, ValueError, UnicodeError) as exc:
            target_plan_failures[identifier] = (
                f"approved target plan input failed: {type(exc).__name__}"
            )
    requirement_map_source = getattr(args, "requirement_map", None)
    protected_paths: tuple[tuple[Path, Path], ...] = (
        _reviewer_path_pair(args.local_ticket, base_dir=cwd),
        _reviewer_path_pair(args.approved_plan, base_dir=cwd),
        *(
            _reviewer_path_pair_allow_missing(path, base_dir=cwd)
            for path in approved_target_plan_paths.values()
        ),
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
    revision = getattr(args, "_stage2_revision", None)
    base_sha = (
        revision.base_sha if revision is not None else _resolve_commit(repo, args.base)
    )
    head_sha = (
        revision.head_sha if revision is not None else _resolve_commit(repo, args.head)
    )
    source = _head_blob(repo, head_sha, relative_implementation)
    test_source = _head_blob(repo, head_sha, relative_tests)
    if revision is None:
        extraction = extract_changes(
            base_ref=base_sha, head_ref=head_sha, ticket_text=ticket, repo=repo
        )
    else:
        extraction = _extract_changes_from_resolved_range(
            repo,
            base_sha=revision.base_sha,
            head_sha=revision.head_sha,
            merge_base_sha=revision.merge_base_sha,
            ticket_text=ticket,
        )
    changed_lines = set(extraction.changed_lines.get(relative_implementation, ()))
    interfaces = parse_public_functions(source, relative_implementation)
    matching = [item for item in interfaces if item.name == args.target]
    if len(matching) != 1:
        raise ValueError("target interface is absent or ambiguous in the head snapshot")
    interface = matching[0]
    primary_has_deleted_lines = _has_deleted_callable_lines(
        extraction, relative_implementation, interface.name
    )
    changed_lines = {
        line
        for line in changed_lines
        if interface.line_start <= line <= interface.line_end
    }
    if not changed_lines and not primary_has_deleted_lines:
        raise ValueError(
            f"head diff contains no added or deleted lines for target {interface.name}"
        )
    primary_identifier = f"{relative_implementation}::{interface.name}"
    approved_plan = parse_plan_json(approved_plan_source)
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
    linked_targets = (
        _linked_execution_targets(
            requirement_coverage,
            primary_identifier,
            getattr(args, "_stage2_eligible_paths", None),
        )
        if requirement_coverage is not None
        else ()
    )
    linked_by_id = {target.identifier: target for target in linked_targets}
    unknown_approved_targets = set(approved_target_plan_paths) - set(linked_by_id)
    if unknown_approved_targets:
        names = ", ".join(sorted(unknown_approved_targets))
        raise ValueError(
            f"approved target plan has no selected linked callable: {names}"
        )
    approved_target_plans: dict[str, TestPlan] = {}
    for identifier, plan_source in approved_target_plan_sources.items():
        try:
            target_plan = parse_plan_json(plan_source)
            linked_target = linked_by_id[identifier]
            if target_plan.target != linked_target.qualified_name:
                raise PlanValidationError(
                    f"approved target plan target does not match {identifier}"
                )
            if target_plan.criterion not in ticket:
                raise PlanValidationError(
                    f"approved target plan criterion for {identifier} is not an exact ticket substring"
                )
            approved_target_plans[identifier] = target_plan
        except (PlanValidationError, ValueError) as exc:
            target_plan_failures[identifier] = (
                f"approved target plan validation failed: {type(exc).__name__}"
            )
    criteria_by_target = {primary_identifier: approved_plan.criterion}
    for linked in linked_targets:
        if linked.identifier in target_plan_failures:
            continue
        approved_for_linked = approved_target_plans.get(linked.identifier)
        criteria_by_target[linked.identifier] = (
            approved_for_linked.criterion
            if approved_for_linked is not None
            else approved_plan.criterion
        )
    requirement_evidence = _requirement_evidence(
        requirement_coverage,
        primary_identifier=primary_identifier,
        criteria_by_target=criteria_by_target,
    )
    if approved_plan.criterion not in ticket:
        raise PlanValidationError(
            "approved plan criterion is not an exact ticket substring"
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
            eligible_paths=getattr(args, "_stage2_eligible_paths", None),
            target_plans=approved_target_plans,
            generation_failures=target_plan_failures,
        )
        primary_compiled = target_results[0][1]
        executions = [
            (identifier, verification)
            for identifier, _compiled, verification in target_results
        ]
        target_statuses = _execution_target_statuses(executions)
        verification, extra_witnesses = _combine_verifications(executions)
        outcomes = _execution_outcomes(executions)
        requirement_evidence = _requirement_evidence(
            requirement_coverage,
            outcomes,
            primary_identifier=primary_identifier,
            criteria_by_target=criteria_by_target,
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
            generated_digest=(
                _sha256_text(primary_compiled.source)
                if primary_compiled is not None
                else None
            ),
            requirement_evidence=requirement_evidence,
            stage_states=verification.stage_states,
            pr_target_statuses=target_statuses,
        )
        return result, exit_code

    # Live local mode: one bounded generation attempt, optional plan reuse, no remote fallback.
    # The selected target set is capped below; reserve one bounded inference per target.
    budget.inference_limit = _MAX_EXECUTION_TARGETS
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
    primary_mismatch = (
        _validate_candidate_against_approved(outcome.plan, approved_plan)
        if outcome.disposition == "success" and outcome.plan is not None
        else None
    )
    if requirement_coverage is None and (
        outcome.disposition != "success" or outcome.plan is None
    ):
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
    if requirement_coverage is None and primary_mismatch is not None:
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
                    f"generated plan was unconfirmed: {primary_mismatch} (unconfirmed)",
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
    generation_failures = dict(target_plan_failures)
    if outcome.disposition != "success" or outcome.plan is None:
        generation_failures[primary_identifier] = outcome.disposition
    elif primary_mismatch is not None:
        generation_failures[primary_identifier] = f"unconfirmed: {primary_mismatch}"
    assert approved_plan is not None
    accepted_plan = (
        cast(TestPlan, outcome.plan)
        if outcome.disposition == "success" and primary_mismatch is None
        else approved_plan
    )
    target_plans = {primary_identifier: accepted_plan}
    generation_outcomes = [outcome]
    if requirement_coverage is not None:
        for linked in _linked_execution_targets(
            requirement_coverage,
            primary_identifier,
            getattr(args, "_stage2_eligible_paths", None),
        ):
            if linked.identifier in generation_failures:
                continue
            try:
                _linked_source, linked_interface, _linked_lines = (
                    _resolve_linked_target(repo, head_sha, extraction, linked)
                )
                linked_outcome = generate_plan(
                    ticket,
                    linked_interface,
                    provider,
                    max_attempts=1,
                    cache=cache,
                    model=local_model,
                    model_revision=model_revision,
                )
                generation_outcomes.append(linked_outcome)
            except (
                ExtractError,
                ProviderError,
                ValueError,
                OSError,
                RuntimeError,
            ) as exc:
                generation_failures[linked.identifier] = (
                    f"target generation setup failed: {type(exc).__name__}"
                )
                continue
            if linked_outcome.disposition != "success" or linked_outcome.plan is None:
                generation_failures[linked.identifier] = linked_outcome.disposition
                continue
            linked_approved = approved_target_plans.get(
                linked.identifier, replace(approved_plan, target=linked_interface.name)
            )
            mismatch = _validate_candidate_against_approved(
                linked_outcome.plan, linked_approved
            )
            if mismatch is not None:
                generation_failures[linked.identifier] = f"unconfirmed: {mismatch}"
                continue
            target_plans[linked.identifier] = linked_outcome.plan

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
        eligible_paths=getattr(args, "_stage2_eligible_paths", None),
        target_plans=target_plans,
        generation_failures=generation_failures,
    )
    generation_usage = _aggregate_generation_usage(
        [item.usage for item in generation_outcomes]
    )
    generation_attempt_count = sum(item.attempt_count for item in generation_outcomes)
    primary_compiled = target_results[0][1]
    executions = [
        (identifier, verification)
        for identifier, _compiled, verification in target_results
    ]
    target_statuses = _execution_target_statuses(executions)
    verification, extra_witnesses = _combine_verifications(executions)
    outcomes = _execution_outcomes(executions)
    requirement_evidence = _requirement_evidence(
        requirement_coverage,
        outcomes,
        primary_identifier=primary_identifier,
        criteria_by_target=criteria_by_target,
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
        plan_source=(
            "local-model-confirmed"
            if outcome.disposition == "success" and primary_mismatch is None
            else "local-model-incomplete"
        ),
        accepted_plan_json=accepted_plan_json,
        outcome_reason=(
            "confirmed"
            if outcome.disposition == "success" and primary_mismatch is None
            else outcome.disposition
            if outcome.disposition != "success"
            else "unconfirmed"
        ),
        resolved_model=outcome.resolved_model,
        attempt_count=generation_attempt_count,
        mutation=verification.mutation.evidence,
        limitations=limitations,
        checks_complete=checks_complete,
        implementation=implementation.name,
        spec_passed=verification.property_check.evidence,
        generation_mode="live",
        generation_usage=generation_usage,
        elapsed_seconds=time.monotonic() - started,
        boundary_witness=verification.witness.evidence
        if verification.witness
        else None,
        extra_boundary_witnesses=extra_witnesses,
        compiler=COMPILER_IDENTITY,
        image=args.image,
        plan_digest=_sha256_text(accepted_plan_json),
        generated_digest=(
            _sha256_text(primary_compiled.source)
            if primary_compiled is not None
            else None
        ),
        requirement_evidence=requirement_evidence,
        stage_states=verification.stage_states,
        pr_target_statuses=target_statuses,
    )
    return result, exit_code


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
        print(f"specoracle adapter report could not be written: {exc}", file=sys.stderr)
        return 2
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


def _run_scope(args: argparse.Namespace) -> int:
    """Write an inventory report without invoking a model or sandbox."""
    cwd = Path.cwd().resolve()
    try:
        repo = _resolve_git_root(cwd)
        revision = resolve_change_range(repo, args.base, args.head)
        protected = _scope_protected_paths(repo, revision)
        _validate_local_report_path(
            repo=repo,
            raw_report=args.report,
            base_dir=cwd,
            protected_paths=protected,
        )
        try:
            inventory = read_change_inventory(repo, revision)
        except ChangeInventoryError as exc:
            report = render_scope_markdown(
                ScopeReport(
                    base_ref=args.base,
                    head_ref=args.head,
                    revision=revision,
                    inventory=None,
                    inventory_complete=False,
                    reason=str(exc),
                )
            )
            _write_local_report_atomic(
                repo=repo,
                raw_report=args.report,
                content=report,
                base_dir=cwd,
                protected_paths=protected,
            )
            print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
            return 1
        report = render_scope_markdown(
            ScopeReport(
                base_ref=args.base,
                head_ref=args.head,
                revision=revision,
                inventory=inventory,
                inventory_complete=True,
            )
        )
        _write_local_report_atomic(
            repo=repo,
            raw_report=args.report,
            content=report,
            base_dir=cwd,
            protected_paths=protected,
        )
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as exc:
        print(f"specoracle scope incomplete: {exc}", file=sys.stderr)
        return 1
    print(f"NOT CHECKED: inventory report written to {args.report}")
    return 2


def _check_input_context(
    args: argparse.Namespace,
    *,
    mode: str,
    cwd: Path,
    repo: Path,
    revision: ResolvedChangeRange,
) -> tuple[Path, str, str, tuple[tuple[Path, Path], ...]]:
    case_dir = Path(args.case_dir)
    if not case_dir.is_absolute():
        case_dir = cwd / case_dir
    case_dir = Path(os.path.abspath(case_dir))
    implementation, relative_implementation = _repository_input(
        repo, case_dir, args.implementation
    )
    tests, relative_tests = _repository_input(repo, case_dir, args.tests)
    protected = list(_scope_protected_paths(repo, revision))
    protected.extend((_path_pair(implementation), _path_pair(tests)))
    if mode == "legacy":
        ticket, _ = _repository_input(repo, case_dir, args.ticket)
        plan, _ = _repository_input(repo, case_dir, args.plan)
        protected.extend((_path_pair(ticket), _path_pair(plan)))
    else:
        protected.append(_reviewer_path_pair(args.local_ticket, base_dir=cwd))
        protected.append(_reviewer_path_pair(args.approved_plan, base_dir=cwd))
        protected.extend(
            _reviewer_path_pair_allow_missing(path, base_dir=cwd)
            for path in _approved_target_plan_paths(args).values()
        )
        if args.requirement_map is not None:
            protected.append(_reviewer_path_pair(args.requirement_map, base_dir=cwd))
    return (
        case_dir,
        relative_implementation,
        relative_tests,
        tuple(protected),
    )


def _placeholder_check_result(
    *,
    revision: ResolvedChangeRange | None,
    inventory: ChangeInventory | None,
    status: str,
    reason: str,
    target_status: str | None = None,
) -> CheckResult:
    head = revision.head_sha if revision is not None else "unresolved"
    return CheckResult(
        head=head,
        ticket="No ticket was evaluated because PR-wide scope did not permit a target check.",
        mutation=None,
        limitations=(reason,),
        checks_complete=False,
        generation_mode="replay",
        base=revision.base_sha if revision is not None else None,
        pr_status=status,
        target_status=target_status or status,
        pr_reason=reason,
        pr_inventory=inventory,
        pr_revision=revision,
    )


def _write_check_report(
    repo: Path,
    cwd: Path,
    args: argparse.Namespace,
    result: CheckResult,
    protected: Sequence[tuple[Path, Path]],
) -> None:
    _write_local_report_atomic(
        repo=repo,
        raw_report=args.report,
        content=render_markdown(result),
        base_dir=cwd,
        protected_paths=protected,
    )


def _coverage_for_selected_target(
    repo: Path,
    revision: ResolvedChangeRange,
    inventory: ChangeInventory | None,
    *,
    selected_path: str,
    target: str,
) -> tuple[bool, str, bool]:
    if inventory is None:
        return False, "no complete inventory is available", False
    try:
        patch = reconcile_patch(repo, revision, inventory)
    except (
        ChangeInventoryError,
        PatchEvidenceError,
        OSError,
        ValueError,
        subprocess.TimeoutExpired,
    ) as exc:
        return False, f"patch evidence is unavailable: {exc}", False
    if not patch.complete:
        return (
            False,
            patch.reason or "patch and inventory records could not be reconciled",
            False,
        )
    selected_bytes = selected_path.encode("utf-8")
    selected_entries = [
        entry
        for entry in inventory.entries
        if entry.change.new_path == selected_bytes
        or entry.change.old_path == selected_bytes
    ]
    if len(selected_entries) != 1:
        return (
            False,
            "selected implementation path is not a unique inventory endpoint",
            False,
        )
    selected_index = inventory.entries.index(selected_entries[0])
    change = selected_entries[0].change
    if (
        change.status != "M"
        or change.old_path != selected_bytes
        or change.new_path != selected_bytes
    ):
        return (
            False,
            "the selected implementation has a non-modification or path change",
            False,
        )
    try:
        base_source = _head_blob(repo, revision.merge_base_sha, selected_path)
        head_source = _head_blob(repo, revision.head_sha, selected_path)
        base_functions = parse_public_functions(base_source, selected_path)
        head_functions = parse_public_functions(head_source, selected_path)
    except (
        OSError,
        ValueError,
        UnicodeError,
        ExtractError,
        subprocess.TimeoutExpired,
    ) as exc:
        return False, f"committed callable evidence is unavailable: {exc}", False
    base_matches = [function for function in base_functions if function.name == target]
    head_matches = [function for function in head_functions if function.name == target]
    if len(base_matches) != 1 or len(head_matches) != 1:
        return (
            False,
            "selected public callable is not present exactly once on both sides",
            False,
        )
    if selected_index >= len(patch.entry_block_indices):
        return False, "selected implementation patch mapping is unavailable", False
    selected_blocks = patch.entry_block_indices[selected_index]
    if not selected_blocks:
        return False, "selected implementation patch mapping is empty", False
    selected_hunks = tuple(
        hunk for index in selected_blocks for hunk in patch.blocks[index].hunks
    )
    if not hunk_ranges_fit_function(
        selected_hunks,
        base_function=base_matches[0],
        head_function=head_matches[0],
        base_source=base_source,
        head_source=head_source,
    ):
        return (
            False,
            "not every old and new changed hunk is inside the selected callable",
            False,
        )
    if len(inventory.entries) != 1:
        return (
            False,
            "the PR changes more than the selected implementation path",
            True,
        )
    return True, "all changed hunk ranges are inside the selected callable", True


def _run_pr_check(args: argparse.Namespace) -> int:
    """Run a check only after the complete PR inventory and target preflight."""
    cwd = Path.cwd().resolve()
    mode = _resolve_mode(args)
    repo = _resolve_git_root(cwd)
    revision = resolve_change_range(repo, args.base, args.head)
    case_dir, relative_implementation, _, protected = _check_input_context(
        args, mode=mode, cwd=cwd, repo=repo, revision=revision
    )
    _validate_local_report_path(
        repo=repo,
        raw_report=args.report,
        base_dir=cwd,
        protected_paths=protected,
    )
    try:
        inventory = read_change_inventory(repo, revision)
    except ChangeInventoryError as exc:
        result = _placeholder_check_result(
            revision=revision,
            inventory=None,
            status="INCOMPLETE",
            reason=f"committed change inventory failed: {exc}",
        )
        _write_check_report(repo, cwd, args, result, protected)
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
        return 1

    eligible = eligible_head_paths(inventory)
    if not eligible:
        reason = "no changed production Python implementation endpoint is eligible"
        result = _placeholder_check_result(
            revision=revision,
            inventory=inventory,
            status="NOT CHECKED",
            reason=reason,
        )
        _write_check_report(repo, cwd, args, result, protected)
        print(f"NOT CHECKED: see {args.report}")
        return 2

    selected_bytes = relative_implementation.encode("utf-8")
    if selected_bytes not in eligible:
        reason = (
            "selected implementation is not a changed eligible Python behavior endpoint"
        )
        result = _placeholder_check_result(
            revision=revision,
            inventory=inventory,
            status="INCOMPLETE",
            reason=reason,
        )
        _write_check_report(repo, cwd, args, result, protected)
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
        return 1

    args._stage2_eligible_paths = frozenset(eligible)

    try:
        head_source = _head_blob(repo, revision.head_sha, relative_implementation)
        selected_functions = parse_public_functions(
            head_source, relative_implementation
        )
    except (
        OSError,
        ValueError,
        UnicodeError,
        ExtractError,
        subprocess.TimeoutExpired,
    ) as exc:
        selected_functions = ()
        target_error = f"selected implementation cannot be read or parsed: {exc}"
    else:
        target_error = "selected target is absent or ambiguous in the committed head"
    matching = [
        function for function in selected_functions if function.name == args.target
    ]
    if len(matching) != 1:
        result = _placeholder_check_result(
            revision=revision,
            inventory=inventory,
            status="INCOMPLETE",
            reason=target_error,
        )
        _write_check_report(repo, cwd, args, result, protected)
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
        return 1

    if mode != "legacy":
        try:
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
            for identifier, path in _approved_target_plan_paths(args).items():
                try:
                    _read_reviewer_file(
                        repo,
                        path,
                        max_bytes=_MAX_PLAN_BYTES,
                        max_chars=_MAX_PLAN_CHARS,
                        label=f"approved target plan for {identifier}",
                        base_dir=cwd,
                    )
                except (OSError, RuntimeError, ValueError, UnicodeError):
                    # _run_check records this as an incomplete target and can
                    # still execute its valid linked siblings.
                    continue
            if args.requirement_map is not None:
                _read_reviewer_file(
                    repo,
                    args.requirement_map,
                    max_bytes=_MAX_PLAN_BYTES,
                    max_chars=_MAX_PLAN_CHARS,
                    label="requirement map",
                    base_dir=cwd,
                )
        except (OSError, ValueError, UnicodeError) as exc:
            result = _placeholder_check_result(
                revision=revision,
                inventory=inventory,
                status="INCOMPLETE",
                reason=f"reviewer input validation failed: {exc}",
            )
            _write_check_report(repo, cwd, args, result, protected)
            print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
            return 1

    args._stage2_revision = revision
    requested_image = args.image
    image_id = _resolve_image_id(requested_image)
    if image_id is None:
        result = _placeholder_check_result(
            revision=revision,
            inventory=inventory,
            status="INCOMPLETE",
            reason="Docker image identity could not be resolved; no sandbox stage was run",
        )
        result = replace(result, image=requested_image)
        result = replace(
            result,
            stage_states=(
                ("property", "pending"),
                ("property", "incomplete"),
                ("mutation", "pending"),
                ("mutation", "incomplete"),
                ("witness", "not_applicable"),
            ),
        )
        _write_check_report(repo, cwd, args, result, protected)
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
        return 1

    args.image = image_id
    try:
        target_result, _ = _run_check(args)
    except (
        OSError,
        ValueError,
        UnicodeError,
        subprocess.SubprocessError,
        ExtractError,
        PlanValidationError,
        SandboxError,
    ) as exc:
        result = _placeholder_check_result(
            revision=revision,
            inventory=inventory,
            status="INCOMPLETE",
            reason=f"required target stage failed: {exc}",
        )
        result = replace(result, image=requested_image, image_id=image_id)
        _write_check_report(repo, cwd, args, result, protected)
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
        return 1

    target_verdict = target_check_verdict(target_result)
    selected_identifier = f"{relative_implementation}::{args.target}"
    selected_target_verdict = next(
        (
            status
            for identifier, status in target_result.pr_target_statuses
            if identifier.replace("\\", "/") == selected_identifier.replace("\\", "/")
        ),
        target_verdict,
    )
    confirmed_linked_failure = any(
        status == "FAIL" for _identifier, status in target_result.pr_target_statuses
    )
    all_target_executions_complete = bool(target_result.pr_target_statuses) and all(
        status != "INCOMPLETE"
        for _identifier, status in target_result.pr_target_statuses
    )
    requirement_evidence = target_result.requirement_evidence
    all_required_clauses_accounted = requirement_evidence is None or (
        bool(requirement_evidence.clauses)
        and all(
            clause.state in {"executed", "failed"}
            for clause in requirement_evidence.clauses
        )
        and not requirement_evidence.unmatched_callables
        and not requirement_evidence.uncertain_links
    )
    if confirmed_linked_failure:
        target_verdict = "FAIL"
    coverage_complete, coverage_reason, selected_path_coverage = (
        _coverage_for_selected_target(
            repo,
            revision,
            inventory,
            selected_path=relative_implementation,
            target=args.target,
        )
    )
    decision = assess_pr_decision(
        inventory,
        selected_path=selected_bytes,
        target_verdict=target_verdict,
        checks_complete=target_result.checks_complete
        or (
            confirmed_linked_failure
            and all_target_executions_complete
            and all_required_clauses_accounted
        ),
        target_selection_valid=True,
        coverage_complete=coverage_complete,
    )
    reason = decision.reason
    if not coverage_complete:
        reason = f"{reason}; coverage: {coverage_reason}"
    result = replace(
        target_result,
        implementation=relative_implementation,
        image=requested_image,
        image_id=image_id,
        pr_status=decision.status,
        target_status=selected_target_verdict,
        pr_reason=reason,
        pr_inventory=inventory,
        pr_revision=revision,
        selected_path_coverage=selected_path_coverage,
    )
    _write_check_report(repo, cwd, args, result, protected)
    if decision.status == "INCOMPLETE":
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
    elif decision.status == "NOT CHECKED":
        print(f"NOT CHECKED: see {args.report}")
    elif decision.status == "FAIL":
        print(f"CHECK FAILED: see {args.report}", file=sys.stderr)
    elif decision.status == "WARN":
        print(f"WARN: see {args.report}", file=sys.stderr)
    else:
        print(f"COMPLETE: report written to {args.report}")
    return decision.exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="specoracle")
    subparsers = parser.add_subparsers(dest="command", required=True)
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
    scope = subparsers.add_parser("scope", help="inventory committed PR changes")
    scope.add_argument("--base", required=True, help="base Git ref")
    scope.add_argument("--head", required=True, help="head Git ref")
    scope.add_argument("--report", required=True, help="Markdown report path")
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
        "--approved-target-plan",
        action="append",
        default=[],
        metavar="CALLABLE_ID=PATH",
        help=(
            "reviewer-owned approved plan JSON for a linked callable; repeat as "
            "needed using path::function=plan.json"
        ),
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
    if args.command == "check-adapter":
        return _run_adapter_check(args)
    if args.command == "scope":
        return _run_scope(args)
    try:
        _resolve_mode(args)
    except ValueError as exc:
        print(f"specoracle check arguments invalid: {exc}", file=sys.stderr)
        return 2
    try:
        return _run_pr_check(args)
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
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
