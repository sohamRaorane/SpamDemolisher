"""Run the deterministic Stage 3 multi-callable fixture in Docker."""

from __future__ import annotations

import argparse
import ast
import json
import tempfile
from pathlib import Path

from src.specoracle.extract import parse_public_functions
from src.specoracle.extract import ExtractError
from src.specoracle.generate.compiler import compile_hypothesis_tests
from src.specoracle.generate.compiler import expected_test_identities
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.verify.sandbox import SandboxError, SandboxLimits, run_sandbox
from evals.run import _PYTEST_PLUGIN_SOURCE, _classify_spec_result
from evals.stage3_mutation import CallableCase, analyse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = ROOT / "evals" / "cases" / "stage3"
DEFAULT_IMAGE = "specoracle-boundary-eligibility:latest"


def _run_target(
    case_dir: Path,
    target: dict[str, str],
    implementation: str,
    image: str,
    timeout: float,
) -> dict[str, object]:
    try:
        plan = StructuredTestPlan.from_json(
            (case_dir / target["plan"]).read_text(encoding="utf-8")
        )
        source = (case_dir / implementation).read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        return {
            "target": target["target"],
            "status": "INCOMPLETE",
            "reason": type(exc).__name__,
        }
    try:
        matches = [
            f
            for f in parse_public_functions(source, target["path"])
            if f.name == target["target"]
        ]
        if len(matches) != 1:
            raise ValueError(
                f"target interface missing or ambiguous: {target['target']}"
            )
        generated = compile_hypothesis_tests(plan, approved_interface=matches[0])
    except (ExtractError, ValueError, TypeError) as exc:
        return {
            "target": target["target"],
            "status": "INCOMPLETE",
            "reason": type(exc).__name__,
        }
    with tempfile.TemporaryDirectory(prefix="specoracle-stage3-") as directory:
        scratch = Path(directory)
        impl = scratch / "impl.py"
        tests = scratch / "test_spec.py"
        plugin = scratch / "specoracle_pytest_plugin.py"
        impl.write_text(source, encoding="utf-8")
        tests.write_text(generated, encoding="utf-8")
        plugin.write_text(_PYTEST_PLUGIN_SOURCE, encoding="utf-8")
        try:
            result = run_sandbox(
                [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "specoracle_pytest_plugin",
                    "test_spec.py",
                ],
                files={
                    "impl.py": impl,
                    "test_spec.py": tests,
                    "specoracle_pytest_plugin.py": plugin,
                },
                source_root=scratch,
                image=image,
                limits=SandboxLimits(timeout_seconds=timeout),
            )
        except SandboxError as exc:
            return {
                "target": target["target"],
                "status": "INCOMPLETE",
                "reason": type(exc).__name__,
            }
    if result.timed_out or result.cleanup_error or result.exit_code not in (0, 1):
        return {
            "target": target["target"],
            "status": "INCOMPLETE",
            "reason": "sandbox execution incomplete",
        }
    complete, passed = _classify_spec_result(result, expected_test_identities(plan))
    if not complete:
        return {
            "target": target["target"],
            "status": "INCOMPLETE",
            "reason": "pytest evidence incomplete",
        }
    return {"target": target["target"], "status": "PASS" if passed else "FAIL"}


def run_evaluation(
    cases_root: Path | None = None, image: str = DEFAULT_IMAGE, timeout: float = 30
) -> dict[str, object]:
    cases = cases_root or DEFAULT_CASES
    detection = {"detected": 0, "eligible": 0}
    false_alarms = {"false_positive": 0, "eligible_clean": 0}
    coverage = {"supported": 0, "eligible": 0}
    outcomes: list[dict[str, object]] = []
    fixture_error = False
    expected_partial_target: str | None = None
    try:
        case_dir = cases / "multi_callable"
        manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        expected_partial_target = manifest.get("partial_failure", {}).get(
            "incomplete_target"
        )
        clean = manifest["targets"]
        for target in clean:
            coverage["eligible"] += 1
            item = _run_target(case_dir, target, target["path"], image, timeout)
            outcomes.append({"case": "clean", **item})
            if item["status"] == "PASS":
                coverage["supported"] += 1
                false_alarms["eligible_clean"] += 1
            elif item["status"] == "FAIL":
                coverage["supported"] += 1
                false_alarms["eligible_clean"] += 1
                false_alarms["false_positive"] += 1
        for defect in manifest["defects"]:
            target = next(t for t in clean if t["target"] == defect["target"])
            item = _run_target(
                case_dir, target, defect["implementation"], image, timeout
            )
            outcomes.append({"case": defect["label"], **item})
            if item["status"] in {"PASS", "FAIL"}:
                detection["eligible"] += 1
            if item["status"] == "FAIL":
                detection["detected"] += 1
        regression = manifest["regression"]
        target = next(t for t in clean if t["target"] == regression["target"])
        reg = _run_target(
            case_dir, target, regression["implementation"], image, timeout
        )
        outcomes.append({"case": regression["label"], **reg})
        unclear_path = case_dir / manifest["unclear"]["ticket"]
        unclear_text = unclear_path.read_text(encoding="utf-8")
        unclear_is_ambiguous = (
            "use your judgment" in unclear_text.casefold()
            and "reasonable" in unclear_text.casefold()
            and not any(char.isdigit() for char in unclear_text)
        )
        outcomes.append(
            {
                "case": "unclear_ticket",
                "status": "EXCLUDED" if unclear_is_ambiguous else "INCOMPLETE",
            }
        )
        unsupported_path = case_dir / manifest["unsupported"]["implementation"]
        unsupported_tree = ast.parse(unsupported_path.read_text(encoding="utf-8"))
        unsupported_target = manifest["unsupported"]["target"]
        is_async = any(
            isinstance(node, ast.AsyncFunctionDef) and node.name == unsupported_target
            for node in unsupported_tree.body
        )
        outcomes.append(
            {
                "case": "unsupported_signature",
                "status": "UNSUPPORTED" if is_async else "INCOMPLETE",
            }
        )
        # Explicit partial failure: keep two completed siblings and one incomplete target.
        for target in clean:
            if target["target"] == manifest["partial_failure"]["incomplete_target"]:
                partial_target = {**target, "path": "missing_partial_target.py"}
                partial = _run_target(
                    case_dir,
                    partial_target,
                    "missing_partial_target.py",
                    image,
                    timeout,
                )
                outcomes.append({"case": "partial_target", **partial})
            else:
                partial_sibling = _run_target(
                    case_dir, target, target["path"], image, timeout
                )
                outcomes.append({"case": "partial_target", **partial_sibling})
        mutation_cases = []
        for target in clean:
            implementation_path = case_dir / target["path"]
            tree = ast.parse(implementation_path.read_text(encoding="utf-8"))
            nodes = [
                node
                for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == target["target"]
            ]
            if len(nodes) != 1:
                raise ValueError(f"callable range missing: {target['target']}")
            node = nodes[0]
            mutation_cases.append(
                CallableCase(
                    target["target"],
                    implementation_path,
                    case_dir / target["pr_tests"],
                    frozenset(range(node.lineno, node.end_lineno + 1)),
                )
            )
        mutation = analyse(
            mutation_cases,
            image=image,
            limits=SandboxLimits(timeout_seconds=timeout),
        )
        mutation_incomplete = (
            mutation["summary"]["callables"]["incomplete"]
            + mutation["summary"]["callables"]["failed"]
        )
        outcomes.append(
            {
                "case": "per_callable_mutation",
                "status": "INCOMPLETE" if mutation_incomplete else "RECORDED",
                "evidence": mutation,
            }
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        StopIteration,
        json.JSONDecodeError,
    ) as exc:
        fixture_error = True
        outcomes.append(
            {
                "case": "fixture_load",
                "status": "INCOMPLETE",
                "reason": type(exc).__name__,
            }
        )
    incomplete = sum(item["status"] == "INCOMPLETE" for item in outcomes)
    unexpected_incomplete = any(
        item["status"] == "INCOMPLETE"
        and not (
            item.get("case") == "partial_target"
            and item.get("target") == expected_partial_target
        )
        for item in outcomes
    )
    return {
        "status": "INCOMPLETE"
        if fixture_error or unexpected_incomplete
        else "COMPLETE",
        "detection": detection,
        "false_alarms": false_alarms,
        "callable_coverage": coverage,
        "incomplete": {"count": incomplete, "attempted": len(outcomes)},
        "cases": outcomes,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args(argv)
    result = run_evaluation(args.cases, args.image, args.timeout)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 1 if result["status"] != "COMPLETE" else 0


if __name__ == "__main__":
    raise SystemExit(main())
