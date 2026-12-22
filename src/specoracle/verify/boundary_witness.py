"""Observe explicit integer-threshold boundary calls in the restricted sandbox.

The trusted caller supplies committed Git source text, a validated version 1
``StructuredTestPlan``, its matching ``PublicFunction`` interface, and sandbox
settings. Source is never imported or executed on the host; it is staged into a
temporary directory and invoked inside ``run_sandbox``.

Each in-bounds boundary point (``threshold - 1``, ``threshold``, and
``threshold + 1``) runs in its own sandbox invocation. Concrete boolean
mismatches are replayed in a fresh sandbox with identical inputs and are
confirmed only when both completed runs report the exact same boolean outcome.
"""

from __future__ import annotations

import ast
import json
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

from ..extract import PublicFunction
from ..generate.plan import PlanValidationError, StructuredTestPlan
from ..harness.limits import BudgetExhausted
from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)
from .staging import StagedSources

_WITNESS_MARKER_PREFIX = "SPECORACLE_BOUNDARY_WITNESS:"
_MAX_TYPE_NAME_LENGTH = 128
_IMPL_FILENAME = "impl.py"
_HARNESS_FILENAME = "witness_harness.py"


class SandboxRunner(Protocol):
    """Callable matching ``specoracle.verify.sandbox.run_sandbox``."""

    def __call__(
        self,
        command: Sequence[str],
        *,
        files: Mapping[str, Path] | None = None,
        source_root: Path | None = None,
        image: str = DEFAULT_IMAGE,
        limits: SandboxLimits = ...,
        docker_executable: str = "docker",
    ) -> SandboxResult: ...


class ObservationStatus(str, Enum):
    """Classified outcome of one boundary sandbox execution."""

    MATCH = "match"
    MISMATCH = "mismatch"
    NON_BOOLEAN = "non_boolean"
    CALL_EXCEPTION = "call_exception"
    EXECUTION_ERROR = "execution_error"
    BUDGET_EXHAUSTED = "budget_exhausted"
    TIMEOUT = "timeout"
    CLEANUP_ERROR = "cleanup_error"
    STDOUT_TRUNCATED = "stdout_truncated"
    STDERR_TRUNCATED = "stderr_truncated"
    NONZERO_EXIT = "nonzero_exit"
    MISSING_OUTPUT = "missing_output"
    DUPLICATE_OUTPUT = "duplicate_output"
    MALFORMED_OUTPUT = "malformed_output"


class ReplayStatus(str, Enum):
    """Replay disposition for one boundary observation."""

    NOT_REQUIRED = "not_required"
    CONFIRMED = "confirmed"
    DISAGREED = "disagreed"
    INCOMPLETE = "incomplete"


class WitnessOutcome(str, Enum):
    """Overall summary status across all in-bounds boundary cases."""

    AGREED = "agreed"
    CONFIRMED_MISMATCH = "confirmed_mismatch"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class BoundaryObservation:
    """Result of executing one explicit boundary input in the sandbox."""

    argument: str
    value: int
    expected_bool: bool
    status: ObservationStatus
    observed_bool: bool | None = None
    observed_type: str | None = None
    exception_type: str | None = None
    exit_code: int | None = None
    detail: str | None = None

    @property
    def is_complete(self) -> bool:
        """Return whether the run produced a complete boolean observation."""
        return self.status in {
            ObservationStatus.MATCH,
            ObservationStatus.MISMATCH,
        }


@dataclass(frozen=True)
class BoundaryWitnessCase:
    """Initial observation and optional fresh-sandbox replay for one input."""

    initial: BoundaryObservation
    replay_status: ReplayStatus = ReplayStatus.NOT_REQUIRED
    replay: BoundaryObservation | None = None

    @property
    def is_confirmed_mismatch(self) -> bool:
        """Return whether both completed runs agreed on a boolean mismatch."""
        return (
            self.initial.status is ObservationStatus.MISMATCH
            and self.replay_status is ReplayStatus.CONFIRMED
        )

    @property
    def is_resolved(self) -> bool:
        """Return whether the case settled as a match or confirmed mismatch."""
        if self.initial.status is ObservationStatus.MATCH:
            return True
        return self.is_confirmed_mismatch


@dataclass(frozen=True)
class BoundaryWitnessResult:
    """Typed boundary observations and replay state for one planned function."""

    target: str
    argument: str
    threshold: int
    minimum: int
    maximum: int
    cases: tuple[BoundaryWitnessCase, ...]

    @property
    def all_matched(self) -> bool:
        """Return whether every in-bounds boundary point matched."""
        return bool(self.cases) and all(
            case.initial.status is ObservationStatus.MATCH for case in self.cases
        )

    @property
    def confirmed_mismatches(self) -> tuple[BoundaryWitnessCase, ...]:
        """Return cases where initial and replay runs confirmed a mismatch."""
        return tuple(case for case in self.cases if case.is_confirmed_mismatch)

    @property
    def has_confirmed_mismatch(self) -> bool:
        """Return whether at least one mismatch was confirmed by replay."""
        return bool(self.confirmed_mismatches)

    @property
    def has_unresolved(self) -> bool:
        """Return whether any case is incomplete, non-boolean, or unstable."""
        return any(not case.is_resolved for case in self.cases)

    @property
    def complete(self) -> bool:
        """Return whether every case resolved cleanly."""
        return bool(self.cases) and all(case.is_resolved for case in self.cases)

    @property
    def outcome(self) -> WitnessOutcome:
        """Summarize agreement, confirmed mismatch, or unresolved state."""
        if self.has_unresolved:
            return WitnessOutcome.UNRESOLVED
        if self.has_confirmed_mismatch:
            return WitnessOutcome.CONFIRMED_MISMATCH
        return WitnessOutcome.AGREED


def _validate_plan_and_interface(
    plan: StructuredTestPlan,
    approved_interface: PublicFunction,
) -> None:
    if type(plan) is not StructuredTestPlan:
        raise PlanValidationError("an exactly validated structured plan is required")
    if type(approved_interface) is not PublicFunction:
        raise PlanValidationError("an extracted approved interface is required")
    if plan.target != approved_interface.name:
        raise PlanValidationError("plan target does not match the approved interface")
    try:
        parsed = ast.parse(f"{approved_interface.signature}\n    pass\n")
    except SyntaxError as exc:
        raise PlanValidationError("approved interface signature is invalid") from exc
    if len(parsed.body) != 1:
        raise PlanValidationError("approved interface signature is invalid")
    function = parsed.body[0]
    if not isinstance(function, ast.FunctionDef) or function.name != plan.target:
        raise PlanValidationError("approved interface signature is invalid")

    positional = function.args.posonlyargs + function.args.args
    required_positional_count = len(positional) - len(function.args.defaults)
    required_positional = positional[:required_positional_count]
    required_keyword_only = [
        argument
        for argument, default in zip(
            function.args.kwonlyargs, function.args.kw_defaults, strict=True
        )
        if default is None
    ]
    accepted_arguments = {argument.arg for argument in function.args.posonlyargs}
    accepted_arguments.update(argument.arg for argument in function.args.args)
    accepted_arguments.update(argument.arg for argument in function.args.kwonlyargs)

    argument_name = plan.input_strategy.argument
    if argument_name not in accepted_arguments:
        raise PlanValidationError(
            "plan argument does not match the approved interface parameters"
        )
    if (
        argument_name in {item.arg for item in function.args.posonlyargs}
        or any(item in function.args.posonlyargs for item in required_positional)
        or any(item.arg != argument_name for item in required_positional)
        or any(item.arg != argument_name for item in required_keyword_only)
    ):
        raise PlanValidationError(
            "approved interface requires unsupported additional arguments"
        )


def _boundary_points(plan: StructuredTestPlan) -> tuple[tuple[int, bool], ...]:
    """Return in-bounds ``(value, expected_bool)`` pairs around the threshold."""
    minimum = plan.input_strategy.minimum
    maximum = plan.input_strategy.maximum
    threshold = plan.assertion.threshold
    candidates = (threshold - 1, threshold, threshold + 1)
    return tuple(
        (value, value >= threshold)
        for value in candidates
        if minimum <= value <= maximum
    )


def _build_harness_source(
    target: str, argument: str, value: int, module_name: str = "impl"
) -> str:
    """Compile the fixed sandbox script for one explicit boundary call."""
    return (
        "\n".join(
            (
                "import json",
                "import sys",
                "",
                "sys.path.insert(0, '/work')",
                "",
                "def _safe_type_name(obj):",
                "    name = type(obj).__name__",
                "    if type(name) is not str:",
                "        return '<unknown>'",
                f"    return name[:{_MAX_TYPE_NAME_LENGTH}]",
                "",
                "def _emit(payload):",
                (
                    f"    print({_WITNESS_MARKER_PREFIX!r} + "
                    "json.dumps(payload, sort_keys=True), file=sys.stderr)"
                ),
                "",
                f"import {module_name} as _specoracle_impl",
                f"_target = getattr(_specoracle_impl, {target!r})",
                (
                    f"_base = {{'version': 1, 'target': {target!r}, "
                    f"'argument': {argument!r}, 'value': {value!r}}}"
                ),
                "try:",
                f"    _observed = _target({argument}={value})",
                "except Exception as _exc:",
                (
                    "    _emit({**_base, 'status': 'exception', "
                    "'exception_type': _safe_type_name(_exc)})"
                ),
                "else:",
                "    if type(_observed) is bool:",
                "        _emit({**_base, 'status': 'bool', 'observed': _observed})",
                "    else:",
                (
                    "        _emit({**_base, 'status': 'non_bool', "
                    "'observed_type': _safe_type_name(_observed)})"
                ),
            )
        )
        + "\n"
    )


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate result field")
        result[key] = value
    return result


def _is_valid_type_name(value: object) -> bool:
    return type(value) is str and len(value) <= _MAX_TYPE_NAME_LENGTH


def _classify_sandbox_result(
    result: SandboxResult,
    *,
    target: str,
    argument: str,
    value: int,
    expected_bool: bool,
) -> BoundaryObservation:
    if result.timed_out:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.TIMEOUT,
            exit_code=result.exit_code,
            detail="sandbox timed out",
        )
    if result.cleanup_error:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.CLEANUP_ERROR,
            exit_code=result.exit_code,
            detail=result.cleanup_error,
        )
    if result.stdout_truncated:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.STDOUT_TRUNCATED,
            exit_code=result.exit_code,
            detail="sandbox stdout was truncated",
        )
    if result.stderr_truncated:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.STDERR_TRUNCATED,
            exit_code=result.exit_code,
            detail="sandbox stderr was truncated",
        )
    if result.exit_code != 0:
        detail = (
            "sandbox exited without exit code"
            if result.exit_code is None
            else f"sandbox exited with code {result.exit_code}"
        )
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.NONZERO_EXIT,
            exit_code=result.exit_code,
            detail=detail,
        )

    markers = [
        line[len(_WITNESS_MARKER_PREFIX) :]
        for line in result.stderr.splitlines()
        if line.startswith(_WITNESS_MARKER_PREFIX)
    ]
    if not markers:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.MISSING_OUTPUT,
            exit_code=result.exit_code,
            detail="boundary witness marker missing from stderr",
        )
    if len(markers) > 1:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.DUPLICATE_OUTPUT,
            exit_code=result.exit_code,
            detail=f"expected 1 witness marker, got {len(markers)}",
        )

    try:
        payload = json.loads(markers[0], object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError):
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.MALFORMED_OUTPUT,
            exit_code=result.exit_code,
            detail="boundary witness payload is not valid JSON",
        )

    if type(payload) is not dict:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.MALFORMED_OUTPUT,
            exit_code=result.exit_code,
            detail="boundary witness payload must be a JSON object",
        )

    if (
        type(payload.get("version")) is not int
        or payload.get("version") != 1
        or payload.get("target") != target
        or payload.get("argument") != argument
        or type(payload.get("value")) is not int
        or payload.get("value") != value
    ):
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.MALFORMED_OUTPUT,
            exit_code=result.exit_code,
            detail="boundary witness metadata does not match the request",
        )

    status = payload.get("status")
    base_keys = {"version", "target", "argument", "value", "status"}
    if status == "bool":
        observed = payload.get("observed")
        if payload.keys() != base_keys | {"observed"} or type(observed) is not bool:
            return BoundaryObservation(
                argument=argument,
                value=value,
                expected_bool=expected_bool,
                status=ObservationStatus.MALFORMED_OUTPUT,
                exit_code=result.exit_code,
                detail="boundary witness bool observation is malformed",
            )
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=(
                ObservationStatus.MATCH
                if observed is expected_bool
                else ObservationStatus.MISMATCH
            ),
            observed_bool=observed,
            exit_code=result.exit_code,
        )

    if status == "non_bool":
        observed_type = payload.get("observed_type")
        if payload.keys() != base_keys | {"observed_type"} or not _is_valid_type_name(
            observed_type
        ):
            return BoundaryObservation(
                argument=argument,
                value=value,
                expected_bool=expected_bool,
                status=ObservationStatus.MALFORMED_OUTPUT,
                exit_code=result.exit_code,
                detail="boundary witness non_bool observation is malformed",
            )
        assert isinstance(observed_type, str)
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.NON_BOOLEAN,
            observed_type=observed_type,
            exit_code=result.exit_code,
        )

    if status == "exception":
        exception_type = payload.get("exception_type")
        if payload.keys() != base_keys | {"exception_type"} or not _is_valid_type_name(
            exception_type
        ):
            return BoundaryObservation(
                argument=argument,
                value=value,
                expected_bool=expected_bool,
                status=ObservationStatus.MALFORMED_OUTPUT,
                exit_code=result.exit_code,
                detail="boundary witness exception observation is malformed",
            )
        assert isinstance(exception_type, str)
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.CALL_EXCEPTION,
            exception_type=exception_type,
            exit_code=result.exit_code,
        )

    return BoundaryObservation(
        argument=argument,
        value=value,
        expected_bool=expected_bool,
        status=ObservationStatus.MALFORMED_OUTPUT,
        exit_code=result.exit_code,
        detail="boundary witness status is unsupported",
    )


def _run_single_point(
    *,
    source: str,
    target: str,
    argument: str,
    value: int,
    expected_bool: bool,
    image: str,
    limits: SandboxLimits,
    docker_executable: str,
    runner: SandboxRunner,
    staged: StagedSources | None = None,
) -> BoundaryObservation:
    module_name = staged.module if staged is not None else "impl"
    harness_source = _build_harness_source(target, argument, value, module_name)
    try:
        with tempfile.TemporaryDirectory(prefix="specoracle-witness-") as temp_dir:
            stage_root = Path(temp_dir)
            files: dict[str, Path] = {}
            if staged is None:
                impl_path = stage_root / _IMPL_FILENAME
                impl_path.write_text(source, encoding="utf-8")
                files[_IMPL_FILENAME] = impl_path
            else:
                for relative_path, content in staged.files:
                    destination = stage_root.joinpath(*relative_path.split("/"))
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(content, encoding="utf-8")
                    files[relative_path] = destination
            harness_path = stage_root / _HARNESS_FILENAME
            harness_path.write_text(harness_source, encoding="utf-8")
            files[_HARNESS_FILENAME] = harness_path
            result = runner(
                ["python", "-B", f"/work/{_HARNESS_FILENAME}"],
                files=files,
                source_root=stage_root,
                image=image,
                limits=limits,
                docker_executable=docker_executable,
            )
    except BudgetExhausted as exc:
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.BUDGET_EXHAUSTED,
            detail=str(exc),
        )
    except (OSError, SandboxError):
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.EXECUTION_ERROR,
            detail="could not stage or execute the sandbox invocation",
        )
    return _classify_sandbox_result(
        result,
        target=target,
        argument=argument,
        value=value,
        expected_bool=expected_bool,
    )


def _classify_replay(
    initial: BoundaryObservation, replay: BoundaryObservation
) -> ReplayStatus:
    if not replay.is_complete:
        if replay.status in {
            ObservationStatus.NON_BOOLEAN,
            ObservationStatus.CALL_EXCEPTION,
        }:
            return ReplayStatus.DISAGREED
        return ReplayStatus.INCOMPLETE
    if (
        replay.status is ObservationStatus.MISMATCH
        and replay.value == initial.value
        and replay.expected_bool is initial.expected_bool
        and replay.observed_bool is initial.observed_bool
    ):
        return ReplayStatus.CONFIRMED
    return ReplayStatus.DISAGREED


def run_boundary_witness(
    *,
    source: str,
    plan: StructuredTestPlan,
    approved_interface: PublicFunction,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
    runner: SandboxRunner = run_sandbox,
    staged: StagedSources | None = None,
) -> BoundaryWitnessResult:
    """Run in-bounds boundary inputs in the sandbox and replay mismatches.

    The caller must supply *source* read from a committed Git revision and an
    already-validated version 1 ``StructuredTestPlan``. Source is staged into a
    fresh temporary directory per sandbox call and is never imported on host.
    """
    if type(source) is not str:
        raise ValueError("source must be a string")
    if staged is not None and type(staged) is not StagedSources:
        raise ValueError("staged must be StagedSources or None")
    _validate_plan_and_interface(plan, approved_interface)

    target = plan.target
    argument = plan.input_strategy.argument
    cases: list[BoundaryWitnessCase] = []
    for value, expected_bool in _boundary_points(plan):
        initial = _run_single_point(
            source=source,
            target=target,
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            image=image,
            limits=limits,
            docker_executable=docker_executable,
            runner=runner,
            staged=staged,
        )
        if initial.status is ObservationStatus.MISMATCH:
            replay = _run_single_point(
                source=source,
                target=target,
                argument=argument,
                value=value,
                expected_bool=expected_bool,
                image=image,
                limits=limits,
                docker_executable=docker_executable,
                runner=runner,
                staged=staged,
            )
            replay_status = _classify_replay(initial, replay)
            cases.append(
                BoundaryWitnessCase(
                    initial=initial,
                    replay_status=replay_status,
                    replay=replay,
                )
            )
        else:
            cases.append(BoundaryWitnessCase(initial=initial))

    return BoundaryWitnessResult(
        target=target,
        argument=argument,
        threshold=plan.assertion.threshold,
        minimum=plan.input_strategy.minimum,
        maximum=plan.input_strategy.maximum,
        cases=tuple(cases),
    )
