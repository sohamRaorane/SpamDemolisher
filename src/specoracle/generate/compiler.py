"""Compile validated test plans into fixed Hypothesis test source."""

from __future__ import annotations

import ast

from ..extract import PublicFunction
from .plan import PlanValidationError, StructuredTestPlan


def compile_hypothesis_tests(
    plan: StructuredTestPlan, *, approved_interface: PublicFunction
) -> str:
    """Return source for the supported integer-threshold property only."""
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
    if plan.input_strategy.argument not in accepted_arguments:
        raise PlanValidationError(
            "plan argument does not match the approved interface parameters"
        )

    argument = plan.input_strategy.argument
    if (
        argument in {item.arg for item in function.args.posonlyargs}
        or any(item in function.args.posonlyargs for item in required_positional)
        or any(item.arg != argument for item in required_positional)
        or any(item.arg != argument for item in required_keyword_only)
    ):
        raise PlanValidationError(
            "approved interface requires unsupported additional arguments"
        )

    minimum = plan.input_strategy.minimum
    maximum = plan.input_strategy.maximum
    threshold = plan.assertion.threshold
    return "\n".join(
        (
            "from hypothesis import given, settings, strategies as st",
            "import impl as _specoracle_impl",
            "",
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({argument}=st.integers(min_value={threshold}, max_value={maximum}))",
            f"def test_{plan.target}_true_from_boundary({argument}: int) -> None:",
            f"    assert _specoracle_impl.{plan.target}({argument}={argument}) is True",
            "",
            f"test_{plan.target}_true_from_boundary()",
            "",
            "@settings(max_examples=100, derandomize=True, deadline=None)",
            f"@given({argument}=st.integers(min_value={minimum}, max_value={threshold - 1}))",
            f"def test_{plan.target}_false_below_boundary({argument}: int) -> None:",
            f"    assert _specoracle_impl.{plan.target}({argument}={argument}) is False",
            "",
            f"test_{plan.target}_false_below_boundary()",
            "",
        )
    )
