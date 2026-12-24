"""Tests for deterministic temporary base/head regression probes."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from src.specoracle.verify import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
)
from src.specoracle.verify import regression_probe as probe
from src.specoracle.verify.staging import StagedSources

FIXTURE_ROOT = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "phase1_shipping"
)
MARKER = "SPECORACLE_REGRESSION_PROBE:"
_HARNESS_NAME = "_specoracle_regression_probe.py"
_WORKER_NAME = "_specoracle_regression_worker.py"
_EVALUATOR_NAME = "_specoracle_regression_evaluator.py"
_FAKE_IMAGE_ID = "sha256:" + "a" * 64


@pytest.fixture(autouse=True)
def deterministic_image_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        probe, "_resolve_image_id", lambda image, executable="docker": _FAKE_IMAGE_ID
    )


def _marker(payload: Mapping[str, object]) -> str:
    return MARKER + json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _result(
    request: str,
    status: str,
    *,
    extra: Mapping[str, object] | None = None,
    exit_code: int = 0,
    stdout: str = "",
    stderr: str = "",
    stderr_override: str | None = None,
    stdout_override: str | None = None,
    timed_out: bool = False,
    cleanup_error: str | None = None,
    stdout_truncated: bool = False,
    stderr_truncated: bool = False,
) -> SandboxResult:
    payload: dict[str, object] = {"version": 1, "request": request, "status": status}
    if extra:
        payload.update(extra)
    output_lines = [stdout] if stdout else []
    output_lines.append(_marker(payload))
    return SandboxResult(
        exit_code=None if timed_out else exit_code,
        timed_out=timed_out,
        stdout=stdout_override
        if stdout_override is not None
        else "\n".join(output_lines) + "\n",
        stderr=stderr_override if stderr_override is not None else stderr,
        duration_seconds=0.01,
        container_name="specoracle-probe-test",
        cleanup_error=cleanup_error,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
    )


def _returned(request: str, value: object) -> SandboxResult:
    return _result(request, "return", extra={"value": _canonical(value)})


def _raised(
    request: str, exception_type: str, exception_message: str | None = None
) -> SandboxResult:
    extra: dict[str, object] = {"exception_type": exception_type}
    if exception_message is not None:
        extra["exception_message"] = exception_message
    return _result(request, "exception", extra=extra)


@dataclass(frozen=True)
class CallRecord:
    command: Sequence[str]
    files: Mapping[str, Path]
    sources: Mapping[str, str]
    source_root: Path | None
    image: str
    limits: SandboxLimits
    docker_executable: str
    harness: str
    worker: str
    evaluator: str
    request: str


class FakeRunner:
    """Deterministic stand-in that never imports staged source on the host."""

    def __init__(
        self,
        responses: Sequence[
            SandboxResult | BaseException | Callable[[CallRecord], SandboxResult]
        ],
    ) -> None:
        self.responses = list(responses)
        self.calls: list[CallRecord] = []

    def __call__(
        self,
        command: Sequence[str],
        *,
        files: Mapping[str, Path] | None = None,
        source_root: Path | None = None,
        image: str = DEFAULT_IMAGE,
        limits: SandboxLimits = SandboxLimits(),
        docker_executable: str = "docker",
    ) -> SandboxResult:
        staged = dict(files or {})
        harness_path = staged[_HARNESS_NAME]
        harness_text = harness_path.read_text(encoding="utf-8")
        worker_text = staged[_WORKER_NAME].read_text(encoding="utf-8")
        evaluator_text = staged[_EVALUATOR_NAME].read_text(encoding="utf-8")
        match = re.search(r"^_REQUEST = '([0-9a-f]{16})'$", harness_text, re.MULTILINE)
        assert match is not None
        record = CallRecord(
            command=command,
            files=staged,
            sources={
                name: path.read_text(encoding="utf-8") for name, path in staged.items()
            },
            source_root=source_root,
            image=image,
            limits=limits,
            docker_executable=docker_executable,
            harness=harness_text,
            worker=worker_text,
            evaluator=evaluator_text,
            request=match.group(1),
        )
        response = self.responses[len(self.calls)]
        self.calls.append(record)
        if isinstance(response, BaseException):
            raise response
        if callable(response):
            return response(record.request)
        return response


_SIMPLE_BASE = {"impl.py": "def probe(x):\n    return x\n"}
_SIMPLE_HEAD = {"impl.py": "def probe(x):\n    return x + 1\n"}
_SIMPLE_TARGET = "impl.probe"
_SIMPLE_CASE = probe.ProbeCase.from_json({"case_id": "c1", "args": [1]})


def _run_simple(
    responses: Sequence[
        SandboxResult | BaseException | Callable[[CallRecord], SandboxResult]
    ],
    *,
    base: Mapping[str, str] | None = None,
    head: Mapping[str, str] | None = None,
    cases: Sequence[probe.ProbeCase | Mapping[str, object] | str] | None = None,
    target: str = _SIMPLE_TARGET,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    repeat_differences: int = 1,
) -> tuple[probe.ProbeReport, FakeRunner]:
    runner = FakeRunner(responses)
    report = probe.run_regression_probes(
        base=_SIMPLE_BASE if base is None else base,
        head=_SIMPLE_HEAD if head is None else head,
        cases=(_SIMPLE_CASE,) if cases is None else cases,
        target=target,
        image=image,
        limits=limits,
        docker_executable="docker-test",
        runner=runner,
        repeat_differences=repeat_differences,
    )
    return report, runner


def test_normalization_canonicalizes_json_structure_and_distinguishes_types() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "nested",
            "args": [{"b": 2, "a": [True, 1, 1.5, None]}],
            "kwargs": {"flag": False},
        }
    )
    values = [
        {"a": [True, 1, 1.5, None], "b": 2},
        {"b": 2, "a": [True, 1, 1.5, None]},
    ]
    runner = FakeRunner(
        [lambda request: _returned(request, value) for value in values] * 2
    )
    sources = {"impl.py": "def probe(x, flag=False):\n    return x\n"}
    report = probe.run_regression_probes(
        base=sources,
        head=sources,
        cases=[case],
        target=_SIMPLE_TARGET,
        runner=runner,
    )

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.STABLE_AGREEMENT
    assert result.base is not None and result.base.outcome is not None
    assert result.head is not None and result.head.outcome is not None
    assert result.base.outcome.value == _canonical(values[0])
    assert result.as_json()["kwargs"] == {"flag": False}


def test_normalization_distinguishes_bool_from_int_and_return_from_exception() -> None:
    cases = [
        probe.ProbeCase.from_json({"case_id": "bool-vs-int", "args": [1]}),
        probe.ProbeCase.from_json(
            {
                "case_id": "expected-exception",
                "args": [1],
                "expected": {"kind": "exception", "exception_type": "ValueError"},
            }
        ),
    ]
    responses = [
        lambda request: _returned(request, True),
        lambda request: _returned(request, 1),
        lambda request: _returned(request, True),
        lambda request: _returned(request, 1),
        lambda request: _returned(request, 1),
        lambda request: _raised(request, "ValueError"),
        lambda request: _returned(request, 1),
        lambda request: _raised(request, "ValueError"),
    ]
    report, _ = _run_simple(responses, cases=cases)

    assert report.cases[0].classification is probe.ProbeClassification.STABLE_REGRESSION
    assert report.cases[0].base is not None and report.cases[0].base.outcome is not None
    assert report.cases[0].head is not None and report.cases[0].head.outcome is not None
    assert report.cases[0].base.outcome.value == "true"
    assert report.cases[0].head.outcome.value == "1"
    assert report.cases[1].classification is probe.ProbeClassification.INTENDED_CHANGE
    assert report.cases[1].head is not None and report.cases[1].head.outcome is not None
    assert report.cases[1].head.outcome.exception_type == "ValueError"


def test_exception_messages_are_normalized_and_compared() -> None:
    responses = [
        lambda request: _raised(request, "ValueError", "too small"),
        lambda request: _raised(request, "ValueError", "too large"),
    ] * 2
    report, _ = _run_simple(responses)

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.STABLE_REGRESSION
    assert result.base is not None and result.base.outcome is not None
    assert result.head is not None and result.head.outcome is not None
    assert result.base.outcome.exception_message == "too small"
    assert result.head.outcome.exception_message == "too large"

    expected = probe.ProbeOutcome.from_json(
        {
            "kind": "exception",
            "exception_type": "ValueError",
            "exception_message": "bad\r\nvalue",
        }
    )
    assert expected.exception_message == "bad\nvalue"


def test_base_and_head_run_separately_with_identical_sandbox_settings() -> None:
    limits = SandboxLimits(timeout_seconds=7.0, cpus=0.25, memory="128m", pids=16)
    responses = [lambda request: _returned(request, False)] * 2
    report, runner = _run_simple(
        responses,
        cases=[probe.ProbeCase.from_json({"case_id": "agree", "args": [5]})],
        image="python:3.12-slim",
        limits=limits,
    )

    assert report.complete is True
    assert len(runner.calls) == 2
    first, second = runner.calls
    assert first.command == [
        "env",
        "PYTHONHASHSEED=0",
        "python",
        "-P",
        "-B",
        f"/work/{_HARNESS_NAME}",
    ]
    assert second.command == first.command
    assert first.image == second.image == _FAKE_IMAGE_ID
    assert report.image_id == _FAKE_IMAGE_ID
    assert first.limits == second.limits == limits
    assert first.docker_executable == second.docker_executable == "docker-test"
    assert first.source_root != second.source_root
    assert first.request == second.request
    assert first.sources["impl.py"] == _SIMPLE_BASE["impl.py"]
    assert second.sources["impl.py"] == _SIMPLE_HEAD["impl.py"]


def test_ticket_violation_exposed_even_when_base_and_head_agree() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "boundary-50",
            "args": [50],
            "expected": {"kind": "return", "value": True},
        }
    )
    responses = [lambda request: _returned(request, False)] * 4
    report, runner = _run_simple(responses, cases=[case])

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.TICKET_VIOLATION
    assert result.stable_difference is False
    assert result.ticket_violation is True
    assert result.is_regression is False
    assert result in report.ticket_violations
    assert report.confirmed_regressions == ()
    assert len(runner.calls) == 4
    assert report.as_json()["cases"][0]["ticket_violation"] is True
    assert report.as_json()["cases"][0]["args"] == [50]


def test_intended_change_suppresses_regression_alarm() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "boundary-51",
            "args": [51],
            "expected": {"kind": "return", "value": True},
        }
    )
    responses = [
        lambda request: _returned(request, False),
        lambda request: _returned(request, True),
    ] * 2
    report, _ = _run_simple(responses, cases=[case])

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.INTENDED_CHANGE
    assert result.stable_difference is True
    assert result.ticket_violation is False
    assert result.is_regression is False
    assert result in report.intended_changes
    assert report.confirmed_regressions == ()


def test_deliberately_regressed_head_is_confirmed_stable_regression() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "preserved-120",
            "args": [120],
            "expected": {"kind": "return", "value": True},
        }
    )
    responses = [
        lambda request: _returned(request, True),
        lambda request: _returned(request, False),
    ] * 2
    report, _ = _run_simple(responses, cases=[case])

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.STABLE_REGRESSION
    assert result.stable_difference is True
    assert result.ticket_violation is True
    assert result.is_regression is True
    assert result in report.confirmed_regressions
    assert result in report.ticket_violations


def test_unexplained_difference_without_expected_is_stable_regression() -> None:
    responses = [
        lambda request: _returned(request, "old"),
        lambda request: _returned(request, "new"),
    ] * 2
    report, _ = _run_simple(responses)

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.STABLE_REGRESSION
    assert result.expected is None
    assert result.ticket_violation is False
    assert result.is_regression is True


def test_stable_agreement_summary_and_report_json() -> None:
    responses = [lambda request: _returned(request, None)] * 2
    report, _ = _run_simple(responses)

    assert report.complete is True
    assert report.summary()["stable_agreement"] == 1
    assert report.summary()["stable_regression"] == 0
    assert report.as_json() == {
        "target": _SIMPLE_TARGET,
        "image": DEFAULT_IMAGE,
        "image_id": _FAKE_IMAGE_ID,
        "seeds": {"python_hash_seed": 0, "random_seed": 0},
        "complete": True,
        "summary": report.summary(),
        "cases": [report.cases[0].as_json()],
    }


def test_resolved_image_id_is_reused_for_base_head_and_repeats() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "pinned",
            "args": [1],
            "expected": {"kind": "return", "value": True},
        }
    )
    runner = FakeRunner(
        [
            lambda request: _returned(request, False),
            lambda request: _returned(request, True),
            lambda request: _returned(request, False),
            lambda request: _returned(request, True),
        ]
    )
    report = probe.run_regression_probes(
        base=_SIMPLE_BASE,
        head=_SIMPLE_HEAD,
        cases=[case],
        target=_SIMPLE_TARGET,
        image="mutable:latest",
        runner=runner,
    )

    assert report.image == "mutable:latest"
    assert report.image_id == _FAKE_IMAGE_ID
    assert len(runner.calls) == 4
    assert all(call.image == _FAKE_IMAGE_ID for call in runner.calls)


def test_unresolved_image_identity_fails_incomplete_without_docker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        probe, "_resolve_image_id", lambda image, executable="docker": None
    )
    runner = FakeRunner([])
    report = probe.run_regression_probes(
        base=_SIMPLE_BASE,
        head=_SIMPLE_HEAD,
        cases=[_SIMPLE_CASE],
        target=_SIMPLE_TARGET,
        image="unpinned:latest",
        runner=runner,
    )

    assert runner.calls == []
    assert report.image_id is None
    assert report.complete is False
    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.EXECUTION_FAILURE
    assert "immutable image identity" in (result.detail or "")


def test_missing_base_callable_is_incompatible_without_docker() -> None:
    responses: list[SandboxResult] = []
    report, runner = _run_simple(
        responses, base={"impl.py": "def other(x):\n    return x\n"}
    )

    assert runner.calls == []
    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.INCOMPATIBLE
    assert result.pairs == ()
    assert "does not define callable" in (result.detail or "")
    assert result.is_regression is False
    assert report.complete is False


def test_missing_head_callable_is_incompatible_without_docker() -> None:
    responses: list[SandboxResult] = []
    report, runner = _run_simple(
        responses, head={"impl.py": "def other(x):\n    return x\n"}
    )

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert report.confirmed_regressions == ()


def test_incompatible_required_signature_is_rejected_before_docker() -> None:
    cases = [probe.ProbeCase.from_json({"case_id": "c1", "args": [1]})]
    report, runner = _run_simple(
        [],
        head={"impl.py": "def probe(x, mode, extra):\n    return x\n"},
        cases=cases,
    )

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert "missing required argument" in (report.cases[0].detail or "")


def test_positional_only_argument_cannot_be_supplied_by_keyword() -> None:
    case = probe.ProbeCase.from_json({"case_id": "posonly-keyword", "kwargs": {"x": 1}})
    source = {"impl.py": "def probe(x, /):\n    return x\n"}
    report, runner = _run_simple([], base=source, head=source, cases=[case])

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert "unknown keyword arguments" in (report.cases[0].detail or "")


def test_positional_only_name_can_be_captured_by_var_keyword() -> None:
    case = probe.ProbeCase.from_json({"case_id": "posonly-extra", "kwargs": {"x": 2}})
    source = {"impl.py": "def probe(x=1, /, **kwargs):\n    return kwargs\n"}
    report, runner = _run_simple(
        [lambda request: _returned(request, {"x": 2})] * 2,
        base=source,
        head=source,
        cases=[case],
    )

    assert len(runner.calls) == 2
    assert report.cases[0].classification is probe.ProbeClassification.STABLE_AGREEMENT


def test_added_optional_parameter_stays_call_compatible() -> None:
    responses = [
        lambda request: _returned(request, 1),
        lambda request: _returned(request, 1),
    ]
    report, runner = _run_simple(
        responses,
        head={"impl.py": "def probe(x, mode='fast'):\n    return x\n"},
    )

    assert len(runner.calls) == 2
    assert report.cases[0].classification is probe.ProbeClassification.STABLE_AGREEMENT


def test_async_callable_is_incompatible_before_docker() -> None:
    report, runner = _run_simple(
        [],
        head={"impl.py": "async def probe(x):\n    return x\n"},
    )

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert "async callable" in (report.cases[0].detail or "")


@pytest.mark.parametrize(
    "bad_path",
    ["../escape.py", "/abs.py", "pkg/CON.py", "pkg/../bad.py", "pkg\\bad.py"],
)
def test_invalid_package_path_rejected_before_docker(bad_path: str) -> None:
    with pytest.raises(probe.ProbeValidationError):
        _run_simple([], base={bad_path: "def probe(x):\n    return x\n"})


def test_unsupported_dependency_rejected_before_docker() -> None:
    with pytest.raises(probe.ProbeValidationError):
        _run_simple(
            [],
            head={"impl.py": "import requests\ndef probe(x):\n    return requests\n"},
        )


def test_reserved_harness_path_is_rejected_before_docker() -> None:
    with pytest.raises(probe.ProbeValidationError):
        _run_simple([], base={_HARNESS_NAME: "def probe(x):\n    return x\n"})
    with pytest.raises(probe.ProbeValidationError):
        _run_simple([], base={_WORKER_NAME: "def probe(x):\n    return x\n"})
    with pytest.raises(probe.ProbeValidationError):
        _run_simple([], base={_EVALUATOR_NAME: "def probe(x):\n    return x\n"})


def test_unstable_difference_is_not_a_confirmed_regression() -> None:
    responses = [
        lambda request: _returned(request, False),
        lambda request: _returned(request, True),
        lambda request: _returned(request, True),
        lambda request: _returned(request, False),
    ]
    report, runner = _run_simple(responses)

    assert len(runner.calls) == 4
    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.UNSTABLE
    assert result.is_regression is False
    assert report.confirmed_regressions == ()
    assert report.complete is False


def test_unstable_expected_mismatch_is_not_a_ticket_violation() -> None:
    case = probe.ProbeCase.from_json(
        {
            "case_id": "flaky",
            "args": [1],
            "expected": {"kind": "return", "value": True},
        }
    )
    responses = [
        lambda request: _returned(request, False),
        lambda request: _returned(request, False),
        lambda request: _returned(request, False),
        lambda request: _returned(request, True),
    ]
    report, _ = _run_simple(responses, cases=[case])

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.UNSTABLE
    assert result.ticket_violation is False
    assert report.ticket_violations == ()


@pytest.mark.parametrize(
    "failure",
    [
        lambda request: _result(request, "return", timed_out=True),
        lambda request: _result(request, "return", cleanup_error="docker rm failed"),
        lambda request: _result(request, "return", exit_code=137),
        lambda request: _result(request, "return", stdout_truncated=True),
        lambda request: _result(request, "return", stderr_truncated=True),
        lambda request: SandboxResult(0, False, "", "", 0.01, "c"),
        lambda request: _result(
            request,
            "return",
            stdout_override=_marker(
                {"version": 1, "request": request, "status": "return", "value": "true"}
            )
            + "\n"
            + _marker(
                {"version": 1, "request": request, "status": "return", "value": "true"}
            )
            + "\n",
        ),
        lambda request: _result(
            request,
            "return",
            stdout_override=_marker(
                {
                    "version": 1,
                    "request": request,
                    "status": "return",
                    "value": '{"b":1,"a":2}',
                }
            )
            + "\n",
        ),
        lambda request: _result(
            request,
            "return",
            stdout_override=_marker(
                {"version": 1, "request": "wrong", "status": "return", "value": "1"}
            )
            + "\n",
        ),
        lambda request: _result(request, "unknown"),
        SandboxError("docker executable not found"),
        OSError("temporary directory unavailable"),
    ],
)
def test_incomplete_observations_are_execution_failures(failure: object) -> None:
    responses = [
        lambda request: _returned(request, 1),
        failure,
        lambda request: _returned(request, 1),
        failure,
    ]
    report, _ = _run_simple(responses)

    result = report.cases[0]
    assert result.classification is probe.ProbeClassification.EXECUTION_FAILURE
    assert result.is_regression is False
    assert report.complete is False


def test_unsupported_return_is_an_incomplete_execution_failure() -> None:
    responses = [
        lambda request: _result(
            request,
            "unsupported_return",
            extra={"return_type": "set"},
        )
    ] * 2
    report, _ = _run_simple(responses)

    assert report.cases[0].classification is probe.ProbeClassification.EXECUTION_FAILURE
    assert "not JSON-normalizable" in (report.cases[0].detail or "")
    assert report.complete is False


def test_malformed_json_case_and_expected_are_rejected() -> None:
    with pytest.raises(probe.ProbeValidationError):
        probe.ProbeCase.from_json('{"case_id": "a", "case_id": "b"}')
    with pytest.raises(probe.ProbeValidationError):
        probe.ProbeCase.from_json({"case_id": "a", "expected": {"kind": "return"}})
    with pytest.raises(probe.ProbeValidationError):
        probe.ProbeCase.from_json({"case_id": "a", "args": [float("nan")]})
    with pytest.raises(probe.ProbeValidationError):
        probe.ProbeCase.from_json({"case_id": "a", "args": [{1: "bad"}]})
    with pytest.raises(probe.ProbeValidationError):
        probe.ProbeCase.from_json({"case_id": "a", "args": [object()]})


@pytest.mark.parametrize(
    "kwargs",
    [
        {"target": "impl"},
        {"target": "impl.probe", "repeat_differences": 0},
        {"target": "impl.probe", "image": ""},
        {"target": "impl.probe", "limits": "not-limits"},
        {"target": "impl.probe", "docker_executable": ""},
    ],
)
def test_invalid_engine_arguments_are_rejected(kwargs: dict[str, object]) -> None:
    params: dict[str, object] = {
        "base": _SIMPLE_BASE,
        "head": _SIMPLE_HEAD,
        "cases": [_SIMPLE_CASE],
        "runner": FakeRunner([]),
    }
    params.update(kwargs)
    with pytest.raises(probe.ProbeValidationError):
        probe.run_regression_probes(**params)  # type: ignore[arg-type]


def test_duplicate_case_ids_are_rejected() -> None:
    with pytest.raises(probe.ProbeValidationError, match="duplicate case_id"):
        _run_simple([], cases=[_SIMPLE_CASE, _SIMPLE_CASE])


def test_stderr_marker_from_evaluated_code_is_not_accepted() -> None:
    fake = _marker(
        {
            "version": 1,
            "request": "0000000000000000",
            "status": "return",
            "value": "true",
        }
    )
    result = SandboxResult(0, False, "", fake, 0.01, "c")

    observation = probe._parse_observation(
        result, '{"args":[],"kwargs":{}}', "0000000000000000"
    )

    assert observation.status is probe.ObservationStatus.MISSING_OUTPUT


def test_call_json_preserves_keyword_and_nested_mapping_order() -> None:
    case = probe.ProbeCase(
        "ordered",
        kwargs={"second": {"z": 1, "a": 2}, "first": 3},
    )
    runner = FakeRunner([lambda request: _returned(request, True)] * 2)
    sources = {"impl.py": "def probe(**kwargs):\n    return True\n"}

    probe.run_regression_probes(
        base=sources,
        head=sources,
        cases=[case],
        target=_SIMPLE_TARGET,
        runner=runner,
    )

    call_literal = re.search(r"call = json.loads\('(.+)'\)", runner.calls[0].evaluator)
    assert call_literal is not None
    assert '"second":{"z":1,"a":2},"first":3' in call_literal.group(1)
    assert runner.calls[0].command[:4] == ["env", "PYTHONHASHSEED=0", "python", "-P"]
    assert "random.seed(0)" in runner.calls[0].evaluator
    assert "subprocess.run" in runner.calls[0].harness
    assert "-P" in runner.calls[0].command
    assert "-P" in runner.calls[0].harness
    assert "-P" in runner.calls[0].worker
    assert runner.calls[0].request not in runner.calls[0].evaluator
    assert "_REQUEST" not in runner.calls[0].evaluator


def test_duplicate_target_definitions_are_incompatible_before_docker() -> None:
    source = (
        "def probe(x):\n    return x\ndef probe(x, required):\n    return required\n"
    )
    report, runner = _run_simple([], base={"impl.py": source})

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert "more than once" in (report.cases[0].detail or "")


def test_nested_helper_local_assignment_is_not_a_module_rebind() -> None:
    source = {
        "impl.py": (
            "def probe(x):\n    return x\n\n"
            "def helper():\n    probe = 3\n    return probe\n"
        )
    }
    runner = FakeRunner([lambda request: _returned(request, 1)] * 2)

    report = probe.run_regression_probes(
        base=source,
        head=source,
        target=_SIMPLE_TARGET,
        cases=[_SIMPLE_CASE],
        runner=runner,
    )

    assert len(runner.calls) == 2
    assert report.cases[0].classification is probe.ProbeClassification.STABLE_AGREEMENT


def test_decorated_target_is_incompatible_before_docker() -> None:
    source = "def identity(function):\n    return function\n@identity\ndef probe(x):\n    return x\n"
    report, runner = _run_simple([], base={"impl.py": source})

    assert runner.calls == []
    assert report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    assert "decorates target" in (report.cases[0].detail or "")


def docker_available() -> bool:
    try:
        completed = subprocess.run(
            ["docker", "info"], capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def require_docker() -> None:
    if not docker_available():
        pytest.skip("Docker engine is unavailable")
    inspected = subprocess.run(
        ["docker", "image", "inspect", DEFAULT_IMAGE],
        capture_output=True,
        timeout=15,
        check=False,
    )
    if inspected.returncode != 0:
        pytest.skip(f"Docker image {DEFAULT_IMAGE!r} is unavailable")


def _fixture_sources(relative_path: str) -> StagedSources:
    return StagedSources(
        module="shipping",
        target_path="shipping.py",
        files=(
            ("shipping.py", (FIXTURE_ROOT / relative_path).read_text(encoding="utf-8")),
        ),
        layout="flat",
    )


def test_integration_shipping_fixture_phase4_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_docker()
    from src.specoracle.verify import sandbox as sandbox_module

    monkeypatch.setattr(probe, "_resolve_image_id", sandbox_module._resolve_image_id)
    base = _fixture_sources("base/shipping.py")
    buggy = _fixture_sources("head_buggy/shipping.py")
    corrected = _fixture_sources("head_corrected/shipping.py")
    regressed = probe.ProbeSources.from_mapping(
        {
            "shipping.py": (
                '"""Synthetic head with a deliberate loss at 120."""\n\n'
                + "def qualifies(total: int) -> bool:\n"
                + "    return total >= 50 and total != 120\n"
            )
        }
    )
    cases = [
        probe.ProbeCase.from_json(
            {
                "case_id": "boundary-50",
                "args": [50],
                "expected": {"kind": "return", "value": True},
            }
        ),
        probe.ProbeCase.from_json(
            {
                "case_id": "boundary-51",
                "args": [51],
                "expected": {"kind": "return", "value": True},
            }
        ),
        probe.ProbeCase.from_json(
            {
                "case_id": "preserved-120",
                "args": [120],
                "expected": {"kind": "return", "value": True},
            }
        ),
    ]
    kwargs = {
        "target": "shipping.qualifies",
        "cases": cases,
        "limits": SandboxLimits(timeout_seconds=15.0),
    }

    buggy_report = probe.run_regression_probes(base=base, head=buggy, **kwargs)
    assert buggy_report.image_id == sandbox_module._resolve_image_id(DEFAULT_IMAGE)
    assert buggy_report.image_id is not None
    assert buggy_report.image_id.startswith("sha256:")
    by_id = {case.case_id: case for case in buggy_report.cases}
    assert (
        by_id["boundary-50"].classification
        is probe.ProbeClassification.TICKET_VIOLATION
    )
    assert (
        by_id["boundary-51"].classification is probe.ProbeClassification.INTENDED_CHANGE
    )
    assert (
        by_id["preserved-120"].classification
        is probe.ProbeClassification.STABLE_AGREEMENT
    )
    assert buggy_report.confirmed_regressions == ()
    assert by_id["boundary-50"] in buggy_report.ticket_violations
    assert len(by_id["boundary-50"].pairs) == 2

    corrected_report = probe.run_regression_probes(base=base, head=corrected, **kwargs)
    corrected_by_id = {case.case_id: case for case in corrected_report.cases}
    assert (
        corrected_by_id["boundary-50"].classification
        is probe.ProbeClassification.INTENDED_CHANGE
    )
    assert (
        corrected_by_id["boundary-51"].classification
        is probe.ProbeClassification.INTENDED_CHANGE
    )
    assert corrected_report.confirmed_regressions == ()
    assert corrected_report.ticket_violations == ()
    assert corrected_report.complete is True

    regressed_report = probe.run_regression_probes(base=base, head=regressed, **kwargs)
    regressed_by_id = {case.case_id: case for case in regressed_report.cases}
    assert (
        regressed_by_id["preserved-120"].classification
        is probe.ProbeClassification.STABLE_REGRESSION
    )
    assert regressed_by_id["preserved-120"].is_regression is True
    assert regressed_by_id["preserved-120"].ticket_violation is True
    assert len(regressed_by_id["preserved-120"].pairs) == 2
    assert (
        regressed_by_id["boundary-50"].classification
        is probe.ProbeClassification.INTENDED_CHANGE
    )
    assert (
        regressed_by_id["boundary-51"].classification
        is probe.ProbeClassification.INTENDED_CHANGE
    )

    marker_source = probe.ProbeSources.from_mapping(
        {
            "shipping.py": (
                "import sys\n\n"
                "def qualifies(total: int) -> bool:\n"
                "    print('SPECORACLE_REGRESSION_PROBE: forged', file=sys.stderr)\n"
                "    return total >= 50\n"
            )
        }
    )
    marker_report = probe.run_regression_probes(
        base=marker_source,
        head=marker_source,
        target="shipping.qualifies",
        cases=[probe.ProbeCase.from_json({"case_id": "marker", "args": [50]})],
        limits=SandboxLimits(timeout_seconds=15.0),
    )
    assert marker_report.complete is True
    assert (
        marker_report.cases[0].classification
        is probe.ProbeClassification.STABLE_AGREEMENT
    )

    import_failure = probe.ProbeSources.from_mapping(
        {
            "shipping.py": (
                "raise RuntimeError('module import failed')\n\n"
                "def qualifies(total: int) -> bool:\n"
                "    return total >= 50\n"
            )
        }
    )
    import_report = probe.run_regression_probes(
        base=base,
        head=import_failure,
        target="shipping.qualifies",
        cases=[probe.ProbeCase.from_json({"case_id": "import-error", "args": [50]})],
        limits=SandboxLimits(timeout_seconds=15.0),
    )
    assert import_report.complete is False
    assert (
        import_report.cases[0].classification
        is probe.ProbeClassification.EXECUTION_FAILURE
    )

    positional_only = probe.ProbeSources.from_mapping(
        {"shipping.py": ("def qualifies(total=1, /, **kwargs):\n    return kwargs\n")}
    )
    positional_case = probe.ProbeCase.from_json(
        {"case_id": "posonly-keyword-capture", "kwargs": {"total": 2}}
    )
    positional_report = probe.run_regression_probes(
        base=positional_only,
        head=positional_only,
        target="shipping.qualifies",
        cases=[positional_case],
        limits=SandboxLimits(timeout_seconds=15.0),
    )
    assert positional_report.complete is True
    assert (
        positional_report.cases[0].classification
        is probe.ProbeClassification.STABLE_AGREEMENT
    )
    assert positional_report.cases[0].base.outcome is not None
    assert positional_report.cases[0].base.outcome.value == '{"total":2}'

    rebound = probe.ProbeSources.from_mapping(
        {
            "shipping.py": (
                "def qualifies(total: int) -> bool:\n"
                "    return total >= 50\n\n"
                "match 123:\n"
                "    case qualifies:\n"
                "        pass\n"
            )
        }
    )
    rebound_report = probe.run_regression_probes(
        base=base,
        head=rebound,
        target="shipping.qualifies",
        cases=[probe.ProbeCase.from_json({"case_id": "rebound", "args": [50]})],
        limits=SandboxLimits(timeout_seconds=15.0),
    )
    assert rebound_report.complete is False
    assert (
        rebound_report.cases[0].classification is probe.ProbeClassification.INCOMPATIBLE
    )


def test_staged_sources_with_nested_qualified_target() -> None:
    base = StagedSources(
        module="pkg.mod",
        target_path="pkg/mod.py",
        files=(
            ("pkg/__init__.py", ""),
            ("pkg/mod.py", "def qualifies(total):\n    return total >= 100\n"),
        ),
        layout="package",
    )
    head = StagedSources(
        module="pkg.mod",
        target_path="pkg/mod.py",
        files=(
            ("pkg/__init__.py", ""),
            ("pkg/mod.py", "def qualifies(total):\n    return total >= 50\n"),
        ),
        layout="package",
    )
    case = probe.ProbeCase.from_json(
        {
            "case_id": "boundary-50",
            "args": [50],
            "expected": {"kind": "return", "value": True},
        }
    )
    runner = FakeRunner(
        [
            lambda request: _returned(request, False),
            lambda request: _returned(request, True),
        ]
        * 2
    )
    limits = SandboxLimits(timeout_seconds=12.0)
    report = probe.run_regression_probes(
        base=base,
        head=head,
        cases=[case],
        target="pkg.mod.qualifies",
        image="python:3.12-slim",
        limits=limits,
        runner=runner,
    )

    assert report.cases[0].classification is probe.ProbeClassification.INTENDED_CHANGE
    assert all(call.image == _FAKE_IMAGE_ID for call in runner.calls)
    assert all(call.limits == limits for call in runner.calls)
    assert all("pkg/mod.py" in call.sources for call in runner.calls)
