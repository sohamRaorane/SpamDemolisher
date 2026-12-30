"""Typed, side-effect-free views of dependency and test configuration files."""

from __future__ import annotations

import configparser
import tomllib
from typing import Any


class DependencyViewError(ValueError):
    """A watched configuration file cannot be projected safely."""


_PYPROJECT_KEYS = (
    "build-system",
    "project.name",
    "project.requires-python",
    "project.dependencies",
    "project.optional-dependencies",
    "project.dynamic",
    "dependency-groups",
    "tool.poetry.requires-plugins",
    "tool.poetry.dependencies",
    "tool.poetry.dev-dependencies",
    "tool.poetry.extras",
    "tool.poetry.source",
    "tool.uv.dev-dependencies",
    "tool.uv.sources",
    "tool.uv.index",
    "tool.uv.index-url",
    "tool.uv.extra-index-url",
    "tool.uv.find-links",
    "tool.uv.no-index",
    "tool.uv.index-strategy",
    "tool.uv.default-groups",
    "tool.uv.build-constraint-dependencies",
    "tool.uv.extra-build-dependencies",
    "tool.uv.exclude-dependencies",
    "tool.uv.constraint-dependencies",
    "tool.uv.override-dependencies",
    "tool.uv.workspace",
    "tool.uv.dependency-groups",
    "tool.pdm.dev-dependencies",
    "tool.pdm.source",
    "tool.pdm.resolution",
    "tool.hatch.metadata.hooks",
)


_NAMED_DEPENDENCY_TABLES = {
    "tool.poetry.group": {"dependencies", "optional", "include-groups"},
    "tool.hatch.envs": {
        "dependencies",
        "extra-dependencies",
        "features",
        "dependency-groups",
        "template",
        "detached",
        "skip-install",
    },
}


def _get_path(value: Any, dotted: str) -> Any:
    current = value
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


_MISSING = object()


def _stable(value: Any) -> Any:
    """Return a comparable typed value, preserving array/list order."""
    if isinstance(value, dict):
        return {key: _stable(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


def pyproject_projection(
    content: bytes, path: str = "pyproject.toml"
) -> dict[str, Any]:
    """Project packaging-relevant TOML; reject dynamic dependencies we cannot trace."""
    try:
        document = tomllib.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise DependencyViewError(f"malformed watched TOML: {path}") from exc
    project_dynamic = _get_path(document, "project.dynamic")
    if project_dynamic is not _MISSING and (
        not isinstance(project_dynamic, list)
        or any(not isinstance(item, str) for item in project_dynamic)
    ):
        raise DependencyViewError(f"malformed project.dynamic list: {path}")
    if isinstance(project_dynamic, list) and any(
        item in {"dependencies", "optional-dependencies"} for item in project_dynamic
    ):
        raise DependencyViewError(
            f"dynamic project dependencies are unverifiable: {path}"
        )
    projection: dict[str, Any] = {}
    for dotted in _PYPROJECT_KEYS:
        value = _get_path(document, dotted)
        if value is not _MISSING:
            projection[dotted] = _stable(value)
    for dotted, fields in _NAMED_DEPENDENCY_TABLES.items():
        groups = _get_path(document, dotted)
        if groups is _MISSING:
            continue
        if not isinstance(groups, dict):
            raise DependencyViewError(f"malformed {dotted} table: {path}")
        for name, group in groups.items():
            if not isinstance(group, dict):
                raise DependencyViewError(f"malformed {dotted}.{name} table: {path}")
            selected = {
                key: _stable(value) for key, value in group.items() if key in fields
            }
            if selected:
                projection.setdefault(dotted, {})[name] = selected
    return projection


def setup_cfg_projection(content: bytes, path: str = "setup.cfg") -> dict[str, Any]:
    """Read selected setup.cfg options without interpolation."""
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(content.decode("utf-8"))
    except (UnicodeDecodeError, configparser.Error) as exc:
        raise DependencyViewError(f"malformed watched setup.cfg: {path}") from exc
    options = {
        "install_requires",
        "setup_requires",
        "tests_require",
        "python_requires",
    }
    result: dict[str, Any] = {}
    if parser.has_section("options"):
        for option, value in parser.items("options", raw=True):
            normalized = option.replace("-", "_")
            if normalized in options:
                key = f"options.{normalized}"
                if key in result:
                    raise DependencyViewError(
                        f"duplicate setup.cfg option {key}: {path}"
                    )
                result[key] = value
    if parser.has_section("options.extras_require"):
        for option, value in sorted(parser.items("options.extras_require", raw=True)):
            if _has_setup_cfg_indirection(value):
                raise DependencyViewError(
                    f"setup.cfg dependency indirection is unverifiable: {path}"
                )
            result[f"options.extras_require.{option}"] = value
    for key, value in tuple(result.items()):
        if key != "options.python_requires" and _has_setup_cfg_indirection(value):
            raise DependencyViewError(
                f"setup.cfg dependency indirection is unverifiable: {path}"
            )
    return result


def _has_setup_cfg_indirection(value: str) -> bool:
    return "%(" in value or "file:" in value.casefold()


_PYTEST_TOML = {"pytest.toml", ".pytest.toml"}
_PYTEST_FILES = _PYTEST_TOML | {"pytest.ini", ".pytest.ini"}
_ROOT_CONFIGS = _PYTEST_FILES | {"tox.ini", "setup.cfg", "pyproject.toml"}


def pytest_config_projection(path: str, content: bytes) -> dict[str, Any]:
    """Return parsed pytest settings where supported, otherwise exact raw bytes."""
    folded = path.casefold()
    if "/" in folded:
        return {}
    if folded == "pyproject.toml" or folded in _PYTEST_TOML:
        try:
            document = tomllib.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            raise DependencyViewError(f"malformed watched TOML: {path}") from exc
        if folded in _PYTEST_TOML:
            return _stable(document)
        settings = _get_path(document, "tool.pytest")
        if settings is _MISSING:
            return {}
        if isinstance(settings, dict) and settings:
            return {
                f"tool.pytest.{key}": _stable(value) for key, value in settings.items()
            }
        return {"tool.pytest": settings}
    if folded == "setup.cfg":
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        try:
            parser.read_string(content.decode("utf-8"))
        except (UnicodeDecodeError, configparser.Error) as exc:
            raise DependencyViewError(f"malformed watched setup.cfg: {path}") from exc
        result = {}
        if parser.has_section("tool:pytest"):
            result["tool:pytest"] = dict(sorted(parser.items("tool:pytest", raw=True)))
        return result
    if folded not in {"pytest.ini", ".pytest.ini", "tox.ini"}:
        return {}
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(content.decode("utf-8"))
    except (UnicodeDecodeError, configparser.Error) as exc:
        raise DependencyViewError(f"malformed watched pytest config: {path}") from exc
    section = "pytest" if folded == "tox.ini" else "pytest"
    if parser.has_section(section):
        return {section: dict(sorted(parser.items(section, raw=True)))}
    return {}


def raw_projection(content: bytes) -> bytes:
    """Represent setup.py, lockfiles and selected requirements without execution."""
    return content


def project_dependency_view(path: str, content: bytes) -> Any:
    """Project a dependency input by recognized format, preserving raw fallbacks."""
    name = path.rsplit("/", 1)[-1].casefold()
    if name == "pyproject.toml":
        return pyproject_projection(content, path)
    if name == "setup.cfg":
        return setup_cfg_projection(content, path)
    return raw_projection(content)


def compare_watched_paths(
    base: dict[str, Any], head: dict[str, Any], watched: set[str]
) -> tuple[str, ...]:
    """List watched paths whose projected presence or value differs."""
    return tuple(
        path
        for path in sorted(watched)
        if (path in base) != (path in head)
        or (path in base and base[path] != head[path])
    )


def pytest_config_changed(base: dict[str, bytes], head: dict[str, bytes]) -> bool:
    """Whether pytest configuration or any conftest file changed or moved."""
    paths = {
        path
        for path in base.keys() | head.keys()
        if path.casefold().rsplit("/", 1)[-1] == "conftest.py"
        or ("/" not in path and path.casefold() in _ROOT_CONFIGS)
    }
    for path in paths:
        # Even an empty dedicated config can override another pytest config.
        if path.casefold() in _PYTEST_FILES and (path not in base or path not in head):
            return True
        if path.rsplit("/", 1)[-1].casefold() == "conftest.py":
            if base.get(path) != head.get(path):
                return True
            continue
        try:
            before = pytest_config_projection(path, base[path]) if path in base else {}
            after = pytest_config_projection(path, head[path]) if path in head else {}
        except DependencyViewError:
            if base.get(path) != head.get(path):
                return True
            continue
        if before != after:
            return True
    return False
