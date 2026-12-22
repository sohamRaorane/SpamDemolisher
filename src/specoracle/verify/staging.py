"""Describe committed sources staged into the sandbox with imports intact."""

from __future__ import annotations

import ast
import keyword
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass

_MODULE_PART_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RESERVED_MODULE = "_specoracle_impl"
_MAX_STAGED_PACKAGE_FILES = 200
_MAX_STAGED_PACKAGE_CHARS = 2_000_000


class StagingError(ValueError):
    """The committed implementation layout cannot be staged safely."""


@dataclass(frozen=True)
class StagedSources:
    """Committed source files and the importable module that contains the target."""

    module: str
    target_path: str
    files: tuple[tuple[str, str], ...]
    layout: str

    def as_mapping(self) -> dict[str, str]:
        return dict(self.files)


def flat_sources(source: str) -> StagedSources:
    """Stage one standalone module under the historical ``impl`` name."""
    return StagedSources(
        module="impl",
        target_path="impl.py",
        files=(("impl.py", source),),
        layout="flat",
    )


def validate_module_name(name: str) -> str:
    if type(name) is not str or not name:
        raise StagingError("module name must be a non-empty dotted identifier")
    if len(name) > 256:
        raise StagingError("module name exceeds the length limit")
    parts = name.split(".")
    if any(
        not _MODULE_PART_RE.fullmatch(part)
        or keyword.iskeyword(part)
        or part == _RESERVED_MODULE
        for part in parts
    ):
        raise StagingError("module name must be a dotted Python identifier")
    if name == _RESERVED_MODULE:
        raise StagingError("module name uses a reserved compiler name")
    return name


def _is_stdlib(top_level: str) -> bool:
    stdlib: frozenset[str] = getattr(sys, "stdlib_module_names", frozenset())
    return top_level in sys.builtin_module_names or top_level in stdlib


def module_index(files: Mapping[str, str]) -> dict[str, str]:
    """Return module dotted name -> staged path, rejecting ambiguous layouts."""
    modules: dict[str, str] = {}
    seen_paths: set[str] = set()
    for raw_path in files:
        if type(raw_path) is not str or not raw_path or not raw_path.endswith(".py"):
            raise StagingError("staged package files must be Python source paths")
        if raw_path.startswith("/") or "\\" in raw_path or ":" in raw_path:
            raise StagingError("staged package paths must be relative POSIX paths")
        parts = raw_path.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise StagingError("staged package path is invalid")
        casefolded = raw_path.casefold()
        if casefolded in seen_paths:
            raise StagingError(f"staged package path is ambiguous: {raw_path}")
        seen_paths.add(casefolded)
        module_parts = parts[:-1] + [parts[-1][:-3]]
        if module_parts[-1] == "__init__":
            module_parts = module_parts[:-1]
        if not module_parts:
            raise StagingError("a root __init__.py cannot be staged as a package")
        module = ".".join(module_parts)
        if module in modules and modules[module] != raw_path:
            raise StagingError(
                f"ambiguous module name {module}: {modules[module]} and {raw_path}"
            )
        modules[module] = raw_path
    return modules


def _module_prefixes(modules: set[str]) -> set[str]:
    prefixes: set[str] = set()
    for module in modules:
        parts = module.split(".")
        for count in range(1, len(parts) + 1):
            prefixes.add(".".join(parts[:count]))
    return prefixes


def validate_standalone_source(source: str) -> None:
    """Reject local dependencies when the implementation is staged flat."""
    if type(source) is not str:
        raise StagingError("standalone source must be a string")
    try:
        tree = ast.parse(source, filename="impl.py")
    except SyntaxError as exc:
        raise StagingError("standalone source cannot be parsed") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "__import__":
                raise StagingError("unsupported dynamic import: __import__")
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "import_module"
            ):
                raise StagingError("unsupported dynamic import: import_module")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if not _is_stdlib(top):
                    raise StagingError(f"unsupported dependency {top} in flat layout")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise StagingError("unsupported relative import in flat layout")
            target = node.module or ""
            top = target.split(".")[0]
            if not target or not _is_stdlib(top):
                raise StagingError(
                    f"unsupported dependency {top or '<missing>'} in flat layout"
                )


def validate_package_sources(files: Mapping[str, str]) -> None:
    """Reject unsupported dependency layouts before staging into Docker."""
    if not files:
        raise StagingError("staged package has no source files")
    if len(files) > _MAX_STAGED_PACKAGE_FILES:
        raise StagingError("staged package contains too many files")
    total = sum(len(source) for source in files.values())
    if total > _MAX_STAGED_PACKAGE_CHARS:
        raise StagingError("staged package exceeds the source size limit")
    modules = module_index(files)
    module_names = set(modules)
    module_prefixes = _module_prefixes(module_names)
    staged_top_level = {name.split(".")[0] for name in module_names}

    for path, source in sorted(files.items()):
        try:
            tree = ast.parse(source, filename=path)
        except SyntaxError as exc:
            raise StagingError(f"staged package file cannot be parsed: {path}") from exc
        directory_parts = path.split("/")[:-1]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "__import__":
                    raise StagingError(
                        f"unsupported dynamic import in {path}: __import__"
                    )
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "import_module"
                ):
                    raise StagingError(
                        f"unsupported dynamic import in {path}: import_module"
                    )
                continue
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in staged_top_level and not _is_stdlib(top):
                        raise StagingError(f"unsupported dependency {top} in {path}")
                continue
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.level:
                if node.level - 1 >= len(directory_parts):
                    raise StagingError(
                        f"relative import escapes the staged package in {path}"
                    )
                base_parts = directory_parts[: len(directory_parts) - (node.level - 1)]
                target_parts = (
                    [*base_parts, *node.module.split(".")]
                    if node.module
                    else base_parts
                )
                target_module = ".".join(target_parts)
                if not target_module or (
                    target_module not in module_prefixes
                    and target_module not in module_names
                ):
                    raise StagingError(
                        f"unsupported dependency .{node.module or ''} in {path}"
                    )
                continue
            target_module = node.module or ""
            top = target_module.split(".")[0]
            if not target_module or (
                top not in staged_top_level and not _is_stdlib(top)
            ):
                raise StagingError(f"unsupported dependency {top} in {path}")
            if top in staged_top_level and target_module not in module_prefixes:
                raise StagingError(f"unsupported dependency {target_module} in {path}")
