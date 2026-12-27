"""Git reader: resolve refs, diff merge-base..head, read committed blobs.

Nothing is checked out, imported or executed. Working-tree edits are
ignored; every source blob comes from ``git show <commit>:<path>``.
Changed-line information is kept internally, separate from the public
interface records that may be serialized for a test generator.
"""

from __future__ import annotations

import re
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .parser import ExtractError, PublicFunction, parse_public_functions

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class DeletedFunction:
    """A public function present at the merge base but gone at head."""

    path: str
    name: str


@dataclass(frozen=True)
class Extraction:
    """Internal extraction result; ``changed_lines`` is never serialized."""

    ticket: str
    functions: tuple[PublicFunction, ...]
    changed_lines: dict[str, tuple[int, ...]]
    deleted_paths: tuple[str, ...] = ()
    deleted_functions: tuple[DeletedFunction, ...] = ()
    # Heads of merge-base resolution, kept for callers/tests.
    merge_base: str = ""
    head_sha: str = ""
    deleted_callable_ranges: dict[tuple[str, str], tuple[tuple[int, int], ...]] = field(
        default_factory=dict
    )


def is_test_path(path: str) -> bool:
    """Return True for test files, which are always skipped."""
    parts = [
        part for part in path.replace("\\", "/").split("/") if part not in ("", ".")
    ]
    if any(part in ("tests", "test", "__pycache__") for part in parts):
        return True
    basename = parts[-1] if parts else path
    return basename.startswith("test_") or basename.endswith("_test.py")


def _run_git(repo: Path, *args: str) -> str:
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
    ):
        env.pop(key, None)
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            timeout=60,
            env=env,
        )
    except OSError as exc:
        raise ExtractError(f"failed to run git: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ExtractError(f"git {' '.join(args[:1])} failed: {detail}")
    return completed.stdout.decode("utf-8", errors="replace")


def _run_git_optional(repo: Path, *args: str) -> str | None:
    """Like :func:`_run_git`, returning ``None`` instead of raising."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            timeout=60,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace")


def _resolve_commit(repo: Path, ref: str, label: str) -> str:
    if not ref or ref.startswith("-"):
        raise ExtractError(f"invalid {label} ref: {ref!r}")
    result = _run_git_optional(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if result is None or not result.strip():
        raise ExtractError(f"invalid {label} ref: {ref!r}")
    return result.strip()


def _read_blob(repo: Path, commit: str, path: str) -> str | None:
    return _run_git_optional(repo, "show", f"{commit}:{path}")


def _regular_paths_at_commit(repo: Path, commit: str) -> frozenset[str]:
    """List committed regular-file paths without following symlinks/gitlinks."""
    output = _run_git(repo, "ls-tree", "-r", "-z", "--full-tree", commit)
    paths: set[str] = set()
    for record in output.split("\x00"):
        if not record:
            continue
        metadata, separator, path = record.partition("\t")
        if not separator:
            raise ExtractError("git tree entry is malformed")
        mode = metadata.split(" ", 1)[0]
        if mode in {"100644", "100755"}:
            paths.add(path)
    return frozenset(paths)


@dataclass
class _DiffEntry:
    old_path: str | None = None
    new_path: str | None = None
    deleted: bool = False
    lines: list[int] = field(default_factory=list)
    deleted_old_ranges: list[tuple[int, int]] = field(default_factory=list)


def _unquote_git_path(text: str) -> str:
    text = text.strip()
    if not (len(text) >= 2 and text.startswith('"') and text.endswith('"')):
        return text
    inner = text[1:-1]
    decoded = bytearray()
    index = 0
    while index < len(inner):
        char = inner[index]
        if char != "\\":
            decoded.extend(char.encode("utf-8"))
            index += 1
            continue
        index += 1
        if index >= len(inner):
            raise ExtractError("invalid quoted path in diff")
        escape = inner[index]
        if escape in ('"', "\\"):
            decoded.extend(escape.encode("utf-8"))
            index += 1
            continue
        if escape in "abfnrtv":
            decoded.append(
                {
                    "a": 7,
                    "b": 8,
                    "f": 12,
                    "n": 10,
                    "r": 13,
                    "t": 9,
                    "v": 11,
                }[escape]
            )
            index += 1
            continue
        if escape in "01234567":
            octal = escape
            index += 1
            for _ in range(2):
                if index < len(inner) and inner[index] in "01234567":
                    octal += inner[index]
                    index += 1
                else:
                    break
            decoded.append(int(octal, 8))
            continue
        decoded.extend(escape.encode("utf-8"))
        index += 1
    return decoded.decode("utf-8", errors="replace")


def _strip_diff_prefix(text: str) -> str | None:
    text = _unquote_git_path(text)
    if text == "/dev/null":
        return None
    if text.startswith(("a/", "b/")):
        return text[2:]
    return text


def _parse_diff(diff_text: str) -> dict[str, _DiffEntry]:
    """Parse a zero-context unified diff into per-file changed head lines."""
    entries: dict[str, _DiffEntry] = {}
    current: _DiffEntry | None = None
    current_key: str | None = None
    old_line: int | None = None
    new_line: int | None = None

    def remember() -> None:
        if current is not None and current_key is not None:
            entries[current_key] = current

    for line in diff_text.split("\n"):
        if line.endswith("\r"):
            line = line[:-1]
        if line.startswith("diff --git "):
            remember()
            current = _DiffEntry()
            current_key = None
            old_line = None
            new_line = None
            continue
        if current is None:
            continue
        if line.startswith("--- ") and old_line is None:
            current.old_path = _strip_diff_prefix(line[4:])
        elif line.startswith("+++ ") and old_line is None:
            current.new_path = _strip_diff_prefix(line[4:])
            if current.new_path is None:
                current.deleted = True
                current_key = current.old_path
            else:
                current_key = current.new_path
        elif line.startswith("@@"):
            match = _HUNK_RE.match(line)
            if match is None:
                continue
            old_start = int(match.group(1))
            new_start = int(match.group(3))
            old_line = old_start
            new_line = new_start
        elif line.startswith("-") and not (
            old_line is None and line.startswith("--- ")
        ):
            if old_line is not None:
                current.deleted_old_ranges.append((old_line, old_line))
                old_line += 1
        elif line.startswith("+") and not (
            new_line is None and line.startswith("+++ ")
        ):
            if new_line is not None:
                current.lines.append(new_line)
                new_line += 1
    remember()
    return entries


def extract_changes(
    base_ref: str,
    head_ref: str,
    ticket_text: str,
    repo: Path | None = None,
) -> Extraction:
    """Extract changed public interfaces between *base_ref* and *head_ref*.

    Refs are resolved to commits, compared through their merge base, and
    head blobs are read from the committed tree (never the worktree).
    Test files and private functions are skipped. Deleted files/functions
    are reported separately in ``deleted_paths``/``deleted_functions``.
    """
    repo_path = Path(repo) if repo is not None else Path.cwd()
    base_sha = _resolve_commit(repo_path, base_ref, "base")
    head_sha = _resolve_commit(repo_path, head_ref, "head")
    merge_base = _run_git_optional(repo_path, "merge-base", base_sha, head_sha)
    if merge_base is None or not merge_base.strip():
        raise ExtractError(f"no merge base between {base_ref!r} and {head_ref!r}")
    merge_base_sha = merge_base.strip()
    return _extract_changes_between(
        repo_path,
        base_sha=base_sha,
        head_sha=head_sha,
        merge_base_sha=merge_base_sha,
        ticket_text=ticket_text,
    )


def _extract_changes_from_resolved_range(
    repo: Path,
    *,
    base_sha: str,
    head_sha: str,
    merge_base_sha: str,
    ticket_text: str,
) -> Extraction:
    """Extract from the exact immutable range already resolved by the CLI."""
    if any(
        not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", sha)
        for sha in (base_sha, head_sha, merge_base_sha)
    ):
        raise ExtractError("resolved range must contain valid commit ids")
    return _extract_changes_between(
        repo,
        base_sha=base_sha,
        head_sha=head_sha,
        merge_base_sha=merge_base_sha,
        ticket_text=ticket_text,
    )


def _extract_changes_between(
    repo_path: Path,
    *,
    base_sha: str,
    head_sha: str,
    merge_base_sha: str,
    ticket_text: str,
) -> Extraction:
    base_regular_paths = _regular_paths_at_commit(repo_path, merge_base_sha)
    head_regular_paths = _regular_paths_at_commit(repo_path, head_sha)
    diff_text = _run_git(
        repo_path,
        "diff",
        "--unified=0",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--diff-algorithm=myers",
        "--no-indent-heuristic",
        "--inter-hunk-context=0",
        "--find-renames=50%",
        "--find-copies=50%",
        "--find-copies-harder",
        "-l0",
        "--ignore-submodules=none",
        merge_base_sha,
        head_sha,
    )
    entries = _parse_diff(diff_text)

    functions: list[PublicFunction] = []
    changed_lines: dict[str, tuple[int, ...]] = {}
    deleted_paths: list[str] = []
    deleted_functions: list[DeletedFunction] = []
    deleted_callable_ranges: dict[tuple[str, str], list[tuple[int, int]]] = {}

    for path in sorted(entries):
        if not path.endswith(".py") or is_test_path(path):
            continue
        entry = entries[path]
        if entry.deleted or entry.new_path is None:
            if entry.old_path is not None and entry.old_path in base_regular_paths:
                deleted_paths.append(entry.old_path)
                base_source = _read_blob(repo_path, merge_base_sha, entry.old_path)
                if base_source is not None:
                    for gone in parse_public_functions(base_source, entry.old_path):
                        deleted_functions.append(
                            DeletedFunction(path=entry.old_path, name=gone.name)
                        )
            continue

        head_path = entry.new_path
        if head_path not in head_regular_paths:
            base_path = entry.old_path if entry.old_path is not None else head_path
            if base_path in base_regular_paths:
                base_source = _read_blob(repo_path, merge_base_sha, base_path)
                if base_source is not None:
                    for gone in parse_public_functions(base_source, base_path):
                        deleted_functions.append(
                            DeletedFunction(path=head_path, name=gone.name)
                        )
            continue
        lines = tuple(sorted(set(entry.lines)))
        changed_lines[head_path] = lines

        head_source = _read_blob(repo_path, head_sha, head_path)
        if head_source is None:
            raise ExtractError(f"{head_path}: cannot read committed head blob")
        head_functions = parse_public_functions(head_source, head_path)
        head_names = {fn.name for fn in head_functions}
        changed_set = set(lines)
        for fn in head_functions:
            if any(fn.line_start <= number <= fn.line_end for number in changed_set):
                functions.append(fn)

        # Deletion-only hunks inside a surviving file. Attribute removed
        # lines to the base function that owned them; never to a gap-adjacent
        # next function. Renames must read the base blob at its old path.
        base_path = entry.old_path if entry.old_path is not None else head_path
        base_source = (
            _read_blob(repo_path, merge_base_sha, base_path)
            if base_path in base_regular_paths
            else None
        )
        if base_source is not None:
            base_functions = parse_public_functions(base_source, base_path)
            for gone in base_functions:
                if gone.name not in head_names:
                    deleted_functions.append(
                        DeletedFunction(path=head_path, name=gone.name)
                    )
            for start, end in sorted(set(entry.deleted_old_ranges)):
                for base_fn in base_functions:
                    if start <= base_fn.line_end and end >= base_fn.line_start:
                        if base_fn.name in head_names:
                            deleted_callable_ranges.setdefault(
                                (head_path, base_fn.name), []
                            ).append((start, end))
                            match = next(
                                (
                                    fn
                                    for fn in head_functions
                                    if fn.name == base_fn.name
                                ),
                                None,
                            )
                            if match is not None and match not in functions:
                                functions.append(match)
                        else:
                            deleted_functions.append(
                                DeletedFunction(path=head_path, name=base_fn.name)
                            )
                        break

    functions.sort(key=lambda fn: (fn.path, fn.line_start, fn.name))
    return Extraction(
        ticket=ticket_text,
        functions=tuple(functions),
        changed_lines=changed_lines,
        deleted_paths=tuple(sorted(set(deleted_paths))),
        deleted_functions=tuple(
            sorted(set(deleted_functions), key=lambda d: (d.path, d.name))
        ),
        merge_base=merge_base_sha,
        head_sha=head_sha,
        deleted_callable_ranges={
            identifier: tuple(sorted(set(ranges)))
            for identifier, ranges in sorted(deleted_callable_ranges.items())
        },
    )


def to_payload(extraction: Extraction) -> dict[str, object]:
    """Build the only JSON-serializable payload: ticket + interfaces."""
    return {
        "ticket": extraction.ticket,
        "functions": [
            {
                "path": fn.path,
                "name": fn.name,
                "signature": fn.signature,
                "docstring": fn.docstring,
            }
            for fn in extraction.functions
        ],
    }
