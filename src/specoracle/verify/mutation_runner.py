"""Run changed-line mutants against an isolated PR test suite."""

from __future__ import annotations

import json
import math
import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..harness.limits import BudgetExhausted
from .mutation import Mutant, generate_mutants
from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)
from .staging import StagedSources

_PYTEST = (
    "python",
    "-m",
    "pytest",
    "-q",
    "-p",
    "specoracle_mutation_plugin",
    "pr_tests.py",
)
_RESULT_MARKER = re.compile(r"SPECORACLE_RESULT:(\{[^\r\n]+\})")
_CLASSIFIER_PLUGIN = """
import json
import pytest

_counts = {"passed": 0, "assertion_failures": 0, "call_errors": 0,
           "setup_errors": 0, "teardown_errors": 0, "skipped": 0}

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        if report.passed:
            _counts["passed"] += 1
        elif report.failed and isinstance(call.excinfo.value, AssertionError):
            _counts["assertion_failures"] += 1
        elif report.failed:
            _counts["call_errors"] += 1
        elif report.skipped:
            _counts["skipped"] += 1
    elif report.when == "setup" and report.failed:
        _counts["setup_errors"] += 1
    elif report.when == "teardown" and report.failed:
        _counts["teardown_errors"] += 1

def pytest_collection_finish(session):
    _counts["collected"] = len(session.items)

def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line("SPECORACLE_RESULT:" + json.dumps(_counts, sort_keys=True))
"""


@dataclass(frozen=True)
class MutantOutcome:
    mutation_id: str
    line: int
    description: str
    status: str
    duration_seconds: float | None
    detail: str | None = None
    target: str | None = None


@dataclass(frozen=True)
class MutationReport:
    baseline: SandboxResult | None
    baseline_error: str | None
    outcomes: tuple[MutantOutcome, ...]
    unrun: int
    score: float | None
    incomplete_reason: str | None = None

    @property
    def killed(self) -> int:
        return sum(outcome.status == "killed" for outcome in self.outcomes)

    @property
    def survived(self) -> int:
        return sum(outcome.status == "survived" for outcome in self.outcomes)

    @property
    def errors(self) -> int:
        return sum(outcome.status == "error" for outcome in self.outcomes)

    @property
    def timeouts(self) -> int:
        return sum(outcome.status == "timeout" for outcome in self.outcomes)


def _valid_scored_evidence(report: MutationReport) -> bool:
    if not report.outcomes or report.score is None:
        return False
    resolved = [
        item for item in report.outcomes if item.status in {"killed", "survived"}
    ]
    if len(resolved) != len(report.outcomes):
        return False
    identifiers = [item.mutation_id for item in report.outcomes]
    if any(not identifier for identifier in identifiers) or len(
        set(identifiers)
    ) != len(identifiers):
        return False
    expected_score = sum(item.status == "killed" for item in resolved) / len(resolved)
    return math.isfinite(report.score) and report.score == expected_score


def _unrecognized_outcomes(outcomes: Sequence[MutantOutcome]) -> bool:
    return any(
        item.status not in {"killed", "survived", "error", "timeout"}
        for item in outcomes
    )


def evaluate_mutants(
    implementation: Path,
    tests: Path,
    changed_lines: set[int] | frozenset[int],
    *,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    sandbox_runner: Callable[..., SandboxResult] | None = None,
    mutant_runner: Callable[..., SandboxResult] | None = None,
    staged: StagedSources | None = None,
) -> MutationReport:
    """Require a green baseline, then classify each changed-line mutant.

    Each invocation receives a fresh sandbox containing the target module,
    any staged package files, and ``pr_tests.py``. Assertion failures kill
    mutants; setup and infrastructure failures are errors, and wall-clock
    expiry is reported as a timeout.
    """
    implementation = Path(implementation).resolve(strict=True)
    tests = Path(tests).resolve(strict=True)
    if not implementation.is_file() or not tests.is_file():
        raise ValueError("implementation and tests must be files")
    original_source = implementation.read_text(encoding="utf-8")
    test_source = tests.read_text(encoding="utf-8")
    mutants = generate_mutants(original_source, changed_lines)
    run_baseline = sandbox_runner if sandbox_runner is not None else run_sandbox
    run_mutant = mutant_runner if mutant_runner is not None else run_baseline
    with tempfile.TemporaryDirectory(prefix="specoracle-mutation-") as temporary:
        root = Path(temporary)
        tests_path = root / "pr_tests.py"
        plugin_path = root / "specoracle_mutation_plugin.py"
        tests_path.write_text(test_source, encoding="utf-8")
        plugin_path.write_text(_CLASSIFIER_PLUGIN, encoding="utf-8")
        if staged is None:
            target_path = "impl.py"
            impl_path = root / target_path
            impl_path.write_text(original_source, encoding="utf-8")
            files = {
                target_path: impl_path,
                "pr_tests.py": tests_path,
                "specoracle_mutation_plugin.py": plugin_path,
            }
        else:
            if type(staged) is not StagedSources:
                raise ValueError("staged must be StagedSources or None")
            target_path = staged.target_path
            reserved = {"pr_tests.py", "specoracle_mutation_plugin.py"}
            collisions = sorted(reserved & {path for path, _ in staged.files})
            if collisions:
                raise ValueError(
                    "staged source collides with reserved file: "
                    + ", ".join(collisions)
                )
            files = {
                "pr_tests.py": tests_path,
                "specoracle_mutation_plugin.py": plugin_path,
            }
            for relative_path, content in staged.files:
                destination = root.joinpath(*relative_path.split("/"))
                destination.parent.mkdir(parents=True, exist_ok=True)
                if relative_path == target_path:
                    content = original_source
                destination.write_text(content, encoding="utf-8")
                files[relative_path] = destination
            impl_path = root.joinpath(*target_path.split("/"))
        try:
            baseline = run_baseline(
                _PYTEST, files=files, source_root=root, image=image, limits=limits
            )
        except (SandboxError, BudgetExhausted) as exc:
            return MutationReport(None, str(exc), (), len(mutants), None)
        if baseline.timed_out or baseline.cleanup_error:
            detail = (
                "baseline timed out" if baseline.timed_out else baseline.cleanup_error
            )
            return MutationReport(baseline, detail, (), len(mutants), None)
        baseline_counts = _result_counts(baseline.stdout + baseline.stderr)
        if (
            baseline.exit_code != 0
            or baseline_counts is None
            or baseline_counts["passed"] < 1
            or baseline_counts["teardown_errors"] > 0
        ):
            return MutationReport(
                baseline,
                "PR test baseline must collect and pass tests before mutation scoring",
                (),
                len(mutants),
                None,
            )

        outcomes: list[MutantOutcome] = []
        incomplete_reason = None
        for mutant in mutants:
            impl_path.write_text(mutant.source, encoding="utf-8")
            try:
                result = run_mutant(
                    _PYTEST, files=files, source_root=root, image=image, limits=limits
                )
            except BudgetExhausted as exc:
                incomplete_reason = str(exc)
                break
            except SandboxError as exc:
                outcomes.append(_outcome(mutant, "error", None, str(exc)))
                continue
            if result.timed_out:
                outcomes.append(_outcome(mutant, "timeout", result.duration_seconds))
            elif result.cleanup_error:
                outcomes.append(
                    _outcome(
                        mutant, "error", result.duration_seconds, result.cleanup_error
                    )
                )
            else:
                counts = _result_counts(result.stdout + result.stderr)
                if (
                    counts is None
                    or counts["collected"] < 1
                    or (
                        counts["passed"] == 0
                        and counts["assertion_failures"] == 0
                        and counts["call_errors"] == 0
                        and counts["setup_errors"] == 0
                        and counts["teardown_errors"] == 0
                    )
                ):
                    outcomes.append(
                        _outcome(
                            mutant,
                            "error",
                            result.duration_seconds,
                            "no tests passed or classifier output missing",
                        )
                    )
                elif (
                    result.exit_code == 0
                    and counts["assertion_failures"] == 0
                    and counts["call_errors"] == 0
                    and counts["setup_errors"] == 0
                    and counts["teardown_errors"] == 0
                ):
                    outcomes.append(
                        _outcome(mutant, "survived", result.duration_seconds)
                    )
                elif (
                    result.exit_code != 0
                    and counts["assertion_failures"] > 0
                    and counts["call_errors"] == 0
                    and counts["setup_errors"] == 0
                    and counts["teardown_errors"] == 0
                ):
                    outcomes.append(_outcome(mutant, "killed", result.duration_seconds))
                else:
                    outcomes.append(
                        _outcome(
                            mutant,
                            "error",
                            result.duration_seconds,
                            (
                                "pytest reported non-assertion, setup, or teardown "
                                f"errors: call={counts['call_errors']}, "
                                f"setup={counts['setup_errors']}, "
                                f"teardown={counts['teardown_errors']}"
                            ),
                        )
                    )
    resolved = sum(item.status in {"killed", "survived"} for item in outcomes)
    score = (
        sum(item.status == "killed" for item in outcomes) / resolved
        if resolved
        else None
    )
    return MutationReport(
        baseline,
        None,
        tuple(outcomes),
        len(mutants) - len(outcomes),
        score,
        incomplete_reason,
    )


def _outcome(
    mutant: Mutant, status: str, duration: float | None, detail: str | None = None
) -> MutantOutcome:
    return MutantOutcome(
        mutant.mutation_id, mutant.line, mutant.description, status, duration, detail
    )


def _result_counts(output: str) -> dict[str, int] | None:
    """Read trusted pytest hook counts for call-phase failures and passes."""
    matches = _RESULT_MARKER.findall(output)
    if not matches:
        return None
    try:
        result = json.loads(matches[-1])
    except json.JSONDecodeError:
        return None
    required = {
        "passed",
        "assertion_failures",
        "call_errors",
        "setup_errors",
        "teardown_errors",
        "skipped",
        "collected",
    }
    if (
        type(result) is not dict
        or set(result) != required
        or any(type(value) is not int or value < 0 for value in result.values())
    ):
        return None
    return result
