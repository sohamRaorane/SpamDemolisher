"""Unit tests for mutation-runner gates and outcome classification."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.specoracle.verify.mutation_runner import (
    MutationReport,
    MutantOutcome,
    _valid_scored_evidence,
    evaluate_mutants,
)
from src.specoracle.verify.sandbox import SandboxError, SandboxResult


def _marker(**overrides: int) -> str:
    counts = {
        "passed": 2,
        "assertion_failures": 0,
        "call_errors": 0,
        "setup_errors": 0,
        "teardown_errors": 0,
        "skipped": 0,
        "collected": 2,
    }
    counts.update(overrides)
    return "SPECORACLE_RESULT:" + json.dumps(counts)


def _result(
    *,
    exit_code: int | None = 0,
    timed_out: bool = False,
    stdout: str = _marker(),
    stderr: str = "",
    cleanup_error: str | None = None,
) -> SandboxResult:
    return SandboxResult(
        exit_code, timed_out, stdout, stderr, 0.01, "test-container", cleanup_error
    )


def _inputs(tmp_path: Path, source: str = "return age >= 18\n") -> tuple[Path, Path]:
    implementation = tmp_path / "impl.py"
    implementation.write_text(f"def eligible(age):\n    {source}", encoding="utf-8")
    tests = tmp_path / "pr_tests.py"
    tests.write_text("def test_placeholder():\n    assert True\n", encoding="utf-8")
    return implementation, tests


def test_failed_baseline_prevents_mutant_runs_and_scoring(
    tmp_path, monkeypatch
) -> None:
    implementation, tests = _inputs(tmp_path)
    calls = []

    def run(*args, **kwargs):
        calls.append((args, kwargs))
        return _result(exit_code=1, stdout=_marker(passed=0, call_errors=1))

    monkeypatch.setattr("src.specoracle.verify.mutation_runner.run_sandbox", run)
    report = evaluate_mutants(implementation, tests, {2})

    assert len(calls) == 1
    assert report.baseline.exit_code == 1
    assert report.baseline_error
    assert report.outcomes == ()
    assert report.score is None


def test_assertion_failure_kills_mutant_after_passing_baseline(
    tmp_path, monkeypatch
) -> None:
    implementation, tests = _inputs(tmp_path)
    results = iter(
        [
            _result(),
            _result(exit_code=1, stdout=_marker(passed=1, assertion_failures=1)),
        ]
    )
    monkeypatch.setattr(
        "src.specoracle.verify.mutation_runner.run_sandbox",
        lambda *args, **kwargs: next(results),
    )

    report = evaluate_mutants(implementation, tests, {2})

    assert report.killed == 1
    assert report.score == 1.0


def test_zero_exit_mutant_survives(tmp_path, monkeypatch) -> None:
    implementation, tests = _inputs(tmp_path)
    results = iter([_result(), _result()])
    monkeypatch.setattr(
        "src.specoracle.verify.mutation_runner.run_sandbox",
        lambda *args, **kwargs: next(results),
    )

    report = evaluate_mutants(implementation, tests, {2})

    assert report.survived == 1
    assert report.score == 0.0


@pytest.mark.parametrize(
    ("result", "status"),
    [
        (_result(timed_out=True), "timeout"),
        (_result(cleanup_error="cleanup failed"), "error"),
    ],
)
def test_timeout_and_cleanup_error_are_separate(
    tmp_path, monkeypatch, result, status
) -> None:
    implementation, tests = _inputs(tmp_path)
    results = iter([_result(), result])
    monkeypatch.setattr(
        "src.specoracle.verify.mutation_runner.run_sandbox",
        lambda *args, **kwargs: next(results),
    )

    report = evaluate_mutants(implementation, tests, {2})

    assert [outcome.status for outcome in report.outcomes] == [status]


def test_sandbox_error_is_reported_separately(tmp_path, monkeypatch) -> None:
    implementation, tests = _inputs(tmp_path)
    calls = 0

    def run(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _result()
        raise SandboxError("docker failed")

    monkeypatch.setattr("src.specoracle.verify.mutation_runner.run_sandbox", run)
    report = evaluate_mutants(implementation, tests, {2})

    assert report.errors == 1
    assert report.outcomes[0].detail == "docker failed"


def test_no_mutants_has_no_score(tmp_path, monkeypatch) -> None:
    implementation, tests = _inputs(tmp_path)
    monkeypatch.setattr(
        "src.specoracle.verify.mutation_runner.run_sandbox",
        lambda *args, **kwargs: _result(),
    )

    report = evaluate_mutants(implementation, tests, {1})

    assert report.outcomes == ()
    assert report.score is None


@pytest.mark.parametrize(
    "report",
    [
        MutationReport(
            None, None, (MutantOutcome("a", 1, "x", "killed", 0.1),), 0, 0.0
        ),
        MutationReport(
            None, None, (MutantOutcome("a", 1, "x", "survived", 0.1),), 0, 1.0
        ),
        MutationReport(
            None, None, (MutantOutcome("a", 1, "x", "killed", 0.1),), 0, float("nan")
        ),
        MutationReport(
            None,
            None,
            (
                MutantOutcome("a", 1, "x", "killed", 0.1),
                MutantOutcome("a", 2, "y", "survived", 0.1),
            ),
            0,
            0.5,
        ),
        MutationReport(None, None, (MutantOutcome("", 1, "x", "killed", 0.1),), 0, 1.0),
    ],
)
def test_rejects_inconsistent_or_ambiguous_scored_evidence(report) -> None:
    assert not _valid_scored_evidence(report)


def test_accepts_score_matching_unique_resolved_mutants() -> None:
    report = MutationReport(
        None,
        None,
        (
            MutantOutcome("a", 1, "x", "killed", 0.1),
            MutantOutcome("b", 2, "y", "survived", 0.1),
        ),
        0,
        0.5,
    )
    assert _valid_scored_evidence(report)
