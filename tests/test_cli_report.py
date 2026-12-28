from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.generate.cost import UsageMetrics
from src.specoracle.report import CheckResult, render_markdown
from src.specoracle.report import render_compare_error, render_compare_markdown
from src.specoracle.verify.mutation_runner import MutationReport, MutantOutcome
from src.specoracle.verify.sandbox import SandboxResult
from src.specoracle.verify.compare import CompareResult
from src.specoracle.verify.sandbox import SandboxLimits


def test_compare_report_keeps_bounded_observations_limits_and_literal_errors() -> None:
    report = render_compare_markdown(
        CompareResult(
            status="INCOMPLETE",
            base_revision="base",
            head_revision="head",
            image_digest=None,
            harness_digest="sha256:test",
            seed=1,
            base_runs=(),
            head_runs=(),
            differences=(),
            unexecuted_changed_head_lines=(),
            incomplete_reason="<script>alert('x')</script>",
            case_observations=(
                ("case/1", {"result": "old `value`"}, {"result": "new `value`"}),
            ),
            limits=SandboxLimits(timeout_seconds=12, cpus=1, memory="256m", pids=32),
            run_observations=(("base", 1, {"case/1": {"result": "old `value`"}}),),
        )
    )

    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in report
    assert "## Case observations" in report
    assert "case/1" in report and "old `value`" in report and "new `value`" in report
    assert "Observations retained from completed runs" in report
    assert "Timeout: 12 seconds" in report
    assert "CPUs: 1" in report
    assert "Memory: `256m`" in report
    assert "PIDs: 32" in report

    error = render_compare_error(
        base="base", head="head", reason="<script>raw</script>"
    )
    assert "&lt;script&gt;raw&lt;/script&gt;" in error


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


def test_windows_report_directory_handle_survives_parent_swap(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("Windows directory-handle locking is platform-specific")
    parent = tmp_path / "report-parent"
    parent.mkdir()
    moved = tmp_path / "moved-report-parent"
    handles = cli._lock_windows_directory_chain(parent)
    try:
        parent.rename(moved)
    finally:
        cli._close_windows_directory_chain(handles)
    assert moved.is_dir()
    assert not parent.exists()


def test_windows_report_handle_identity_survives_parent_swap(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("Windows directory-handle identity is platform-specific")
    import _winapi

    parent = tmp_path / "report-parent"
    parent.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    moved = tmp_path / "original-parent"
    locks = cli._lock_windows_directory_chain(parent)
    replacement_handle: int | None = None
    try:
        original_identity = cli._windows_directory_identity(locks[-1])
        parent.rename(moved)
        _winapi.CreateJunction(str(external), str(parent))
        replacement_handle = cli._open_windows_directory_for_identity(parent)
        assert cli._windows_directory_identity(replacement_handle) != original_identity
        assert cli._windows_directory_identity(locks[-1]) == original_identity
    finally:
        if replacement_handle is not None:
            cli._close_windows_directory_chain((replacement_handle,))
        cli._close_windows_directory_chain(locks)
        try:
            if cli._windows_path_is_reparse_point(parent):
                parent.rmdir()
        finally:
            if moved.exists():
                moved.rename(parent)


def test_windows_report_writer_keeps_in_place_junction_swap_anchored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name != "nt":
        pytest.skip("Windows junction semantics")
    import _winapi

    parent = tmp_path / "report-parent"
    parent.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    moved = tmp_path / "original-parent"
    junction = tmp_path / "report-parent-junction"
    locks = cli._lock_windows_directory_chain(parent)
    real_create = cli._create_windows_file_relative
    swapped = False

    def swap_then_create(root_handle: int, name: str) -> int:
        nonlocal swapped
        parent.rename(moved)
        _winapi.CreateJunction(str(external), str(parent))
        swapped = True
        return real_create(root_handle, name)

    try:
        monkeypatch.setattr(cli, "_create_windows_file_relative", swap_then_create)
        cli._write_report_windows_locked(parent, "report.md", "anchored", locks)
    finally:
        cli._close_windows_directory_chain(locks)
        try:
            if cli._windows_path_is_reparse_point(parent):
                parent.rmdir()
            if junction.exists() and cli._windows_path_is_reparse_point(junction):
                junction.rmdir()
        finally:
            if moved.exists():
                moved.rename(parent)
    assert swapped
    assert (parent / "report.md").read_text(encoding="utf-8") == "anchored"
    assert not (external / "report.md").exists()


def test_windows_report_chain_rejects_junction_swapped_during_acquisition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name != "nt":
        pytest.skip("Windows junction semantics")
    import _winapi

    root = tmp_path / "root"
    root.mkdir()
    parent = root / "parent"
    parent.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    moved = root / "original-parent"
    real_open = cli._open_windows_directory_relative
    swapped = False

    def swap_before_child_open(handle: int, component: str, access: int) -> int:
        nonlocal swapped
        if component == "parent" and not swapped:
            parent.rename(moved)
            _winapi.CreateJunction(str(external), str(parent))
            swapped = True
        return real_open(handle, component, access)

    monkeypatch.setattr(cli, "_open_windows_directory_relative", swap_before_child_open)
    try:
        with pytest.raises(ValueError, match="reparse point"):
            cli._lock_windows_directory_chain(parent)
    finally:
        try:
            if cli._windows_path_is_reparse_point(parent):
                parent.rmdir()
        finally:
            if moved.exists():
                moved.rename(parent)

    assert swapped
