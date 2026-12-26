"""Per-callable mutation counts, using local pytest in place of Docker."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from evals.stage3_mutation import CallableCase, analyse
from evals.stage3_repeat_check import differences, main
from src.specoracle.verify.sandbox import SandboxError, SandboxResult

SOURCE = """def adult(age):
    return age >= 18


def cheap(price):
    return price < 10
"""
STRONG = """from impl import adult

def test_boundary():
    assert adult(18) and not adult(17)
"""
WEAK = """from impl import cheap

def test_far_from_boundary():
    assert cheap(1)
"""
FAILING = """from impl import adult

def test_wrong():
    assert adult(17)
"""


def local_runner(command, *, files, source_root, image, limits):
    """Trusted test fixtures only: this has none of the sandbox's isolation."""
    done = subprocess.run(
        [sys.executable, *command[1:]],
        check=False,
        cwd=source_root,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    return SandboxResult(done.returncode, False, done.stdout, done.stderr, 0.0, "x")


def case(tmp_path: Path, name: str, tests: str, line: int) -> CallableCase:
    implementation = tmp_path / f"{name}_impl.py"
    implementation.write_text(SOURCE, encoding="utf-8")
    test_file = tmp_path / f"{name}_tests.py"
    test_file.write_text(tests, encoding="utf-8")
    return CallableCase(name, implementation, test_file, frozenset({line}))


def test_counts_killed_survived_and_excludes_failed_baseline(tmp_path):
    report = analyse(
        [
            case(tmp_path, "adult", STRONG, 2),
            case(tmp_path, "cheap", WEAK, 6),
            case(tmp_path, "broken", FAILING, 2),
        ],
        sandbox_runner=local_runner,
    )
    rows = {row["callable"]: row for row in report["callables"]}
    assert rows["adult"]["counts"]["killed"] == 1
    assert rows["cheap"]["counts"]["survived"] >= 1
    assert rows["broken"]["reason"] == "baseline_failed"
    assert rows["broken"]["counts"]["not_run"] == 1
    cheap = rows["cheap"]["counts"]
    assert (
        report["summary"]["score"]["denominator"]
        == 1 + cheap["killed"] + cheap["survived"]
    )


def green_baseline(command, **kwargs):
    """A canned passing baseline, so this test starts no pytest subprocess."""
    counts = {
        "passed": 1,
        "assertion_failures": 0,
        "call_errors": 0,
        "setup_errors": 0,
        "teardown_errors": 0,
        "skipped": 0,
        "collected": 1,
    }
    marker = "SPECORACLE_RESULT:" + json.dumps(counts)
    return SandboxResult(0, False, marker, "", 0.0, "x")


def timing_out(command, **kwargs):
    return SandboxResult(None, True, "", "", 1.0, "x")


def crashing(command, **kwargs):
    raise SandboxError("boom")


@pytest.mark.parametrize(
    ("runner", "status"), [(timing_out, "timeout"), (crashing, "error")]
)
def test_timeouts_and_errors_are_not_scored(tmp_path, runner, status):
    report = analyse(
        [case(tmp_path, "adult", STRONG, 2)],
        sandbox_runner=green_baseline,
        mutant_runner=runner,
    )
    row = report["callables"][0]
    assert row["reason"] == "unresolved_mutants", row
    assert report["summary"]["mutants"][status] == 1, row
    assert report["summary"]["score"]["value"] is None


def test_no_mutants_and_unreadable_source(tmp_path):
    missing = CallableCase(
        "gone", tmp_path / "no.py", tmp_path / "no_tests.py", frozenset({1})
    )
    report = analyse(
        [case(tmp_path, "adult", STRONG, 1), missing], sandbox_runner=local_runner
    )
    assert report["summary"]["callables"]["no_mutants"] == 1
    assert report["summary"]["callables"]["failed"] == 1


def test_repeat_check(capsys):
    assert differences({"a": [1]}, {"a": [2]}) == ["$.a[0]: 1 != 2"]
    stable = [sys.executable, "-c", "print('{\"a\": 1}')"]
    volatile = [sys.executable, "-c", "import time; print(time.time_ns())"]
    assert main(["--", *stable]) == 0
    assert main(["--", *volatile]) == 1
