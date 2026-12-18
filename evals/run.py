"""Run the checked-in golden cases with deterministic plan replay."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.specoracle.extract import parse_public_functions
from src.specoracle.generate.compiler import compile_hypothesis_tests
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.verify.mutation_runner import (
    _CLASSIFIER_PLUGIN,
    _result_counts,
    MutationReport,
    evaluate_mutants,
)
from src.specoracle.verify.sandbox import (
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)
from src.specoracle.verify.spec_runner import (
    _PYTEST_PLUGIN_SOURCE,
    _classify_spec_result,
)

_ROOT = Path(__file__).resolve().parents[1]
_CASES = _ROOT / "evals" / "cases"
_DEFAULT_EVAL_IMAGE = "specoracle-boundary-eligibility:latest"
_PREFLIGHT_MARKER = "SPECORACLE_GOLDEN_PREFLIGHT_OK"
_WITNESS_PREFIX = "SPECORACLE_WITNESS_RESULT:"


@dataclass(frozen=True)
class BugResult:
    completed: bool
    detected: bool | None
    weak_suite_passed: bool | None
    reason: str | None


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    elapsed_seconds: float
    reference_completed: bool
    false_positive: bool | None
    bugs: tuple[BugResult, ...]
    mutation: MutationReport | None
    incomplete_reasons: tuple[str, ...]
    attempted: bool = True


def _read_case(case_dir: Path) -> tuple[dict[str, Any], str, StructuredTestPlan]:
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    required = {
        "version",
        "case_id",
        "target",
        "argument",
        "threshold",
        "ticket",
        "plan",
        "good_implementation",
        "pr_tests",
        "bugs",
    }
    if (
        type(manifest) is not dict
        or set(manifest) != required
        or type(manifest["version"]) is not int
        or manifest["version"] != 1
        or type(manifest["case_id"]) is not str
        or not manifest["case_id"].strip()
        or type(manifest["bugs"]) is not list
        or not manifest["bugs"]
    ):
        raise ValueError("invalid case manifest")
    if manifest["case_id"] != case_dir.name:
        raise ValueError("case ID must match its directory name")
    for field in (
        "target",
        "argument",
        "ticket",
        "plan",
        "good_implementation",
        "pr_tests",
    ):
        value = manifest[field]
        if type(value) is not str or not value.strip() or Path(value).name != value:
            raise ValueError(f"invalid {field} in case manifest")
    if type(manifest["threshold"]) is not int:
        raise ValueError("threshold must be an integer")
    ticket = (case_dir / manifest["ticket"]).read_text(encoding="utf-8")
    plan = StructuredTestPlan.from_json(
        (case_dir / manifest["plan"]).read_text(encoding="utf-8")
    )
    if plan.criterion not in ticket:
        raise ValueError("plan criterion is not an exact ticket substring")
    if (
        plan.target != manifest["target"]
        or plan.input_strategy.argument != manifest["argument"]
        or plan.assertion.threshold != manifest["threshold"]
    ):
        raise ValueError("plan does not match the hand-labeled manifest")
    return manifest, ticket, plan


def _compile(case_dir: Path, manifest: dict[str, Any], plan: StructuredTestPlan) -> str:
    source = (case_dir / manifest["good_implementation"]).read_text(encoding="utf-8")
    interfaces = parse_public_functions(source, "impl.py")
    matching = [item for item in interfaces if item.name == manifest["target"]]
    if len(matching) != 1:
        raise ValueError("target interface is absent or ambiguous")
    return compile_hypothesis_tests(plan, approved_interface=matching[0])


def _run_spec(
    case_dir: Path,
    implementation_name: str,
    generated: str,
    target: str,
    image: str,
    timeout: float,
) -> tuple[bool, bool | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="specoracle-golden-spec-") as temporary:
        scratch = Path(temporary)
        (scratch / "impl.py").write_text(
            (case_dir / implementation_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (scratch / "test_spec.py").write_text(generated, encoding="utf-8")
        (scratch / "specoracle_pytest_plugin.py").write_text(
            _PYTEST_PLUGIN_SOURCE, encoding="utf-8"
        )
        try:
            result = run_sandbox(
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
                    "impl.py": scratch / "impl.py",
                    "test_spec.py": scratch / "test_spec.py",
                    "specoracle_pytest_plugin.py": scratch
                    / "specoracle_pytest_plugin.py",
                },
                source_root=scratch,
                image=image,
                limits=SandboxLimits(timeout_seconds=timeout),
            )
        except SandboxError as exc:
            return False, None, str(exc)
    names = (f"test_{target}_true_from_boundary", f"test_{target}_false_below_boundary")
    complete, passed = _classify_spec_result(result, names)
    if not complete:
        return False, None, "specification suite was incomplete"
    return True, passed, None


def _run_weak_suite(
    case_dir: Path,
    implementation_name: str,
    tests_name: str,
    image: str,
    timeout: float,
) -> tuple[bool | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="specoracle-golden-weak-") as temporary:
        scratch = Path(temporary)
        (scratch / "impl.py").write_text(
            (case_dir / implementation_name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (scratch / "pr_tests.py").write_text(
            (case_dir / tests_name).read_text(encoding="utf-8"), encoding="utf-8"
        )
        (scratch / "specoracle_mutation_plugin.py").write_text(
            _CLASSIFIER_PLUGIN, encoding="utf-8"
        )
        try:
            result = run_sandbox(
                [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "specoracle_mutation_plugin",
                    "pr_tests.py",
                ],
                files={
                    "impl.py": scratch / "impl.py",
                    "pr_tests.py": scratch / "pr_tests.py",
                    "specoracle_mutation_plugin.py": scratch
                    / "specoracle_mutation_plugin.py",
                },
                source_root=scratch,
                image=image,
                limits=SandboxLimits(timeout_seconds=timeout),
            )
        except SandboxError as exc:
            return None, str(exc)
    if (
        result.timed_out
        or result.cleanup_error
        or result.exit_code is None
        or result.stdout_truncated
        or result.stderr_truncated
    ):
        return None, "weak PR suite execution was incomplete"
    counts = _result_counts(result.stdout + result.stderr)
    if not _weak_result_passed(result.exit_code, counts):
        return False, "weak PR suite failed or skipped tests on labeled bug"
    return True, None


def _weak_result_passed(exit_code: int | None, counts: dict[str, int] | None) -> bool:
    return (
        exit_code == 0
        and counts is not None
        and counts["collected"] > 0
        and counts["passed"] == counts["collected"]
        and counts["skipped"] == 0
        and counts["assertion_failures"] == 0
        and counts["call_errors"] == 0
        and counts["setup_errors"] == 0
        and counts["teardown_errors"] == 0
    )


def _verify_witness(
    case_dir: Path,
    good_name: str,
    bug_name: str,
    target: str,
    argument: str,
    witness: int,
    image: str,
    timeout: float,
) -> tuple[bool, str | None]:
    """Confirm the reference and labeled bug disagree at the declared input."""
    source = "\n".join(
        (
            "import json",
            "import good_impl",
            "import buggy_impl",
            "result = {",
            f"    'reference': good_impl.{target}({argument}={witness}),",
            f"    'buggy': buggy_impl.{target}({argument}={witness}),",
            "}",
            f"print({_WITNESS_PREFIX!r} + json.dumps(result, sort_keys=True))",
        )
    )
    with tempfile.TemporaryDirectory(prefix="specoracle-golden-witness-") as temporary:
        scratch = Path(temporary)
        (scratch / "good_impl.py").write_text(
            (case_dir / good_name).read_text(encoding="utf-8"), encoding="utf-8"
        )
        (scratch / "buggy_impl.py").write_text(
            (case_dir / bug_name).read_text(encoding="utf-8"), encoding="utf-8"
        )
        (scratch / "witness.py").write_text(source, encoding="utf-8")
        try:
            result = run_sandbox(
                ["python", "witness.py"],
                files={
                    "good_impl.py": scratch / "good_impl.py",
                    "buggy_impl.py": scratch / "buggy_impl.py",
                    "witness.py": scratch / "witness.py",
                },
                source_root=scratch,
                image=image,
                limits=SandboxLimits(timeout_seconds=timeout),
            )
        except SandboxError as exc:
            return False, str(exc)
    return _classify_witness_result(result)


def _classify_witness_result(result: SandboxResult) -> tuple[bool, str | None]:
    """Require one clean machine-readable reference/bug witness result."""
    if (
        result.exit_code != 0
        or result.timed_out
        or result.cleanup_error
        or result.stdout_truncated
        or result.stderr_truncated
    ):
        return False, "witness execution did not complete cleanly"
    markers = [
        line[len(_WITNESS_PREFIX) :]
        for line in result.stdout.splitlines()
        if line.startswith(_WITNESS_PREFIX)
    ]
    if len(markers) != 1:
        return False, "witness output was missing or ambiguous"
    try:
        values = json.loads(markers[0])
    except (ValueError, RecursionError):
        return False, "witness output was malformed"
    if (
        type(values) is not dict
        or set(values) != {"reference", "buggy"}
        or type(values["reference"]) is not bool
        or type(values["buggy"]) is not bool
        or values["reference"] is not True
        or values["buggy"] is not False
    ):
        return False, "labeled witness does not distinguish reference from bug"
    return True, None


def _mutation_complete(report: MutationReport | None) -> bool:
    return (
        report is not None
        and report.baseline is not None
        and report.baseline.exit_code == 0
        and not report.baseline.timed_out
        and report.baseline.cleanup_error is None
        and report.baseline_error is None
        and report.unrun == 0
        and report.errors == 0
        and report.timeouts == 0
        and report.score is not None
    )


def _run_case(case_dir: Path, image: str, timeout: float) -> CaseResult:
    started = time.monotonic()
    case_id = case_dir.name
    reasons: list[str] = []
    mutation: MutationReport | None = None
    bug_results: list[BugResult] = []
    reference_completed = False
    false_positive: bool | None = None
    try:
        manifest, _ticket, plan = _read_case(case_dir)
        case_id = manifest["case_id"]
        generated = _compile(case_dir, manifest, plan)
        complete, passed, reason = _run_spec(
            case_dir,
            manifest["good_implementation"],
            generated,
            manifest["target"],
            image,
            timeout,
        )
        reference_completed = complete
        false_positive = (not passed) if complete else None
        if reason:
            reasons.append(f"reference: {reason}")

        for bug in manifest["bugs"]:
            if (
                type(bug) is not dict
                or set(bug) != {"implementation", "label", "witness"}
                or type(bug["implementation"]) is not str
                or Path(bug["implementation"]).name != bug["implementation"]
                or type(bug["label"]) is not str
                or type(bug["witness"]) is not int
                or bug["witness"] != manifest["threshold"]
            ):
                raise ValueError("invalid labeled bug entry")
            witness_complete, witness_reason = _verify_witness(
                case_dir,
                manifest["good_implementation"],
                bug["implementation"],
                manifest["target"],
                manifest["argument"],
                bug["witness"],
                image,
                timeout,
            )
            if not witness_complete:
                reason = witness_reason or "labeled witness failed validation"
                reasons.append(f"{bug['label']} witness: {reason}")
                bug_results.append(BugResult(False, None, None, reason))
                continue
            bug_complete, bug_passed, bug_reason = _run_spec(
                case_dir,
                bug["implementation"],
                generated,
                manifest["target"],
                image,
                timeout,
            )
            weak_passed, weak_reason = _run_weak_suite(
                case_dir,
                bug["implementation"],
                manifest["pr_tests"],
                image,
                timeout,
            )
            if bug_reason:
                reasons.append(f"{bug['label']} spec: {bug_reason}")
            if weak_reason:
                reasons.append(f"{bug['label']} weak suite: {weak_reason}")
            bug_results.append(
                BugResult(
                    bug_complete,
                    (not bug_passed) if bug_complete else None,
                    weak_passed,
                    bug_reason or weak_reason,
                )
            )

        source = (case_dir / manifest["good_implementation"]).read_text(
            encoding="utf-8"
        )
        changed_lines = set(range(1, len(source.splitlines()) + 1))
        mutation = evaluate_mutants(
            case_dir / manifest["good_implementation"],
            case_dir / manifest["pr_tests"],
            changed_lines,
            image=image,
            limits=SandboxLimits(timeout_seconds=timeout),
        )
        if (
            mutation.baseline is None
            or mutation.baseline_error is not None
            or mutation.unrun
            or mutation.errors
            or mutation.timeouts
            or mutation.score is None
        ):
            reasons.append("mutation evaluation incomplete")
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        reasons.append(f"case setup: {exc}")
    return CaseResult(
        case_id,
        time.monotonic() - started,
        reference_completed,
        false_positive,
        tuple(bug_results),
        mutation,
        tuple(reasons),
    )


def _preflight(image: str, timeout: float) -> str | None:
    """Check Docker and the selected image once before launching the suite."""
    try:
        result = run_sandbox(
            [
                "python",
                "-c",
                "import pytest, hypothesis; print('SPECORACLE_GOLDEN_PREFLIGHT_OK')",
            ],
            image=image,
            limits=SandboxLimits(timeout_seconds=timeout),
        )
    except SandboxError as exc:
        return f"Docker preflight failed: {exc}"
    if result.timed_out or result.cleanup_error or result.exit_code != 0:
        detail = " ".join(result.stderr.split())[:512]
        return (
            "Docker preflight did not complete successfully "
            f"(exit={result.exit_code}, timeout={result.timed_out}, "
            f"cleanup={result.cleanup_error or 'none'})"
            + (f": {detail}" if detail else "")
        )
    if result.stdout_truncated or result.stderr_truncated:
        return "Docker preflight output was truncated"
    if result.stdout.strip() != _PREFLIGHT_MARKER:
        return "Docker preflight returned unexpected output or missing dependencies"
    return None


def _ratio(numerator: int, denominator: int) -> str:
    return (
        "N/A"
        if denominator == 0
        else f"{numerator}/{denominator} ({numerator / denominator:.1%})"
    )


def render_report(results: list[CaseResult]) -> str:
    eligible = len(results)
    attempted = sum(result.attempted for result in results)
    completed_cases = sum(
        result.attempted and not result.incomplete_reasons for result in results
    )
    incomplete = [result for result in results if result.incomplete_reasons]
    buggy = [bug for result in results for bug in result.bugs if bug.completed]
    detected = sum(bug.detected is True for bug in buggy)
    references = [result for result in results if result.reference_completed]
    false_positives = sum(result.false_positive is True for result in references)
    mutation_reports = [
        result.mutation
        for result in results
        if _mutation_complete(result.mutation) and result.mutation is not None
    ]
    killed = sum(report.killed for report in mutation_reports)
    resolved = sum(report.killed + report.survived for report in mutation_reports)
    completed_weak = [
        result
        for result in results
        if _mutation_complete(result.mutation)
        and result.bugs
        and all(bug.weak_suite_passed is True for bug in result.bugs)
    ]
    weak_detected = sum(
        any(item.status == "survived" for item in result.mutation.outcomes)
        for result in completed_weak
        if result.mutation is not None
    )
    total_elapsed = sum(result.elapsed_seconds for result in results)
    return "\n".join(
        [
            "# SpecOracle golden evaluation",
            "",
            "Plans are checked-in deterministic replays; no model generation was run. This first golden set exercises the supported integer inclusive-threshold plan only. It does not estimate general language understanding or live-provider cost.",
            "",
            f"- Eligible cases: {eligible}",
            f"- Attempted cases: {attempted}/{eligible}",
            f"- Completed cases: {completed_cases}/{attempted}",
            f"- Incomplete cases: {eligible - completed_cases}/{eligible}",
            "",
            "| Metric | Numerator / denominator | Result |",
            "|---|---:|---:|",
            f"| Bug detection rate | {detected}/{len(buggy)} completed buggy implementations | {_ratio(detected, len(buggy))} |",
            f"| False positive rate | {false_positives}/{len(references)} completed references | {_ratio(false_positives, len(references))} |",
            f"| Mutation kill score | {killed}/{resolved} resolved mutants | {_ratio(killed, resolved)} |",
            f"| Weak-test detection | {weak_detected}/{len(completed_weak)} completed weak suites with survivors | {_ratio(weak_detected, len(completed_weak))} |",
            f"| Cost per case | 0 tokens, $0.00 / {attempted} replayed cases | $0.00, 0 tokens per case |"
            if attempted
            else "| Cost per case | 0 tokens, $0.00 / 0 attempted cases | N/A |",
            f"| Latency per case | {total_elapsed:.3f}s / {attempted} attempted cases | {total_elapsed / attempted:.3f}s average |"
            if attempted
            else "| Latency per case | 0s / 0 attempted cases | N/A |",
            "",
            "Unresolved mutation outcomes are excluded from the kill-score denominator and cause the case to be listed as incomplete.",
            "",
            "## Incomplete runs",
            "",
            *(
                f"- `{item.case_id}`: {'; '.join(item.incomplete_reasons)}"
                for item in incomplete
            ),
            *(["- None."] if not incomplete else []),
            "",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=_CASES)
    parser.add_argument("--image", default=_DEFAULT_EVAL_IMAGE)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args(argv)
    case_dirs = sorted(path.parent for path in args.cases.glob("*/case.json"))
    if not 20 <= len(case_dirs) <= 30:
        parser.error(f"expected 20 to 30 golden cases, found {len(case_dirs)}")
    preflight_error = _preflight(args.image, args.timeout)
    if preflight_error:
        results = [
            CaseResult(
                path.name,
                0.0,
                False,
                None,
                (),
                None,
                (preflight_error,),
                False,
            )
            for path in case_dirs
        ]
    else:
        results = [_run_case(path, args.image, args.timeout) for path in case_dirs]
    report = render_report(results)
    print(report, end="")
    artifact = _ROOT / "artifacts" / "golden-evaluation.md"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(report, encoding="utf-8")
    return 1 if any(result.incomplete_reasons for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
