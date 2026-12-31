"""Bounded committed-tree checks before starting a PR sandbox."""

from dataclasses import dataclass
from pathlib import Path
import re

from ..extract.snapshot import read_snapshot
from .dependency_views import pytest_config_changed
from .project_runs import _dependency_drift, _git_read_bounded, _revision


@dataclass(frozen=True)
class Preflight:
    effective_base: str | None
    changed: tuple[str, ...]
    notes: tuple[str, ...]
    status: str | None
    reason: str


def _documentation(path: str) -> bool:
    return path in {"README.md", "README.rst", "CHANGELOG.md", "CONTRIBUTING.md"} or (
        path.startswith("docs/") and path.endswith((".md", ".rst"))
    )


def preflight(
    repo: Path,
    base: str,
    head: str,
    approved_base: str | None = None,
    *,
    approved_head: str | None = None,
) -> Preflight:
    """Check revision identity, trust, support and drift before filtering docs."""
    effective = None
    changed: tuple[str, ...] = ()
    notes: list[str] = []
    try:
        for revision in (base, head):
            if (
                not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision)
                or _revision(repo, revision) != revision
            ):
                raise ValueError("base and head must be full commit SHAs")
        codes: list[int] = []
        common = (
            _git_read_bounded(
                repo,
                "merge-base",
                "--all",
                base,
                head,
                max_bytes=4096,
                returncode_out=codes,
            )
            .decode("ascii")
            .splitlines()
        )
        if codes != [0] or len(common) != 1:
            raise ValueError("a unique merge base is required")
        effective = common[0]
        if effective != base:
            notes.append(
                f"requested base {base} diverged; effective merge base {effective}"
            )
            if approved_base != effective:
                raise ValueError(
                    "reviewer approval required for effective merge base " + effective
                )
        before = read_snapshot(repo, effective, git_reader=_git_read_bounded)
        after = read_snapshot(repo, head, git_reader=_git_read_bounded)
        unsupported = sorted(set(before.unsupported + after.unsupported))
        if unsupported:
            detail = ", ".join(f"{path} ({reason})" for path, _, reason in unsupported)
            return Preflight(
                effective,
                (),
                tuple(notes),
                "NOT CHECKED",
                f"unsupported snapshot entries: {detail}",
            )
        modes = before.executable ^ after.executable
        changed = tuple(
            sorted(
                path
                for path in before.files.keys() | after.files.keys()
                if path in modes or before.files.get(path) != after.files.get(path)
            )
        )
        if pytest_config_changed(before.files, after.files):
            notes.append("test configuration changed")
        drift = _dependency_drift(before.files, after.files)
        if drift and approved_head != head:
            raise ValueError(
                "dependencies changed, approve a new environment: " + ", ".join(drift)
            )
        if drift:
            notes.append(f"Dependency changes approved for {head}: " + ", ".join(drift))
        if not changed:
            return Preflight(
                effective,
                changed,
                tuple(notes),
                "NOT CHECKED",
                "no committed file changes",
            )
        if all(_documentation(path) for path in changed) and not modes:
            return Preflight(
                effective,
                changed,
                tuple(notes),
                "NOT CHECKED",
                "documentation-only changes",
            )
        if any(not path.endswith(".py") for path in changed):
            notes.append(
                "Non-Python changes are covered only through observed test behavior."
            )
        return Preflight(effective, changed, tuple(notes), None, "")
    except (ValueError, OSError) as exc:
        return Preflight(effective, changed, tuple(notes), "INCOMPLETE", str(exc))
