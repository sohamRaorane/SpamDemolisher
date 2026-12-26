import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.specoracle.extract import PublicFunction
from src.specoracle.generate.compiler import compile_plan_tests
from src.specoracle.generate.plan import IntegerRange, StructuredTestPlan, TrueAtOrAbove
from src.specoracle.harness.coordinator import run_verification
from src.specoracle.harness.limits import ReviewBudget
from src.specoracle.verify.boundary_witness import (
    BoundaryObservation,
    BoundaryWitnessCase,
    BoundaryWitnessResult,
    ObservationStatus,
    ReplayStatus,
    run_boundary_witness,
)
from src.specoracle.verify.mutation_runner import MutationReport, evaluate_mutants
from src.specoracle.verify.sandbox import (
    SandboxError,
    SandboxResult,
    run_sandbox,
)
from src.specoracle.verify.spec_runner import _SPEC_RESULT_PREFIX

_PLAN = StructuredTestPlan(
    target="qualifies",
    criterion="Free shipping at 50 or greater.",
    input_strategy=IntegerRange("total", 49, 51),
    assertion=TrueAtOrAbove("total", 50),
)
_INTERFACE = PublicFunction(
    path="shipping.py",
    name="qualifies",
    signature="def qualifies(total: int) -> bool:",
    docstring="",
    line_start=1,
    line_end=2,
)


@pytest.mark.parametrize(
    ("failure", "local", "complete"),
    [
        (None, False, True),
        (None, True, True),
        ("property", True, False),
        ("mutation", True, False),
        ("witness", True, False),
        ("limits", True, False),
        ("baseline_error", True, False),
    ],
)
def test_coordinator_preserves_other_stages(failure, local, complete):
    calls = []
    marker = _SPEC_RESULT_PREFIX + json.dumps(
        {
            f"test_spec.py::test_qualifies_{name}": dict.fromkeys(
                ("setup", "call", "teardown"), "passed"
            )
            for name in ("true_from_boundary", "false_below_boundary")
        }
    )
    success = SandboxResult(0, False, "", marker, 0.0, "test")
    mutation = MutationReport(
        success, "" if failure == "baseline_error" else None, (), 0, 0.0
    )
    observation = BoundaryObservation("total", 50, True, ObservationStatus.MATCH, True)
    witness = BoundaryWitnessResult(
        "qualifies", "total", 50, 49, 51, (BoundaryWitnessCase(observation),)
    )

    def property_runner(_command, **kwargs):
        calls.append("property")
        assert kwargs["files"]["impl.py"].read_text(encoding="utf-8") == "source marker"
        if failure == "property":
            raise SandboxError("property stopped")
        return success

    def mutation_runner(_implementation, tests, _changed_lines, **_kwargs):
        calls.append("mutation")
        assert tests.read_text(encoding="utf-8") == "generated marker\n\ntest marker"
        if failure == "mutation":
            raise OSError("mutation stopped")
        return mutation

    def witness_runner(**_kwargs):
        calls.append("witness")
        if failure == "witness":
            raise SandboxError("witness stopped")
        return witness

    result = run_verification(
        source="source marker",
        test_source="test marker",
        generated="generated marker",
        plan=_PLAN,
        changed_lines={1},
        image="synthetic",
        timeout=0 if failure == "limits" else 5,
        run_sandbox=property_runner,
        evaluate_mutants=mutation_runner,
        run_boundary_witness=witness_runner,
        accepted_local_interface=_INTERFACE if local else None,
    )
    expected_order = ["property", "mutation"] + (["witness"] if local else [])
    assert calls == ([] if failure == "limits" else expected_order)
    assert result.checks_complete is complete
    assert result.exit_code == (0 if complete else 1)
    assert result.property_check.evidence is (
        None if failure in {"property", "limits"} else True
    )
    assert result.mutation.evidence is (
        None if failure in {"mutation", "limits"} else mutation
    )
    if local:
        assert result.witness is not None
        assert result.witness.evidence is (
            None if failure in {"witness", "limits"} else witness
        )
    else:
        assert result.witness is None


def test_completed_reproduced_mismatch_fails_without_repeating_witness():
    property_report = _SPEC_RESULT_PREFIX + json.dumps(
        {
            f"test_spec.py::test_qualifies_{name}": dict.fromkeys(
                ("setup", "call", "teardown"), "passed"
            )
            for name in ("true_from_boundary", "false_below_boundary")
        }
    )
    success = SandboxResult(0, False, "", property_report, 0.0, "test")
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
    calls = []

    def observe(**_kwargs):
        calls.append("witness")
        return witness

    result = run_verification(
        source="source marker",
        test_source="test marker",
        generated="generated marker",
        plan=_PLAN,
        changed_lines={1},
        image="synthetic",
        timeout=5,
        run_sandbox=lambda *_args, **_kwargs: success,
        evaluate_mutants=lambda *_args, **_kwargs: MutationReport(
            success, None, (), 0, 0.0
        ),
        run_boundary_witness=observe,
        accepted_local_interface=_INTERFACE,
    )
    assert calls == ["witness"]
    assert result.checks_complete and result.exit_code == 1
    assert result.witness is not None and result.witness.evidence is witness


def test_review_budget_exhaustion_preserves_completed_property_evidence():
    marker = _SPEC_RESULT_PREFIX + json.dumps(
        {
            f"test_spec.py::test_qualifies_{name}": dict.fromkeys(
                ("setup", "call", "teardown"), "passed"
            )
            for name in ("true_from_boundary", "false_below_boundary")
        }
    )
    success = SandboxResult(0, False, "", marker, 0.0, "test")
    starts = []
    budget = ReviewBudget(sandbox_limit=1)

    def run_sandbox(*_args, **_kwargs):
        starts.append("sandbox")
        return success

    result = run_verification(
        source="def qualifies(total):\n    return total >= 50\n",
        test_source="test marker",
        generated="generated marker",
        plan=_PLAN,
        changed_lines={2},
        image="synthetic",
        timeout=5,
        run_sandbox=run_sandbox,
        evaluate_mutants=evaluate_mutants,
        run_boundary_witness=run_boundary_witness,
        accepted_local_interface=_INTERFACE,
        budget=budget,
    )

    assert starts == ["sandbox"]
    assert result.property_check.complete is True
    assert result.property_check.evidence is True
    assert result.mutation.complete is False
    assert result.mutation.evidence is not None
    assert result.mutation.evidence.baseline_error == "sandbox start budget exhausted"
    assert result.witness is not None and result.witness.evidence is not None
    assert result.witness.complete is False
    grouped = [
        case.initial.status
        for case in result.witness.evidence.cases
        if case.initial.status is ObservationStatus.BUDGET_EXHAUSTED
    ]
    assert grouped
    assert result.checks_complete is False
    assert result.exit_code == 1
    assert budget.sandbox_starts == 1


def test_docker_timeout_after_valid_property_preserves_evidence(tmp_path: Path):
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker CLI is unavailable")
    image = "specoracle-boundary-eligibility:latest"
    try:
        engine = subprocess.run(
            [docker, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=10,
            check=False,
        )
        available_image = subprocess.run(
            [docker, "image", "inspect", image],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine or test image is unavailable")
    if engine.returncode or available_image.returncode:
        pytest.skip("Docker engine or test image is unavailable")

    source = "def qualifies(total: int) -> bool:\n    return total >= 50\n"
    compiled = compile_plan_tests(_PLAN, approved_interface=_INTERFACE)
    tests = "import time\n\ndef test_timeout_after_property():\n    time.sleep(60)\n"
    result = run_verification(
        source=source,
        test_source=tests,
        generated=compiled.source,
        plan=_PLAN,
        changed_lines={2},
        image=image,
        timeout=10.0,
        run_sandbox=run_sandbox,
        evaluate_mutants=evaluate_mutants,
        run_boundary_witness=run_boundary_witness,
        expected_tests=compiled.expected_tests,
    )

    assert result.property_check.complete is True
    assert result.property_check.evidence is True
    assert result.mutation.complete is False
    assert result.mutation.evidence is not None
    assert result.mutation.evidence.baseline is not None
    assert result.mutation.evidence.baseline.timed_out is True
    assert result.checks_complete is False
    assert result.exit_code == 1
    assert ("property", "complete") in result.stage_states
    assert ("mutation", "incomplete") in result.stage_states
    removed = subprocess.run(
        [
            docker,
            "container",
            "inspect",
            result.mutation.evidence.baseline.container_name,
        ],
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert removed.returncode != 0


@pytest.mark.parametrize("expected", [(), ("",), ("a", "a")])
def test_invalid_expected_test_identities_fail_before_execution(expected):
    calls = []
    result = run_verification(
        source="def qualifies(total):\n    return total >= 50\n",
        test_source="test marker",
        generated="generated marker",
        plan=_PLAN,
        changed_lines={2},
        image="synthetic",
        timeout=5,
        run_sandbox=lambda *_args, **_kwargs: calls.append("sandbox"),
        evaluate_mutants=lambda *_args, **_kwargs: calls.append("mutation"),
        run_boundary_witness=lambda *_args, **_kwargs: calls.append("witness"),
        accepted_local_interface=_INTERFACE,
        expected_tests=expected,
    )
    assert calls == []
    assert result.checks_complete is False
    assert result.exit_code == 1
    assert "compiler-declared test identities are invalid" in result.limitations


def test_generated_specification_tests_are_included_in_mutation_baseline():
    generated = "generated specification tests"
    submitted = "submitted PR tests"
    captured: dict[str, str] = {}

    def mutation_runner(implementation, tests, changed_lines, **_kwargs):
        captured["tests"] = tests.read_text(encoding="utf-8")
        return MutationReport(
            baseline=SandboxResult(0, False, "", "", 0.0, "test"),
            baseline_error=None,
            outcomes=(),
            unrun=0,
            score=1.0,
        )

    def property_runner(*_args, **_kwargs):
        return SandboxResult(
            0,
            False,
            "",
            _SPEC_RESULT_PREFIX
            + json.dumps(
                {
                    f"test_spec.py::{name}": dict.fromkeys(
                        ("setup", "call", "teardown"), "passed"
                    )
                    for name in (
                        "test_qualifies_true_from_boundary",
                        "test_qualifies_false_below_boundary",
                    )
                }
            ),
            0.0,
            "test",
        )

    result = run_verification(
        source="def qualifies(total):\n    return total >= 50\n",
        test_source=submitted,
        generated=generated,
        plan=_PLAN,
        changed_lines={2},
        image="synthetic",
        timeout=5,
        run_sandbox=property_runner,
        evaluate_mutants=mutation_runner,
        run_boundary_witness=lambda **_kwargs: BoundaryWitnessResult(
            "qualifies", "total", 50, 49, 51, ()
        ),
    )

    assert result.mutation.complete is True
    assert captured["tests"] == f"{generated}\n\n{submitted}"
