"""Deterministic temporary base/head regression probes in the restricted sandbox.

The trusted caller supplies committed Git source text for a base and a head
revision, a fixed set of JSON probe cases, and an optional reviewer-approved
expected outcome per case. Package paths and interface compatibility are
validated before Docker is invoked. Source is never imported or executed on
the host; each base and head observation runs separately inside
``run_sandbox`` with identical image and limits.

Normalized return values are canonical JSON strings and exceptions are bounded
class names. A differing observation is repeated with fresh staging before it
can become a confirmed difference. The base output is never treated as the
specification: an expected outcome must come from reviewer-approved ticket
evidence.
"""

from __future__ import annotations

import ast
import hashlib
import json
import keyword
import math
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, cast

from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    _resolve_image_id,
    _validate_staged_path,
    run_sandbox,
)
from .staging import (
    StagedSources,
    StagingError,
    module_index,
    validate_module_name,
    validate_package_sources,
)

_MARKER = "SPECORACLE_REGRESSION_PROBE:"
_HARNESS_NAME = "_specoracle_regression_probe.py"
_WORKER_NAME = "_specoracle_regression_worker.py"
_EVALUATOR_NAME = "_specoracle_regression_evaluator.py"
_MAX_ID_LENGTH = 128
_MAX_TYPE_NAME_LENGTH = 128
_MAX_DETAIL_LENGTH = 512
_MAX_EXCEPTION_MESSAGE_LENGTH = 512
_MAX_CASES = 100
_MAX_ARGS = 32
_MAX_JSON_DEPTH = 16
_MAX_COLLECTION_ITEMS = 512
_MAX_JSON_CHARS = 65536
_MAX_REPEATS = 5
_PYTHON_HASH_SEED = 0
_RANDOM_SEED = 0
_CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_EXCEPTION_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ProbeValidationError(ValueError):
    """Raised when probe inputs or package paths are invalid before Docker."""


class ProbeOutcomeKind(str, Enum):
    """Kind of a normalized callable outcome."""

    RETURN = "return"
    EXCEPTION = "exception"


class ObservationStatus(str, Enum):
    """Status of one sandbox observation."""

    OK = "ok"
    TIMEOUT = "timeout"
    CLEANUP_ERROR = "cleanup_error"
    NONZERO_EXIT = "nonzero_exit"
    STDOUT_TRUNCATED = "stdout_truncated"
    STDERR_TRUNCATED = "stderr_truncated"
    MISSING_OUTPUT = "missing_output"
    DUPLICATE_OUTPUT = "duplicate_output"
    MALFORMED_OUTPUT = "malformed_output"
    UNSUPPORTED_RETURN = "unsupported_return"
    EXECUTION_ERROR = "execution_error"


class ProbeClassification(str, Enum):
    """Classification of one case after base/head observations and repeats."""

    STABLE_AGREEMENT = "stable_agreement"
    TICKET_VIOLATION = "ticket_violation"
    INTENDED_CHANGE = "intended_change"
    STABLE_REGRESSION = "stable_regression"
    INCOMPATIBLE = "incompatible"
    UNSTABLE = "unstable"
    EXECUTION_FAILURE = "execution_failure"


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


@dataclass(frozen=True)
class ProbeOutcome:
    """Normalized return value or raised exception of one probe call."""

    kind: ProbeOutcomeKind
    value: str | None = None
    exception_type: str | None = None
    exception_message: str | None = None

    def as_json(self) -> dict[str, str]:
        if self.kind is ProbeOutcomeKind.RETURN:
            assert self.value is not None
            return {"kind": "return", "value": self.value}
        assert self.exception_type is not None
        result = {"kind": "exception", "exception_type": self.exception_type}
        if self.exception_message is not None:
            result["exception_message"] = self.exception_message
        return result

    @classmethod
    def from_json(cls, data: object) -> ProbeOutcome:
        if type(data) is not dict:
            raise ProbeValidationError("expected outcome must be a JSON object")
        kind = data.get("kind")
        if kind == "return" and set(data) == {"kind", "value"}:
            return cls(
                kind=ProbeOutcomeKind.RETURN,
                value=_canonical_json(data["value"]),
            )
        if kind == "exception" and set(data) in (
            {"kind", "exception_type"},
            {"kind", "exception_type", "exception_message"},
        ):
            name = data["exception_type"]
            if (
                type(name) is not str
                or not _EXCEPTION_NAME_RE.fullmatch(name)
                or len(name) > _MAX_TYPE_NAME_LENGTH
            ):
                raise ProbeValidationError("expected exception_type is invalid")
            message = data.get("exception_message")
            if message is not None and (
                type(message) is not str or len(message) > _MAX_EXCEPTION_MESSAGE_LENGTH
            ):
                raise ProbeValidationError("expected exception_message is invalid")
            if message is not None:
                message = message.replace("\r\n", "\n").replace("\r", "\n")
            return cls(
                kind=ProbeOutcomeKind.EXCEPTION,
                exception_type=name,
                exception_message=message,
            )
        raise ProbeValidationError(
            "expected outcome must be {'kind': 'return', 'value': ...} "
            "or {'kind': 'exception', 'exception_type': ...}"
        )


@dataclass(frozen=True)
class ProbeCase:
    """One deterministic call and its optional ticket-derived expected outcome."""

    case_id: str
    args: tuple[object, ...] = ()
    kwargs: Mapping[str, object] = field(default_factory=dict)
    expected: ProbeOutcome | None = None

    def __post_init__(self) -> None:
        if type(self.case_id) is not str or not _CASE_ID_RE.fullmatch(self.case_id):
            raise ProbeValidationError("case_id must be a bounded safe identifier")
        if len(self.case_id) > _MAX_ID_LENGTH:
            raise ProbeValidationError("case_id exceeds the length limit")
        raw_args = self.args
        if type(raw_args) not in (tuple, list) or len(raw_args) > _MAX_ARGS:
            raise ProbeValidationError("args must be a bounded sequence")
        raw_kwargs = self.kwargs
        if type(raw_kwargs) is not dict and not isinstance(raw_kwargs, Mapping):
            raise ProbeValidationError("kwargs must be a mapping")
        if len(raw_kwargs) > _MAX_ARGS:
            raise ProbeValidationError("kwargs exceeds the argument limit")
        canonical_kwargs: dict[str, object] = {}
        for key, value in raw_kwargs.items():
            if (
                type(key) is not str
                or not _IDENTIFIER_RE.fullmatch(key)
                or keyword.iskeyword(key)
            ):
                raise ProbeValidationError("kwargs keys must be Python identifiers")
            canonical_kwargs[key] = _canonical_value(value)
        if self.expected is not None and type(self.expected) is not ProbeOutcome:
            raise ProbeValidationError("expected must be ProbeOutcome or None")
        object.__setattr__(
            self, "args", tuple(_canonical_value(item) for item in raw_args)
        )
        object.__setattr__(self, "kwargs", MappingProxyType(canonical_kwargs))

    @classmethod
    def from_json(cls, data: Mapping[str, object] | str) -> ProbeCase:
        if type(data) is str:
            try:
                parsed = json.loads(data, object_pairs_hook=_unique_json_object)
            except (ValueError, RecursionError) as exc:
                raise ProbeValidationError("case JSON is invalid") from exc
        else:
            parsed = data
        if type(parsed) is not dict:
            raise ProbeValidationError("probe case must be a JSON object")
        allowed = {"case_id", "args", "kwargs", "expected"}
        if "case_id" not in parsed or set(parsed) - allowed:
            raise ProbeValidationError("probe case has missing or unknown fields")
        expected = parsed.get("expected")
        return cls(
            case_id=parsed["case_id"],  # type: ignore[arg-type]
            args=parsed.get("args", []),  # type: ignore[arg-type]
            kwargs=parsed.get("kwargs", {}),  # type: ignore[arg-type]
            expected=None if expected is None else ProbeOutcome.from_json(expected),
        )


@dataclass(frozen=True)
class ProbeSources:
    """Committed source text for one revision staged with imports intact."""

    files: tuple[tuple[str, str], ...]

    @classmethod
    def from_mapping(cls, files: Mapping[str, str]) -> ProbeSources:
        if not isinstance(files, Mapping) or not files:
            raise ProbeValidationError("probe sources must be a non-empty mapping")
        normalized: dict[str, str] = {}
        for path, source in files.items():
            if type(path) is not str or type(source) is not str:
                raise ProbeValidationError("staged paths and sources must be strings")
            normalized[path] = source
        return cls(files=tuple(sorted(normalized.items())))

    def as_mapping(self) -> dict[str, str]:
        return dict(self.files)


@dataclass(frozen=True)
class ProbeSignature:
    """Synced-function parameter metadata extracted from committed source."""

    posonly: tuple[str, ...]
    args: tuple[str, ...]
    vararg: str | None
    kwonly: tuple[str, ...]
    kwarg: str | None
    required_positional: tuple[str, ...]
    required_kwonly: tuple[str, ...]

    @property
    def parameter_names(self) -> frozenset[str]:
        names = set((*self.posonly, *self.args, *self.kwonly))
        if self.vararg is not None:
            names.add(self.vararg)
        if self.kwarg is not None:
            names.add(self.kwarg)
        return frozenset(names)


@dataclass(frozen=True)
class ProbeObservation:
    """Normalized outcome or execution status for one revision call."""

    status: ObservationStatus
    outcome: ProbeOutcome | None = None
    detail: str | None = None

    @property
    def is_complete(self) -> bool:
        return self.status is ObservationStatus.OK and self.outcome is not None


@dataclass(frozen=True)
class ProbePair:
    """Base and head observations for one invocation pair."""

    base: ProbeObservation
    head: ProbeObservation


@dataclass(frozen=True)
class ProbeCaseResult:
    """Classified evidence for one fixed probe case."""

    case_id: str
    classification: ProbeClassification
    pairs: tuple[ProbePair, ...]
    expected: ProbeOutcome | None
    args: tuple[object, ...] = ()
    kwargs: Mapping[str, object] = field(default_factory=dict)
    detail: str | None = None

    @property
    def base(self) -> ProbeObservation | None:
        return self.pairs[0].base if self.pairs else None

    @property
    def head(self) -> ProbeObservation | None:
        return self.pairs[0].head if self.pairs else None

    @property
    def stable_difference(self) -> bool:
        return self.classification in {
            ProbeClassification.INTENDED_CHANGE,
            ProbeClassification.STABLE_REGRESSION,
        }

    @property
    def ticket_violation(self) -> bool:
        if self.expected is None or not self.pairs:
            return False
        return self.classification in {
            ProbeClassification.TICKET_VIOLATION,
            ProbeClassification.STABLE_REGRESSION,
        }

    @property
    def is_regression(self) -> bool:
        return self.classification is ProbeClassification.STABLE_REGRESSION

    def as_json(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "args": list(self.args),
            "kwargs": dict(self.kwargs),
            "classification": self.classification.value,
            "stable_difference": self.stable_difference,
            "ticket_violation": self.ticket_violation,
            "is_regression": self.is_regression,
            "expected": None if self.expected is None else self.expected.as_json(),
            "detail": self.detail,
            "pairs": [
                {
                    "base": _observation_as_json(pair.base),
                    "head": _observation_as_json(pair.head),
                }
                for pair in self.pairs
            ],
        }


@dataclass(frozen=True)
class ProbeReport:
    """Complete evidence across all fixed probe cases."""

    target: str
    image: str
    cases: tuple[ProbeCaseResult, ...]
    image_id: str | None = None
    python_hash_seed: int = _PYTHON_HASH_SEED
    random_seed: int = _RANDOM_SEED

    @property
    def complete(self) -> bool:
        return bool(self.cases) and all(
            case.classification
            not in {
                ProbeClassification.INCOMPATIBLE,
                ProbeClassification.UNSTABLE,
                ProbeClassification.EXECUTION_FAILURE,
            }
            for case in self.cases
        )

    def selected(
        self, classification: ProbeClassification
    ) -> tuple[ProbeCaseResult, ...]:
        return tuple(
            case for case in self.cases if case.classification is classification
        )

    @property
    def confirmed_regressions(self) -> tuple[ProbeCaseResult, ...]:
        return self.selected(ProbeClassification.STABLE_REGRESSION)

    @property
    def ticket_violations(self) -> tuple[ProbeCaseResult, ...]:
        return tuple(case for case in self.cases if case.ticket_violation)

    @property
    def intended_changes(self) -> tuple[ProbeCaseResult, ...]:
        return self.selected(ProbeClassification.INTENDED_CHANGE)

    def summary(self) -> dict[str, int]:
        counts = {status.value: 0 for status in ProbeClassification}
        for case in self.cases:
            counts[case.classification.value] += 1
        return counts

    def as_json(self) -> dict[str, object]:
        return {
            "target": self.target,
            "image": self.image,
            "image_id": self.image_id,
            "seeds": {
                "python_hash_seed": self.python_hash_seed,
                "random_seed": self.random_seed,
            },
            "complete": self.complete,
            "summary": self.summary(),
            "cases": [case.as_json() for case in self.cases],
        }


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _canonical_value(value: object, *, depth: int = 0) -> object:
    if depth > _MAX_JSON_DEPTH:
        raise ProbeValidationError("probe JSON exceeds the nesting limit")
    kind = type(value)
    if value is None or kind is bool or kind is str or kind is int:
        return value
    if kind is float:
        number = cast(float, value)
        if not math.isfinite(number):
            raise ProbeValidationError("probe JSON contains a non-finite float")
        return number
    if kind is list or kind is tuple:
        items = cast(Sequence[object], value)
        if len(items) > _MAX_COLLECTION_ITEMS:
            raise ProbeValidationError("probe JSON collection exceeds the size limit")
        return [_canonical_value(item, depth=depth + 1) for item in items]
    if kind is dict:
        mapping = cast(dict[object, object], value)
        if len(mapping) > _MAX_COLLECTION_ITEMS:
            raise ProbeValidationError("probe JSON object exceeds the size limit")
        result: dict[str, object] = {}
        for key, item in mapping.items():
            if type(key) is not str:
                raise ProbeValidationError("probe JSON object keys must be strings")
            result[key] = _canonical_value(item, depth=depth + 1)
        return result
    raise ProbeValidationError(f"unsupported probe JSON type: {kind.__name__}")


def _canonical_json(value: object) -> str:
    canonical = _canonical_value(value)
    try:
        text = json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
            ensure_ascii=True,
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise ProbeValidationError("probe value cannot be canonically encoded") from exc
    if len(text) > _MAX_JSON_CHARS:
        raise ProbeValidationError("probe JSON exceeds the character limit")
    return text


def _short_detail(detail: str) -> str:
    return detail[:_MAX_DETAIL_LENGTH]


def _validate_target(target: object) -> tuple[str, str]:
    if type(target) is not str or "." not in target:
        raise ProbeValidationError("target must be a dotted 'module.function' name")
    module, function = target.rsplit(".", 1)
    validate_module_name(module)
    if (
        not _IDENTIFIER_RE.fullmatch(function)
        or keyword.iskeyword(function)
        or len(function) > _MAX_ID_LENGTH
    ):
        raise ProbeValidationError("target function name is invalid")
    return module, function


def _validate_sources(
    sources: ProbeSources | StagedSources | Mapping[str, str], label: str
) -> tuple[dict[str, str], dict[str, str]]:
    if isinstance(sources, StagedSources):
        probe_sources = ProbeSources.from_mapping(sources.as_mapping())
    elif isinstance(sources, ProbeSources):
        probe_sources = sources
    else:
        probe_sources = ProbeSources.from_mapping(sources)
    files = probe_sources.as_mapping()
    if any(
        path.casefold()
        in {
            _HARNESS_NAME.casefold(),
            _WORKER_NAME.casefold(),
            _EVALUATOR_NAME.casefold(),
        }
        for path in files
    ):
        raise ProbeValidationError(f"{label} reserves a probe harness path")
    try:
        for path in files:
            _validate_staged_path(path)
        validate_package_sources(files)
    except (SandboxError, StagingError) as exc:
        raise ProbeValidationError(f"{label} package paths are invalid: {exc}") from exc
    return files, module_index(files)


def _extract_signature(
    files: Mapping[str, str],
    modules: Mapping[str, str],
    module: str,
    function: str,
    label: str,
) -> tuple[ProbeSignature | None, str | None]:
    path = modules.get(module)
    if path is None:
        return None, f"{label} does not stage module {module!r}"
    source = files.get(path)
    if source is None:
        return None, f"{label} does not stage module {module!r}"
    tree = ast.parse(source, filename=path)
    definitions = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function
    ]
    if len(definitions) > 1:
        return None, f"{label} defines target {function!r} more than once"
    for node in definitions:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.decorator_list:
                return (
                    None,
                    f"{label} decorates target {function!r}; its signature is not statically safe",
                )
            if isinstance(node, ast.AsyncFunctionDef):
                return None, f"{label} target {function!r} is an async callable"
            for statement in tree.body:
                if statement is not node and _module_binds_name(statement, function):
                    return None, f"{label} rebinds target {function!r}"
            arguments = node.args
            posonly = tuple(arg.arg for arg in arguments.posonlyargs)
            positional = (*posonly, *(arg.arg for arg in arguments.args))
            required_positional = positional[
                : len(positional) - len(arguments.defaults)
            ]
            required_kwonly = tuple(
                arg.arg
                for arg, default in zip(
                    arguments.kwonlyargs, arguments.kw_defaults, strict=True
                )
                if default is None
            )
            return (
                ProbeSignature(
                    posonly=posonly,
                    args=tuple(arg.arg for arg in arguments.args),
                    vararg=arguments.vararg.arg if arguments.vararg else None,
                    kwonly=tuple(arg.arg for arg in arguments.kwonlyargs),
                    kwarg=arguments.kwarg.arg if arguments.kwarg else None,
                    required_positional=required_positional,
                    required_kwonly=required_kwonly,
                ),
                None,
            )
    return None, f"{label} does not define callable {function!r}"


def _module_binds_name(node: ast.AST, name: str) -> bool:
    """Find module-scope bindings without treating nested locals as globals."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name == name
    if isinstance(node, ast.Name):
        return node.id == name and isinstance(node.ctx, (ast.Store, ast.Del))
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            bound = alias.asname or (
                alias.name.split(".", 1)[0]
                if isinstance(node, ast.Import)
                else alias.name
            )
            if bound == name:
                return True
        return False
    if isinstance(node, ast.MatchAs) and node.name == name:
        return True
    if isinstance(node, ast.MatchStar) and node.name == name:
        return True
    if isinstance(node, ast.MatchMapping) and node.rest == name:
        return True
    return any(_module_binds_name(child, name) for child in ast.iter_child_nodes(node))


def _case_compatibility(signature: ProbeSignature, case: ProbeCase) -> str | None:
    positional = (*signature.posonly, *signature.args)
    if len(case.args) > len(positional) and signature.vararg is None:
        return f"too many positional arguments for {case.case_id!r}"
    supplied = set(case.kwargs)
    keywordable = set((*signature.args, *signature.kwonly))
    unknown = supplied - keywordable
    if unknown and signature.kwarg is None:
        return f"unknown keyword arguments for {case.case_id!r}: {sorted(unknown)}"
    positional_supplied = set(positional[: len(case.args)])
    positional_keywordable = set(
        signature.args[: max(0, len(case.args) - len(signature.posonly))]
    )
    overlap = positional_keywordable & supplied
    if overlap:
        return f"arguments supplied twice for {case.case_id!r}: {sorted(overlap)}"
    for name in signature.required_positional:
        is_positional_only = name in signature.posonly
        if name not in positional_supplied and (
            is_positional_only or name not in supplied
        ):
            return f"missing required argument {name!r} for {case.case_id!r}"
    for name in signature.required_kwonly:
        if name not in supplied:
            return f"missing required keyword argument {name!r} for {case.case_id!r}"
    return None


def _build_evaluator(module: str, function: str, call_json: str) -> str:
    """Compile the untrusted process that imports and calls evaluated code."""
    return (
        "\n".join(
            (
                "import contextlib",
                "import importlib",
                "import inspect",
                "import io",
                "import json",
                "import math",
                "import os",
                "import random",
                "import sys",
                "",
                "sys.path.insert(0, '/work')",
                "_MAX_DEPTH = 16",
                "_MAX_TYPE_NAME_LENGTH = 128",
                "",
                "def _safe_type_name(value):",
                "    name = type(value).__name__",
                "    return name[:_MAX_TYPE_NAME_LENGTH] if type(name) is str else '<unknown>'",
                "",
                "def _canonical(value, depth=0):",
                "    if depth > _MAX_DEPTH:",
                "        raise ValueError('json depth exceeded')",
                "    kind = type(value)",
                "    if value is None or kind is bool or kind is str or kind is int:",
                "        return value",
                "    if kind is float:",
                "        if not math.isfinite(value):",
                "            raise ValueError('non-finite float')",
                "        return value",
                "    if kind is list:",
                "        return [_canonical(item, depth + 1) for item in value]",
                "    if kind is dict:",
                "        if any(type(key) is not str for key in value):",
                "            raise ValueError('non-string object key')",
                "        return {key: _canonical(value[key], depth + 1) for key in sorted(value)}",
                "    raise TypeError('unsupported return type: ' + _safe_type_name(value))",
                "",
                "def _exception_payload(exc):",
                "    try:",
                "        message = str(exc)",
                "    except Exception:",
                "        message = '<unprintable exception>'",
                "    if type(message) is not str:",
                "        message = '<invalid exception message>'",
                "    message = message.replace('\\r\\n', '\\n').replace('\\r', '\\n')[:512]",
                "    return {'status': 'exception', 'exception_type': _safe_type_name(exc), 'exception_message': message}",
                "",
                "def _main():",
                f"    call = json.loads({call_json!r})",
                "    saved_stdout = os.dup(1)",
                "    sink = os.open(os.devnull, os.O_WRONLY)",
                "    os.dup2(sink, 1)",
                "    os.close(sink)",
                "    try:",
                "        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):",
                "            random.seed(0)",
                "            try:",
                f"                module = importlib.import_module({module!r})",
                f"                target = getattr(module, {function!r})",
                "                signature = inspect.signature(target)",
                "                validation_kwargs = dict(call['kwargs'])",
                "                if any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in signature.parameters.values()):",
                "                    for parameter in signature.parameters.values():",
                "                        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:",
                "                            validation_kwargs.pop(parameter.name, None)",
                "                signature.bind(*call['args'], **validation_kwargs)",
                "            except Exception as exc:",
                "                payload = {'status': 'setup_error', 'detail': type(exc).__name__ + ': ' + str(exc)[:384]}",
                "            else:",
                "                try:",
                "                    value = target(*call['args'], **call['kwargs'])",
                "                except Exception as exc:",
                "                    payload = _exception_payload(exc)",
                "                else:",
                "                    try:",
                "                        text = json.dumps(_canonical(value), sort_keys=True, separators=(',', ':'), allow_nan=False)",
                "                    except (TypeError, ValueError, RecursionError):",
                "                        payload = {'status': 'unsupported_return', 'return_type': _safe_type_name(value)}",
                "                    else:",
                "                        payload = {'status': 'return', 'value': text}",
                "    finally:",
                "        os.dup2(saved_stdout, 1)",
                "        os.close(saved_stdout)",
                "    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\\n')",
                "",
                "_main()",
            )
        )
        + "\n"
    )


def _build_worker() -> str:
    """Compile a trusted relay between the evaluator and observer processes."""
    return (
        "import json\n"
        "import subprocess\n"
        "import sys\n"
        f"_EVALUATOR = '/work/{_EVALUATOR_NAME}'\n"
        "try:\n"
        "    result = subprocess.run([sys.executable, '-P', '-B', _EVALUATOR], capture_output=True, text=True, check=False)\n"
        "    payload = json.loads(result.stdout) if result.returncode == 0 else {'status': 'execution_error', 'detail': 'evaluator exited unsuccessfully'}\n"
        "except (OSError, ValueError, RecursionError):\n"
        "    payload = {'status': 'execution_error', 'detail': 'evaluator returned malformed output'}\n"
        "if type(payload) is not dict or payload.get('status') not in {'return', 'exception', 'unsupported_return', 'setup_error', 'execution_error'}:\n"
        "    payload = {'status': 'execution_error', 'detail': 'evaluator returned an invalid result'}\n"
        "sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\\n')\n"
    )


def _build_harness(request: str) -> str:
    """Compile the trusted observer; evaluated source runs in its child process."""
    return (
        "\n".join(
            (
                "import json",
                "import subprocess",
                "import sys",
                "",
                "_MARKER = 'SPECORACLE_REGRESSION_PROBE:'",
                f"_REQUEST = {request!r}",
                f"_WORKER = '/work/{_WORKER_NAME}'",
                "",
                "def _emit(payload):",
                "    print(_MARKER + json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False))",
                "",
                "def _main():",
                "    try:",
                "        result = subprocess.run([sys.executable, '-P', '-B', _WORKER], capture_output=True, text=True, check=False)",
                "    except Exception as exc:",
                "        _emit({'version': 1, 'request': _REQUEST, 'status': 'execution_error', 'detail': type(exc).__name__})",
                "        return",
                "    if result.returncode != 0:",
                "        _emit({'version': 1, 'request': _REQUEST, 'status': 'execution_error', 'detail': 'evaluation worker exited unsuccessfully'})",
                "        return",
                "    try:",
                "        payload = json.loads(result.stdout)",
                "    except (ValueError, RecursionError):",
                "        _emit({'version': 1, 'request': _REQUEST, 'status': 'execution_error', 'detail': 'evaluation worker returned malformed output'})",
                "        return",
                "    if type(payload) is not dict or payload.get('status') not in {'return', 'exception', 'unsupported_return', 'setup_error', 'execution_error'}:",
                "        _emit({'version': 1, 'request': _REQUEST, 'status': 'execution_error', 'detail': 'evaluation worker returned an invalid result'})",
                "        return",
                "    payload.update({'version': 1, 'request': _REQUEST})",
                "    _emit(payload)",
                "",
                "_main()",
            )
        )
        + "\n"
    )


def _observation_as_json(observation: ProbeObservation) -> dict[str, object]:
    return {
        "status": observation.status.value,
        "outcome": None
        if observation.outcome is None
        else observation.outcome.as_json(),
        "detail": observation.detail,
    }


def _failure(status: ObservationStatus, detail: str) -> ProbeObservation:
    return ProbeObservation(status=status, detail=_short_detail(detail))


def _parse_observation(
    result: SandboxResult, call_json: str, request: str
) -> ProbeObservation:
    if result.timed_out:
        return _failure(ObservationStatus.TIMEOUT, "sandbox timed out")
    if result.cleanup_error:
        return _failure(ObservationStatus.CLEANUP_ERROR, result.cleanup_error)
    if result.stdout_truncated:
        return _failure(ObservationStatus.STDOUT_TRUNCATED, "sandbox stdout truncated")
    if result.stderr_truncated:
        return _failure(ObservationStatus.STDERR_TRUNCATED, "sandbox stderr truncated")
    if result.exit_code != 0:
        detail = (
            "sandbox exited without exit code"
            if result.exit_code is None
            else f"sandbox exited with code {result.exit_code}"
        )
        return _failure(ObservationStatus.NONZERO_EXIT, detail)

    markers = [
        line[len(_MARKER) :]
        for line in result.stdout.splitlines()
        if line.startswith(_MARKER)
    ]
    if not markers:
        return _failure(ObservationStatus.MISSING_OUTPUT, "probe marker missing")
    if len(markers) > 1:
        return _failure(
            ObservationStatus.DUPLICATE_OUTPUT,
            f"expected 1 probe marker, got {len(markers)}",
        )
    try:
        payload = json.loads(markers[0], object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError):
        return _failure(ObservationStatus.MALFORMED_OUTPUT, "probe payload is not JSON")
    if type(payload) is not dict:
        return _failure(
            ObservationStatus.MALFORMED_OUTPUT, "probe payload must be an object"
        )
    base_keys = {"version", "request", "status"}
    if (
        type(payload.get("version")) is not int
        or payload["version"] != 1
        or payload.get("request") != request
    ):
        return _failure(ObservationStatus.MALFORMED_OUTPUT, "probe metadata mismatch")

    status = payload.get("status")
    if status == "return":
        value = payload.get("value")
        if set(payload) != base_keys | {"value"} or type(value) is not str:
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT, "return payload is malformed"
            )
        try:
            parsed = json.loads(value, object_pairs_hook=_unique_json_object)
            canonical = _canonical_json(parsed)
        except (ValueError, RecursionError, ProbeValidationError):
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT, "return value is not JSON"
            )
        if canonical != value:
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT, "return value is not canonical"
            )
        return ProbeObservation(
            status=ObservationStatus.OK,
            outcome=ProbeOutcome(kind=ProbeOutcomeKind.RETURN, value=value),
        )

    if status == "exception":
        name = payload.get("exception_type")
        message = payload.get("exception_message")
        if (
            set(payload)
            not in (
                base_keys | {"exception_type"},
                base_keys | {"exception_type", "exception_message"},
            )
            or type(name) is not str
            or len(name) > _MAX_TYPE_NAME_LENGTH
            or not _EXCEPTION_NAME_RE.fullmatch(name)
            or (
                message is not None
                and (
                    type(message) is not str
                    or len(message) > _MAX_EXCEPTION_MESSAGE_LENGTH
                )
            )
        ):
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT, "exception payload is malformed"
            )
        return ProbeObservation(
            status=ObservationStatus.OK,
            outcome=ProbeOutcome(
                kind=ProbeOutcomeKind.EXCEPTION,
                exception_type=name,
                exception_message=message,
            ),
        )

    if status == "unsupported_return":
        name = payload.get("return_type")
        if (
            set(payload) != base_keys | {"return_type"}
            or type(name) is not str
            or len(name) > _MAX_TYPE_NAME_LENGTH
            or not _EXCEPTION_NAME_RE.fullmatch(name)
        ):
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT, "return type payload is malformed"
            )
        return _failure(
            ObservationStatus.UNSUPPORTED_RETURN,
            f"return value of type {name} is not JSON-normalizable",
        )

    if status in {"setup_error", "execution_error"}:
        error_detail = payload.get("detail")
        if set(payload) != base_keys | {"detail"} or type(error_detail) is not str:
            return _failure(
                ObservationStatus.MALFORMED_OUTPUT,
                "setup or execution error payload is malformed",
            )
        return _failure(ObservationStatus.EXECUTION_ERROR, error_detail)

    return _failure(ObservationStatus.MALFORMED_OUTPUT, "probe status is unsupported")


def _run_single(
    *,
    files: Mapping[str, str],
    module: str,
    function: str,
    call_json: str,
    request: str,
    image: str,
    limits: SandboxLimits,
    docker_executable: str,
    runner: SandboxRunner,
) -> ProbeObservation:
    harness_source = _build_harness(request)
    worker_source = _build_worker()
    evaluator_source = _build_evaluator(module, function, call_json)
    try:
        with tempfile.TemporaryDirectory(prefix="specoracle-probe-") as temp_dir:
            stage_root = Path(temp_dir)
            stage_files: dict[str, Path] = {}
            for relative_path, content in files.items():
                destination = stage_root.joinpath(*relative_path.split("/"))
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(content, encoding="utf-8")
                stage_files[relative_path] = destination
            harness_path = stage_root / _HARNESS_NAME
            harness_path.write_text(harness_source, encoding="utf-8")
            stage_files[_HARNESS_NAME] = harness_path
            worker_path = stage_root / _WORKER_NAME
            worker_path.write_text(worker_source, encoding="utf-8")
            stage_files[_WORKER_NAME] = worker_path
            evaluator_path = stage_root / _EVALUATOR_NAME
            evaluator_path.write_text(evaluator_source, encoding="utf-8")
            stage_files[_EVALUATOR_NAME] = evaluator_path
            result = runner(
                [
                    "env",
                    f"PYTHONHASHSEED={_PYTHON_HASH_SEED}",
                    "python",
                    "-P",
                    "-B",
                    f"/work/{_HARNESS_NAME}",
                ],
                files=stage_files,
                source_root=stage_root,
                image=image,
                limits=limits,
                docker_executable=docker_executable,
            )
    except (OSError, SandboxError, StagingError) as exc:
        return _failure(
            ObservationStatus.EXECUTION_ERROR,
            f"could not stage or execute sandbox invocation: {exc}",
        )
    return _parse_observation(result, call_json, request)


def _classify_case(
    case: ProbeCase,
    pairs: tuple[ProbePair, ...],
    incompatible_detail: str | None = None,
) -> ProbeCaseResult:
    if incompatible_detail is not None:
        return ProbeCaseResult(
            case_id=case.case_id,
            classification=ProbeClassification.INCOMPATIBLE,
            pairs=(),
            expected=case.expected,
            args=case.args,
            kwargs=case.kwargs,
            detail=_short_detail(incompatible_detail),
        )

    observations = [
        observation for pair in pairs for observation in (pair.base, pair.head)
    ]
    failed = [
        observation for observation in observations if not observation.is_complete
    ]
    if failed:
        details = sorted(
            {observation.detail or observation.status.value for observation in failed}
        )
        return ProbeCaseResult(
            case_id=case.case_id,
            classification=ProbeClassification.EXECUTION_FAILURE,
            pairs=pairs,
            expected=case.expected,
            args=case.args,
            kwargs=case.kwargs,
            detail=_short_detail("; ".join(details)),
        )

    signatures = {(pair.base.outcome, pair.head.outcome) for pair in pairs}
    if len(signatures) != 1:
        return ProbeCaseResult(
            case_id=case.case_id,
            classification=ProbeClassification.UNSTABLE,
            pairs=pairs,
            expected=case.expected,
            args=case.args,
            kwargs=case.kwargs,
            detail="repeated observations disagreed",
        )

    base_outcome = pairs[0].base.outcome
    head_outcome = pairs[0].head.outcome
    assert base_outcome is not None and head_outcome is not None
    if base_outcome == head_outcome:
        if case.expected is not None and not _matches_expected(
            case.expected, head_outcome
        ):
            return ProbeCaseResult(
                case_id=case.case_id,
                classification=ProbeClassification.TICKET_VIOLATION,
                pairs=pairs,
                expected=case.expected,
                args=case.args,
                kwargs=case.kwargs,
                detail="head disagrees with the approved expected outcome",
            )
        return ProbeCaseResult(
            case_id=case.case_id,
            classification=ProbeClassification.STABLE_AGREEMENT,
            pairs=pairs,
            expected=case.expected,
            args=case.args,
            kwargs=case.kwargs,
        )

    if case.expected is not None and _matches_expected(case.expected, head_outcome):
        return ProbeCaseResult(
            case_id=case.case_id,
            classification=ProbeClassification.INTENDED_CHANGE,
            pairs=pairs,
            expected=case.expected,
            args=case.args,
            kwargs=case.kwargs,
            detail="base-to-head difference matches the approved expected outcome",
        )
    return ProbeCaseResult(
        case_id=case.case_id,
        classification=ProbeClassification.STABLE_REGRESSION,
        pairs=pairs,
        expected=case.expected,
        args=case.args,
        kwargs=case.kwargs,
        detail="confirmed base-to-head difference without approved expected outcome",
    )


def _matches_expected(expected: ProbeOutcome, observed: ProbeOutcome) -> bool:
    """Match an approved expected value; missing exception text is a wildcard."""
    if expected.kind is not observed.kind:
        return False
    if expected.kind is ProbeOutcomeKind.RETURN:
        return expected.value == observed.value
    return expected.exception_type == observed.exception_type and (
        expected.exception_message is None
        or expected.exception_message == observed.exception_message
    )


def run_regression_probes(
    *,
    base: ProbeSources | StagedSources | Mapping[str, str],
    head: ProbeSources | StagedSources | Mapping[str, str],
    cases: Sequence[ProbeCase | Mapping[str, object] | str],
    target: str,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
    runner: SandboxRunner = run_sandbox,
    repeat_differences: int = 1,
) -> ProbeReport:
    """Run fixed deterministic base/head probes in the restricted sandbox.

    ``target`` is a dotted ``'module.function'`` name. ``base`` and ``head``
    accept ``StagedSources`` (as built from committed Git blobs),
    ``ProbeSources``, or path-to-source mappings; staged text is never
    imported or executed on the host. ``cases`` contains ``ProbeCase``
    instances or their fixed JSON dict/string form. An explicit ``expected``
    outcome must be derived from reviewer-approved ticket evidence; no
    expected value is ever inferred from the base revision.
    """
    module, function = _validate_target(target)
    if type(image) is not str or not image or "\x00" in image:
        raise ProbeValidationError("image must be a non-empty string")
    if type(limits) is not SandboxLimits:
        raise ProbeValidationError("limits must be SandboxLimits")
    if (
        type(repeat_differences) is not int
        or not 1 <= repeat_differences <= _MAX_REPEATS
    ):
        raise ProbeValidationError("repeat_differences must be between 1 and 5")
    if (
        type(docker_executable) is not str
        or not docker_executable
        or "\x00" in docker_executable
    ):
        raise ProbeValidationError("docker_executable must be a non-empty string")

    raw_cases = cases
    if (
        isinstance(raw_cases, (str, bytes, Mapping))
        or not isinstance(raw_cases, Sequence)
        or not raw_cases
        or len(raw_cases) > _MAX_CASES
    ):
        raise ProbeValidationError("cases must be a non-empty bounded sequence")
    normalized_cases: list[ProbeCase] = []
    seen_ids: set[str] = set()
    for item in raw_cases:
        case = item if isinstance(item, ProbeCase) else ProbeCase.from_json(item)
        if case.case_id in seen_ids:
            raise ProbeValidationError(f"duplicate case_id: {case.case_id!r}")
        seen_ids.add(case.case_id)
        normalized_cases.append(case)

    resolved_image = _resolve_image_id(image, docker_executable)
    if resolved_image is None:
        return ProbeReport(
            target=target,
            image=image,
            cases=tuple(
                ProbeCaseResult(
                    case_id=case.case_id,
                    classification=ProbeClassification.EXECUTION_FAILURE,
                    pairs=(),
                    expected=case.expected,
                    args=case.args,
                    kwargs=case.kwargs,
                    detail=f"could not resolve immutable image identity for {image!r}",
                )
                for case in normalized_cases
            ),
            image_id=None,
        )

    base_files, base_modules = _validate_sources(base, "base")
    head_files, head_modules = _validate_sources(head, "head")
    base_signature, base_reason = _extract_signature(
        base_files, base_modules, module, function, "base"
    )
    head_signature, head_reason = _extract_signature(
        head_files, head_modules, module, function, "head"
    )

    results: list[ProbeCaseResult] = []
    for case in normalized_cases:
        compatibility_error = base_reason or head_reason
        if base_signature is not None:
            compatibility_error = compatibility_error or _case_compatibility(
                base_signature, case
            )
        if head_signature is not None:
            compatibility_error = compatibility_error or _case_compatibility(
                head_signature, case
            )
        if compatibility_error is not None:
            results.append(_classify_case(case, (), compatibility_error))
            continue

        call_json = json.dumps(
            {"args": list(case.args), "kwargs": dict(case.kwargs)},
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
        request = hashlib.sha256(call_json.encode("utf-8")).hexdigest()[:16]

        def observe(files: Mapping[str, str]) -> ProbeObservation:
            return _run_single(
                files=files,
                module=module,
                function=function,
                call_json=call_json,
                request=request,
                image=resolved_image,
                limits=limits,
                docker_executable=docker_executable,
                runner=runner,
            )

        initial = ProbePair(base=observe(base_files), head=observe(head_files))
        pairs = [initial]
        should_repeat = (
            initial.base.is_complete
            and initial.head.is_complete
            and (
                initial.base.outcome != initial.head.outcome
                or (case.expected is not None and initial.head.outcome != case.expected)
            )
        )
        if should_repeat:
            for _ in range(repeat_differences):
                pairs.append(
                    ProbePair(base=observe(base_files), head=observe(head_files))
                )
        results.append(_classify_case(case, tuple(pairs)))

    return ProbeReport(
        target=target,
        image=image,
        cases=tuple(results),
        image_id=resolved_image,
    )
