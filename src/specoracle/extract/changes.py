"""Committed Git change inventory and deterministic path classification.

This module reads tree metadata only. It never reads a file body from the
worktree and never imports or executes code from an evaluated revision.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .git_reader import is_test_path

_RAW_OPTIONS = (
    "diff",
    "--raw",
    "-z",
    "--no-abbrev",
    "--find-renames=50%",
    "--find-copies=50%",
    "--find-copies-harder",
    "-l0",
    "--no-ext-diff",
    "--no-textconv",
    "--ignore-submodules=none",
)
_PATCH_OPTIONS = (
    "diff",
    "--patch",
    "--no-color",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "--full-index",
    "--binary",
    "--find-renames=50%",
    "--find-copies=50%",
    "--find-copies-harder",
    "-l0",
    "--no-ext-diff",
    "--no-textconv",
    "--submodule=short",
    "--ignore-submodules=none",
    "--diff-algorithm=myers",
    "--no-indent-heuristic",
    "--inter-hunk-context=0",
    "--unified=0",
)
_OID = re.compile(rb"^[0-9a-fA-F]+$")
_MODE = re.compile(rb"^[0-7]{6}$")
_REGULAR_MODES = {"100644", "100755"}
_SPECIAL_MODES = {"120000", "160000"}
_CONFIG_DIRS = {
    ".github",
    ".gitlab",
    ".circleci",
    ".devcontainer",
    ".mcp",
    "mcp",
    "config",
}
_CONFIG_BASENAMES = {
    ".mcp.json",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "tox.ini",
    "pytest.ini",
    "mypy.ini",
    ".pre-commit-config.yaml",
    "poetry.lock",
    "uv.lock",
    "pdm.lock",
    "package.json",
    "package-lock.json",
    "npm-shrinkwrap.json",
    "yarn.lock",
    "pnpm-lock.yaml",
}
_CONFIG_SUFFIXES = {".toml", ".yaml", ".yml", ".json", ".ini", ".cfg"}
_DOC_SUFFIXES = {".md", ".rst", ".adoc", ".txt"}
_RASTER_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
_OTHER_SOURCE_SUFFIXES = {
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".java",
    ".kt",
    ".kts",
    ".swift",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".cs",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".scala",
    ".sql",
    ".sh",
    ".ps1",
    ".bat",
}
_ROOT_DOC_NAMES = {
    "readme",
    "readme.md",
    "readme.rst",
    "readme.adoc",
    "changelog",
    "changelog.md",
    "changelog.rst",
    "changelog.adoc",
    "contributing",
    "contributing.md",
    "contributing.rst",
    "contributing.adoc",
    "license",
    "license.txt",
    "license.md",
}
_HEADER_RE = re.compile(
    rb"^:(?P<old_mode>[0-7]{6}) (?P<new_mode>[0-7]{6}) "
    rb"(?P<old_oid>[0-9a-fA-F]+) (?P<new_oid>[0-9a-fA-F]+) "
    rb"(?P<status>[A-Z])(?P<score>[0-9]{1,3})?$"
)
_VALID_STATUSES = {"A", "C", "D", "M", "R", "T", "U", "X", "B"}


class ChangeInventoryError(ValueError):
    """Raised when Git cannot provide a complete, well-formed inventory."""


@dataclass(frozen=True)
class ResolvedChangeRange:
    """Requested refs and the immutable commits used for Stage 2 reads."""

    base_ref: str
    head_ref: str
    base_sha: str
    head_sha: str
    merge_base_sha: str


@dataclass(frozen=True)
class GitChange:
    """One parsed raw-diff record, retaining paths as original bytes."""

    status: str
    old_mode: str
    new_mode: str
    old_oid: str
    new_oid: str
    score: int | None
    old_path: bytes | None
    new_path: bytes | None

    @property
    def changed_paths(self) -> tuple[bytes, ...]:
        """Return changed endpoints; a copy's source is provenance only."""
        if self.status == "D":
            return (self.old_path,) if self.old_path is not None else ()
        if self.status == "R":
            return tuple(path for path in (self.old_path, self.new_path) if path)
        if self.new_path is not None:
            return (self.new_path,)
        return (self.old_path,) if self.old_path is not None else ()


@dataclass(frozen=True)
class PathClassification:
    """Deterministic routing category and conservative handling."""

    category: str
    disposition: str
    reason: str


@dataclass(frozen=True)
class EndpointDisposition:
    """Classification for one changed endpoint in a Git change record."""

    path: bytes
    side: str
    category: str
    disposition: str
    reason: str


@dataclass(frozen=True)
class InventoryEntry:
    """A Git change plus every changed endpoint and its classification."""

    change: GitChange
    endpoints: tuple[EndpointDisposition, ...]
    disposition: str
    reason: str


@dataclass(frozen=True)
class ChangeInventory:
    """Complete inventory from merge base through the committed head."""

    revision: ResolvedChangeRange
    entries: tuple[InventoryEntry, ...]

    @property
    def endpoint_count(self) -> int:
        return sum(len(entry.endpoints) for entry in self.entries)


def _git_env() -> dict[str, str]:
    """Return a Git environment with ambient diff/config overrides disabled."""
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
    return env


def _run_git_bytes(repo: Path, *args: str) -> bytes:
    try:
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "core.quotePath=true",
                "-c",
                "diff.interHunkContext=0",
                "-c",
                "diff.suppressBlankEmpty=false",
                *args,
            ],
            capture_output=True,
            check=False,
            timeout=60,
            env=_git_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ChangeInventoryError(f"failed to run git: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ChangeInventoryError(f"git {args[0]} failed: {detail}")
    return completed.stdout


def _resolve_commit(repo: Path, ref: str, label: str) -> str:
    if not ref or ref.startswith("-") or "\x00" in ref:
        raise ChangeInventoryError(f"invalid {label} ref: {ref!r}")
    output = _run_git_bytes(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    try:
        sha = output.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise ChangeInventoryError(
            f"Git returned an invalid {label} commit id"
        ) from exc
    if not sha or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", sha):
        raise ChangeInventoryError(f"invalid {label} ref: {ref!r}")
    return sha.lower()


def resolve_change_range(
    repo: Path, base_ref: str, head_ref: str
) -> ResolvedChangeRange:
    """Resolve refs and merge base once for all inventory and coverage reads."""
    base_sha = _resolve_commit(repo, base_ref, "base")
    head_sha = _resolve_commit(repo, head_ref, "head")
    output = _run_git_bytes(repo, "merge-base", base_sha, head_sha)
    try:
        merge_base_sha = output.decode("ascii").strip().lower()
    except UnicodeDecodeError as exc:
        raise ChangeInventoryError("Git returned an invalid merge-base id") from exc
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", merge_base_sha):
        raise ChangeInventoryError(
            f"no merge base between {base_ref!r} and {head_ref!r}"
        )
    return ResolvedChangeRange(
        base_ref=base_ref,
        head_ref=head_ref,
        base_sha=base_sha,
        head_sha=head_sha,
        merge_base_sha=merge_base_sha,
    )


def parse_raw_diff(raw: bytes) -> tuple[GitChange, ...]:
    """Parse `git diff --raw -z` without decoding or normalizing path bytes."""
    if not isinstance(raw, bytes):
        raise TypeError("raw diff must be bytes")
    if not raw:
        return ()
    if not raw.endswith(b"\x00"):
        raise ChangeInventoryError("raw Git diff is missing its NUL terminator")
    fields = raw.split(b"\x00")
    if fields[-1] == b"":
        fields.pop()
    records: list[GitChange] = []
    index = 0
    while index < len(fields):
        header = fields[index]
        index += 1
        match = _HEADER_RE.fullmatch(header)
        if match is None:
            raise ChangeInventoryError("malformed NUL-delimited raw Git diff header")
        status = match.group("status").decode("ascii")
        if status not in _VALID_STATUSES:
            raise ChangeInventoryError(f"unsupported Git diff status: {status}")
        score_bytes = match.group("score")
        score = int(score_bytes) if score_bytes is not None else None
        if status in {"R", "C"}:
            if score is None or score > 100:
                raise ChangeInventoryError("rename/copy record has invalid similarity")
            required_paths = 2
        else:
            if score is not None:
                raise ChangeInventoryError("non-rename/copy record has a score")
            required_paths = 1
        if index + required_paths > len(fields):
            raise ChangeInventoryError("raw Git diff record is missing a path")
        paths = fields[index : index + required_paths]
        index += required_paths
        if any(not path for path in paths):
            raise ChangeInventoryError("raw Git diff contains an empty path")
        old_path: bytes | None
        new_path: bytes | None
        if status == "A":
            old_path, new_path = None, paths[0]
        elif status == "D":
            old_path, new_path = paths[0], None
        elif status == "R":
            old_path, new_path = paths
        elif status == "C":
            old_path, new_path = paths
        else:
            old_path, new_path = paths[0], paths[0]
        try:
            old_mode = match.group("old_mode").decode("ascii")
            new_mode = match.group("new_mode").decode("ascii")
            old_oid = match.group("old_oid").decode("ascii").lower()
            new_oid = match.group("new_oid").decode("ascii").lower()
        except UnicodeDecodeError as exc:  # pragma: no cover - regex is ASCII
            raise ChangeInventoryError("raw Git diff metadata is not ASCII") from exc
        if not _MODE.fullmatch(match.group("old_mode")) or not _MODE.fullmatch(
            match.group("new_mode")
        ):
            raise ChangeInventoryError("raw Git diff contains an invalid object mode")
        if (
            not _OID.fullmatch(match.group("old_oid"))
            or len(match.group("old_oid")) not in {40, 64}
            or not _OID.fullmatch(match.group("new_oid"))
            or len(match.group("new_oid")) not in {40, 64}
        ):
            raise ChangeInventoryError("raw Git diff contains an invalid object id")
        records.append(
            GitChange(
                status=status,
                old_mode=old_mode,
                new_mode=new_mode,
                old_oid=old_oid,
                new_oid=new_oid,
                score=score,
                old_path=old_path,
                new_path=new_path,
            )
        )
    return tuple(records)


def render_path(path: bytes) -> str:
    """Return a distinct ASCII JSON string for any Git path byte sequence."""
    text = path.decode("utf-8", errors="surrogateescape")
    return json.dumps(text, ensure_ascii=True)


def _decoded_path(path: bytes) -> str | None:
    try:
        return path.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None


def classify_path(path: bytes) -> PathClassification:
    """Classify a raw Git path using the Stage 2 priority rules."""
    decoded = _decoded_path(path)
    if decoded is None or not decoded or decoded.startswith("/"):
        return PathClassification(
            "unknown", "unknown", "path is not a valid relative UTF-8 path"
        )
    parts = decoded.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return PathClassification(
            "unknown", "unknown", "path is not a normalized repository path"
        )
    lowered_parts = [part.casefold() for part in parts]
    basename = lowered_parts[-1]
    suffix = Path(basename).suffix
    if any(part in _CONFIG_DIRS for part in lowered_parts):
        return PathClassification(
            "configuration_review",
            "human_review",
            "configuration, dependency, CI, or MCP paths require human review",
        )
    if (
        basename in _CONFIG_BASENAMES
        or basename.startswith("dockerfile")
        or basename.startswith("compose")
        and suffix in {".yaml", ".yml"}
        or basename.startswith("pipfile")
        or basename.startswith("requirements")
        and basename.endswith(".txt")
        or basename.startswith("constraints")
        and basename.endswith(".txt")
        or suffix in _CONFIG_SUFFIXES
    ):
        return PathClassification(
            "configuration_review",
            "human_review",
            "configuration or dependency file requires human review",
        )
    if suffix in {".py", ".pyi"} and is_test_path(decoded):
        return PathClassification(
            "python_tests", "unverified", "changed test code is not behavior evidence"
        )
    if suffix in {".py", ".pyi"}:
        return PathClassification(
            "python_behavior", "behavior", "Python implementation or interface change"
        )
    if (
        suffix in _DOC_SUFFIXES
        and len(parts) > 1
        and lowered_parts[0] in {"docs", "documentation"}
    ) or (len(parts) == 1 and basename in _ROOT_DOC_NAMES):
        return PathClassification(
            "documentation_candidate",
            "unverified",
            "documentation may be a runtime input and is not automatically skipped",
        )
    if (
        suffix in _RASTER_SUFFIXES
        and len(parts) > 1
        and lowered_parts[0]
        in {
            "docs",
            "documentation",
        }
    ):
        return PathClassification(
            "asset_candidate",
            "unverified",
            "asset may be a runtime input and is not automatically skipped",
        )
    if suffix in _OTHER_SOURCE_SUFFIXES:
        return PathClassification(
            "other_language_unsupported",
            "unsupported",
            "source language is inventoried but not executed or evaluated",
        )
    return PathClassification(
        "unknown", "unknown", "path does not match a supported category"
    )


def _endpoint(
    path: bytes, side: str, old_mode: str, new_mode: str
) -> EndpointDisposition:
    changed_modes = (
        old_mode != "000000" and new_mode != "000000" and old_mode != new_mode
    )
    modes = {mode for mode in (old_mode, new_mode) if mode != "000000"}
    if changed_modes:
        return EndpointDisposition(
            path,
            side,
            "special_object",
            "human_review",
            f"Git object mode changed from {old_mode} to {new_mode}",
        )
    if any(mode not in _REGULAR_MODES for mode in modes):
        mode = next(mode for mode in modes if mode not in _REGULAR_MODES)
        label = (
            "symlink"
            if mode == "120000"
            else "gitlink/submodule"
            if mode == "160000"
            else "non-regular object"
        )
        return EndpointDisposition(
            path,
            side,
            "special_object",
            "human_review",
            f"{label} requires human review",
        )
    classified = classify_path(path)
    return EndpointDisposition(
        path, side, classified.category, classified.disposition, classified.reason
    )


_DISPOSITION_RANK = {
    "behavior": 0,
    "unverified": 1,
    "unsupported": 2,
    "unknown": 3,
    "human_review": 4,
}


def classify_change(change: GitChange) -> InventoryEntry:
    """Classify the changed endpoints and retain the most restrictive result."""
    if change.status == "D":
        raw_endpoints = [(change.old_path, "old")]
    elif change.status == "R":
        raw_endpoints = [(change.old_path, "old"), (change.new_path, "new")]
    else:
        raw_endpoints = [(change.new_path or change.old_path, "new")]
    endpoints = tuple(
        _endpoint(path, side, change.old_mode, change.new_mode)
        for path, side in raw_endpoints
        if path is not None
    )
    if not endpoints:
        raise ChangeInventoryError("Git change has no changed endpoint")
    most_restrictive = max(
        endpoints, key=lambda item: _DISPOSITION_RANK.get(item.disposition, 99)
    )
    reason = most_restrictive.reason
    if len(endpoints) > 1:
        reason = f"rename endpoints; most restrictive: {reason}"
    return InventoryEntry(change, endpoints, most_restrictive.disposition, reason)


def read_change_inventory(repo: Path, revision: ResolvedChangeRange) -> ChangeInventory:
    """Read the complete raw inventory for the immutable resolved range."""
    raw = _run_git_bytes(
        repo,
        *_RAW_OPTIONS,
        revision.merge_base_sha,
        revision.head_sha,
        "--",
    )
    changes = parse_raw_diff(raw)
    entries = tuple(classify_change(change) for change in changes)
    return ChangeInventory(revision=revision, entries=entries)


def read_patch_diff(repo: Path, revision: ResolvedChangeRange) -> bytes:
    """Read pinned zero-context patch bytes for the same immutable range."""
    return _run_git_bytes(
        repo,
        *_PATCH_OPTIONS,
        revision.merge_base_sha,
        revision.head_sha,
        "--",
    )


def build_change_inventory(repo: Path, base_ref: str, head_ref: str) -> ChangeInventory:
    """Resolve a range and inventory all committed changed paths."""
    revision = resolve_change_range(repo, base_ref, head_ref)
    return read_change_inventory(repo, revision)
