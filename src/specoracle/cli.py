"""Fail-closed command for the labeled boundary evaluation."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from .extract import ExtractError, extract_changes, parse_public_functions
from .generate.compiler import compile_hypothesis_tests
from .generate.plan import PlanValidationError, StructuredTestPlan
from .report import CheckResult, render_markdown
from .verify.mutation_runner import MutationReport, evaluate_mutants
from .verify.sandbox import DEFAULT_IMAGE, SandboxError, SandboxLimits, run_sandbox

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CASE = _ROOT / "evals" / "cases" / "boundary_eligibility"


def _head_blob(repo: Path, head: str, relative_path: str) -> str:
    result = subprocess.run(
        ["git", "show", f"{head}:{relative_path}"],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError(f"head snapshot does not contain {relative_path}")
    return result.stdout.decode("utf-8", errors="strict")


def _run_check(args: argparse.Namespace) -> tuple[CheckResult, int]:
    case_dir = Path(args.case_dir).resolve(strict=True)
    implementation = (case_dir / args.implementation).resolve(strict=True)
    tests = (case_dir / args.tests).resolve(strict=True)
    ticket_path = (case_dir / args.ticket).resolve(strict=True)
    plan_path = (case_dir / args.plan).resolve(strict=True)
    repo = Path.cwd().resolve()
    relative_ticket = ticket_path.relative_to(repo).as_posix()
    relative_implementation = implementation.relative_to(repo).as_posix()
    source = _head_blob(repo, args.head, relative_implementation)
    ticket = _head_blob(repo, args.head, relative_ticket)
    test_source = _head_blob(repo, args.head, tests.relative_to(repo).as_posix())
    plan_source = _head_blob(repo, args.head, plan_path.relative_to(repo).as_posix())
    extraction = extract_changes(
        base_ref=args.base, head_ref=args.head, ticket_text=ticket, repo=repo
    )
    changed_lines = set(extraction.changed_lines.get(relative_implementation, ()))
    if not changed_lines:
        raise ValueError("head diff contains no changed implementation lines")
    interfaces = parse_public_functions(source, relative_implementation)
    matching = [item for item in interfaces if item.name == args.target]
    if len(matching) != 1:
        raise ValueError("target interface is absent or ambiguous in the head snapshot")
    interface = matching[0]
    plan = StructuredTestPlan.from_json(plan_source)
    if plan.criterion not in ticket:
        raise PlanValidationError("plan criterion is not an exact ticket substring")
    generated = compile_hypothesis_tests(plan, approved_interface=interface)

    limitations: list[str] = []
    mutation: MutationReport | None = None
    spec_complete = False
    spec_passed = False
    with tempfile.TemporaryDirectory(prefix="specoracle-check-") as directory:
        scratch = Path(directory)
        implementation_copy = scratch / "impl.py"
        implementation_copy.write_text(source, encoding="utf-8")
        tests_copy = scratch / "pr_tests.py"
        tests_copy.write_text(test_source, encoding="utf-8")
        spec_test = scratch / "test_spec.py"
        spec_test.write_text(generated, encoding="utf-8")
        try:
            spec_result = run_sandbox(
                ["python", "-m", "pytest", "-q", "test_spec.py"],
                files={"impl.py": implementation_copy, "test_spec.py": spec_test},
                source_root=scratch,
                image=args.image,
                limits=SandboxLimits(timeout_seconds=args.timeout),
            )
        except SandboxError as exc:
            limitations.append(f"spec sandbox failed: {exc}")
        else:
            spec_complete = (
                not spec_result.timed_out
                and not spec_result.cleanup_error
                and spec_result.exit_code is not None
                and spec_result.exit_code not in {125, 126, 127}
            )
            spec_passed = spec_complete and spec_result.exit_code == 0
            if not spec_complete:
                limitations.append(
                    "spec sandbox infrastructure or command execution did not complete cleanly"
                )
            elif not spec_passed:
                limitations.append("generated specification tests failed")

        try:
            mutation = evaluate_mutants(
                implementation_copy,
                tests_copy,
                changed_lines,
                image=args.image,
                limits=SandboxLimits(timeout_seconds=args.timeout),
            )
        except (OSError, SandboxError, ValueError) as exc:
            limitations.append(f"mutation evaluation failed: {exc}")
        if mutation is None or mutation.baseline is None or mutation.baseline_error:
            limitations.append("mutation baseline or mutation run is incomplete")

    checks_complete = (
        spec_complete
        and mutation is not None
        and mutation.baseline is not None
        and mutation.baseline_error is None
        and mutation.unrun == 0
        and mutation.score is not None
        and mutation.errors == 0
        and mutation.timeouts == 0
    )
    result = CheckResult(
        head=extraction.head_sha or args.head,
        ticket=ticket,
        mutation=mutation,
        limitations=tuple(limitations),
        checks_complete=checks_complete,
        implementation=implementation.name,
        spec_passed=spec_passed if spec_complete else None,
    )
    return result, 0 if checks_complete and spec_passed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="specoracle")
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser("check", help="run the boundary evaluation")
    check.add_argument("--base", required=True, help="base Git ref")
    check.add_argument("--head", required=True, help="head Git ref")
    check.add_argument("--case-dir", default=str(_DEFAULT_CASE))
    check.add_argument("--ticket", default="ticket.md")
    check.add_argument("--plan", default="spec_plan.json")
    check.add_argument("--implementation", default="good_impl.py")
    check.add_argument("--tests", default="pr_tests.py")
    check.add_argument("--target", default="is_eligible")
    check.add_argument("--image", default=DEFAULT_IMAGE)
    check.add_argument("--timeout", type=float, default=30.0)
    check.add_argument("--report", required=True, help="Markdown report path")
    args = parser.parse_args(argv)
    try:
        result, exit_code = _run_check(args)
        report = render_markdown(result)
        report_path = Path(args.report).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
    except (
        OSError,
        ValueError,
        UnicodeError,
        subprocess.SubprocessError,
        ExtractError,
        PlanValidationError,
        SandboxError,
    ) as exc:
        print(f"specoracle check incomplete: {exc}", file=sys.stderr)
        return 2
    if not result.checks_complete:
        print(f"INCOMPLETE: see {args.report}", file=sys.stderr)
    elif exit_code != 0:
        print(f"CHECK FAILED: see {args.report}", file=sys.stderr)
    else:
        print(f"COMPLETE: report written to {args.report}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
