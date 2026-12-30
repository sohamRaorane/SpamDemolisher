"""Shared source-root validation and import-layout inference."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence

from .sandbox import SandboxError, _validate_staged_path


class SourceLayoutError(ValueError):
    """A source root or expected import does not fit the staged snapshot."""


def normalize_source_roots(source_roots: Sequence[str]) -> tuple[str, ...]:
    if isinstance(source_roots, (str, bytes)):
        raise SourceLayoutError("source_roots must be a sequence of paths")
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in source_roots:
        if type(raw) is not str or not raw or "\\" in raw or "\x00" in raw:
            raise SourceLayoutError("source_roots must contain relative POSIX paths")
        if raw.startswith("/") or raw.endswith("/"):
            raise SourceLayoutError(f"invalid source root path: {raw}")
        try:
            _validate_staged_path(raw)
        except SandboxError as exc:
            raise SourceLayoutError(str(exc)) from exc
        if raw.casefold() == "__specoracle__" or raw.casefold().startswith(
            "__specoracle__/"
        ):
            raise SourceLayoutError("source root cannot use __specoracle__ namespace")
        if raw not in seen:
            seen.add(raw)
            normalized.append(raw)
    return tuple(normalized)


def is_expected_module_origin(
    name: str, origin: str, paths: Collection[str], source_roots: Sequence[str] = ()
) -> bool:
    return origin == _module_path(name, paths, source_roots)


def _module_path(name: str, paths: Collection[str], roots: Sequence[str]) -> str | None:
    module = name.replace(".", "/")
    package = module.split("/", 1)[0]
    for prefix in [*(root + "/" for root in roots), ""]:
        for suffix in ("/__init__.py", ".py"):
            candidate = prefix + module + suffix
            if candidate in paths:
                return candidate
        if (
            prefix + package + "/__init__.py" in paths
            or prefix + package + ".py" in paths
        ):
            break
    return None


def infer_source_roots(
    expected_imports: Sequence[str], paths: Collection[str]
) -> tuple[str, ...]:
    """Infer only the conventional src layout when it is unambiguous."""
    inferred = False
    for name in expected_imports:
        package = name.partition(".")[0]
        if f"src/{package}/__init__.py" in paths:
            if f"{package}/__init__.py" in paths or f"{package}.py" in paths:
                raise SourceLayoutError(f"expected import has ambiguous source: {name}")
            inferred = True
    return ("src",) if inferred else ()


def resolve_source_roots(
    expected_imports: Sequence[str],
    paths: Collection[str],
    source_roots: Sequence[str] = (),
) -> tuple[str, ...]:
    roots = normalize_source_roots(source_roots)
    for root in roots:
        if not any(path.startswith(root + "/") for path in paths):
            raise SourceLayoutError(f"source root is not a staged directory: {root}")
    selected = roots or infer_source_roots(expected_imports, paths)
    for name in expected_imports:
        if _module_path(name, paths, selected) is None:
            raise SourceLayoutError(f"expected import has no staged source: {name}")
    return selected


def import_failure_reason(stderr: str) -> str | None:
    """Name demonstrated build prerequisites without guessing from arbitrary imports."""
    if "PackageNotFoundError: No package metadata was found for " in stderr:
        return "project must be installed for distribution metadata"
    if re.search(
        r"""ModuleNotFoundError: No module named ['"](?:[\w.]+\.)?_version['"]""",
        stderr,
    ):
        return "missing generated _version.py"
    if "ImportError: dynamic module does not define module export function" in stderr:
        return "C extension needs a build"
    return None
