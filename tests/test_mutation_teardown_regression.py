from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.specoracle.verify import mutation_runner
from src.specoracle.verify.sandbox import SandboxResult


def _result(exit_code: int, counts: dict[str, int]) -> SandboxResult:
    return SandboxResult(
        exit_code=exit_code,
        timed_out=False,
        stdout="SPECORACLE_RESULT:" + json.dumps(counts),
        stderr="",
        duration_seconds=0.1,
        container_name="test-container",
    )


def test_call_assertion_plus_teardown_error_is_not_a_kill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    implementation = tmp_path / "impl.py"
    implementation.write_text(
        "def eligible(age):\n    return age >= 18\n", encoding="utf-8"
    )
    tests = tmp_path / "pr_tests.py"
    tests.write_text("def test_boundary():\n    assert True\n", encoding="utf-8")
    baseline_counts = {
        "passed": 1,
        "assertion_failures": 0,
        "call_errors": 0,
        "setup_errors": 0,
        "teardown_errors": 0,
        "skipped": 0,
        "collected": 1,
    }
    mutant_counts = {
        **baseline_counts,
        "passed": 0,
        "assertion_failures": 1,
        "teardown_errors": 1,
    }
    outputs = iter([_result(0, baseline_counts), _result(1, mutant_counts)])
    monkeypatch.setattr(
        mutation_runner, "run_sandbox", lambda *args, **kwargs: next(outputs)
    )

    report = mutation_runner.evaluate_mutants(implementation, tests, {2})

    assert report.killed == 0
    assert report.errors == 1
    assert report.score is None
    assert "teardown=1" in report.outcomes[0].detail
