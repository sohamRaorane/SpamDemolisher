from __future__ import annotations

from pathlib import Path

import pytest

from src.specoracle.verify import mutation_runner
from src.specoracle.verify.sandbox import SandboxResult


def result(
    exit_code: int,
    output: str,
    *,
    timed_out: bool = False,
) -> SandboxResult:
    return SandboxResult(
        exit_code=exit_code,
        timed_out=timed_out,
        stdout=output,
        stderr="",
        duration_seconds=0.1,
        container_name="test-container",
    )


def inputs(tmp_path: Path) -> tuple[Path, Path]:
    impl = tmp_path / "impl.py"
    impl.write_text("def eligible(age):\n    return age >= 18\n", encoding="utf-8")
    tests = tmp_path / "pr_tests.py"
    tests.write_text("def test_example():\n    assert True\n", encoding="utf-8")
    return impl, tests


def marker(
    *,
    passed: int = 0,
    assertion_failures: int = 0,
    call_errors: int = 0,
    setup_errors: int = 0,
    teardown_errors: int = 0,
    skipped: int = 0,
    collected: int = 1,
) -> str:
    import json

    counts = {
        "passed": passed,
        "assertion_failures": assertion_failures,
        "call_errors": call_errors,
        "setup_errors": setup_errors,
        "teardown_errors": teardown_errors,
        "skipped": skipped,
        "collected": collected,
    }
    return "SPECORACLE_RESULT:" + json.dumps(counts)


def test_fixture_assertion_and_other_test_type_error_are_not_combined_as_kill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    impl, tests = inputs(tmp_path)
    outputs = iter(
        [
            result(0, marker(passed=1)),
            result(
                1,
                marker(
                    assertion_failures=1, call_errors=1, setup_errors=1, collected=2
                ),
            ),
        ]
    )
    monkeypatch.setattr(mutation_runner, "run_sandbox", lambda *a, **kw: next(outputs))

    report = mutation_runner.evaluate_mutants(impl, tests, {2})

    assert report.killed == 0
    assert report.errors == 1
    assert report.score is None


def test_all_skipped_mutant_is_unresolved_not_survived(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    impl, tests = inputs(tmp_path)
    outputs = iter([result(0, marker(passed=1)), result(0, marker(skipped=1))])
    monkeypatch.setattr(mutation_runner, "run_sandbox", lambda *a, **kw: next(outputs))

    report = mutation_runner.evaluate_mutants(impl, tests, {2})

    assert report.survived == 0
    assert report.errors == 1
    assert report.score is None


def test_call_phase_assertion_failure_kills_mutant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    impl, tests = inputs(tmp_path)
    outputs = iter(
        [
            result(0, marker(passed=1)),
            result(1, marker(assertion_failures=1)),
        ]
    )
    monkeypatch.setattr(mutation_runner, "run_sandbox", lambda *a, **kw: next(outputs))

    report = mutation_runner.evaluate_mutants(impl, tests, {2})

    assert report.killed == 1
    assert report.errors == 0
    assert report.score == 1.0
