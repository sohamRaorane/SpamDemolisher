from __future__ import annotations

from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.report import CheckResult, render_markdown
from src.specoracle.verify.mutation_runner import MutationReport, MutantOutcome
from src.specoracle.verify.sandbox import SandboxResult


def test_report_shows_survivor_evidence_and_limitations() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(
            MutantOutcome(
                "L6:>=-to->",
                6,
                "replace >= with >",
                "survived",
                0.2,
            ),
        ),
        unrun=0,
        score=0.0,
    )

    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            limitations=["One labeled case only."],
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "abc123" in report
    assert "surviv" in report.lower()
    assert "L6" in report
    assert "replace >= with >" in report
    assert "One labeled case only." in report


def test_incomplete_report_cannot_claim_success() -> None:
    mutation = MutationReport(
        baseline=None,
        baseline_error="Docker unavailable",
        outcomes=(),
        unrun=1,
        score=None,
    )

    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            limitations=["Docker unavailable."],
            checks_complete=False,
            spec_passed=None,
        )
    )

    assert "incomplete" in report.lower()
    assert "Docker unavailable" in report
    assert "## PASS" not in report


def test_complete_spec_failure_is_reported_as_fail_not_pass() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("L6", 6, "replace >= with >", "killed", 0.1),),
        unrun=0,
        score=1.0,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            checks_complete=True,
            spec_passed=False,
        )
    )

    assert "**Status:** FAIL" in report
    assert "Checks complete: **yes**" in report
    assert "Specification tests: **failed**" in report


def test_cli_writes_incomplete_report_and_returns_failure(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    result = CheckResult(
        head="abc123",
        ticket="Age 18 is eligible.",
        mutation=MutationReport(None, "Docker unavailable", (), 1, None),
        limitations=("Docker unavailable",),
        checks_complete=False,
    )
    monkeypatch.setattr(cli, "_run_check", lambda _args: (result, 1))
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            "main",
            "--head",
            "feature",
            "--report",
            str(report_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "INCOMPLETE" in captured.err
    assert "incomplete" in report_path.read_text(encoding="utf-8").lower()
    assert "## PASS" not in report_path.read_text(encoding="utf-8")


def test_cli_requires_git_refs() -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["check"])

    assert exc_info.value.code == 2
