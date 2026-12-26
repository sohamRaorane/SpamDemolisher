"""Conservative changed-hunk and pull-request status accounting."""

from __future__ import annotations

import re
import ast
from dataclasses import dataclass
from pathlib import Path

from .extract.changes import (
    ChangeInventory,
    GitChange,
    ResolvedChangeRange,
    read_patch_diff,
)
from .extract.parser import PublicFunction

_HUNK_RE = re.compile(
    rb"^@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@(?:[ \t].*)?$"
)


class PatchEvidenceError(ValueError):
    """Raised when patch output cannot be mapped exactly to the inventory."""


@dataclass(frozen=True)
class PatchHunk:
    """Old and new ranges from a unified diff hunk header."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int


@dataclass(frozen=True)
class PatchFile:
    """One patch file block with byte-preserving endpoint paths."""

    old_header_path: bytes
    new_header_path: bytes
    old_path: bytes | None
    new_path: bytes | None
    hunks: tuple[PatchHunk, ...]
    binary: bool
    raw_header: bytes
    metadata_only: bool = False


@dataclass(frozen=True)
class PatchCoverage:
    """Parsed patch blocks reconciled against inventory records."""

    blocks: tuple[PatchFile, ...]
    complete: bool
    reason: str | None = None
    entry_block_indices: tuple[tuple[int, ...], ...] = ()


@dataclass(frozen=True)
class PullRequestDecision:
    """Single source of truth for the PR-wide status and exit code."""

    status: str
    exit_code: int
    reason: str


def _read_quoted_path(data: bytes, start: int) -> tuple[bytes, int]:
    while start < len(data) and data[start] == 0x20:
        start += 1
    if start >= len(data):
        raise PatchEvidenceError("patch path is missing")
    if data[start] != ord('"'):
        end = data.find(b" ", start)
        if end < 0:
            end = len(data)
        return data[start:end], end
    index = start + 1
    decoded = bytearray()
    while index < len(data):
        value = data[index]
        index += 1
        if value == ord('"'):
            return bytes(decoded), index
        if value != ord("\\"):
            decoded.append(value)
            continue
        if index >= len(data):
            raise PatchEvidenceError("unterminated quoted patch path")
        escaped = data[index]
        index += 1
        simple = {
            ord('"'): ord('"'),
            ord("\\"): ord("\\"),
            ord("a"): 7,
            ord("b"): 8,
            ord("f"): 12,
            ord("n"): 10,
            ord("r"): 13,
            ord("t"): 9,
            ord("v"): 11,
        }
        if escaped in simple:
            decoded.append(simple[escaped])
        elif ord("0") <= escaped <= ord("7"):
            digits = bytes([escaped])
            while (
                index < len(data)
                and len(digits) < 3
                and ord("0") <= data[index] <= ord("7")
            ):
                digits += bytes([data[index]])
                index += 1
            decoded.append(int(digits, 8))
        else:
            raise PatchEvidenceError("unknown escape in quoted patch path")
    raise PatchEvidenceError("unterminated quoted patch path")


def _patch_header_paths(line: bytes) -> tuple[bytes, bytes]:
    prefix = b"diff --git "
    if not line.startswith(prefix):
        raise PatchEvidenceError("malformed Git patch file header")
    if not line.startswith(prefix + b'"'):
        content = line[len(prefix) :]
        separator = content.rfind(b" b/")
        if separator > 0 and content.startswith(b"a/"):
            return content[:separator], content[separator + 1 :]
    old_path, index = _read_quoted_path(line, len(prefix))
    while index < len(line) and line[index] == 0x20:
        index += 1
    new_path, end = _read_quoted_path(line, index)
    if line[end:].strip():
        raise PatchEvidenceError("unexpected text after Git patch file header")
    return old_path, new_path


def _file_header_path(line: bytes, prefix: bytes) -> bytes | None:
    if not line.startswith(prefix):
        raise PatchEvidenceError("malformed unified patch path line")
    remainder = line[len(prefix) :]
    if not remainder.startswith(b'"'):
        path = remainder.rstrip(b"\r\n").split(b"\t", 1)[0]
        if path.startswith((b"a/", b"b/")):
            path = path[2:]
        return None if path == b"/dev/null" else path
    path, end = _read_quoted_path(line, len(prefix))
    if line[end:].strip():
        raise PatchEvidenceError("unexpected text after unified patch path")
    if path.startswith((b"a/", b"b/")):
        path = path[2:]
    return None if path == b"/dev/null" else path


def parse_patch_output(raw: bytes) -> tuple[PatchFile, ...]:
    """Parse file identity and hunk ranges from pinned Git patch output."""
    if not isinstance(raw, bytes):
        raise TypeError("patch output must be bytes")
    files: list[PatchFile] = []
    header_old: bytes | None = None
    header_new: bytes | None = None
    old_path: bytes | None = None
    new_path: bytes | None = None
    hunks: list[PatchHunk] = []
    binary = False
    raw_header = b""
    old_seen = False
    new_seen = False
    metadata_seen = False
    active_hunk: PatchHunk | None = None
    consumed_old = 0
    consumed_new = 0

    def finish_hunk() -> None:
        nonlocal active_hunk, consumed_old, consumed_new
        if active_hunk is None:
            return
        if (consumed_old, consumed_new) != (
            active_hunk.old_count,
            active_hunk.new_count,
        ):
            raise PatchEvidenceError("hunk body does not match its declared ranges")
        active_hunk = None
        consumed_old = 0
        consumed_new = 0

    def finish() -> None:
        nonlocal header_old, header_new, old_path, new_path, hunks, binary, raw_header
        nonlocal old_seen, new_seen, metadata_seen
        finish_hunk()
        if header_old is None or header_new is None:
            return
        metadata_only = metadata_seen and not old_seen and not new_seen and not hunks
        if not binary and not metadata_only and (not old_seen or not new_seen):
            raise PatchEvidenceError("unified patch file headers are incomplete")
        files.append(
            PatchFile(
                old_header_path=header_old,
                new_header_path=header_new,
                old_path=old_path,
                new_path=new_path,
                hunks=tuple(hunks),
                binary=binary,
                raw_header=raw_header,
                metadata_only=metadata_only,
            )
        )
        header_old = None
        header_new = None
        old_path = None
        new_path = None
        hunks = []
        binary = False
        raw_header = b""
        old_seen = False
        new_seen = False
        metadata_seen = False

    for line in raw.splitlines():
        if active_hunk is not None:
            if line.startswith(b" "):
                consumed_old += 1
                consumed_new += 1
                continue
            if line.startswith(b"-"):
                consumed_old += 1
                continue
            if line.startswith(b"+"):
                consumed_new += 1
                continue
            if line.startswith(b"\\"):
                continue
            finish_hunk()
        if line.startswith(b"diff --git "):
            finish()
            header_old, header_new = _patch_header_paths(line)
            raw_header = line
        elif header_old is None:
            if line:
                raise PatchEvidenceError("unexpected content outside Git patch")
        elif line.startswith(b"--- "):
            if old_seen or active_hunk is not None:
                raise PatchEvidenceError("duplicate or misplaced old patch path")
            old_path = _file_header_path(line, b"--- ")
            old_seen = True
        elif line.startswith(b"+++ "):
            if new_seen or not old_seen or active_hunk is not None:
                raise PatchEvidenceError("duplicate or misplaced new patch path")
            new_path = _file_header_path(line, b"+++ ")
            new_seen = True
        elif line.startswith(b"@@"):
            finish_hunk()
            if not old_seen or not new_seen:
                raise PatchEvidenceError("hunk precedes unified file headers")
            match = _HUNK_RE.match(line)
            if match is None:
                raise PatchEvidenceError("malformed unified hunk header")
            active_hunk = PatchHunk(
                old_start=int(match.group(1)),
                old_count=int(match.group(2)) if match.group(2) else 1,
                new_start=int(match.group(3)),
                new_count=int(match.group(4)) if match.group(4) else 1,
            )
            hunks.append(active_hunk)
        elif line.startswith(
            (
                b"index ",
                b"new file mode ",
                b"deleted file mode ",
                b"old mode ",
                b"new mode ",
                b"similarity index ",
                b"dissimilarity index ",
                b"rename from ",
                b"rename to ",
                b"copy from ",
                b"copy to ",
            )
        ):
            metadata_seen = True
        elif line.startswith((b"Binary files ", b"GIT binary patch")):
            binary = True
        elif binary:
            continue
        elif line:
            raise PatchEvidenceError("unexpected content in Git patch")
    finish()
    return tuple(files)


def _expected_header_paths(change: GitChange) -> tuple[bytes, bytes]:
    fallback = change.old_path or change.new_path
    old_path = change.old_path or fallback
    new_path = change.new_path or fallback
    if old_path is None or new_path is None:
        raise PatchEvidenceError("inventory record has no path endpoints")
    return old_path, new_path


def reconcile_patch(
    repo: Path, revision: ResolvedChangeRange, inventory: ChangeInventory
) -> PatchCoverage:
    """Require patch file identity/order to agree with the raw inventory."""
    try:
        blocks = parse_patch_output(read_patch_diff(repo, revision))
    except PatchEvidenceError as exc:
        return PatchCoverage((), False, f"patch evidence is malformed: {exc}")
    entry_block_indices: list[tuple[int, ...]] = []
    block_index = 0
    for entry in inventory.entries:
        expected_old, expected_new = _expected_header_paths(entry.change)
        expected_header = b"diff --git a/" + expected_old + b" b/" + expected_new
        expected_paths = (b"a/" + expected_old, b"b/" + expected_new)
        if block_index >= len(blocks):
            return PatchCoverage(
                blocks,
                False,
                "patch file count does not match the raw Git inventory",
            )
        block = blocks[block_index]
        header_matches = (block.old_header_path, block.new_header_path) == (
            expected_paths
        ) or block.raw_header == expected_header
        if not header_matches:
            return PatchCoverage(
                blocks,
                False,
                "patch path records do not match the raw Git inventory",
            )
        block_indices = [block_index]
        if entry.change.status == "T":
            while block_index + 1 < len(blocks):
                following = blocks[block_index + 1]
                if (following.old_header_path, following.new_header_path) != (
                    expected_paths
                ) and following.raw_header != expected_header:
                    break
                block_index += 1
                block_indices.append(block_index)
        for index in block_indices:
            block = blocks[index]
            if block.metadata_only:
                if entry.change.status not in {"R", "C", "T"} and (
                    entry.change.old_mode == entry.change.new_mode
                ):
                    return PatchCoverage(
                        blocks,
                        False,
                        "metadata-only patch has no matching rename, copy, or mode change",
                    )
                continue
            if block.binary:
                if entry.change.status == "T":
                    continue
                return PatchCoverage(
                    blocks, False, "binary patch evidence is uncovered"
                )
            if entry.change.status == "T":
                if (block.old_path, block.new_path) not in {
                    (entry.change.old_path, None),
                    (None, entry.change.new_path),
                    (entry.change.old_path, entry.change.new_path),
                }:
                    return PatchCoverage(
                        blocks,
                        False,
                        "type-change patch endpoints do not match the raw Git inventory",
                    )
                continue
            if (block.old_path, block.new_path) != (
                entry.change.old_path,
                entry.change.new_path,
            ):
                return PatchCoverage(
                    blocks,
                    False,
                    "unified patch endpoints do not match the raw Git inventory",
                )
        entry_block_indices.append(tuple(block_indices))
        block_index += 1
    if block_index != len(blocks):
        return PatchCoverage(
            blocks,
            False,
            "patch file count does not match the raw Git inventory",
        )
    return PatchCoverage(
        blocks=blocks,
        complete=True,
        entry_block_indices=tuple(entry_block_indices),
    )


def _contains_range(start: int, count: int, line_start: int, line_end: int) -> bool:
    if count:
        return start >= line_start and start + count - 1 <= line_end
    return line_start - 1 <= start <= line_end


def hunk_ranges_fit_function(
    hunks: tuple[PatchHunk, ...],
    *,
    base_function: PublicFunction | None,
    head_function: PublicFunction | None,
    base_source: str | None = None,
    head_source: str | None = None,
) -> bool:
    """Return true only if every old/new hunk range stays in one callable."""
    if not hunks or base_function is None or head_function is None:
        return False
    if any(
        "\r" in source for source in (base_source, head_source) if source is not None
    ):
        return False
    if base_source is not None and _has_nested_callable(base_source, base_function):
        return False
    if head_source is not None and _has_nested_callable(head_source, head_function):
        return False
    return all(
        _contains_range(
            hunk.old_start,
            hunk.old_count,
            base_function.line_start,
            base_function.line_end,
        )
        and _contains_range(
            hunk.new_start,
            hunk.new_count,
            head_function.line_start,
            head_function.line_end,
        )
        for hunk in hunks
    )


def _has_nested_callable(source: str, function: PublicFunction) -> bool:
    """Reject span-only ownership when a selected callable contains nested defs."""
    try:
        module = ast.parse(source)
    except SyntaxError:
        return True
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            node.name == function.name and node.lineno == function.line_start
        ):
            return any(
                isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                and child is not node
                for child in ast.walk(node)
            )
    return True


def eligible_head_paths(inventory: ChangeInventory) -> tuple[bytes, ...]:
    """Return changed regular-file Python implementation head endpoints."""
    paths = {
        endpoint.path
        for entry in inventory.entries
        for endpoint in entry.endpoints
        if endpoint.side == "new"
        and endpoint.category == "python_behavior"
        and endpoint.path.endswith(b".py")
        and entry.change.new_mode in {"100644", "100755"}
        and entry.change.status != "D"
    }
    return tuple(sorted(paths))


def assess_pr_decision(
    inventory: ChangeInventory,
    *,
    selected_path: bytes,
    target_verdict: str | None,
    checks_complete: bool,
    target_selection_valid: bool,
    coverage_complete: bool,
) -> PullRequestDecision:
    """Compute the conservative PR status once for report and process exit."""
    eligible = eligible_head_paths(inventory)
    if not eligible:
        return PullRequestDecision(
            "NOT CHECKED", 2, "no changed production Python target is eligible"
        )
    if selected_path not in eligible or not target_selection_valid:
        return PullRequestDecision(
            "INCOMPLETE",
            1,
            "selected target does not resolve to an eligible changed endpoint",
        )
    if not checks_complete or target_verdict in {None, "INCOMPLETE"}:
        return PullRequestDecision(
            "INCOMPLETE", 1, "required target evidence did not complete"
        )
    if target_verdict == "FAIL":
        return PullRequestDecision(
            "FAIL", 1, "completed evidence for the eligible target confirmed a mismatch"
        )
    if target_verdict not in {"PASS", "WARN"}:
        return PullRequestDecision(
            "INCOMPLETE", 1, "target evidence has an unknown result"
        )
    blocking = [
        endpoint
        for entry in inventory.entries
        for endpoint in entry.endpoints
        if endpoint.path != selected_path or endpoint.category != "python_behavior"
    ]
    if target_verdict == "WARN" or not coverage_complete or blocking:
        return PullRequestDecision(
            "WARN",
            2,
            "usable target evidence exists but PR-wide behavior has unverified changes",
        )
    return PullRequestDecision(
        "PASS",
        0,
        "all changed behavior is positively accounted for by passing evidence",
    )
