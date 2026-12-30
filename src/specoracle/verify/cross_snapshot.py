"""Compose WP6 cross-run files in memory from two committed snapshots."""

from collections.abc import Collection
from pathlib import PurePosixPath

from ..extract.snapshot import (
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_TOTAL_BYTES,
    SnapshotError,
    validate_snapshot_paths,
)

_PROJECT_CONFIG = frozenset(
    {
        "pytest.ini",
        ".pytest.ini",
        "pyproject.toml",
        "setup.cfg",
        "tox.ini",
        "pytest.toml",
        ".pytest.toml",
    }
)


class CrossUnavailable(ValueError):
    """The selected base tests cannot be isolated from the head project."""


def cross_snapshot(
    base: dict[str, bytes],
    head: dict[str, bytes],
    base_modes: Collection[str],
    head_modes: Collection[str],
    test_path: str,
    production_paths: Collection[str],
) -> tuple[dict[str, bytes], frozenset[str]]:
    """Keep head code/config and substitute exactly the selected base tests and fixtures."""
    try:
        validate_snapshot_paths((test_path,))
    except SnapshotError as exc:
        raise CrossUnavailable(str(exc)) from exc
    if test_path.startswith(("-", "@")):
        raise CrossUnavailable("test path must not be an option")

    fixtures = {
        str(parent / "conftest.py") for parent in PurePosixPath(test_path).parents
    }
    prefix = test_path + "/"

    def selected(path: str) -> bool:
        return path == test_path or path.startswith(prefix)

    for path in production_paths:
        if selected(path) or test_path.startswith(path + "/") or path in fixtures:
            raise CrossUnavailable(f"test and production paths overlap: {path}")

    def replace(path: str) -> bool:
        return path in fixtures or (
            selected(path) and path.rsplit("/", 1)[-1] not in _PROJECT_CONFIG
        )

    # Inputs are independently validated by read_snapshot. Validate the union
    # again, since different revisions can introduce new aliases and conflicts.
    if not any(selected(path) and replace(path) for path in base):
        raise CrossUnavailable(f"base test selection is absent: {test_path}")
    files: dict[str, bytes] = {}
    modes: set[str] = set()
    for snapshot, executable, use_base in (
        (head, head_modes, False),
        (base, base_modes, True),
    ):
        executable_paths = set(executable)
        for path, data in snapshot.items():
            if replace(path) != use_base:
                # Never silently discard a path that escapes the selection.
                if ".." in path.split("/"):
                    raise CrossUnavailable(f"invalid snapshot path: {path}")
                continue
            files[path] = data
            if path in executable_paths:
                modes.add(path)

    if (
        len(files) > MAX_SNAPSHOT_FILES
        or sum(map(len, files.values())) > MAX_SNAPSHOT_TOTAL_BYTES
    ):
        raise CrossUnavailable("combined test snapshot exceeds snapshot limits")
    try:
        validate_snapshot_paths(tuple(files))
    except SnapshotError as exc:
        raise CrossUnavailable(str(exc)) from exc
    return files, frozenset(modes)
