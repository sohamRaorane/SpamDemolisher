"""Compile validated test plans into fixed Hypothesis test source."""

from __future__ import annotations

import ast
import keyword
import re
from dataclasses import dataclass

from ..extract import PublicFunction
from .plan import (
    ExactExamplesPlan,
    ExceptionPlan,
    IntervalPlan,
    MultipleArgumentsPlan,
    PlanValidationError,
    StructuredTestPlan,
    TestPlan,
)

COMPILER_IDENTITY = "specoracle-hypothesis-compiler-v1"
_MODULE_PART_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MODULE_ALIAS = "_specoracle_impl"


@dataclass(frozen=True)
class CompiledTests:
    """Generated test source and the exact test identities it declares."""

    source: str
    expected_tests: tuple[str, ...]


def _require_plan(plan: object) -> TestPlan:
    if type(plan) not in (
        StructuredTestPlan,
        ExactExamplesPlan,
        ExceptionPlan,
        IntervalPlan,
        MultipleArgumentsPlan,
    ):
        raise PlanValidationError("an exactly validated structured plan is required")
    return plan  # type: ignore[return-value]


def _validate_module_name(module_name: object) -> str:
    if type(module_name) is not str or not module_name:
        raise PlanValidationError("module_name must be a dotted Python identifier")
    if len(module_name) > 256:
        raise PlanValidationError("module_name exceeds the length limit")
    parts = module_name.split(".")
    if any(
        not _MODULE_PART_RE.fullmatch(part)
        or keyword.iskeyword(part)
        or part == _MODULE_ALIAS
        for part in parts
    ):
        raise PlanValidationError("module_name must be a dotted Python identifier")
    if module_name == _MODULE_ALIAS:
        raise PlanValidationError("module_name uses a reserved compiler name")
    return module_name


def _plan_arguments(plan: TestPlan) -> tuple[str, ...]:
    if type(plan) is StructuredTestPlan:
        return (plan.input_strategy.argument,)
    if type(plan) in (ExactExamplesPlan, ExceptionPlan, IntervalPlan):
        return (plan.argument,)  # type: ignore[union-attr]
    assert type(plan) is MultipleArgumentsPlan
    return tuple(item.argument for item in plan.arguments)


def expected_test_identities(plan: TestPlan) -> tuple[str, ...]:
    """Return the test functions that a compiled supported plan declares."""
    plan = _require_plan(plan)
    if type(plan) is StructuredTestPlan:
        return (
            f"test_{plan.target}_true_from_boundary",
            f"test_{plan.target}_false_below_boundary",
        )
    if type(plan) is ExactExamplesPlan:
        return tuple(
            f"test_{plan.target}_example_{index}"
            for index in range(len(plan.examples))
        )
    if type(plan) is ExceptionPlan:
        return tuple(
            f"test_{plan.target}_case_{index}" for index in range(len(plan.cases))
        )
    if type(plan) is IntervalPlan:
        return (
            f"test_{plan.target}_true_in_interval",
            f"test_{plan.target}_false_outside_interval",
        )
    assert type(plan) is MultipleArgumentsPlan
    return (
        f"test_{plan.target}_true_when_all_at_or_above",
        *(
            f"test_{plan.target}_false_when_{item.argument}_below"
            for item in plan.arguments
        ),
    )


def compile_plan_tests(
    plan: TestPlan,
    *,
    approved_interface: PublicFunction,
    module_name: str = "impl",
) -> CompiledTests:
    """Compile the plan and report the identities the compiler declared."""
    plan = _require_plan(plan)
    source = compile_hypothesis_tests(
        plan, approved_interface=approved_interface, module_name=module_name
    )
    return CompiledTests(source, expected_test_identities(plan))


def _approved_function(
    plan: TestPlan, approved_interface: PublicFunction
) -> ast.FunctionDef:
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
    plan_arguments = set(_plan_arguments(plan))
    if not plan_arguments <= accepted_arguments:
        raise PlanValidationError(
            "plan argument does not match the approved interface parameters"
        )
    if (
        any(item in {arg.arg for arg in function.args.posonlyargs} for item in plan_arguments)
        or any(item in function.args.posonlyargs for item in required_positional)
        or any(item.arg not in plan_arguments for item in required_positional)
        or any(item.arg not in plan_arguments for item in required_keyword_only)
    ):
        raise PlanValidationError(
            "approved interface requires unsupported additional arguments"
        )
    return function


def compile_hypothesis_tests(
    plan: TestPlan,
    *,
    approved_interface: PublicFunction,
    module_name: str = "impl",
) -> str:
    """Return deterministic test source for a supported validated plan."""
    plan = _require_plan(plan)
    module = _validate_module_name(module_name)
    _approved_function(plan, approved_interface)
    if type(plan) is StructuredTestPlan:
        return _compile_threshold(plan, module)
    if type(plan) is ExactExamplesPlan:
        return _compile_examples(plan, module)
    if type(plan) is ExceptionPlan:
        return _compile_exceptions(plan, module)
    if type(plan) is IntervalPlan:
        return _compile_intervals(plan, module)
    assert type(plan) is MultipleArgumentsPlan
    return _compile_multiple_arguments(plan, module)


def _header(module: str) -> tuple[str, ...]:
    return (
        "from hypothesis import given, settings, strategies as st",
        f"import {module} as {_MODULE_ALIAS}",
        "",
    )


def _compile_threshold(plan: StructuredTestPlan, module: str) -> str:
    argument = plan.input_strategy.argument
    true_test, false_test = expected_test_identities(plan)
    minimum = plan.input_strategy.minimum
    maximum = plan.input_strategy.maximum
    threshold = plan.assertion.threshold
    return "\n".join(
        (
            *_header(module),
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({argument}=st.integers(min_value={threshold}, max_value={maximum}))",
            f"def {true_test}({argument}: int) -> None:",
            f"    assert {_MODULE_ALIAS}.{plan.target}({argument}={argument}) is True",
            "",
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({argument}=st.integers(min_value={minimum}, max_value={threshold - 1}))",
            f"def {false_test}({argument}: int) -> None:",
            f"    assert {_MODULE_ALIAS}.{plan.target}({argument}={argument}) is False",
        )
    )


def _compile_examples(plan: ExactExamplesPlan, module: str) -> str:
    lines = list(_header(module))
    for index, example in enumerate(plan.examples):
        test_name = f"test_{plan.target}_example_{index}"
        expected = "True" if example.expected else "False"
        lines.extend(
            (
                f"def {test_name}() -> None:",
                (
                    f"    assert {_MODULE_ALIAS}.{plan.target}"
                    f"({plan.argument}={example.value}) is {expected}"
                ),
                "",
            )
        )
    return "\n".join(lines[:-1])


def _compile_exceptions(plan: ExceptionPlan, module: str) -> str:
    lines = list(_header(module))
    for index, case in enumerate(plan.cases):
        test_name = f"test_{plan.target}_case_{index}"
        call = f"{_MODULE_ALIAS}.{plan.target}({plan.argument}={case.value})"
        if case.raises is not None:
            lines.extend(
                (
                    f"def {test_name}() -> None:",
                    "    try:",
                    f"        {call}",
                    f"    except {case.raises}:",
                    "        return",
                    f'    raise AssertionError("expected {case.raises}")',
                    "",
                )
            )
        else:
            expected = "True" if case.expected else "False"
            lines.extend(
                (
                    f"def {test_name}() -> None:",
                    f"    assert {call} is {expected}",
                    "",
                )
            )
    return "\n".join(lines[:-1])


def _compile_intervals(plan: IntervalPlan, module: str) -> str:
    true_test, false_test = expected_test_identities(plan)
    false_ranges: list[str] = []
    if plan.minimum < plan.true_minimum:
        false_ranges.append(
            f"st.integers(min_value={plan.minimum}, "
            f"max_value={plan.true_minimum - 1})"
        )
    if plan.true_maximum < plan.maximum:
        false_ranges.append(
            f"st.integers(min_value={plan.true_maximum + 1}, "
            f"max_value={plan.maximum})"
        )
    if len(false_ranges) == 2:
        false_strategy = f"st.one_of({false_ranges[0]}, {false_ranges[1]})"
    else:
        false_strategy = false_ranges[0]
    argument = plan.argument
    return "\n".join(
        (
            *_header(module),
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            (
                f"@given({argument}=st.integers(min_value={plan.true_minimum}, "
                f"max_value={plan.true_maximum}))"
            ),
            f"def {true_test}({argument}: int) -> None:",
            f"    assert {_MODULE_ALIAS}.{plan.target}({argument}={argument}) is True",
            "",
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({argument}={false_strategy})",
            f"def {false_test}({argument}: int) -> None:",
            f"    assert {_MODULE_ALIAS}.{plan.target}({argument}={argument}) is False",
        )
    )


def _compile_multiple_arguments(plan: MultipleArgumentsPlan, module: str) -> str:
    names = [item.argument for item in plan.arguments]
    true_test = f"test_{plan.target}_true_when_all_at_or_above"
    true_strategies = [
        f"{item.argument}=st.integers(min_value={threshold}, max_value={item.maximum})"
        for item, threshold in zip(plan.arguments, plan.thresholds, strict=True)
    ]
    lines = list(_header(module))
    lines.extend(
        (
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({', '.join(true_strategies)})",
            f"def {true_test}({', '.join(f'{name}: int' for name in names)}) -> None:",
            (
                f"    assert {_MODULE_ALIAS}.{plan.target}"
                f"({', '.join(f'{name}={name}' for name in names)}) is True"
            ),
            "",
        )
    )
    for target_argument, threshold in zip(
        plan.arguments, plan.thresholds, strict=True
    ):
        false_test = f"test_{plan.target}_false_when_{target_argument.argument}_below"
        strategies = [
            (
                f"{item.argument}=st.integers(min_value={item.minimum}, "
                f"max_value={threshold - 1})"
                if item.argument == target_argument.argument
                else (
                    f"{item.argument}=st.integers(min_value={item.minimum}, "
                    f"max_value={item.maximum})"
                )
            )
            for item in plan.arguments
        ]
        lines.extend(
            (
                "@settings(max_examples=100, derandomize=True, deadline=None)",
                f"@given({', '.join(strategies)})",
                (
                    f"def {false_test}"
                    f"({', '.join(f'{name}: int' for name in names)}) -> None:"
                ),
                (
                    f"    assert {_MODULE_ALIAS}.{plan.target}"
                    f"({', '.join(f'{name}={name}' for name in names)}) is False"
                ),
                "",
            )
        )
    return "\n".join(lines[:-1])
