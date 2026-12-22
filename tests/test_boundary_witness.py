"""Tests for local boundary witness execution and replay classification."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from specoracle.extract import PublicFunction
from specoracle.generate.plan import (
    IntegerRange,
    PlanValidationError,
    StructuredTestPlan,
    TrueAtOrAbove,
)
from specoracle.verify.boundary_witness import (
    ObservationStatus,
    ReplayStatus,
    WitnessOutcome,
    _WITNESS_MARKER_PREFIX,
    run_boundary_witness,
)
from specoracle.verify.sandbox import SandboxError, SandboxLimits, SandboxResult

_SAMPLE_SOURCE = "def is_eligible(age: int) -> bool:\n    return age >= 18\n"
_SAMPLE_INTERFACE = PublicFunction(
    path="eligibility.py",
    name="is_eligible",
    signature="def is_eligible(age: int) -> bool:",
    docstring="Return True when age is at least 18.",
    line_start=1,
    line_end=2,
)
_SAMPLE_PLAN = StructuredTestPlan(
    target="is_eligible",
    criterion="Eligible at age 18 or above.",
    input_strategy=IntegerRange("age", 0, 120),
    assertion=TrueAtOrAbove("age", 18),
)


@dataclass(frozen=True)
class RecordedCall:
    command: tuple[str, ...]
    files: dict[str, Path]
    source_root: Path | None
    image: str
    limits: SandboxLimits
    docker_executable: str
    impl_text: str
    harness_text: str


class RecordingRunner:
    """In-memory runner double that records every sandbox invocation."""

    def __init__(
        self,
        responder: Callable[[RecordedCall, int], SandboxResult],
    ) -> None:
        self._responder = responder
        self.calls: list[RecordedCall] = []

    def __call__(
        self,
        command: Sequence[str],
        *,
        files: Mapping[str, Path] | None = None,
        source_root: Path | None = None,
        image: str = "python:3.12-slim",
        limits: SandboxLimits = SandboxLimits(),
        docker_executable: str = "docker",
    ) -> SandboxResult:
        staged_files = dict(files or {})
        assert source_root is not None
        assert set(staged_files) == {"impl.py", "witness_harness.py"}
        impl_path = staged_files["impl.py"]
        harness_path = staged_files["witness_harness.py"]
        assert impl_path.resolve().is_relative_to(source_root.resolve())
        assert harness_path.resolve().is_relative_to(source_root.resolve())
        recorded = RecordedCall(
            command=tuple(command),
            files=staged_files,
            source_root=source_root,
            image=image,
            limits=limits,
            docker_executable=docker_executable,
            impl_text=impl_path.read_text(encoding="utf-8"),
            harness_text=harness_path.read_text(encoding="utf-8"),
        )
        index = len(self.calls)
        self.calls.append(recorded)
        return self._responder(recorded, index)


def _marker_result(
    payload: dict[str, object],
    *,
    exit_code: int | None = 0,
    timed_out: bool = False,
    cleanup_error: str | None = None,
    stdout_truncated: bool = False,
    stderr_truncated: bool = False,
    stderr_prefix: str = "",
) -> SandboxResult:
    stderr = f"{stderr_prefix}{_WITNESS_MARKER_PREFIX}{json.dumps(payload)}\n"
    return SandboxResult(
        exit_code=exit_code,
        timed_out=timed_out,
        stdout="",
        stderr=stderr,
        duration_seconds=0.01,
        container_name="specoracle-sandbox-test",
        cleanup_error=cleanup_error,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
    )


def _bool_payload(value: int, observed: bool) -> dict[str, object]:
    return {
        "version": 1,
        "target": "is_eligible",
        "argument": "age",
        "value": value,
        "status": "bool",
        "observed": observed,
    }


def _value_from_harness(harness_text: str) -> int:
    for line in harness_text.splitlines():
        if line.startswith("    _observed = _target("):
            _, _, rhs = line.partition("=")
            # "    _observed = _target(age=17)" -> split on second "="
            _, arg_part = line.split("(", 1)
            _, raw_value = arg_part.rstrip(")").split("=", 1)
            return int(raw_value)
    raise AssertionError("harness call line not found")


def test_complete_agreement_runs_three_boundary_values_with_no_replay() -> None:
    expected = {17: False, 18: True, 19: True}

    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        value = _value_from_harness(call.harness_text)
        return _marker_result(_bool_payload(value, expected[value]))

    runner = RecordingRunner(responder)
    limits = SandboxLimits(timeout_seconds=12.0, cpus=0.25, memory="128m", pids=32)
    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        image="custom/python:3.12",
        limits=limits,
        docker_executable="docker-alt",
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.AGREED
    assert result.complete is True
    assert result.all_matched is True
    assert result.has_confirmed_mismatch is False
    assert result.has_unresolved is False
    assert [(c.initial.value, c.initial.expected_bool) for c in result.cases] == [
        (17, False),
        (18, True),
        (19, True),
    ]
    assert all(c.initial.status is ObservationStatus.MATCH for c in result.cases)
    assert all(c.replay_status is ReplayStatus.NOT_REQUIRED for c in result.cases)
    assert all(c.replay is None for c in result.cases)
    assert len(runner.calls) == 3
    for call in runner.calls:
        assert call.command == ("python", "-B", "/work/witness_harness.py")
        assert call.image == "custom/python:3.12"
        assert call.limits == limits
        assert call.docker_executable == "docker-alt"
        assert call.impl_text == _SAMPLE_SOURCE
        assert "repr(" not in call.harness_text


def test_omits_threshold_plus_one_when_threshold_equals_maximum() -> None:
    plan = StructuredTestPlan(
        target="is_eligible",
        criterion="Eligible at age 18 or above.",
        input_strategy=IntegerRange("age", 17, 18),
        assertion=TrueAtOrAbove("age", 18),
    )

    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        value = _value_from_harness(call.harness_text)
        return _marker_result(_bool_payload(value, value >= 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=plan,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.AGREED
    assert [case.initial.value for case in result.cases] == [17, 18]
    assert len(runner.calls) == 2


def test_replay_execution_error_preserves_the_initial_mismatch() -> None:
    def responder(call: RecordedCall, index: int) -> SandboxResult:
        if index == 2:
            raise SandboxError("sandbox start failed")
        value = _value_from_harness(call.harness_text)
        return _marker_result(_bool_payload(value, value > 18))

    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=RecordingRunner(responder),
    )

    assert result.outcome is WitnessOutcome.UNRESOLVED
    assert [case.initial.value for case in result.cases] == [17, 18, 19]
    case = result.cases[1]
    assert case.initial.status is ObservationStatus.MISMATCH
    assert case.initial.observed_bool is False
    assert case.replay_status is ReplayStatus.INCOMPLETE
    assert case.replay is not None
    assert case.replay.status is ObservationStatus.EXECUTION_ERROR


def test_repeated_threshold_mismatch_is_confirmed_in_fresh_sandbox() -> None:
    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        value = _value_from_harness(call.harness_text)
        # Off-by-one bug: uses > 18 instead of >= 18.
        return _marker_result(_bool_payload(value, value > 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source="def is_eligible(age: int) -> bool:\n    return age > 18\n",
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.CONFIRMED_MISMATCH
    assert result.complete is True
    assert result.all_matched is False
    assert result.has_confirmed_mismatch is True
    assert result.has_unresolved is False
    assert len(result.confirmed_mismatches) == 1

    mismatch_case = result.cases[1]
    assert mismatch_case.initial.value == 18
    assert mismatch_case.initial.expected_bool is True
    assert mismatch_case.initial.observed_bool is False
    assert mismatch_case.initial.status is ObservationStatus.MISMATCH
    assert mismatch_case.replay_status is ReplayStatus.CONFIRMED
    assert mismatch_case.replay is not None
    assert mismatch_case.replay.status is ObservationStatus.MISMATCH
    assert mismatch_case.replay.observed_bool is False

    # Initial 17, initial 18, replay 18, initial 19.
    assert len(runner.calls) == 4
    initial_call = runner.calls[1]
    replay_call = runner.calls[2]
    assert initial_call.command == replay_call.command
    assert initial_call.impl_text == replay_call.impl_text
    assert initial_call.harness_text == replay_call.harness_text
    assert initial_call.source_root != replay_call.source_root


def test_replay_disagreement_is_labeled_unresolved() -> None:
    threshold_attempts = 0

    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        nonlocal threshold_attempts
        value = _value_from_harness(call.harness_text)
        if value == 18:
            threshold_attempts += 1
            return _marker_result(_bool_payload(18, threshold_attempts > 1))
        return _marker_result(_bool_payload(value, value >= 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.UNRESOLVED
    assert result.complete is False
    assert result.has_confirmed_mismatch is False
    assert result.has_unresolved is True
    threshold_case = result.cases[1]
    assert threshold_case.initial.status is ObservationStatus.MISMATCH
    assert threshold_case.replay_status is ReplayStatus.DISAGREED
    assert threshold_case.replay is not None
    assert threshold_case.replay.status is ObservationStatus.MATCH


def test_replay_timeout_is_labeled_incomplete() -> None:
    threshold_attempts = 0

    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        nonlocal threshold_attempts
        value = _value_from_harness(call.harness_text)
        if value == 18:
            threshold_attempts += 1
            if threshold_attempts == 1:
                return _marker_result(_bool_payload(18, False))
            return SandboxResult(
                exit_code=None,
                timed_out=True,
                stdout="",
                stderr="",
                duration_seconds=30.0,
                container_name="specoracle-sandbox-timeout",
            )
        return _marker_result(_bool_payload(value, value >= 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.UNRESOLVED
    assert result.complete is False
    assert result.has_confirmed_mismatch is False
    threshold_case = result.cases[1]
    assert threshold_case.initial.status is ObservationStatus.MISMATCH
    assert threshold_case.replay_status is ReplayStatus.INCOMPLETE
    assert threshold_case.replay is not None
    assert threshold_case.replay.status is ObservationStatus.TIMEOUT


@pytest.mark.parametrize(
    ("sandbox_result", "expected_status"),
    [
        (
            SandboxResult(
                exit_code=None,
                timed_out=True,
                stdout="",
                stderr="",
                duration_seconds=5.0,
                container_name="c",
            ),
            ObservationStatus.TIMEOUT,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr="",
                duration_seconds=0.1,
                container_name="c",
                cleanup_error="docker rm failed",
            ),
            ObservationStatus.CLEANUP_ERROR,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="x",
                stderr="",
                duration_seconds=0.1,
                container_name="c",
                stdout_truncated=True,
            ),
            ObservationStatus.STDOUT_TRUNCATED,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr="x",
                duration_seconds=0.1,
                container_name="c",
                stderr_truncated=True,
            ),
            ObservationStatus.STDERR_TRUNCATED,
        ),
        (
            SandboxResult(
                exit_code=2,
                timed_out=False,
                stdout="",
                stderr="boom",
                duration_seconds=0.1,
                container_name="c",
            ),
            ObservationStatus.NONZERO_EXIT,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr="no marker here\n",
                duration_seconds=0.1,
                container_name="c",
            ),
            ObservationStatus.MISSING_OUTPUT,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr=(
                    f"{_WITNESS_MARKER_PREFIX}{json.dumps(_bool_payload(18, True))}\n"
                    f"{_WITNESS_MARKER_PREFIX}{json.dumps(_bool_payload(18, False))}\n"
                ),
                duration_seconds=0.1,
                container_name="c",
            ),
            ObservationStatus.DUPLICATE_OUTPUT,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr=f"{_WITNESS_MARKER_PREFIX}{{not-json\n",
                duration_seconds=0.1,
                container_name="c",
            ),
            ObservationStatus.MALFORMED_OUTPUT,
        ),
        (
            SandboxResult(
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr=(
                    f"{_WITNESS_MARKER_PREFIX}"
                    '{"version":1,"target":"is_eligible","argument":"age",'
                    '"value":18,"status":"bool","observed":true,"observed":false}\n'
                ),
                duration_seconds=0.1,
                container_name="c",
            ),
            ObservationStatus.MALFORMED_OUTPUT,
        ),
        (
            _marker_result(
                {
                    "version": 1,
                    "target": "is_eligible",
                    "argument": "age",
                    "value": 18,
                    "status": "bool",
                    "observed": 1,
                }
            ),
            ObservationStatus.MALFORMED_OUTPUT,
        ),
        (
            _marker_result(
                {
                    "version": 1,
                    "target": "is_eligible",
                    "argument": "age",
                    "value": 18,
                    "status": "non_bool",
                    "observed_type": "int",
                }
            ),
            ObservationStatus.NON_BOOLEAN,
        ),
        (
            _marker_result(
                {
                    "version": 1,
                    "target": "is_eligible",
                    "argument": "age",
                    "value": 18,
                    "status": "exception",
                    "exception_type": "ValueError",
                }
            ),
            ObservationStatus.CALL_EXCEPTION,
        ),
    ],
)
def test_distinct_unresolved_conditions(
    sandbox_result: SandboxResult,
    expected_status: ObservationStatus,
) -> None:
    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        value = _value_from_harness(call.harness_text)
        if value == 18:
            return sandbox_result
        return _marker_result(_bool_payload(value, value >= 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source=_SAMPLE_SOURCE,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.outcome is WitnessOutcome.UNRESOLVED
    assert result.complete is False
    assert result.has_confirmed_mismatch is False
    assert result.has_unresolved is True
    case = result.cases[1]
    assert case.initial.status is expected_status
    assert case.replay_status is ReplayStatus.NOT_REQUIRED
    assert case.replay is None


def test_source_is_never_imported_on_host_and_harness_avoids_repr() -> None:
    bomb_source = (
        "raise RuntimeError('must not execute on host')\n"
        "def is_eligible(age: int) -> bool:\n"
        "    return age >= 18\n"
    )

    def responder(call: RecordedCall, _index: int) -> SandboxResult:
        value = _value_from_harness(call.harness_text)
        return _marker_result(_bool_payload(value, value >= 18))

    runner = RecordingRunner(responder)
    result = run_boundary_witness(
        source=bomb_source,
        plan=_SAMPLE_PLAN,
        approved_interface=_SAMPLE_INTERFACE,
        runner=runner,
    )

    assert result.all_matched is True
    assert "impl" not in sys.modules
    assert len(runner.calls) == 3
    for call in runner.calls:
        assert "repr(" not in call.harness_text
        assert "str(" not in call.harness_text
        assert "type(obj).__name__" in call.harness_text


def test_rejects_mismatched_plan_or_interface() -> None:
    wrong_interface = PublicFunction(
        path="eligibility.py",
        name="other_fn",
        signature="def other_fn(age: int) -> bool:",
        docstring="",
        line_start=1,
        line_end=2,
    )
    runner = RecordingRunner(
        lambda call, _i: _marker_result(
            _bool_payload(_value_from_harness(call.harness_text), True)
        )
    )

    with pytest.raises(PlanValidationError):
        run_boundary_witness(
            source=_SAMPLE_SOURCE,
            plan=_SAMPLE_PLAN,
            approved_interface=wrong_interface,
            runner=runner,
        )
    assert runner.calls == []
