from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.generate.cost import UsageMetrics
from src.specoracle.report import CheckResult, render_markdown
from src.specoracle.verify.boundary_witness import (
    BoundaryObservation,
    BoundaryWitnessCase,
    BoundaryWitnessResult,
    ObservationStatus,
    ReplayStatus,
)
from src.specoracle.verify.mutation_runner import MutationReport, MutantOutcome
from src.specoracle.harness.coordinator import StageResult, VerificationResult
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


@pytest.mark.parametrize("mismatch_kind", ["specification", "boundary"])
def test_confirmed_mismatch_with_incomplete_mutation_renders_fail_and_returns_nonzero(
    tmp_path: Path, monkeypatch, capsys, mismatch_kind: str
) -> None:
    observation = BoundaryObservation(
        "total", 50, True, ObservationStatus.MISMATCH, False
    )
    witness = BoundaryWitnessResult(
        "qualifies",
        "total",
        50,
        49,
        51,
        (BoundaryWitnessCase(observation, ReplayStatus.CONFIRMED, observation),),
    )
    result = CheckResult(
        head="abc123",
        ticket="Free shipping at 50 or greater.",
        mutation=MutationReport(None, "mutation stopped", (), 1, None),
        limitations=("mutation baseline or mutation run is incomplete",),
        checks_complete=False,
        spec_passed=mismatch_kind != "specification",
        boundary_witness=witness if mismatch_kind == "boundary" else None,
    )
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:synthetic")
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

    report = report_path.read_text(encoding="utf-8")
    stderr = capsys.readouterr().err
    assert exit_code == 1
    assert "**Status:** FAIL" in report
    assert "mutation baseline or mutation run is incomplete" in report
    assert "CHECK FAILED:" in stderr
    assert "INCOMPLETE:" not in stderr


def test_no_mismatch_with_incomplete_mutation_renders_incomplete() -> None:
    mutation = MutationReport(None, "mutation stopped", (), 1, None)
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            limitations=("mutation baseline or mutation run is incomplete",),
            checks_complete=False,
            spec_passed=True,
        )
    )

    assert "**Status:** INCOMPLETE" in report
    assert "mutation baseline or mutation run is incomplete" in report
    assert "**Status:** PASS" not in report


@pytest.mark.parametrize("mismatch_kind", ["property", "boundary"])
def test_execution_outcome_keeps_confirmed_mismatch_failed_when_mutation_incomplete(
    mismatch_kind: str,
) -> None:
    observation = BoundaryObservation(
        "total", 50, True, ObservationStatus.MISMATCH, False
    )
    witness = BoundaryWitnessResult(
        "qualifies",
        "total",
        50,
        49,
        51,
        (BoundaryWitnessCase(observation, ReplayStatus.CONFIRMED, observation),),
    )
    verification = VerificationResult(
        property_check=StageResult(
            False if mismatch_kind == "property" else True, True
        ),
        mutation=StageResult(
            MutationReport(None, "mutation timed out", (), 1, None),
            False,
            ("mutation timed out",),
        ),
        witness=(StageResult(witness, True) if mismatch_kind == "boundary" else None),
    )

    outcomes = cli._execution_outcomes([("shipping.py::qualifies", verification)])

    assert outcomes == {"shipping.py::qualifies": "failed"}


def test_completed_surviving_mutant_renders_warn() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(
            MutantOutcome("L2:>=-to->", 2, "replace >= with >", "survived", 0.1),
        ),
        unrun=0,
        score=0.0,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "**Status:** WARN" in report
    assert "**Status:** PASS" not in report


def test_zero_mutants_render_warn_without_a_score() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(),
        unrun=0,
        score=None,
        incomplete_reason=None,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            limitations=(
                "zero mutants generated for these changed lines; no mutation score",
            ),
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "**Status:** WARN" in report
    assert "**Status:** PASS" not in report
    assert "**Status:** INCOMPLETE" not in report
    assert "Checks complete: **yes**" in report
    assert "Zero mutants were generated for these changed lines" in report
    assert "no mutation score is available" in report
    assert "not a pass" in report
    assert "- Score: not available (zero mutants)" in report


def test_score_without_outcomes_is_incomplete_and_not_a_pass() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(),
        unrun=0,
        score=1.0,
        incomplete_reason=None,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "**Status:** INCOMPLETE" in report
    assert "**Status:** PASS" not in report
    assert "Checks complete: **no**" in report
    assert "mutation score was reported without mutant outcomes" in report
    assert "- Score: not available" in report
    assert "- Score: 100.0%" not in report
    assert "Zero mutants were generated" not in report
    assert "- Score: not available (zero mutants)" not in report


def test_malformed_outcome_status_cannot_pass() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("L2:>=-to->", 2, ">=", ">", 1.0, "killed"),),
        unrun=0,
        score=1.0,
        incomplete_reason=None,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "**Status:** INCOMPLETE" in report
    assert "**Status:** PASS" not in report
    assert "Checks complete: **no**" in report
    assert "unrecognized status" in report
    assert "- Score: not available" in report
    assert "- Score: 100.0%" not in report
    assert "Zero mutants were generated" not in report


def test_scored_outcomes_without_score_cannot_pass() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("L2:>=-to->", 2, ">=", "killed", 0.1),),
        unrun=0,
        score=None,
        incomplete_reason=None,
    )
    report = render_markdown(
        CheckResult(
            head="abc123",
            ticket="Age 18 is eligible.",
            mutation=mutation,
            checks_complete=True,
            spec_passed=True,
        )
    )

    assert "**Status:** INCOMPLETE" in report
    assert "**Status:** PASS" not in report
    assert "Zero mutants were generated" not in report
