"""Tests for structured plan validation and safe code compilation."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.specoracle.generate.compiler import (
    compile_hypothesis_tests,
    compile_plan_tests,
)
from src.specoracle.generate.plan import (
    ExactExamplesPlan,
    ExceptionPlan,
    IntegerRange,
    IntervalPlan,
    MultipleArgumentsPlan,
    PlanValidationError,
    StructuredTestPlan,
    TrueAtOrAbove,
    parse_plan_json,
    parse_plan_mapping,
)
from src.specoracle.extract import PublicFunction, parse_public_functions
from src.specoracle.verify import SandboxLimits, run_sandbox

PLAN_PATH = (
    Path(__file__).resolve().parents[1]
    / "evals"
    / "cases"
    / "boundary_eligibility"
    / "spec_plan.json"
)


def extract_interface(source: str) -> PublicFunction:
    return parse_public_functions(source, "impl.py")[0]


APPROVED_INTERFACE = extract_interface("def is_eligible(age: int) -> bool:\n    pass\n")


def load_plan_mapping() -> dict[str, object]:
    return json.loads(PLAN_PATH.read_text(encoding="utf-8"))


def test_fixed_plan_validates_and_compiles_to_deterministic_hypothesis_source() -> None:
    plan = StructuredTestPlan.from_json(PLAN_PATH.read_text(encoding="utf-8"))
    source = compile_hypothesis_tests(plan, approved_interface=APPROVED_INTERFACE)

    ast.parse(source)
    compile(source, "<generated-plan>", "exec")
    assert "derandomize=True" in source
    assert "@given(age=st.integers(min_value=18, max_value=100))" in source
    assert "@given(age=st.integers(min_value=0, max_value=17))" in source
    assert "_specoracle_impl.is_eligible(age=age) is True" in source
    assert "_specoracle_impl.is_eligible(age=age) is False" in source
    assert "Eligibility is true" not in source


def test_fixture_plan_criterion_is_an_exact_ticket_substring() -> None:
    case_dir = PLAN_PATH.parent
    plan = StructuredTestPlan.from_json(PLAN_PATH.read_text(encoding="utf-8"))
    ticket = (case_dir / "ticket.md").read_text(encoding="utf-8")

    assert plan.criterion in ticket


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda plan: plan.update(
                target="is_eligible; __import__('os').system('bad')"
            ),
            "target",
        ),
        (lambda plan: plan.update(extra="not supported"), "unsupported"),
        (lambda plan: plan["input"].update(minimum=True), "minimum must be an integer"),
        (
            lambda plan: plan["assertion"].update(threshold=101),
            "within the integer input bounds",
        ),
        (
            lambda plan: plan["assertion"].update(argument="other"),
            "must match the input argument",
        ),
        (lambda plan: plan.update(version=1.0), "version must be 1"),
    ],
)
def test_invalid_plan_is_rejected(mutate: object, message: str) -> None:
    plan = load_plan_mapping()
    mutate(plan)  # type: ignore[operator]
    with pytest.raises(PlanValidationError, match=message):
        StructuredTestPlan.from_mapping(plan)


def test_plan_rejects_unknown_strategy_and_assertion_kinds() -> None:
    plan = load_plan_mapping()
    plan["input"]["kind"] = "python_expression"
    with pytest.raises(PlanValidationError, match="input kind"):
        StructuredTestPlan.from_mapping(plan)

    plan = load_plan_mapping()
    plan["assertion"]["kind"] = "arbitrary_python"
    with pytest.raises(PlanValidationError, match="assertion kind"):
        StructuredTestPlan.from_mapping(plan)


def test_invalid_json_is_reported_explicitly() -> None:
    with pytest.raises(PlanValidationError, match="invalid plan JSON"):
        StructuredTestPlan.from_json("{bad json")


@pytest.mark.parametrize(
    "source",
    [
        "[" * 2000 + "0" + "]" * 2000,
        " " * 65537,
    ],
    ids=["deeply-nested", "oversized"],
)
def test_invalid_or_oversized_json_is_normalized(source: str) -> None:
    with pytest.raises(PlanValidationError):
        StructuredTestPlan.from_json(source)


def test_duplicate_json_field_in_a_valid_plan_is_rejected() -> None:
    source = PLAN_PATH.read_text(encoding="utf-8")
    duplicate = source.replace('"version": 1,', '"version": 1,\n  "version": 1,', 1)
    with pytest.raises(PlanValidationError, match="duplicate JSON field: version"):
        StructuredTestPlan.from_json(duplicate)


def test_direct_plan_construction_cannot_bypass_validation() -> None:
    with pytest.raises(PlanValidationError, match="target"):
        StructuredTestPlan(
            "is_eligible; print('injected')",
            "age rule",
            IntegerRange("age", 0, 100),
            TrueAtOrAbove("age", 18),
        )

    class ForgedInt(int):
        def __format__(self, spec: str) -> str:
            return "18); __import__('os').system('bad'); (18"

    with pytest.raises(PlanValidationError, match="maximum must be an integer"):
        IntegerRange("age", 0, ForgedInt(100))

    class ForgedString(str):
        def __format__(self, spec: str) -> str:
            return "age); __import__('os').system('bad'); (age"

    with pytest.raises(PlanValidationError, match="input argument"):
        IntegerRange(ForgedString("age"), 0, 100)

    class ForgedIntegerRange(IntegerRange):
        def __post_init__(self) -> None:
            pass

    class ForgedAssertion(TrueAtOrAbove):
        def __post_init__(self) -> None:
            pass

    with pytest.raises(PlanValidationError, match="input_strategy must be"):
        StructuredTestPlan(
            "is_eligible",
            "age rule",
            ForgedIntegerRange("age", 0, 100),
            TrueAtOrAbove("age", 18),
        )

    with pytest.raises(PlanValidationError, match="assertion must be"):
        StructuredTestPlan(
            "is_eligible",
            "age rule",
            IntegerRange("age", 0, 100),
            ForgedAssertion("other", 999_999),
        )

    class ForgedPlan(StructuredTestPlan):
        def __post_init__(self) -> None:
            pass

    forged_plan = ForgedPlan(
        "is_eligible",
        "age rule",
        IntegerRange("age", 0, 100),
        TrueAtOrAbove("age", 999),
    )
    with pytest.raises(PlanValidationError, match="exactly validated"):
        compile_hypothesis_tests(forged_plan, approved_interface=APPROVED_INTERFACE)


def test_generated_argument_cannot_shadow_module_or_compile_time_constant() -> None:
    plan = load_plan_mapping()
    plan["input"]["argument"] = "_specoracle_impl"
    plan["assertion"]["argument"] = "_specoracle_impl"
    with pytest.raises(PlanValidationError, match="reserved compiler name"):
        StructuredTestPlan.from_mapping(plan)

    plan = load_plan_mapping()
    plan["input"]["argument"] = "__debug__"
    plan["assertion"]["argument"] = "__debug__"
    with pytest.raises(PlanValidationError, match="Python identifier"):
        StructuredTestPlan.from_mapping(plan)


def test_argument_named_impl_does_not_shadow_imported_implementation() -> None:
    plan = load_plan_mapping()
    plan["input"]["argument"] = "impl"
    plan["assertion"]["argument"] = "impl"
    interface = extract_interface("def is_eligible(impl: int) -> bool:\n    pass\n")
    source = compile_hypothesis_tests(
        StructuredTestPlan.from_mapping(plan), approved_interface=interface
    )
    compile(source, "<generated-plan>", "exec")
    assert "import impl as _specoracle_impl" in source
    assert "_specoracle_impl.is_eligible(impl=impl)" in source


def test_compiler_requires_plan_target_and_argument_from_approved_interface() -> None:
    plan = StructuredTestPlan.from_json(PLAN_PATH.read_text(encoding="utf-8"))
    other_target = extract_interface(
        "def other_function(age: int) -> bool:\n    pass\n"
    )
    with pytest.raises(PlanValidationError, match="target does not match"):
        compile_hypothesis_tests(plan, approved_interface=other_target)

    other_parameter = extract_interface(
        "def is_eligible(years: int) -> bool:\n    pass\n"
    )
    with pytest.raises(PlanValidationError, match="argument does not match"):
        compile_hypothesis_tests(plan, approved_interface=other_parameter)

    for source in (
        "def is_eligible(age: int, country: str) -> bool:\n    pass\n",
        "def is_eligible(age: int, /) -> bool:\n    pass\n",
        "def is_eligible(age: int, *, country: str) -> bool:\n    pass\n",
    ):
        with pytest.raises(PlanValidationError, match="additional arguments"):
            compile_hypothesis_tests(plan, approved_interface=extract_interface(source))


def test_generated_hypothesis_plan_replays_in_sandbox(tmp_path: Path) -> None:
    image = "specoracle-boundary-eligibility:latest"
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI is unavailable")
    try:
        engine = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        image_check = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine or the Hypothesis image is unavailable")
    if engine.returncode != 0 or image_check.returncode != 0:
        pytest.skip("Docker engine or the Hypothesis image is unavailable")

    plan = StructuredTestPlan.from_json(PLAN_PATH.read_text(encoding="utf-8"))
    generated = compile_hypothesis_tests(plan, approved_interface=APPROVED_INTERFACE)
    (tmp_path / "test_spec.py").write_text(generated, encoding="utf-8")

    fixture_impls = {
        "good": "good_impl.py",
        "buggy": "buggy_impl_off_by_one.py",
    }
    results = {}
    for label, fixture_name in fixture_impls.items():
        shutil.copyfile(PLAN_PATH.parent / fixture_name, tmp_path / "impl.py")
        results[label] = run_sandbox(
            ["python", "-m", "pytest", "-q", "-rA", "test_spec.py"],
            files={
                "impl.py": tmp_path / "impl.py",
                "test_spec.py": tmp_path / "test_spec.py",
            },
            source_root=tmp_path,
            image=image,
            limits=SandboxLimits(timeout_seconds=30.0),
        )

    good = results["good"]
    assert good.timed_out is False
    assert good.exit_code == 0, good.stdout + good.stderr
    assert "2 passed" in good.stdout + good.stderr
    assert "skipped" not in good.stdout + good.stderr

    buggy = results["buggy"]
    output = buggy.stdout + buggy.stderr
    assert buggy.timed_out is False
    assert buggy.exit_code != 0, output
    assert "age=18" in output


@pytest.mark.parametrize(
    ("raw", "expected_type", "expected_tests", "snippets"),
    [
        (
            {
                "version": 2,
                "target": "is_eligible",
                "criterion": "Eligibility is true at 18",
                "family": "exact_examples",
                "argument": "age",
                "examples": [
                    {"value": 17, "expected": False},
                    {"value": 18, "expected": True},
                ],
            },
            ExactExamplesPlan,
            ("test_is_eligible_example_0", "test_is_eligible_example_1"),
            (
                "import pkg.rules as _specoracle_impl",
                "_specoracle_impl.is_eligible(age=17) is False",
                "_specoracle_impl.is_eligible(age=18) is True",
            ),
        ),
        (
            {
                "version": 2,
                "target": "is_eligible",
                "criterion": "Negative ages raise ValueError",
                "family": "expected_exceptions",
                "argument": "age",
                "cases": [
                    {"value": -1, "raises": "ValueError"},
                    {"value": 18, "expected": True},
                ],
            },
            ExceptionPlan,
            ("test_is_eligible_case_0", "test_is_eligible_case_1"),
            (
                "import pkg.rules as _specoracle_impl",
                "except ValueError:",
                'raise AssertionError("expected ValueError")',
            ),
        ),
        (
            {
                "version": 2,
                "target": "is_eligible",
                "criterion": "Eligibility is true from 18 through 65",
                "family": "intervals",
                "argument": "age",
                "minimum": 0,
                "maximum": 100,
                "true_minimum": 18,
                "true_maximum": 65,
            },
            IntervalPlan,
            (
                "test_is_eligible_true_in_interval",
                "test_is_eligible_false_outside_interval",
            ),
            (
                "import pkg.rules as _specoracle_impl",
                "@given(age=st.one_of(st.integers(min_value=0, max_value=17), "
                "st.integers(min_value=66, max_value=100)))",
            ),
        ),
    ],
)
def test_v2_single_argument_families_round_trip_and_compile(
    raw: dict[str, object],
    expected_type: type[object],
    expected_tests: tuple[str, ...],
    snippets: tuple[str, ...],
) -> None:
    plan = parse_plan_json(json.dumps(raw))
    assert type(plan) is expected_type
    assert parse_plan_mapping(raw) == plan
    compiled = compile_plan_tests(
        plan,
        approved_interface=APPROVED_INTERFACE,
        module_name="pkg.rules",
    )
    assert compiled.expected_tests == expected_tests
    ast.parse(compiled.source)
    compile(compiled.source, "<generated-v2>", "exec")
    for snippet in snippets:
        assert snippet in compiled.source


def test_v2_multiple_arguments_compiles_all_threshold_tests() -> None:
    interface = parse_public_functions(
        "def qualifies(total: int, items: int) -> bool:\n    pass\n", "impl.py"
    )[0]
    raw = {
        "version": 2,
        "target": "qualifies",
        "criterion": "Free shipping requires total and items at thresholds",
        "family": "multiple_arguments",
        "arguments": [
            {"argument": "total", "minimum": 0, "maximum": 100},
            {"argument": "items", "minimum": 0, "maximum": 10},
        ],
        "assertion": {
            "kind": "true_when_all_at_or_above",
            "thresholds": {"total": 50, "items": 2},
        },
    }
    plan = parse_plan_mapping(raw)
    assert type(plan) is MultipleArgumentsPlan
    compiled = compile_plan_tests(
        plan,
        approved_interface=interface,
        module_name="pkg.rules",
    )
    assert compiled.expected_tests == (
        "test_qualifies_true_when_all_at_or_above",
        "test_qualifies_false_when_total_below",
        "test_qualifies_false_when_items_below",
    )
    compile(compiled.source, "<generated-v2-multi>", "exec")
    assert (
        "@given(total=st.integers(min_value=50, max_value=100), "
        "items=st.integers(min_value=2, max_value=10))" in compiled.source
    )
    assert "max_value=49" in compiled.source
    assert "max_value=1" in compiled.source


def test_expected_exceptions_rejects_top_level_exception_type() -> None:
    raw = {
        "version": 2,
        "target": "is_eligible",
        "criterion": "Negative ages raise ValueError",
        "family": "expected_exceptions",
        "argument": "age",
        "exception_type": "ValueError",
        "cases": [{"value": -1, "raises": "ValueError"}],
    }

    with pytest.raises(PlanValidationError, match="exception_type.*per-case raises"):
        parse_plan_mapping(raw)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda plan: plan.pop("family"), "missing family"),
        (lambda plan: plan.update(family="unknown"), "unsupported plan family"),
        (
            lambda plan: (
                plan.clear(),
                plan.update(
                    {
                        "version": 2,
                        "target": "is_eligible",
                        "criterion": "Eligibility",
                        "family": "expected_exceptions",
                        "argument": "age",
                        "cases": [{"value": -1, "raises": "os.system"}],
                    }
                ),
            ),
            "builtin Exception",
        ),
        (
            lambda plan: (
                plan.clear(),
                plan.update(
                    {
                        "version": 2,
                        "target": "is_eligible",
                        "criterion": "Eligibility",
                        "family": "intervals",
                        "argument": "age",
                        "minimum": 18,
                        "maximum": 65,
                        "true_minimum": 18,
                        "true_maximum": 65,
                    }
                ),
            ),
            "outside the true interval",
        ),
        (
            lambda plan: plan.update(
                {
                    "version": 2,
                    "family": "exact_examples",
                    "argument": "age",
                    "examples": [
                        {"value": 18, "expected": True},
                        {"value": 18, "expected": False},
                    ],
                }
            ),
            "distinct",
        ),
        (
            lambda plan: (
                plan.clear(),
                plan.update(
                    {
                        "version": 2,
                        "target": "qualifies",
                        "criterion": "Thresholds",
                        "family": "multiple_arguments",
                        "arguments": [
                            {"argument": "total", "minimum": 50, "maximum": 100},
                            {"argument": "items", "minimum": 0, "maximum": 10},
                        ],
                        "assertion": {
                            "kind": "true_when_all_at_or_above",
                            "thresholds": {"total": 50, "items": 2},
                        },
                    }
                ),
            ),
            "below the threshold",
        ),
    ],
)
def test_v2_invalid_plans_are_rejected(mutate: object, message: str) -> None:
    plan: dict[str, object] = {
        "version": 2,
        "target": "is_eligible",
        "criterion": "Eligibility",
        "family": "exact_examples",
        "argument": "age",
        "examples": [{"value": 18, "expected": True}],
    }
    mutate(plan)  # type: ignore[operator]
    with pytest.raises(PlanValidationError, match=message):
        parse_plan_mapping(plan)
