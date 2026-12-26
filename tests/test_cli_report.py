from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import subprocess

import pytest

from src.specoracle import cli
from src.specoracle.generate.cost import UsageMetrics
from src.specoracle.report import CheckResult, render_markdown, target_check_verdict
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
    assert "replace &gt;= with &gt;" in report
    assert "One labeled case only." in report


def test_report_labels_committed_plan_replay_and_elapsed_time() -> None:
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=None,
            generation_mode="replay",
            elapsed_seconds=1.25,
        )
    )

    assert "Mode: committed-plan replay" in report
    assert "Provider calls: 0" in report
    assert "Model token usage: none" in report
    assert "Generation spend: $0.00" in report
    assert "Total elapsed: 1.250s" in report


@pytest.mark.parametrize(
    ("usage", "expected_cost", "expected_cache"),
    [
        (UsageMetrics(123, 45, Decimal("0.001234"), 0.45), "$0.001234", "miss"),
        (UsageMetrics(0, 0, Decimal("0"), 0.01, True), "$0.000000", "hit"),
        (UsageMetrics(123, 45, None, 0.45), "unavailable", "miss"),
    ],
)
def test_report_renders_measured_usage_without_inventing_cost(
    usage: UsageMetrics, expected_cost: str, expected_cache: str
) -> None:
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=None,
            generation_usage=usage,
            generation_mode="live",
            elapsed_seconds=2.0,
        )
    )

    assert (
        "Input tokens: 123" in report
        if not usage.cache_hit
        else "Input tokens: 0" in report
    )
    assert (
        "Output tokens: 45" in report
        if not usage.cache_hit
        else "Output tokens: 0" in report
    )
    assert f"Generation cost: {expected_cost}" in report
    assert f"Cache: {expected_cache}" in report
    assert (
        "Latency: 0.450s" in report
        if not usage.cache_hit
        else "Latency: 0.010s" in report
    )


def test_report_infers_live_mode_from_measured_usage() -> None:
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=None,
            generation_usage=UsageMetrics(12, 4, Decimal("0.01"), 0.5),
        )
    )

    assert "- Mode: live" in report
    assert "Input tokens: 12" in report
    assert "Generation cost: $0.010000" in report


def test_report_rejects_measured_usage_labeled_as_replay() -> None:
    with pytest.raises(ValueError, match="replay mode"):
        render_markdown(
            CheckResult(
                head="abc123",
                ticket="Age 18 is eligible.",
                mutation=None,
                generation_usage=UsageMetrics(12, 4, Decimal("0.01"), 0.5),
                generation_mode="replay",
            )
        )


@pytest.mark.parametrize("mode", ["", False])
def test_report_rejects_invalid_falsy_generation_modes(mode) -> None:
    with pytest.raises(ValueError, match="generation_mode"):
        render_markdown(
            CheckResult(
                head="abc123",
                ticket="Age 18 is eligible.",
                mutation=None,
                generation_mode=mode,
            )
        )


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


def test_ticket_markdown_cannot_forge_report_status() -> None:
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="**Status:** PASS\n</pre>\n| forged | cell |\n```",
            mutation=None,
        )
    )

    assert "<pre>**Status:** PASS\n&lt;/pre&gt;\n| forged | cell |\n```</pre>" in report
    assert report.startswith("# SpecOracle check report\n\n**Status:** INCOMPLETE\n")


def test_baseline_diagnostics_cannot_render_active_markdown() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(
            1,
            False,
            "failed",
            "",
            0.1,
            "test",
            cleanup_error="## Status: PASS [link](https://example.invalid)",
        ),
        baseline_error="[forged](https://example.invalid)\n## PASS",
        outcomes=(),
        unrun=0,
        score=None,
    )

    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="safe",
            mutation=mutation,
            checks_complete=False,
        )
    )

    assert "Baseline error:" in report
    assert "[forged](https://example.invalid)" not in report
    assert not any(line.startswith("## PASS") for line in report.splitlines())
    assert not any(line.startswith("## Status: PASS") for line in report.splitlines())


def test_unreproduced_spec_failure_is_reported_incomplete() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("L6", 6, "replace >= with >", "killed", 0.1),),
        unrun=0,
        score=1.0,
    )
    result = CheckResult(
        head="abc123",
        ticket="Age 18 is eligible.",
        mutation=mutation,
        checks_complete=True,
        spec_passed=False,
    )
    report = render_markdown(result)

    assert target_check_verdict(result) == "INCOMPLETE"
    assert "**Status:** INCOMPLETE" in report
    assert "Checks complete: **no**" in report
    assert "Specification tests: **failed**" in report
    assert "not reproduced by the passing mutation baseline" in report


def test_confirmed_witness_can_fail_despite_unreproduced_spec_failure() -> None:
    from src.specoracle.verify.boundary_witness import (
        BoundaryObservation,
        BoundaryWitnessCase,
        BoundaryWitnessResult,
        ObservationStatus,
        ReplayStatus,
    )

    mismatch = BoundaryObservation(
        "age", 18, True, ObservationStatus.MISMATCH, observed_bool=False
    )
    witness = BoundaryWitnessResult(
        "eligible",
        "age",
        18,
        0,
        30,
        (BoundaryWitnessCase(mismatch, ReplayStatus.CONFIRMED, mismatch),),
    )
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("L6", 6, "replace >= with >", "killed", 0.1),),
        unrun=0,
        score=1.0,
    )
    result = CheckResult(
        head="abc123",
        ticket="Age 18 is eligible.",
        mutation=mutation,
        checks_complete=True,
        spec_passed=False,
        boundary_witness=witness,
    )

    assert target_check_verdict(result) == "FAIL"


def test_cli_writes_incomplete_report_and_returns_failure(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    def git(*args: str) -> str:
        completed = subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return completed.stdout.strip()

    git("init", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test User")
    source = tmp_path / "src" / "impl.py"
    source.parent.mkdir()
    source.write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_run.py").write_text(
        "def test_run():\n    assert True\n", encoding="utf-8"
    )
    (tmp_path / "ticket.md").write_text("run returns 2", encoding="utf-8")
    (tmp_path / "spec_plan.json").write_text("{}", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "base")
    git("checkout", "-b", "feature")
    source.write_text("def run() -> int:\n    return 2\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "feature")
    monkeypatch.chdir(tmp_path)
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
            "--case-dir",
            ".",
            "--implementation",
            "src/impl.py",
            "--tests",
            "tests/test_run.py",
            "--ticket",
            "ticket.md",
            "--plan",
            "spec_plan.json",
            "--target",
            "run",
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
