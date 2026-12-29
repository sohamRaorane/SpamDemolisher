"""Parse the deliberately small, non-executable test-plan format."""

from __future__ import annotations

import builtins
import json
import keyword
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MAX_IDENTIFIER_LENGTH = 128
_MAX_INTEGER_BOUND = 1_000_000
_MAX_CRITERION_LENGTH = 1_000
_MAX_PLAN_LENGTH = 65_536
_MAX_EXAMPLES = 32
_MAX_ARGUMENTS = 4
_MODULE_ALIAS = "_specoracle_impl"


class PlanValidationError(ValueError):
    """Raised when a structured plan is malformed or unsupported."""


@dataclass(frozen=True)
class IntegerRange:
    """One integer argument strategy with inclusive bounds."""

    argument: str
    minimum: int
    maximum: int

    def __post_init__(self) -> None:
        _argument_identifier(self.argument, "input argument")
        minimum = _bounded_integer(self.minimum, "minimum")
        maximum = _bounded_integer(self.maximum, "maximum")
        if minimum > maximum:
            raise PlanValidationError("minimum must not exceed maximum")


@dataclass(frozen=True)
class TrueAtOrAbove:
    """A boolean assertion requiring True at and above a boundary."""

    argument: str
    threshold: int

    def __post_init__(self) -> None:
        _argument_identifier(self.argument, "assertion argument")
        _bounded_integer(self.threshold, "threshold")


@dataclass(frozen=True)
class StructuredTestPlan:
    """One criterion, integer input strategy, and threshold assertion."""

    target: str
    criterion: str
    input_strategy: IntegerRange
    assertion: TrueAtOrAbove

    def __post_init__(self) -> None:
        _identifier(self.target, "target")
        if (
            type(self.criterion) is not str
            or not self.criterion.strip()
            or len(self.criterion) > _MAX_CRITERION_LENGTH
        ):
            raise PlanValidationError(
                "criterion must be non-empty and at most 1000 characters"
            )
        if type(self.input_strategy) is not IntegerRange:
            raise PlanValidationError("input_strategy must be an IntegerRange")
        if type(self.assertion) is not TrueAtOrAbove:
            raise PlanValidationError("assertion must be a TrueAtOrAbove")
        if self.assertion.argument != self.input_strategy.argument:
            raise PlanValidationError(
                "assertion argument must match the input argument"
            )
        if not (
            self.input_strategy.minimum
            <= self.assertion.threshold
            <= self.input_strategy.maximum
        ):
            raise PlanValidationError(
                "threshold must be within the integer input bounds"
            )
        if self.input_strategy.minimum >= self.assertion.threshold:
            raise PlanValidationError(
                "integer input bounds must include a value below the threshold"
            )

    @classmethod
    def from_json(cls, source: str) -> StructuredTestPlan:
        """Parse and validate a JSON plan without evaluating its contents."""
        if type(source) is not str or len(source) > _MAX_PLAN_LENGTH:
            raise PlanValidationError(
                "plan JSON must be a string at most 65536 characters"
            )
        try:
            raw = json.loads(source, object_pairs_hook=_unique_object)
        except json.JSONDecodeError as exc:
            raise PlanValidationError(f"invalid plan JSON: {exc.msg}") from exc
        except PlanValidationError:
            raise
        except (ValueError, RecursionError) as exc:
            raise PlanValidationError("invalid plan JSON structure") from exc
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: object) -> StructuredTestPlan:
        """Validate an already-decoded plan, rejecting unknown fields."""
        plan = _object(raw, "plan")
        _require_keys(
            plan, {"version", "target", "criterion", "input", "assertion"}, "plan"
        )
        version = plan["version"]
        if isinstance(version, bool) or not isinstance(version, int) or version != 1:
            raise PlanValidationError("plan version must be 1")

        target = _identifier(plan["target"], "target")
        criterion = plan["criterion"]
        if (
            type(criterion) is not str
            or not criterion.strip()
            or len(criterion) > _MAX_CRITERION_LENGTH
        ):
            raise PlanValidationError(
                "criterion must be non-empty and at most 1000 characters"
            )

        input_data = _object(plan["input"], "input")
        _require_keys(input_data, {"kind", "argument", "minimum", "maximum"}, "input")
        if input_data["kind"] != "integer_range":
            raise PlanValidationError("input kind must be 'integer_range'")
        argument = _argument_identifier(input_data["argument"], "input argument")
        minimum = _bounded_integer(input_data["minimum"], "minimum")
        maximum = _bounded_integer(input_data["maximum"], "maximum")

        assertion_data = _object(plan["assertion"], "assertion")
        _require_keys(assertion_data, {"kind", "argument", "threshold"}, "assertion")
        if assertion_data["kind"] != "true_at_or_above":
            raise PlanValidationError("assertion kind must be 'true_at_or_above'")
        assertion_argument = _argument_identifier(
            assertion_data["argument"], "assertion argument"
        )
        threshold = _bounded_integer(assertion_data["threshold"], "threshold")

        return cls(
            target=target,
            criterion=criterion.strip(),
            input_strategy=IntegerRange(argument, minimum, maximum),
            assertion=TrueAtOrAbove(assertion_argument, threshold),
        )


@dataclass(frozen=True)
class ExactExample:
    """One explicit integer input and its required boolean result."""

    value: int
    expected: bool

    def __post_init__(self) -> None:
        _bounded_integer(self.value, "example value")
        if type(self.expected) is not bool:
            raise PlanValidationError("example expected must be a boolean")


@dataclass(frozen=True)
class ExceptionCase:
    """One explicit input expecting either a boolean or an exception type."""

    value: int
    expected: bool | None = None
    raises: str | None = None

    def __post_init__(self) -> None:
        _bounded_integer(self.value, "case value")
        if (self.expected is None) == (self.raises is None):
            raise PlanValidationError(
                "case must specify exactly one of expected or raises"
            )
        if self.expected is not None and type(self.expected) is not bool:
            raise PlanValidationError("case expected must be a boolean")
        if self.raises is not None:
            _builtin_exception_name(self.raises)


@dataclass(frozen=True)
class ExactExamplesPlan:
    """A version 2 plan executing explicit input/output examples."""

    target: str
    criterion: str
    argument: str
    examples: tuple[ExactExample, ...]

    def __post_init__(self) -> None:
        _common_fields(self.target, self.criterion)
        _argument_identifier(self.argument, "argument")
        if (
            type(self.examples) is not tuple
            or not 1 <= len(self.examples) <= _MAX_EXAMPLES
        ):
            raise PlanValidationError(
                f"examples must contain between 1 and {_MAX_EXAMPLES} entries"
            )
        if any(type(item) is not ExactExample for item in self.examples):
            raise PlanValidationError("examples must contain ExactExample entries")
        values = [item.value for item in self.examples]
        if len(set(values)) != len(values):
            raise PlanValidationError("example values must be distinct")


@dataclass(frozen=True)
class ExceptionPlan:
    """A version 2 plan expecting boolean results or builtin exceptions."""

    target: str
    criterion: str
    argument: str
    cases: tuple[ExceptionCase, ...]

    def __post_init__(self) -> None:
        _common_fields(self.target, self.criterion)
        _argument_identifier(self.argument, "argument")
        if type(self.cases) is not tuple or not 1 <= len(self.cases) <= _MAX_EXAMPLES:
            raise PlanValidationError(
                f"cases must contain between 1 and {_MAX_EXAMPLES} entries"
            )
        if any(type(item) is not ExceptionCase for item in self.cases):
            raise PlanValidationError("cases must contain ExceptionCase entries")
        values = [item.value for item in self.cases]
        if len(set(values)) != len(values):
            raise PlanValidationError("case values must be distinct")


@dataclass(frozen=True)
class IntervalPlan:
    """A version 2 plan requiring True only inside an inclusive interval."""

    target: str
    criterion: str
    argument: str
    minimum: int
    maximum: int
    true_minimum: int
    true_maximum: int

    def __post_init__(self) -> None:
        _common_fields(self.target, self.criterion)
        _argument_identifier(self.argument, "argument")
        minimum = _bounded_integer(self.minimum, "minimum")
        maximum = _bounded_integer(self.maximum, "maximum")
        true_minimum = _bounded_integer(self.true_minimum, "true_minimum")
        true_maximum = _bounded_integer(self.true_maximum, "true_maximum")
        if minimum > maximum:
            raise PlanValidationError("minimum must not exceed maximum")
        if true_minimum > true_maximum:
            raise PlanValidationError("true_minimum must not exceed true_maximum")
        if minimum > true_minimum or true_maximum > maximum:
            raise PlanValidationError(
                "true interval must lie within the integer input bounds"
            )
        if minimum == true_minimum and maximum == true_maximum:
            raise PlanValidationError(
                "integer input bounds must include a value outside the true interval"
            )


@dataclass(frozen=True)
class MultipleArgumentsPlan:
    """A version 2 plan requiring True when every argument meets its threshold."""

    target: str
    criterion: str
    arguments: tuple[IntegerRange, ...]
    thresholds: tuple[int, ...]

    def __post_init__(self) -> None:
        _common_fields(self.target, self.criterion)
        if (
            type(self.arguments) is not tuple
            or not 2 <= len(self.arguments) <= _MAX_ARGUMENTS
        ):
            raise PlanValidationError(
                f"arguments must contain between 2 and {_MAX_ARGUMENTS} ranges"
            )
        if any(type(item) is not IntegerRange for item in self.arguments):
            raise PlanValidationError("arguments must contain IntegerRange entries")
        names = [item.argument for item in self.arguments]
        if len(set(names)) != len(names):
            raise PlanValidationError("argument names must be distinct")
        if type(self.thresholds) is not tuple or len(self.thresholds) != len(
            self.arguments
        ):
            raise PlanValidationError("thresholds must align with arguments")
        for argument, threshold in zip(self.arguments, self.thresholds, strict=True):
            value = _bounded_integer(threshold, "threshold")
            if not argument.minimum <= value <= argument.maximum:
                raise PlanValidationError(
                    "threshold must be within the integer input bounds"
                )
            if argument.minimum >= value:
                raise PlanValidationError(
                    "integer input bounds must include a value below the threshold"
                )


TestPlan: TypeAlias = (
    StructuredTestPlan
    | ExactExamplesPlan
    | ExceptionPlan
    | IntervalPlan
    | MultipleArgumentsPlan
)


def _common_fields(target: object, criterion: object) -> None:
    _identifier(target, "target")
    if (
        type(criterion) is not str
        or not criterion.strip()
        or len(criterion) > _MAX_CRITERION_LENGTH
    ):
        raise PlanValidationError(
            "criterion must be non-empty and at most 1000 characters"
        )


def _builtin_exception_name(value: object) -> str:
    if type(value) is not str or not _IDENTIFIER_RE.fullmatch(value):
        raise PlanValidationError("raises must name a builtin Exception class")
    name = value
    if len(name) > _MAX_IDENTIFIER_LENGTH or keyword.iskeyword(name):
        raise PlanValidationError("raises must name a builtin Exception class")
    candidate = getattr(builtins, name, None)
    if (
        not isinstance(candidate, type)
        or not issubclass(candidate, Exception)
        or candidate.__module__ != "builtins"
    ):
        raise PlanValidationError("raises must name a builtin Exception class")
    return name


def _parse_json_value(source: object) -> object:
    if type(source) is not str or len(source) > _MAX_PLAN_LENGTH:
        raise PlanValidationError("plan JSON must be a string at most 65536 characters")
    try:
        return json.loads(source, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        raise PlanValidationError(f"invalid plan JSON: {exc.msg}") from exc
    except PlanValidationError:
        raise
    except (ValueError, RecursionError) as exc:
        raise PlanValidationError("invalid plan JSON structure") from exc


def parse_plan_json(source: object) -> TestPlan:
    """Parse and validate a version 1 or version 2 JSON plan."""
    return parse_plan_mapping(_parse_json_value(source))


def parse_plan_mapping(raw: object) -> TestPlan:
    """Validate an already-decoded version 1 or version 2 plan."""
    plan = _object(raw, "plan")
    if "version" not in plan:
        raise PlanValidationError("plan fields: missing version")
    version = plan["version"]
    if isinstance(version, bool) or not isinstance(version, int):
        raise PlanValidationError("plan version must be 1 or 2")
    if version == 1:
        return StructuredTestPlan.from_mapping(plan)
    if version == 2:
        return _parse_v2_mapping(plan)
    raise PlanValidationError("plan version must be 1 or 2")


def _parse_v2_mapping(plan: Mapping[str, object]) -> TestPlan:
    if "family" not in plan:
        raise PlanValidationError("plan fields: missing family")
    family = plan["family"]
    if type(family) is not str:
        raise PlanValidationError("family must be a string")
    if family == "exact_examples":
        _require_keys(
            plan,
            {"version", "target", "criterion", "family", "argument", "examples"},
            "plan",
        )
        examples_data = plan["examples"]
        if type(examples_data) is not list:
            raise PlanValidationError("examples must be a list")
        examples: list[ExactExample] = []
        for item in examples_data:
            entry = _object(item, "example")
            _require_keys(entry, {"value", "expected"}, "example")
            examples.append(
                ExactExample(
                    _bounded_integer(entry["value"], "example value"),
                    _boolean(entry["expected"], "example expected"),
                )
            )
        return ExactExamplesPlan(
            _identifier(plan["target"], "target"),
            _criterion(plan["criterion"]),
            _argument_identifier(plan["argument"], "argument"),
            tuple(examples),
        )
    if family == "expected_exceptions":
        if "exception_type" in plan:
            raise PlanValidationError(
                "exception_type is not a supported expected_exceptions field; use per-case raises"
            )
        _require_keys(
            plan,
            {"version", "target", "criterion", "family", "argument", "cases"},
            "plan",
        )
        cases_data = plan["cases"]
        if type(cases_data) is not list:
            raise PlanValidationError("cases must be a list")
        cases: list[ExceptionCase] = []
        for item in cases_data:
            entry = _object(item, "case")
            keys = entry.keys()
            if keys == {"value", "expected"}:
                cases.append(
                    ExceptionCase(
                        _bounded_integer(entry["value"], "case value"),
                        expected=_boolean(entry["expected"], "case expected"),
                    )
                )
            elif keys == {"value", "raises"}:
                cases.append(
                    ExceptionCase(
                        _bounded_integer(entry["value"], "case value"),
                        raises=_builtin_exception_name(entry["raises"]),
                    )
                )
            else:
                raise PlanValidationError(
                    "case fields must be exactly value plus expected or raises"
                )
        return ExceptionPlan(
            _identifier(plan["target"], "target"),
            _criterion(plan["criterion"]),
            _argument_identifier(plan["argument"], "argument"),
            tuple(cases),
        )
    if family == "intervals":
        _require_keys(
            plan,
            {
                "version",
                "target",
                "criterion",
                "family",
                "argument",
                "minimum",
                "maximum",
                "true_minimum",
                "true_maximum",
            },
            "plan",
        )
        return IntervalPlan(
            _identifier(plan["target"], "target"),
            _criterion(plan["criterion"]),
            _argument_identifier(plan["argument"], "argument"),
            _bounded_integer(plan["minimum"], "minimum"),
            _bounded_integer(plan["maximum"], "maximum"),
            _bounded_integer(plan["true_minimum"], "true_minimum"),
            _bounded_integer(plan["true_maximum"], "true_maximum"),
        )
    if family == "multiple_arguments":
        _require_keys(
            plan,
            {
                "version",
                "target",
                "criterion",
                "family",
                "arguments",
                "assertion",
            },
            "plan",
        )
        arguments_data = plan["arguments"]
        if type(arguments_data) is not list:
            raise PlanValidationError("arguments must be a list")
        arguments: list[IntegerRange] = []
        for item in arguments_data:
            entry = _object(item, "argument")
            _require_keys(entry, {"argument", "minimum", "maximum"}, "argument")
            arguments.append(
                IntegerRange(
                    _argument_identifier(entry["argument"], "argument"),
                    _bounded_integer(entry["minimum"], "minimum"),
                    _bounded_integer(entry["maximum"], "maximum"),
                )
            )
        assertion_data = _object(plan["assertion"], "assertion")
        _require_keys(assertion_data, {"kind", "thresholds"}, "assertion")
        if assertion_data["kind"] != "true_when_all_at_or_above":
            raise PlanValidationError(
                "assertion kind must be 'true_when_all_at_or_above'"
            )
        thresholds_data = _object(assertion_data["thresholds"], "thresholds")
        names = [item.argument for item in arguments]
        if thresholds_data.keys() != set(names):
            raise PlanValidationError("thresholds must match the argument names")
        thresholds = tuple(
            _bounded_integer(thresholds_data[name], "threshold") for name in names
        )
        return MultipleArgumentsPlan(
            _identifier(plan["target"], "target"),
            _criterion(plan["criterion"]),
            tuple(arguments),
            thresholds,
        )
    raise PlanValidationError(f"unsupported plan family: {family}")


def _criterion(value: object) -> str:
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > _MAX_CRITERION_LENGTH
    ):
        raise PlanValidationError(
            "criterion must be non-empty and at most 1000 characters"
        )
    return value.strip()


def _boolean(value: object, label: str) -> bool:
    if type(value) is not bool:
        raise PlanValidationError(f"{label} must be a boolean")
    return value


def _object(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(type(key) is not str for key in value):
        raise PlanValidationError(f"{label} must be an object with string keys")
    return value


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise PlanValidationError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _require_keys(value: Mapping[str, object], expected: set[str], label: str) -> None:
    if value.keys() != expected:
        missing = expected - value.keys()
        extra = value.keys() - expected
        details = []
        if missing:
            details.append(f"missing {', '.join(sorted(missing))}")
        if extra:
            details.append(f"unsupported {', '.join(sorted(extra))}")
        raise PlanValidationError(f"{label} fields: {'; '.join(details)}")


def _identifier(value: object, label: str) -> str:
    if (
        type(value) is not str
        or not _IDENTIFIER_RE.fullmatch(value)
        or len(value) > _MAX_IDENTIFIER_LENGTH
        or keyword.iskeyword(value)
        or value == "__debug__"
    ):
        raise PlanValidationError(f"{label} must be a Python identifier")
    return value


def _argument_identifier(value: object, label: str) -> str:
    identifier = _identifier(value, label)
    if identifier == _MODULE_ALIAS:
        raise PlanValidationError(f"{label} uses a reserved compiler name")
    return identifier


def _bounded_integer(value: object, label: str) -> int:
    if type(value) is not int:
        raise PlanValidationError(f"{label} must be an integer")
    if not -_MAX_INTEGER_BOUND <= value <= _MAX_INTEGER_BOUND:
        raise PlanValidationError(f"{label} is outside the supported integer range")
    return value
