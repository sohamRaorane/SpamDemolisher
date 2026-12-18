"""Fail-closed command for the labeled boundary evaluation."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .extract import ExtractError, extract_changes, parse_public_functions
from .generate.compiler import compile_hypothesis_tests
from .generate.plan import PlanValidationError, StructuredTestPlan
from .report import CheckResult, render_markdown
from .verify.mutation_runner import MutationReport, evaluate_mutants
from .verify.sandbox import DEFAULT_IMAGE, SandboxError, SandboxLimits, run_sandbox

_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CASE = _ROOT / "evals" / "cases" / "boundary_eligibility"
_SPEC_RESULT_PREFIX = "SPECORACLE_SPEC_RESULT:"

_PYTEST_PLUGIN_SOURCE = """import json
import sys

_reports = {}


def pytest_runtest_logreport(report):
    phases = _reports.setdefault(report.nodeid, {})
    if report.when in phases:
        phases[report.when] = "duplicate"
        return
    if getattr(report, "wasxfail", None) is not None:
        outcome = "xfailed"
    elif report.passed:
        outcome = "passed"
    elif report.failed:
        outcome = "failed"
    else:
        outcome = "skipped"
    phases[report.when] = outcome


def pytest_sessionfinish(session, exitstatus):
    print("\\nSPECORACLE_SPEC_RESULT:" + json.dumps(_reports, sort_keys=True), file=sys.stderr)
"""


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate result field")
        result[key] = value
    return result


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


def _repository_input(repo: Path, case_dir: Path, filename: str) -> tuple[Path, str]:
    """Return a lexical worktree path and its requested Git-relative path."""
    path = Path(os.path.abspath(case_dir / filename))
    try:
        relative_path = path.relative_to(repo).as_posix()
    except ValueError as exc:
        raise ValueError("case input paths must be inside the repository") from exc
    return path, relative_path


def _resolve_commit(repo: Path, ref: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise ValueError(f"head ref does not resolve to a commit: {ref}")
    return result.stdout.decode("ascii", errors="strict").strip()


def _spec_completed(result: object) -> bool:
    """Return whether pytest completed with a meaningful test outcome."""
    exit_code = getattr(result, "exit_code", None)
    return (
        not getattr(result, "timed_out", False)
        and not getattr(result, "cleanup_error", None)
        and exit_code in {0, 1}
    )


def _classify_spec_result(
    result: object, expected_tests: tuple[str, ...]
) -> tuple[bool, bool | None]:
    """Require complete setup, call, and teardown reports for both properties."""
    if (
        not _spec_completed(result)
        or getattr(result, "stdout_truncated", False)
        or getattr(result, "stderr_truncated", False)
    ):
        return False, None
    markers = [
        line[len(_SPEC_RESULT_PREFIX) :]
        for line in getattr(result, "stderr", "").splitlines()
        if line.startswith(_SPEC_RESULT_PREFIX)
    ]
    if len(markers) != 1:
        return False, None
    try:
        reports = json.loads(markers[0], object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError):
        return False, None
    expected_nodeids = {f"test_spec.py::{name}" for name in expected_tests}
    if type(reports) is not dict or set(reports) != expected_nodeids:
        return False, None
    call_outcomes: list[str] = []
    for phases in reports.values():
        if type(phases) is not dict or set(phases) != {"setup", "call", "teardown"}:
            return False, None
        setup_outcome = phases["setup"]
        call_outcome = phases["call"]
        teardown_outcome = phases["teardown"]
        if (
            type(setup_outcome) is not str
            or type(call_outcome) is not str
            or type(teardown_outcome) is not str
        ):
            return False, None
        if setup_outcome != "passed" or teardown_outcome != "passed":
            return False, None
        if call_outcome not in {"passed", "failed"}:
            return False, None
        call_outcomes.append(call_outcome)
    passed = all(outcome == "passed" for outcome in call_outcomes)
    expected_exit_code = 0 if passed else 1
    if getattr(result, "exit_code", None) != expected_exit_code:
        return False, None
    return True, passed


def _run_check(args: argparse.Namespace) -> tuple[CheckResult, int]:
    started = time.monotonic()
    repo = Path.cwd().resolve()
    case_dir = Path(args.case_dir)
    if not case_dir.is_absolute():
        case_dir = repo / case_dir
    case_dir = Path(os.path.abspath(case_dir))

    implementation, relative_implementation = _repository_input(
        repo, case_dir, args.implementation
    )
    tests, relative_tests = _repository_input(repo, case_dir, args.tests)
    _, relative_ticket = _repository_input(repo, case_dir, args.ticket)
    _, relative_plan = _repository_input(repo, case_dir, args.plan)

    head_sha = _resolve_commit(repo, args.head)
    source = _head_blob(repo, head_sha, relative_implementation)
    ticket = _head_blob(repo, head_sha, relative_ticket)
    test_source = _head_blob(repo, head_sha, relative_tests)
    plan_source = _head_blob(repo, head_sha, relative_plan)
    extraction = extract_changes(
        base_ref=args.base, head_ref=head_sha, ticket_text=ticket, repo=repo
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
    spec_passed: bool | None = None
    with tempfile.TemporaryDirectory(prefix="specoracle-check-") as directory:
        scratch = Path(directory)
        implementation_copy = scratch / "impl.py"
        implementation_copy.write_text(source, encoding="utf-8")
        tests_copy = scratch / "pr_tests.py"
        tests_copy.write_text(test_source, encoding="utf-8")
        spec_test = scratch / "test_spec.py"
        spec_test.write_text(generated, encoding="utf-8")
        pytest_plugin = scratch / "specoracle_pytest_plugin.py"
        pytest_plugin.write_text(_PYTEST_PLUGIN_SOURCE, encoding="utf-8")
        expected_tests = (
            f"test_{plan.target}_true_from_boundary",
            f"test_{plan.target}_false_below_boundary",
        )
        try:
            spec_result = run_sandbox(
                [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-rA",
                    "-p",
                    "specoracle_pytest_plugin",
                    "test_spec.py",
                ],
                files={
                    "impl.py": implementation_copy,
                    "test_spec.py": spec_test,
                    "specoracle_pytest_plugin.py": pytest_plugin,
                },
                source_root=scratch,
                image=args.image,
                limits=SandboxLimits(timeout_seconds=args.timeout),
            )
        except SandboxError as exc:
            limitations.append(f"spec sandbox failed: {exc}")
        else:
            spec_complete, spec_passed = _classify_spec_result(
                spec_result, expected_tests
            )
            if not spec_complete:
                limitations.append(
                    "specification test outcomes were skipped, missing, or did not complete cleanly"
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
        generation_mode="replay",
        elapsed_seconds=time.monotonic() - started,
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
