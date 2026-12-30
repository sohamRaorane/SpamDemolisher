"""Repeatable, bounded behavior comparison for committed project snapshots."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any, Sequence

from ..extract.snapshot import (
    MAX_LS_TREE_BYTES,
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_TOTAL_BYTES,
    SnapshotError,
    read_snapshot,
)
from .project_runs import ProjectRunError, _validate_snapshot_paths
from .sandbox import (
    SandboxError,
    SandboxLimits,
    _resolve_image_id,
    project_limits,
    run_sandbox,
)
from .source_layout import (
    SourceLayoutError,
    import_failure_reason,
    is_expected_module_origin,
    normalize_source_roots,
    resolve_source_roots,
)
from .executable_lines import executable_lines

_CASE_FIELDS = {"case_id", "input", "result", "exception_type", "visible_state"}
_MAX_CASES = 128
_MAX_VALUE_DEPTH = 16
_MAX_VALUE_BYTES = 8192
_MAX_OUTPUT_BYTES = 64 * 1024
_MAX_TRACKED_CHANGED_LINES = 100_000
_MAX_NUMBER_CHARS = 1024
_MAX_DECIMAL_DIGITS = 1000
_MAX_DECIMAL_EXPONENT = 10_000
_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class CompareError(ValueError):
    """A comparison request cannot be prepared safely."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


@dataclass(frozen=True)
class CompareRun:
    """One observed execution of the reviewer harness."""

    status: str
    case_count: int
    output_digest: str | None
    executed_lines: tuple[tuple[str, int], ...]
    import_origins: tuple[tuple[str, str], ...]
    reason: str | None = None
    non_executable: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class BehaviorDifference:
    """A stable case observation that differs between revisions."""

    case_id: str
    base: dict[str, Any] | None
    head: dict[str, Any] | None


@dataclass(frozen=True)
class CompareResult:
    """Complete evidence and an intentionally limited behavior verdict."""

    status: str
    base_revision: str
    head_revision: str
    image_digest: str | None
    harness_digest: str
    seed: int
    base_runs: tuple[CompareRun, ...]
    head_runs: tuple[CompareRun, ...]
    differences: tuple[BehaviorDifference, ...]
    unexecuted_changed_head_lines: tuple[tuple[str, int], ...]
    incomplete_reason: str | None = None
    case_observations: tuple[
        tuple[str, dict[str, Any] | None, dict[str, Any] | None], ...
    ] = ()
    limits: SandboxLimits | None = None
    run_observations: tuple[tuple[str, int, dict[str, dict[str, Any]]], ...] = ()
    non_executable_changed_head_lines: tuple[tuple[str, int], ...] = ()
    omitted_changes: tuple[tuple[str, str], ...] = ()


def _git(repo: Path, *args: str) -> bytes:
    environment = os.environ.copy()
    for key in tuple(environment):
        if key.startswith("GIT_CONFIG_") or key in {
            "GIT_CONFIG",
            "GIT_CONFIG_COUNT",
            "GIT_CONFIG_PARAMETERS",
            "GIT_GLOB_PATHSPECS",
            "GIT_NOGLOB_PATHSPECS",
        }:
            environment.pop(key, None)
    for key in (
        "GIT_DIFF_OPTS",
        "GIT_LITERAL_PATHSPECS",
        "GIT_ICASE_PATHSPECS",
        "GIT_PREFIX",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_GRAFT_FILE",
        "GIT_REPLACE_REF_BASE",
    ):
        environment.pop(key, None)
    environment["GIT_NO_REPLACE_OBJECTS"] = "1"
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            env=environment,
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CompareError(f"git command failed: {args[0]}") from exc
    if result.returncode:
        raise CompareError(
            f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}"
        )
    return result.stdout


def _revision(repo: Path, revision: str) -> str:
    if not revision or revision.startswith("-"):
        raise CompareError("revision must identify a committed Git tree")
    return (
        _git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}")
        .decode("ascii", errors="strict")
        .strip()
    )


def _tree_entries(
    repo: Path,
    revision: str,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> dict[str, tuple[bytes, str]]:
    try:
        snapshot = read_snapshot(
            repo,
            revision,
            max_files=max_files,
            max_total_bytes=max_total_bytes,
            max_listing_bytes=max_listing_bytes,
        )
    except SnapshotError as exc:
        raise CompareError(str(exc)) from exc
    if snapshot.unsupported:
        path, _mode, reason = snapshot.unsupported[0]
        raise CompareError(f"{reason} is unsupported in project snapshot: {path}")
    return {
        path: (content, "100755" if path in snapshot.executable else "100644")
        for path, content in snapshot.files.items()
    }


def _tree(
    repo: Path,
    revision: str,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> dict[str, bytes]:
    """Return snapshot contents while preserving the established byte-map API."""
    return {
        path: content
        for path, (content, _mode) in _tree_entries(
            repo,
            revision,
            max_files=max_files,
            max_total_bytes=max_total_bytes,
            max_listing_bytes=max_listing_bytes,
        ).items()
    }


def _parse_decimal(raw: str) -> Decimal:
    if len(raw) > _MAX_NUMBER_CHARS:
        raise ValueError("JSON number exceeds the length limit")
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid JSON decimal number") from exc
    if not value.is_finite():
        raise ValueError("non-finite number")
    if len(value.as_tuple().digits) > _MAX_DECIMAL_DIGITS:
        raise ValueError("JSON number exceeds the digit limit")
    if value and abs(value.adjusted()) > _MAX_DECIMAL_EXPONENT:
        raise ValueError("JSON number exceeds the exponent limit")
    return value


def _parse_integer(raw: str) -> int:
    if len(raw) > _MAX_NUMBER_CHARS:
        raise ValueError("JSON number exceeds the length limit")
    return int(raw)


def _reject_constant(_: str) -> Any:
    raise ValueError("non-finite number")


def _dumps_json(value: Any, *, sort_keys: bool = True) -> str:
    if value is None or type(value) in (bool, int, str):
        return json.dumps(value, ensure_ascii=False)
    if type(value) is Decimal:
        if not value.is_finite():
            raise ValueError("non-finite number")
        parts = value.as_tuple()
        if not value:
            return "-0.0" if parts.sign else "0.0"
        digits = list(parts.digits)
        exponent = int(parts.exponent)
        while len(digits) > 1 and digits[-1] == 0:
            digits.pop()
            exponent += 1
        coefficient = "".join(str(digit) for digit in digits)
        sign = "-" if parts.sign else ""
        if exponent >= 0:
            return f"{sign}{coefficient}{'0' * exponent}.0"
        point = len(coefficient) + exponent
        if point > 0:
            return f"{sign}{coefficient[:point]}.{coefficient[point:]}"
        return f"{sign}0.{('0' * -point)}{coefficient}"
    if type(value) is float:
        if not (value == value and abs(value) != float("inf")):
            raise ValueError("non-finite number")
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if type(value) is list:
        return (
            "["
            + ",".join(_dumps_json(item, sort_keys=sort_keys) for item in value)
            + "]"
        )
    if type(value) is dict:
        items = (
            sorted(value.items(), key=lambda pair: pair[0])
            if sort_keys
            else value.items()
        )
        return (
            "{"
            + ",".join(
                json.dumps(key, ensure_ascii=False)
                + ":"
                + _dumps_json(item, sort_keys=sort_keys)
                for key, item in items
            )
            + "}"
        )
    raise TypeError(f"unsupported JSON value type: {type(value).__name__}")


def _json_value(value: Any, depth: int = 0) -> bool:
    if depth > _MAX_VALUE_DEPTH:
        return False
    if value is None or type(value) in (str, bool, int):
        return True
    if type(value) is Decimal:
        return (
            value.is_finite()
            and len(value.as_tuple().digits) <= _MAX_DECIMAL_DIGITS
            and (not value or abs(value.adjusted()) <= _MAX_DECIMAL_EXPONENT)
        )
    if type(value) is float:
        return value == value and abs(value) != float("inf")
    if type(value) is list:
        return all(_json_value(item, depth + 1) for item in value)
    if type(value) is dict:
        return all(
            type(key) is str and _json_value(item, depth + 1)
            for key, item in value.items()
        )
    return False


def _canonical_records(records: dict[str, dict[str, Any]]) -> dict[str, str]:
    return {
        case_id: _dumps_json(record, sort_keys=True)
        for case_id, record in records.items()
    }


def _parse_output(
    output: str,
    tracked_lines: Sequence[tuple[str, int]] = (),
    *,
    non_executable: list[tuple[str, int]] | None = None,
) -> tuple[
    dict[str, dict[str, Any]], tuple[tuple[str, int], ...], tuple[tuple[str, str], ...]
]:
    if len(output.encode("utf-8")) > _MAX_OUTPUT_BYTES:
        raise CompareError("harness output exceeds the byte limit")
    try:
        payload = json.loads(
            output,
            object_pairs_hook=_unique_object,
            parse_float=_parse_decimal,
            parse_int=_parse_integer,
            parse_constant=_reject_constant,
        )
    except (json.JSONDecodeError, ValueError, RecursionError, UnicodeError) as exc:
        raise CompareError("harness output is not valid JSON") from exc
    fields = {"schema_version", "cases", "executed_changed_bits", "import_origins"}
    if non_executable is not None:
        fields.add("non_executable_bits")
    if (
        type(payload) is not dict
        or set(payload) != fields
        or type(payload["schema_version"]) is not int
        or payload["schema_version"] != 1
    ):
        raise CompareError("harness output has an invalid envelope")
    cases = payload["cases"]
    if type(cases) is not list or not 1 <= len(cases) <= _MAX_CASES:
        raise CompareError("harness case count is outside the allowed range")
    by_id: dict[str, dict[str, Any]] = {}
    for case in cases:
        if type(case) is not dict or set(case) != _CASE_FIELDS:
            raise CompareError("harness case has an invalid shape")
        case_id = case["case_id"]
        if (
            type(case_id) is not str
            or not case_id
            or len(case_id.encode("utf-8")) > 128
        ):
            raise CompareError("harness case ID is invalid")
        if case_id in by_id:
            raise CompareError("harness emitted duplicate case IDs")
        if (
            case["exception_type"] is not None
            and type(case["exception_type"]) is not str
        ):
            raise CompareError("harness exception_type must be a string or null")
        if not all(
            _json_value(case[key])
            for key in _CASE_FIELDS - {"case_id", "exception_type"}
        ):
            raise CompareError(
                "harness case contains an unsupported or oversized value"
            )
        if len(_dumps_json(case, sort_keys=False).encode("utf-8")) > _MAX_VALUE_BYTES:
            raise CompareError("harness case exceeds the byte limit")
        by_id[case_id] = case
    encoded_lines = payload["executed_changed_bits"]
    expected_bytes = (len(tracked_lines) + 7) // 8
    if (
        type(encoded_lines) is not str
        or len(encoded_lines) != expected_bytes * 2
        or any(char not in "0123456789abcdef" for char in encoded_lines)
    ):
        raise CompareError("execution evidence is invalid")
    bits = bytes.fromhex(encoded_lines)
    if int.from_bytes(bits, "little") >> len(tracked_lines):
        raise CompareError("execution evidence outside changed lines")
    if non_executable is not None:
        encoded = payload["non_executable_bits"]
        if (
            type(encoded) is not str
            or len(encoded) != expected_bytes * 2
            or any(c not in "0123456789abcdef" for c in encoded)
        ):
            raise CompareError("line classification is invalid")
        omitted = bytes.fromhex(encoded)
        if int.from_bytes(omitted, "little") >> len(tracked_lines) or any(
            a & b for a, b in zip(bits, omitted)
        ):
            raise CompareError("line classification conflicts with execution evidence")
        non_executable.extend(
            item
            for index, item in enumerate(tracked_lines)
            if omitted[index // 8] & (1 << (index % 8))
        )
    lines = [
        item
        for index, item in enumerate(tracked_lines)
        if bits[index // 8] & (1 << (index % 8))
    ]
    origins: list[tuple[str, str]] = []
    if type(payload["import_origins"]) is not list:
        raise CompareError("import-origin evidence is invalid")
    for item in payload["import_origins"]:
        if (
            type(item) is not list
            or len(item) != 2
            or not all(type(part) is str for part in item)
        ):
            raise CompareError("import-origin evidence is invalid")
        path = PurePosixPath(item[1])
        if (
            path.is_absolute()
            or any(part in {"", ".", ".."} for part in path.parts)
            or "\\" in item[1]
        ):
            raise CompareError("import-origin path is invalid")
        origins.append((item[0], item[1]))
    return by_id, tuple(sorted(set(lines))), tuple(sorted(origins))


def _runner_source(
    harness_path: str,
    seed: int,
    expected_imports: Sequence[str],
    tracked_lines: Sequence[tuple[str, int]],
    classify: bool = False,
) -> str:
    return """import contextlib, io, json, os, runpy, sys, threading
from decimal import Decimal, InvalidOperation
from pathlib import Path

harness = %r
seed = %r
expected = %r
snapshot = Path.cwd().resolve()
prefix = str(snapshot) + '/'
source_roots = json.loads((snapshot / '__specoracle__/roots.json').read_text(encoding='utf-8'))
search = [str(snapshot / root) for root in source_roots] + [str(snapshot)]
sys.path[:0] = search
os.environ['PYTHONPATH'] = os.pathsep.join(search)
tracked = {item: index for index, item in enumerate(%r)}
classify = %r
if classify:
    classifier = runpy.run_path(str(snapshot / '__specoracle__/executable_lines.py'))['executable_lines']
    by_path = {}
    for (path, line), index in tracked.items():
        by_path.setdefault(path, []).append((line, index))
    omitted = bytearray((len(tracked) + 7) // 8)
    for path, coordinates in by_path.items():
        executable = classifier((snapshot / path).read_bytes(), path)
        for line, index in coordinates:
            if line not in executable:
                omitted[index // 8] |= 1 << (index %% 8)
seen = set()
def trace(frame, event, arg):
    if event == 'line' and frame.f_code.co_filename.startswith(prefix):
        path = frame.f_code.co_filename[len(prefix):]
        index = tracked.get((path, frame.f_lineno))
        if index is not None:
            seen.add(index)
    return trace
class BoundedText:
    def __init__(self):
        self.parts = []
        self.size = 0
    def write(self, value):
        size = len(value.encode('utf-8'))
        if self.size + size > 65536:
            raise RuntimeError('harness output exceeds the byte limit')
        self.parts.append(value)
        self.size += size
        return len(value)
    def getvalue(self):
        return ''.join(self.parts)
captured = BoundedText()
sys.argv = [harness, '--seed', str(seed)]
sys.settrace(trace)
threading.settrace(trace)
with contextlib.redirect_stdout(captured):
    try:
        runpy.run_path(str(snapshot / harness), run_name='__main__')
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise
sys.settrace(None)
origins = []
for name in expected:
    module = sys.modules.get(name)
    origin = getattr(module, '__file__', None) if module is not None else None
    if not origin:
        raise RuntimeError('expected module was not imported: ' + name)
    resolved = str(Path(origin).resolve())
    if not resolved.startswith(prefix):
        raise RuntimeError('wrong import origin for ' + name + ': ' + resolved)
    relative = resolved[len(prefix):]
    module_path = name.replace('.', '/')
    bases = (module_path,) + tuple(root + '/' + module_path for root in source_roots)
    if relative.startswith('__specoracle__/') or not any(relative in (base + '.py', base + '/__init__.py') for base in bases):
        raise RuntimeError('wrong import origin for ' + name + ': ' + relative)
    origins.append([name, relative])
try:
    raw = captured.getvalue()
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON object key')
            result[key] = value
        return result
    def parse_decimal(token):
        if len(token) > 1024:
            raise ValueError('JSON number exceeds the length limit')
        try:
            value = Decimal(token)
        except InvalidOperation as exc:
            raise ValueError('invalid JSON decimal number') from exc
        if not value.is_finite():
            raise ValueError('non-finite number')
        if len(value.as_tuple().digits) > 1000:
            raise ValueError('JSON number exceeds the digit limit')
        if value and abs(value.adjusted()) > 10000:
            raise ValueError('JSON number exceeds the exponent limit')
        return value
    def parse_integer(token):
        if len(token) > 1024:
            raise ValueError('JSON number exceeds the length limit')
        return int(token)
    def reject_constant(_):
        raise ValueError('non-finite number')
    def dumps_json(value):
        if value is None or type(value) in (bool, int, str):
            return json.dumps(value, ensure_ascii=False)
        if type(value) is Decimal:
            if not value.is_finite():
                raise ValueError('non-finite number')
            parts = value.as_tuple()
            if not value:
                return '-0.0' if parts.sign else '0.0'
            digits = list(parts.digits)
            exponent = int(parts.exponent)
            while len(digits) > 1 and digits[-1] == 0:
                digits.pop()
                exponent += 1
            coefficient = ''.join(str(digit) for digit in digits)
            sign = '-' if parts.sign else ''
            if exponent >= 0:
                return sign + coefficient + ('0' * exponent) + '.0'
            point = len(coefficient) + exponent
            if point > 0:
                return sign + coefficient[:point] + '.' + coefficient[point:]
            return sign + '0.' + ('0' * -point) + coefficient
        if type(value) is list:
            return '[' + ','.join(dumps_json(item) for item in value) + ']'
        if type(value) is dict:
            return '{' + ','.join(json.dumps(key, ensure_ascii=False) + ':' + dumps_json(item) for key, item in value.items()) + '}'
        raise TypeError('unsupported JSON value type')
    harness_payload = json.loads(raw, object_pairs_hook=unique_object, parse_float=parse_decimal, parse_int=parse_integer, parse_constant=reject_constant)
except Exception as exc:
    raise RuntimeError('harness did not emit one JSON object') from exc
if not isinstance(harness_payload, dict) or set(harness_payload) != {'schema_version', 'cases'}:
    raise RuntimeError('harness output has invalid top-level fields')
bits = bytearray((len(tracked) + 7) // 8)
for index in seen:
    bits[index // 8] |= 1 << (index %% 8)
harness_payload['executed_changed_bits'] = bits.hex()
if classify:
    harness_payload['non_executable_bits'] = omitted.hex()
harness_payload['import_origins'] = origins
print(dumps_json(harness_payload))
""" % (
        harness_path,
        seed,
        tuple(expected_imports),
        tuple(tracked_lines),
        classify,
    )


def _omitted_changes(repo: Path, base: str, head: str) -> tuple[tuple[str, str], ...]:
    """List changes for which a changed-head Python trace cannot supply evidence."""
    data = _git(
        repo,
        "diff",
        "--numstat",
        "-z",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        base,
        head,
        "--",
    )
    skipped = []
    for record in data.split(b"\0"):
        if not record:
            continue
        added, removed, raw_path = record.split(b"\t", 2)
        path = raw_path.decode("utf-8")
        if added == b"-" or removed == b"-":
            skipped.append((path, "binary diff"))
        elif added == b"0" and removed != b"0":
            skipped.append((path, "deletion only"))
        elif not path.endswith(".py"):
            skipped.append((path, "non-Python file"))
        elif added == b"0":
            skipped.append((path, "no added lines"))
    return tuple(sorted(skipped))


def _changed_lines(repo: Path, base: str, head: str) -> tuple[tuple[str, int], ...]:
    found: set[tuple[str, int]] = set()
    raw_paths = _git(
        repo,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--name-only",
        "-z",
        "--no-renames",
        base,
        head,
        "--",
        ":(glob)**/*.py",
    ).split(b"\0")
    changed_paths: set[str] = set()
    for raw_path in raw_paths:
        if not raw_path:
            continue
        try:
            path = raw_path.decode("utf-8", errors="strict")
        except UnicodeError as exc:
            raise CompareError("Git diff path is not valid UTF-8") from exc
        if "\n" in path or "\r" in path:
            raise CompareError("changed Python path contains a line separator")
        changed_paths.add(path)
    if not changed_paths:
        return ()

    text = _git(
        repo,
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-prefix",
        "--diff-algorithm=myers",
        "--no-indent-heuristic",
        "--no-ext-diff",
        "--no-textconv",
        "--unified=0",
        "--inter-hunk-context=0",
        "--text",
        "--no-color",
        "--no-renames",
        base,
        head,
        "--",
        ":(glob)**/*.py",
    ).decode("utf-8", errors="surrogateescape")
    active_path: str | None = None
    hunk_remaining = 0
    for line in text.split("\n"):
        if hunk_remaining == 0 and line.startswith("+++ "):
            new_path = line[4:].removesuffix("\t")
            active_path = None if new_path == "/dev/null" else new_path
            if active_path is not None and active_path not in changed_paths:
                raise CompareError("Git diff path does not match changed-path evidence")
            continue
        match = _HUNK_RE.match(line)
        if match:
            old_count = int(match.group(1) or "1")
            start = int(match.group(2))
            count = int(match.group(3) or "1")
            if active_path is not None:
                for number in range(start, start + count):
                    found.add((active_path, number))
                    if len(found) > _MAX_TRACKED_CHANGED_LINES:
                        raise CompareError(
                            "changed-line evidence exceeds the bounded 100000-line limit"
                        )
            hunk_remaining = old_count + count
            continue
        if hunk_remaining and line.startswith(("+", "-", " ")):
            hunk_remaining -= 1
    head_files = _tree(repo, head)
    line_counts: dict[str, int] = {}
    for changed_path, changed_line in found:
        content = head_files.get(changed_path)
        if content is None:
            raise CompareError("changed-line evidence does not match the head snapshot")
        if changed_path not in line_counts:
            if b"\r" in content.replace(b"\r\n", b""):
                raise CompareError(
                    "changed-line mapping is ambiguous due to bare CR line endings"
                )
            line_counts[changed_path] = content.count(b"\n") + (
                0 if not content or content.endswith(b"\n") else 1
            )
        lf_lines = line_counts[changed_path]
        if changed_line < 1 or changed_line > lf_lines:
            raise CompareError("changed-line evidence does not match the head snapshot")
    return tuple(sorted(found))


def _classify_changed_lines(
    head_files: dict[str, bytes], changed: Sequence[tuple[str, int]]
) -> tuple[tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]:
    """Split changed head lines into bytecode-bearing and non-executable lines."""
    by_path: dict[str, set[int]] = {}
    for path, _line in changed:
        if path in by_path:
            continue
        source = head_files.get(path)
        if source is None:
            raise CompareError("changed-line evidence does not match the head snapshot")
        try:
            by_path[path] = executable_lines(source, path)
        except (SyntaxError, RecursionError) as exc:
            raise CompareError(
                f"changed Python file cannot be compiled for line classification: {path}"
            ) from exc
    executable = tuple(item for item in changed if item[1] in by_path[item[0]])
    non_executable = tuple(item for item in changed if item[1] not in by_path[item[0]])
    return executable, non_executable


def _execute_side(
    repo: Path,
    revision: str,
    harness_bytes: bytes,
    seed: int,
    image_digest: str,
    expected_imports: Sequence[str],
    tracked_lines: Sequence[tuple[str, int]],
    limits: SandboxLimits,
    docker_executable: str,
    source_roots: Sequence[str] = (),
    classify: bool = False,
) -> tuple[CompareRun, dict[str, dict[str, Any]] | None]:
    try:
        files = _tree_entries(repo, revision)
        if any(path.casefold().startswith("__specoracle__/") for path in files):
            raise CompareError(
                "project snapshot collides with the reserved harness namespace"
            )
        source_roots = resolve_source_roots(expected_imports, files, source_roots)
        _validate_snapshot_paths(tuple(files))
        with tempfile.TemporaryDirectory(prefix="specoracle-compare-") as temporary:
            root = Path(temporary)
            for path, (content, mode) in files.items():
                target = root.joinpath(*path.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                try:
                    if mode == "100755":
                        target.chmod(target.stat().st_mode | 0o111)
                    elif target.stat().st_mode & 0o111:
                        raise CompareError(
                            f"could not preserve non-executable mode for {path}"
                        )
                    actual_executable = bool(target.stat().st_mode & 0o111)
                except OSError as exc:
                    raise CompareError(
                        f"could not preserve executable mode for {path}"
                    ) from exc
                # Windows stat has no POSIX execute bit. The sandbox launcher
                # restores and verifies every Git mode before invoking Python.
                if os.name != "nt" and actual_executable != (mode == "100755"):
                    raise CompareError(f"could not preserve executable mode for {path}")
            harness_path = "__specoracle__/harness.py"
            harness = root.joinpath(*harness_path.split("/"))
            harness.parent.mkdir(parents=True, exist_ok=True)
            harness.write_bytes(harness_bytes)
            wrapper_path = "__specoracle__/runner.py"
            wrapper = harness.parent / "runner.py"
            wrapper.write_text(
                _runner_source(
                    harness_path, seed, expected_imports, tracked_lines, classify
                ),
                encoding="utf-8",
            )
            sources = {path: root.joinpath(*path.split("/")) for path in files}
            sources[harness_path] = harness
            sources[wrapper_path] = wrapper
            if classify:
                classifier = harness.parent / "executable_lines.py"
                classifier.write_bytes(
                    Path(__file__).with_name("executable_lines.py").read_bytes()
                )
                sources["__specoracle__/executable_lines.py"] = classifier
            roots_file = harness.parent / "roots.json"
            roots_file.write_text(json.dumps(source_roots), encoding="utf-8")
            sources["__specoracle__/roots.json"] = roots_file
            effective_limits = project_limits(
                limits, [path.stat().st_size for path in sources.values()]
            )
            result = run_sandbox(
                ["python", "-I", wrapper_path],
                files=sources,
                source_root=root,
                executable_files=tuple(
                    path for path, (_content, mode) in files.items() if mode == "100755"
                ),
                image=image_digest,
                limits=effective_limits,
                docker_executable=docker_executable,
                strict_stdout=True,
            )
        if result.timed_out:
            return CompareRun("INCOMPLETE", 0, None, (), (), "harness timed out"), None
        if result.stdout_truncated or result.stderr_truncated:
            return CompareRun(
                "INCOMPLETE", 0, None, (), (), "sandbox output was truncated"
            ), None
        if result.cleanup_error:
            return CompareRun(
                "INCOMPLETE", 0, None, (), (), "sandbox cleanup failed"
            ), None
        if result.exit_code != 0:
            detail = result.stderr[-512:].replace("\n", " ").strip()
            reason = (
                import_failure_reason(result.stderr)
                or f"harness or sandbox failed (exit {result.exit_code})"
            )
            if detail:
                reason += f": {detail}"
            return CompareRun("INCOMPLETE", 0, None, (), (), reason), None
        excluded: list[tuple[str, int]] = []
        records, lines, origins = _parse_output(
            result.stdout, tracked_lines, non_executable=excluded if classify else None
        )
        expected = set(expected_imports)
        if len(origins) != len(expected) or {name for name, _ in origins} != expected:
            raise CompareError("expected import-origin evidence is missing")
        for name, origin in origins:
            if not is_expected_module_origin(name, origin, files, source_roots):
                raise CompareError(f"wrong import origin for {name}: {origin}")
        return CompareRun(
            "PASS",
            len(records),
            "sha256:" + sha256(result.stdout.encode()).hexdigest(),
            lines,
            origins,
            non_executable=tuple(excluded),
        ), records
    except (
        CompareError,
        ProjectRunError,
        SandboxError,
        SourceLayoutError,
        OSError,
        UnicodeError,
    ) as exc:
        return CompareRun("INCOMPLETE", 0, None, (), (), str(exc)), None


def compare_revisions(
    repo: Path,
    base: str,
    head: str,
    harness: Path,
    image: str,
    seed: int,
    limits: SandboxLimits,
    expected_imports: Sequence[str] = (),
    *,
    source_roots: Sequence[str] = (),
    expected_harness_digest: str | None = None,
    docker_executable: str = "docker",
) -> CompareResult:
    """Run one trusted harness twice on each exact committed Git snapshot."""
    repo_path = Path(repo).resolve(strict=True)
    worktree_root = Path(
        _git(repo_path, "rev-parse", "--show-toplevel")
        .decode("utf-8", errors="strict")
        .strip()
    ).resolve(strict=True)
    base_sha = _revision(repo_path, base)
    head_sha = _revision(repo_path, head)
    if type(seed) is not int:
        raise CompareError("seed must be an integer")
    if (
        not isinstance(expected_imports, (tuple, list))
        or any(
            type(name) is not str
            or not name
            or any(not part.isidentifier() for part in name.split("."))
            for name in expected_imports
        )
        or len(set(expected_imports)) != len(expected_imports)
    ):
        raise CompareError("expected_imports must contain unique module names")
    if not expected_imports:
        raise CompareError("expected_imports must name at least one staged module")
    try:
        normalized_roots = normalize_source_roots(source_roots)
    except SourceLayoutError as exc:
        raise CompareError(str(exc)) from exc
    raw_harness = Path(harness)
    lexical_harness = raw_harness.absolute()
    if raw_harness.is_symlink():
        raise CompareError("reviewer-owned harness must not be a symlink")
    harness_path = raw_harness.resolve(strict=True)
    if lexical_harness.is_relative_to(worktree_root) or harness_path.is_relative_to(
        worktree_root
    ):
        raise CompareError(
            "reviewer-owned harness must be outside the evaluated checkout"
        )
    if not harness_path.is_file():
        raise CompareError("harness must be a regular file")
    with harness_path.open("rb") as stream:
        harness_bytes = stream.read(64 * 1024 + 1)
    if len(harness_bytes) > 64 * 1024:
        raise CompareError("reviewer-owned harness exceeds the 64 KiB limit")
    harness_digest = "sha256:" + sha256(harness_bytes).hexdigest()
    if (
        expected_harness_digest is not None
        and harness_digest != expected_harness_digest
    ):
        raise CompareError("reviewer harness changed after preflight")
    empty_runs: tuple[CompareRun, ...] = ()
    try:
        changed = _changed_lines(worktree_root, base_sha, head_sha)
    except CompareError as exc:
        if "ambiguous" in str(exc):
            return CompareResult(
                "INCOMPLETE",
                base_sha,
                head_sha,
                None,
                harness_digest,
                seed,
                empty_runs,
                empty_runs,
                (),
                (),
                str(exc),
                limits=limits,
            )
        raise
    if len(changed) > _MAX_TRACKED_CHANGED_LINES:
        return CompareResult(
            "INCOMPLETE",
            base_sha,
            head_sha,
            None,
            harness_digest,
            seed,
            empty_runs,
            empty_runs,
            (),
            (),
            "changed-line evidence exceeds the bounded 100000-line limit",
            limits=limits,
        )
    image_digest = _resolve_image_id(image, docker_executable)
    if image_digest is None:
        return CompareResult(
            "INCOMPLETE",
            base_sha,
            head_sha,
            None,
            harness_digest,
            seed,
            empty_runs,
            empty_runs,
            (),
            (),
            "image identity could not be resolved",
            limits=limits,
        )
    base_runs_list: list[CompareRun] = []
    head_runs_list: list[CompareRun] = []
    base_records: list[dict[str, dict[str, Any]]] = []
    head_records: list[dict[str, dict[str, Any]]] = []
    run_observations: list[tuple[str, int, dict[str, dict[str, Any]]]] = []
    for side, revision, runs, collected in (
        ("base", base_sha, base_runs_list, base_records),
        ("head", head_sha, head_runs_list, head_records),
    ):
        for _ in range(2):
            run, records = _execute_side(
                repo_path,
                revision,
                harness_bytes,
                seed,
                image_digest,
                expected_imports,
                changed,
                limits,
                docker_executable,
                normalized_roots,
                side == "head",
            )
            runs.append(run)
            if records is not None:
                collected.append(records)
                run_observations.append((side, len(runs), records))
            if run.status != "PASS":
                return CompareResult(
                    "INCOMPLETE",
                    base_sha,
                    head_sha,
                    image_digest,
                    harness_digest,
                    seed,
                    tuple(base_runs_list),
                    tuple(head_runs_list),
                    (),
                    (),
                    run.reason,
                    limits=limits,
                    run_observations=tuple(run_observations),
                )
    assert len(base_records) == len(head_records) == 2
    if (
        _canonical_records(base_records[0]) != _canonical_records(base_records[1])
        or _canonical_records(head_records[0]) != _canonical_records(head_records[1])
        or base_runs_list[0].executed_lines != base_runs_list[1].executed_lines
        or head_runs_list[0].executed_lines != head_runs_list[1].executed_lines
        or head_runs_list[0].non_executable != head_runs_list[1].non_executable
        or base_runs_list[0].import_origins != base_runs_list[1].import_origins
        or head_runs_list[0].import_origins != head_runs_list[1].import_origins
    ):
        return CompareResult(
            "INCOMPLETE",
            base_sha,
            head_sha,
            image_digest,
            harness_digest,
            seed,
            tuple(base_runs_list),
            tuple(head_runs_list),
            (),
            (),
            "harness results were nondeterministic",
            limits=limits,
            run_observations=tuple(run_observations),
        )
    base_ids = set(base_records[0])
    head_ids = set(head_records[0])
    missing_on_base = sorted(head_ids - base_ids)
    missing_on_head = sorted(base_ids - head_ids)
    if missing_on_base or missing_on_head:
        details = []
        if missing_on_base:
            details.append("missing on base: " + ", ".join(missing_on_base))
        if missing_on_head:
            details.append("missing on head: " + ", ".join(missing_on_head))
        return CompareResult(
            "INCOMPLETE",
            base_sha,
            head_sha,
            image_digest,
            harness_digest,
            seed,
            tuple(base_runs_list),
            tuple(head_runs_list),
            (),
            (),
            "case IDs differ between revisions (" + "; ".join(details) + ")",
            case_observations=tuple(
                (
                    case_id,
                    base_records[0].get(case_id),
                    head_records[0].get(case_id),
                )
                for case_id in sorted(base_ids | head_ids)
            ),
            limits=limits,
            run_observations=tuple(run_observations),
        )
    differences = tuple(
        BehaviorDifference(
            case_id, base_records[0].get(case_id), head_records[0].get(case_id)
        )
        for case_id in sorted(set(base_records[0]) | set(head_records[0]))
        if _dumps_json(base_records[0].get(case_id), sort_keys=True)
        != _dumps_json(head_records[0].get(case_id), sort_keys=True)
    )
    exercised = set(head_runs_list[0].executed_lines) | set(
        head_runs_list[1].executed_lines
    )
    non_executable_changed = head_runs_list[0].non_executable
    excluded = set(non_executable_changed)
    unexecuted = tuple(
        item for item in changed if item not in exercised and item not in excluded
    )
    return CompareResult(
        "DIFFERENT" if differences else "NO DIFFERENCE OBSERVED",
        base_sha,
        head_sha,
        image_digest,
        harness_digest,
        seed,
        tuple(base_runs_list),
        tuple(head_runs_list),
        differences,
        unexecuted,
        case_observations=tuple(
            (
                case_id,
                base_records[0].get(case_id),
                head_records[0].get(case_id),
            )
            for case_id in sorted(set(base_records[0]) | set(head_records[0]))
        ),
        limits=limits,
        non_executable_changed_head_lines=non_executable_changed,
        omitted_changes=_omitted_changes(worktree_root, base_sha, head_sha),
    )
