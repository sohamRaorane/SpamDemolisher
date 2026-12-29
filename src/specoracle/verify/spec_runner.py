"""Classify completed execution of generated specification properties."""

from __future__ import annotations

import json

_SPEC_RESULT_PREFIX = "SPECORACLE_SPEC_RESULT:"

_PYTEST_PLUGIN_SOURCE = """import json
from pathlib import Path
import sys

_reports = {}
_call_failures = {}


def pytest_runtest_makereport(item, call):
    if call.when != "call" or call.excinfo is None:
        return
    if item.nodeid in _call_failures:
        _call_failures[item.nodeid] = "duplicate"
        return
    if call.excinfo.type is AssertionError:
        traceback = call.excinfo.traceback
        last_frame = traceback[-1] if len(traceback) > 0 else None
        frame_name = Path(str(last_frame.path)).name if last_frame is not None else ""
        expected_module = Path(item.nodeid.split("::", 1)[0]).name
        _call_failures[item.nodeid] = (
            "assertion" if frame_name == expected_module else "internal_assertion"
        )
        return
    _call_failures[item.nodeid] = "exception"


def pytest_runtest_logreport(report):
    phases = _reports.setdefault(report.nodeid, {})
    if report.when in phases:
        phases[report.when] = "duplicate"
        return
    if getattr(report, "wasxfail", None) is not None:
        outcome = "xfailed"
    elif report.passed:
        outcome = "passed"
    elif report.failed:
        outcome = "failed"
    else:
        outcome = "skipped"
    phases[report.when] = outcome
    if report.when == "call" and outcome == "failed":
        phases["call_failure"] = _call_failures.get(report.nodeid, "unknown")


def pytest_sessionfinish(session, exitstatus):
    print("\\nSPECORACLE_SPEC_RESULT:" + json.dumps(_reports, sort_keys=True), file=sys.stderr)
"""


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate result field")
        result[key] = value
    return result


def _spec_completed(result: object) -> bool:
    """Return whether pytest completed with a meaningful test outcome."""
    exit_code = getattr(result, "exit_code", None)
    return (
        not getattr(result, "timed_out", False)
        and not getattr(result, "cleanup_error", None)
        and exit_code in {0, 1}
    )


def _classify_spec_result(
    result: object, expected_tests: tuple[str, ...]
) -> tuple[bool, bool | None]:
    """Require complete setup, call, and teardown reports for every property."""
    if (
        not _spec_completed(result)
        or getattr(result, "stdout_truncated", False)
        or getattr(result, "stderr_truncated", False)
    ):
        return False, None
    markers = [
        line[len(_SPEC_RESULT_PREFIX) :]
        for line in getattr(result, "stderr", "").splitlines()
        if line.startswith(_SPEC_RESULT_PREFIX)
    ]
    if len(markers) != 1:
        return False, None
    try:
        reports = json.loads(markers[0], object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError):
        return False, None
    expected_nodeids = {f"test_spec.py::{name}" for name in expected_tests}
    if type(reports) is not dict or set(reports) != expected_nodeids:
        return False, None
    call_outcomes: list[str] = []
    for phases in reports.values():
        if type(phases) is not dict:
            return False, None
        setup_outcome = phases.get("setup")
        call_outcome = phases.get("call")
        teardown_outcome = phases.get("teardown")
        if (
            type(setup_outcome) is not str
            or type(call_outcome) is not str
            or type(teardown_outcome) is not str
        ):
            return False, None
        if setup_outcome != "passed" or teardown_outcome != "passed":
            return False, None
        if call_outcome == "passed":
            if set(phases) != {"setup", "call", "teardown"}:
                return False, None
        elif call_outcome == "failed":
            if set(phases) != {"setup", "call", "teardown", "call_failure"}:
                return False, None
            if phases.get("call_failure") != "assertion":
                return False, None
        else:
            return False, None
        call_outcomes.append(call_outcome)
    passed = all(outcome == "passed" for outcome in call_outcomes)
    expected_exit_code = 0 if passed else 1
    if getattr(result, "exit_code", None) != expected_exit_code:
        return False, None
    return True, passed
