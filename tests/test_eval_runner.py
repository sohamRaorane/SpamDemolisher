from __future__ import annotations

from src.specoracle.verify.mutation_runner import MutationReport, MutantOutcome
from src.specoracle.verify.sandbox import SandboxResult

from evals import run as eval_runner
from evals.run import BugResult, CaseResult, render_report


def test_golden_report_shows_six_metrics_and_exact_denominators() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "2 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(
            MutantOutcome("L4C11:>=-to->", 4, "replace >= with >", "survived", 0.1),
        ),
        unrun=0,
        score=0.0,
    )
    result = CaseResult(
        "case-a",
        1.5,
        True,
        False,
        (BugResult(True, True, True, None),),
        mutation,
        (),
    )

    report = render_report([result])

    assert (
        "Bug detection rate | 1/1 completed buggy implementations | 1/1 (100.0%)"
        in report
    )
    assert "False positive rate | 0/1 completed references | 0/1 (0.0%)" in report
    assert "Mutation kill score | 0/1 resolved mutants | 0/1 (0.0%)" in report
    assert (
        "Weak-test detection | 1/1 completed weak suites with survivors | 1/1 (100.0%)"
        in report
    )
    assert "Cost per case | 0 tokens, $0.00 / 1 replayed cases" in report
    assert "Latency per case | 1.500s / 1 attempted cases" in report
    assert "Incomplete runs\n\n- None." in report


def test_golden_report_lists_incomplete_runs_and_empty_denominators() -> None:
    result = CaseResult(
        "case-b", 0.0, False, None, (), None, ("Docker is unavailable",), False
    )

    report = render_report([result])

    assert "Attempted cases: 0/1" in report
    assert "Completed cases: 0/0" in report
    assert "Incomplete cases: 1/1" in report
    assert "0/0 completed buggy implementations | N/A" in report
    assert "0/0 resolved mutants | N/A" in report
    assert "`case-b`: Docker is unavailable" in report


def test_preflight_preserves_the_engine_error(monkeypatch) -> None:
    monkeypatch.setattr(
        eval_runner,
        "run_sandbox",
        lambda *args, **kwargs: SandboxResult(
            125, False, "", "docker internal server error", 0.1, "preflight"
        ),
    )

    error = eval_runner._preflight("test-image", 1)

    assert error is not None
    assert "docker internal server error" in error


def test_checked_in_golden_catalog_has_twenty_compilable_cases() -> None:
    case_dirs = sorted(path.parent for path in eval_runner._CASES.glob("*/case.json"))

    assert len(case_dirs) == 20
    for case_dir in case_dirs:
        manifest, _, plan = eval_runner._read_case(case_dir)
        generated = eval_runner._compile(case_dir, manifest, plan)
        assert f"def test_{manifest['target']}_true_from_boundary" in generated
