from __future__ import annotations

import json
import shutil

import pytest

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


@pytest.mark.parametrize("stdout", ["", "unexpected output\n"])
def test_preflight_requires_expected_marker_and_dependencies(
    monkeypatch, stdout
) -> None:
    monkeypatch.setattr(
        eval_runner,
        "run_sandbox",
        lambda *args, **kwargs: SandboxResult(0, False, stdout, "", 0.1, "preflight"),
    )

    error = eval_runner._preflight("test-image", 1)

    assert (
        error == "Docker preflight returned unexpected output or missing dependencies"
    )


def test_preflight_checks_pytest_and_hypothesis(monkeypatch) -> None:
    command: list[str] = []

    def fake_run(command_arg, **kwargs):
        command.extend(command_arg)
        return SandboxResult(
            0, False, eval_runner._PREFLIGHT_MARKER, "", 0.1, "preflight"
        )

    monkeypatch.setattr(eval_runner, "run_sandbox", fake_run)

    assert eval_runner._preflight("test-image", 1) is None
    assert "import pytest, hypothesis" in command[-1]


def test_weak_suite_requires_every_collected_test_to_pass() -> None:
    passing = {
        "collected": 2,
        "passed": 2,
        "assertion_failures": 0,
        "call_errors": 0,
        "setup_errors": 0,
        "teardown_errors": 0,
        "skipped": 0,
    }
    partial = {**passing, "collected": 3}
    skipped = {**passing, "skipped": 1}

    assert eval_runner._weak_result_passed(0, passing)
    assert not eval_runner._weak_result_passed(0, partial)
    assert not eval_runner._weak_result_passed(0, skipped)
    assert not eval_runner._weak_result_passed(1, passing)


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        (
            'SPECORACLE_WITNESS_RESULT:{"buggy": false, "reference": true}\n',
            (True, None),
        ),
        (
            'SPECORACLE_WITNESS_RESULT:{"buggy": true, "reference": true}\n',
            (False, "labeled witness does not distinguish reference from bug"),
        ),
        (
            'SPECORACLE_WITNESS_RESULT:{"buggy": false, "reference": true}\n'
            'SPECORACLE_WITNESS_RESULT:{"buggy": false, "reference": true}\n',
            (False, "witness output was missing or ambiguous"),
        ),
    ],
)
def test_witness_classifier_requires_a_unique_distinguishing_result(
    stdout: str, expected: tuple[bool, str | None]
) -> None:
    result = SandboxResult(0, False, stdout, "", 0.1, "witness")

    assert eval_runner._classify_witness_result(result) == expected


def test_checked_in_golden_catalog_has_twenty_compilable_cases() -> None:
    case_dirs = sorted(path.parent for path in eval_runner._CASES.glob("*/case.json"))

    assert len(case_dirs) == 20
    for case_dir in case_dirs:
        manifest, _, plan = eval_runner._read_case(case_dir)
        generated = eval_runner._compile(case_dir, manifest, plan)
        assert f"def test_{manifest['target']}_true_from_boundary" in generated


def test_completed_bug_detection_is_not_removed_by_mutation_incompleteness() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("M1", 1, "edit", "error", 0.1),),
        unrun=0,
        score=None,
    )
    result = CaseResult(
        "case-c",
        0.8,
        True,
        False,
        (BugResult(True, True, True, None),),
        mutation,
        ("mutation evaluation incomplete",),
    )

    report = render_report([result])

    assert (
        "Bug detection rate | 1/1 completed buggy implementations | 1/1 (100.0%)"
        in report
    )
    assert "Mutation kill score | 0/0 resolved mutants | N/A" in report
    assert (
        "Weak-test detection | 0/0 completed weak suites with survivors | N/A" in report
    )


def test_mutation_score_counts_resolved_outcomes_from_incomplete_report() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "2 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(
            MutantOutcome("M1", 1, "edit", "killed", 0.1),
            MutantOutcome("M2", 2, "edit", "timeout", 1.0),
        ),
        unrun=0,
        score=None,
    )
    result = CaseResult(
        "case-mixed-mutation",
        1.2,
        True,
        False,
        (),
        mutation,
        ("mutation evaluation incomplete",),
    )

    report = render_report([result])

    assert "Mutation kill score | 1/1 resolved mutants | 1/1 (100.0%)" in report
    assert "`case-mixed-mutation`: mutation evaluation incomplete" in report
    assert (
        "Weak-test detection | 0/0 completed weak suites with survivors | N/A" in report
    )


def test_weak_detection_counts_each_pr_suite_once_for_multiple_bugs() -> None:
    mutation = MutationReport(
        baseline=SandboxResult(0, False, "2 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("M1", 1, "edit", "survived", 0.1),),
        unrun=0,
        score=0.0,
    )
    result = CaseResult(
        "case-multiple-bugs",
        1.2,
        True,
        False,
        (BugResult(True, True, True, None), BugResult(True, True, True, None)),
        mutation,
        (),
    )

    report = render_report([result])

    assert "Bug detection rate | 2/2 completed buggy implementations" in report
    assert "Weak-test detection | 1/1 completed weak suites with survivors" in report


def test_run_case_checks_each_witness_and_excludes_invalid_bug(
    tmp_path, monkeypatch
) -> None:
    source_case = eval_runner._CASES / "adult_eligibility"
    case_dir = tmp_path / "adult_eligibility"
    shutil.copytree(source_case, case_dir)
    second_bug = case_dir / "buggy_impl_low_threshold.py"
    second_bug.write_text(
        "def is_age_eligible(age: int) -> bool:\n    return age >= 17\n",
        encoding="utf-8",
    )
    manifest_path = case_dir / "case.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["bugs"] = [
        {
            "implementation": second_bug.name,
            "label": "invalid low threshold witness",
            "witness": manifest["threshold"],
        },
        {
            "implementation": "buggy_impl_off_by_one.py",
            "label": "known boundary bug",
            "witness": manifest["threshold"],
        },
    ]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    witness_values = iter(
        (
            '{"buggy": true, "reference": true}',
            '{"buggy": false, "reference": true}',
        )
    )
    witness_runs = []
    mounted_implementations = []

    def fake_sandbox(command, **kwargs):
        witness_runs.append(command)
        mounted_implementations.append(
            kwargs["files"]["buggy_impl.py"].read_text(encoding="utf-8")
        )
        return SandboxResult(
            0,
            False,
            eval_runner._WITNESS_PREFIX + next(witness_values),
            "",
            0.1,
            "witness",
        )

    spec_runs = []

    def fake_spec(_case, implementation, _generated, _target, _image, _timeout):
        spec_runs.append(implementation)
        return True, implementation == manifest["good_implementation"], None

    complete_mutation = MutationReport(
        baseline=SandboxResult(0, False, "2 passed", "", 0.1, "baseline"),
        baseline_error=None,
        outcomes=(MutantOutcome("M1", 1, "edit", "survived", 0.1),),
        unrun=0,
        score=0.0,
    )
    monkeypatch.setattr(eval_runner, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(eval_runner, "_run_spec", fake_spec)
    monkeypatch.setattr(eval_runner, "_run_weak_suite", lambda *_args: (True, None))
    monkeypatch.setattr(
        eval_runner, "evaluate_mutants", lambda *_args, **_kwargs: complete_mutation
    )

    result = eval_runner._run_case(case_dir, "unused-image", 1.0)

    assert len(witness_runs) == 2
    assert ">= 17" in mounted_implementations[0]
    assert "> 18" in mounted_implementations[1]
    assert len(spec_runs) == 2  # Reference and the verified bug only.
    assert result.bugs[0].completed is False
    assert result.bugs[0].detected is None
    assert result.bugs[1] == BugResult(True, True, True, None)
    assert any(
        "invalid low threshold witness" in reason
        for reason in result.incomplete_reasons
    )
    assert "Bug detection rate | 1/1 completed buggy implementations" in render_report(
        [result]
    )
