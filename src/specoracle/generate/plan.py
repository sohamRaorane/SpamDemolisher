"""Parse the deliberately small, non-executable test-plan format."""

from __future__ import annotations

import json
import keyword
import re
from collections.abc import Mapping
from dataclasses import dataclass

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MAX_IDENTIFIER_LENGTH = 128
_MAX_INTEGER_BOUND = 1_000_000
_MAX_CRITERION_LENGTH = 1_000
_MAX_PLAN_LENGTH = 65_536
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
