"""Bounded transport for process-reported pytest observations."""

import base64
from dataclasses import dataclass
import json
from pathlib import PurePosixPath
import re
from typing import Any, cast
import zlib

from .differential import Outcome

MAX_DECOMPRESSED = 32 * 1024 * 1024
_ADDRESS_PATTERN = r"(?<= at )0x[0-9a-fA-F]+(?=>)"


@dataclass(frozen=True)
class Evidence:
    python_version: str
    origins: tuple[tuple[str, str], ...]
    tests: tuple[tuple[str, Outcome], ...]
    failure_ids: tuple[tuple[str, str], ...]
    deselected: tuple[str, ...]
    executed: int
    collection_error: str | None
    syntax_path: str | None


def plugin(nonce: str, expected_imports: tuple[str, ...]) -> str:
    """Return a standalone plugin for the staged __specoracle__ directory."""
    return (
        f"_prefix={'SPECORACLE_PYTEST:' + nonce + ':'!r}\n_names={expected_imports!r}\n"
        f"_address_pattern={_ADDRESS_PATTERN!r}\n" + _PLUGIN
    )


_PLUGIN = r"""
import base64, json, pathlib, platform, re, sys, zlib
import pytest
from _pytest.main import Interrupted

_root = pathlib.Path(__file__).resolve().parents[1]
_deselected = []
_collection_skips = []
_phases = []
_errors = []
_interrupted = False

def _relative(filename):
    try:
        return pathlib.Path(filename).resolve().relative_to(_root).as_posix()
    except (ValueError, TypeError, OSError):
        return None

def pytest_deselected(items):
    _deselected.extend(item.nodeid for item in items)

def pytest_keyboard_interrupt(excinfo):
    global _interrupted
    # pytest itself raises Interrupted after a collection error.
    _interrupted = not (isinstance(excinfo.value, Interrupted) and _errors)

@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        error = getattr(report, "call", None)
        info = getattr(error, "excinfo", None)
        exc = info.value if info else None
        path = None
        kind = type(exc).__name__ if exc else "CollectionError"
        seen = set()
        while exc is not None and id(exc) not in seen:
            seen.add(id(exc))
            if isinstance(exc, SyntaxError):
                path = _relative(exc.filename)
                kind = type(exc).__name__
                break
            exc = exc.__cause__ or exc.__context__
        report._spec_detail = [kind, path]

def pytest_collectreport(report):
    if report.skipped:
        _collection_skips.append(report.nodeid or ".")
    if report.failed:
        _errors.append([report.nodeid or ".", *getattr(report, "_spec_detail", ["CollectionError",None])])

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    identity = None
    if report.failed:
        crash = getattr(report.longrepr, "reprcrash", None)
        location = _relative(crash.path) if crash else _relative(item.path)
        if location:
            kind = call.excinfo.typename if call.excinfo else "PytestFailure"
            summary = crash.message if crash else str(report.longrepr)
            summary = str(summary).replace(str(_root), "<root>")
            summary = re.sub(_address_pattern, "<address>", summary)
            summary = re.sub(r"/tmp/pytest-of-[^/\s]+/pytest-\d+", "<tmp>", summary)
            line = crash.lineno if crash else item.location[1] + 1
            identity = [kind, location + ":" + str(line), " ".join(summary.split())]
    report._spec_identity = identity

@pytest.hookimpl(trylast=True)
def pytest_runtest_logreport(report):
    import hashlib
    try:
        from _pytest.subtests import SubtestReport
    except ImportError:
        SubtestReport = ()
    when = report.when
    if isinstance(report, SubtestReport):
        context = re.sub(_address_pattern, "<address>", report._sub_test_description())
        when = "subtest:" + hashlib.sha256(context.encode()).hexdigest()[:32]
    _phases.append([report.nodeid, when, report.outcome, hasattr(report,"wasxfail"), getattr(report, "_spec_identity", None)])

@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    origins = []
    for name in _names:
        mod = sys.modules.get(name)
        if mod is not None:
            origins.append([name, _relative(getattr(mod,"__file__",None))])
    record = dict(version=1, python=platform.python_version(), exit=int(exitstatus),
                  origins=origins, collected=session.testscollected,
                  ids=[item.nodeid for item in session.items], phases=_phases,
                  errors=_errors, deselected=_deselected, interrupted=_interrupted,
                  collection_skips=_collection_skips)
    raw = json.dumps(record, separators=(",",":")).encode()
    sys.__stdout__.write("\n"+_prefix+base64.b64encode(zlib.compress(raw)).decode()+"\n")
    sys.__stdout__.flush()
"""


def _check(ok: bool, code: str = "INVALID_RECORD") -> None:
    if not ok:
        raise ValueError(code)


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(items)
    _check(len(result) == len(items))
    return result


def _text(s: Any) -> bool:
    return (
        isinstance(s, str)
        and bool(s.strip())
        and re.search(r"[\x00\ud800-\udfff]", s) is None
    )


def _path(s: Any) -> bool:
    return (
        _text(s)
        and "\\" not in s
        and ":" not in s
        and all(part not in {"", ".", ".."} for part in s.split("/"))
        and not PurePosixPath(s).is_absolute()
    )


def _rows(rows: Any, width: int) -> list[list[Any]]:
    _check(
        isinstance(rows, list)
        and all(isinstance(r, list) and len(r) == width for r in rows)
    )
    return cast(list[list[Any]], rows)


def _record(stdout: str, nonce: str) -> dict[str, Any]:
    marker = "SPECORACLE_PYTEST:" + nonce + ":"
    matches = [s[len(marker) :] for s in stdout.splitlines() if s.startswith(marker)]
    _check(len(matches) == 1, "MARKER_COUNT")
    try:
        compressed = base64.b64decode(matches[0], validate=True)
        _check(base64.b64encode(compressed).decode() == matches[0])
        stream = zlib.decompressobj()
        raw = stream.decompress(compressed, MAX_DECOMPRESSED + 1)
        _check(
            len(raw) <= MAX_DECOMPRESSED
            and stream.eof
            and not stream.unused_data
            and not stream.unconsumed_tail
        )
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    except (zlib.error, RecursionError) as exc:
        raise ValueError("invalid compressed pytest evidence") from exc
    _check(
        isinstance(record, dict)
        and set(record)
        == {
            "version",
            "python",
            "exit",
            "origins",
            "collected",
            "ids",
            "phases",
            "errors",
            "deselected",
            "collection_skips",
            "interrupted",
        }
    )
    return cast(dict[str, Any], record)


class PhaseSequenceError(ValueError):
    """Expose validated provenance so callers can check independent trace eligibility."""

    def __init__(self, message: str, version: str, origins: dict[str, str]):
        super().__init__(message)
        self.version = version
        self.origins = origins


def decode(stdout: str, nonce: str, exit_code: int) -> Evidence:
    """Validate a complete record before classifying any test failures."""
    r = _record(stdout, nonce)
    _check(type(r["version"]) is int and r["version"] == 1)
    _check(
        _text(r["python"]) and re.fullmatch(r"\d+\.\d+\.\d+", r["python"]) is not None
    )
    _check(
        type(exit_code) is int
        and type(r["exit"]) is int
        and r["exit"] == exit_code
        and exit_code in (0, 1, 2),
        "EXIT_STATUS",
    )
    _check(r["interrupted"] is False)
    ids, deselected = r["ids"], r["deselected"]
    collection_skips = r["collection_skips"]
    _check(
        isinstance(ids, list)
        and isinstance(deselected, list)
        and isinstance(collection_skips, list)
    )
    all_ids = ids + deselected + collection_skips
    _check(all(_text(i) for i in all_ids) and len(set(all_ids)) == len(all_ids))
    _check(
        type(r["collected"]) is int and r["collected"] == len(ids), "COLLECTION_COUNT"
    )
    origins: dict[str, str] = {}
    for name, path in _rows(r["origins"], 2):
        _check(_text(name) and name not in origins and _path(path), "IMPORT_ORIGIN")
        origins[name] = path
    errors = _rows(r["errors"], 3)
    for filename, kind, syntax in errors:
        _check(_text(filename) and _text(kind))
        if syntax is not None:
            _check(
                _path(syntax)
                and kind in ("SyntaxError", "IndentationError", "TabError")
            )
    _check(len({row[0] for row in errors}) == len(errors))
    _check(set(collection_skips).isdisjoint(row[0] for row in errors))
    _check(bool(errors) == (exit_code == 2))
    phases: dict[str, list[list[Any]]] = {name: [] for name in ids}
    for node, when, outcome, xfail, identity in _rows(r["phases"], 5):
        child = isinstance(when, str) and bool(
            re.fullmatch(r"subtest:[0-9a-f]{32}", when)
        )
        _check(
            _text(node)
            and node in phases
            and (child or when in ("setup", "call", "teardown")),
            "PHASE_ID",
        )
        _check(outcome in ("passed", "failed", "skipped") and type(xfail) is bool)
        _check(
            not xfail
            or outcome == "skipped"
            or ((child or when == "call") and outcome == "passed")
        )
        if identity is not None:
            _check(
                outcome == "failed"
                and isinstance(identity, list)
                and len(identity) == 3
                and all(_text(i) for i in identity)
            )
            path, _, number = identity[1].rpartition(":")
            _check(_path(path) and number.isdecimal())
        phases[node].append([when, outcome, xfail, identity])
    tests: list[tuple[str, Outcome]] = []
    failures: list[tuple[str, str]] = []
    executed = 0
    for node, rows in phases.items():
        if errors:
            _check(not rows)
            continue
        _check(bool(rows))
        children = [row for row in rows if row[0].startswith("subtest:")]
        if children:
            _check(
                rows[0][:2] == ["setup", "passed"]
                and rows[1 : 1 + len(children)] == children,
                "SUBTEST_ORDER",
            )
            rows = [rows[0], *rows[1 + len(children) :]]
        called = rows[0][1] == "passed"
        expected = ["setup", "call", "teardown"] if called else ["setup", "teardown"]
        if [row[0] for row in rows] != expected:
            label = re.sub(r"[^a-zA-Z0-9_.:/-]", "_", node.split("[", 1)[0][:120])
            sequence = ",".join(row[0] for row in rows[:10])
            raise PhaseSequenceError(
                f"PHASE_SEQUENCE {label}: {sequence}", r["python"], origins
            )
        executed += int(called)
        failed = [row for row in rows if row[1] == "failed"]
        status: Outcome
        if failed:
            status = "failed" if failed[-1][0] == "call" else "error"
            if len(failed) == 1 and failed[0][3] is not None:
                failures.append(
                    (
                        node,
                        json.dumps(
                            [failed[0][0], *failed[0][3]], separators=(",", ":")
                        ),
                    )
                )
        elif any(row[1] == "skipped" for row in rows):
            status = (
                "xfail"
                if any(row[2] for row in rows if row[1] == "skipped")
                else "skipped"
            )
        else:
            status = "xpass" if rows[1][2] else "passed"
        occurrences: dict[str, int] = {}
        for key, outcome, xfail, identity in children:
            occurrences[key] = occurrences.get(key, 0) + 1
            child_id = f"{node}::{key}:{occurrences[key]}"
            tests.append(
                (
                    child_id,
                    ("xpass" if outcome == "passed" else "xfail") if xfail else outcome,
                )
            )
            if outcome == "failed":
                if identity:
                    failures.append(
                        (
                            child_id,
                            json.dumps(["call", *identity], separators=(",", ":")),
                        )
                    )
                if status != "error":
                    status = "failed"
        if (
            children
            and all(c[1] == "skipped" for c in children)
            and status in ("passed", "skipped")
        ):
            status = "skipped"
            executed -= 1
        tests.append((node, status))
    tests.extend((node, "skipped") for node in collection_skips)
    _check(len(dict(tests)) == len(tests), "DUPLICATE_ID")
    _check(
        (exit_code == 1) == any(s in ("failed", "error") for _, s in tests),
        "EXIT_DISAGREEMENT",
    )
    return Evidence(
        r["python"],
        tuple(origins.items()),
        tuple(tests),
        tuple(failures),
        tuple(deselected),
        executed,
        json.dumps(sorted(errors), separators=(",", ":")) if errors else None,
        errors[0][2] if len(errors) == 1 else None,
    )
