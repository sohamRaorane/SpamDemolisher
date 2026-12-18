from __future__ import annotations

import ast
import json
from pathlib import Path

from src.specoracle.generate.plan import StructuredTestPlan

CASE_ROOT = Path(__file__).resolve().parents[1] / "evals" / "cases"


def _return_expression(filename: Path, target: str) -> ast.expr:
    tree = ast.parse(filename.read_text(encoding="utf-8"))
    function = next(
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == target
    )
    return function.body[0].value


def test_every_golden_case_matches_its_plan_and_witness_without_execution() -> None:
    case_dirs = sorted(path.parent for path in CASE_ROOT.glob("*/case.json"))
    assert len(case_dirs) == 20

    for case_dir in case_dirs:
        manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        ticket = (case_dir / manifest["ticket"]).read_text(encoding="utf-8")
        plan = StructuredTestPlan.from_json(
            (case_dir / manifest["plan"]).read_text(encoding="utf-8")
        )
        assert manifest["case_id"] == case_dir.name
        assert plan.criterion in ticket
        assert plan.target == manifest["target"]
        assert plan.input_strategy.argument == manifest["argument"]
        assert plan.assertion.threshold == manifest["threshold"]

        argument = manifest["argument"]
        threshold = manifest["threshold"]
        for bug in manifest["bugs"]:
            assert bug["witness"] == threshold
            good = _return_expression(
                case_dir / manifest["good_implementation"], manifest["target"]
            )
            faulty = _return_expression(
                case_dir / bug["implementation"], manifest["target"]
            )
            for expression, expected in ((good, ast.GtE), (faulty, ast.Gt)):
                assert isinstance(expression, ast.Compare)
                assert isinstance(expression.left, ast.Name)
                assert expression.left.id == argument
                assert isinstance(expression.ops[0], expected)
                assert isinstance(expression.comparators[0], ast.Constant)
                assert expression.comparators[0].value == threshold

            weak_tests = (case_dir / manifest["pr_tests"]).read_text(encoding="utf-8")
            assert f"{argument}={threshold}" not in weak_tests
