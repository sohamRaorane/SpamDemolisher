"""Run changed-line mutants against an isolated PR test suite."""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .mutation import Mutant, generate_mutants
from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)

_PYTEST = ("python", "-m", "pytest", "-q", "pr_tests.py")
_FAILED_TEST = re.compile(r"\bFAILED\s+\S+::\S+")
_ASSERTION_ERROR = re.compile(r"\bAssertionError\b")
_PASSED_SUMMARY = re.compile(r"\b[1-9]\d* passed\b")


@dataclass(frozen=True)
class MutantOutcome:
    mutation_id: str
    line: int
    description: str
    status: str
    duration_seconds: float | None
    detail: str | None = None


@dataclass(frozen=True)
class MutationReport:
    baseline: SandboxResult | None
    baseline_error: str | None
    outcomes: tuple[MutantOutcome, ...]
    unrun: int
    score: float | None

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


def evaluate_mutants(
    implementation: Path,
    tests: Path,
    changed_lines: set[int] | frozenset[int],
    *,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
) -> MutationReport:
    """Require a green baseline, then classify each changed-line mutant.

    Each invocation receives a fresh sandbox and only ``impl.py`` and
    ``pr_tests.py``. Assertion failures kill mutants; setup and infrastructure
    failures are errors, and wall-clock expiry is reported as a timeout.
    """
    implementation = Path(implementation).resolve(strict=True)
    tests = Path(tests).resolve(strict=True)
    if not implementation.is_file() or not tests.is_file():
        raise ValueError("implementation and tests must be files")
    original_source = implementation.read_text(encoding="utf-8")
    test_source = tests.read_text(encoding="utf-8")
    mutants = generate_mutants(original_source, changed_lines)
    with tempfile.TemporaryDirectory(prefix="specoracle-mutation-") as temporary:
        root = Path(temporary)
        impl_path = root / "impl.py"
        tests_path = root / "pr_tests.py"
        impl_path.write_text(original_source, encoding="utf-8")
        tests_path.write_text(test_source, encoding="utf-8")
        files = {"impl.py": impl_path, "pr_tests.py": tests_path}
        try:
            baseline = run_sandbox(
                _PYTEST, files=files, source_root=root, image=image, limits=limits
            )
        except SandboxError as exc:
            return MutationReport(None, str(exc), (), len(mutants), None)
        if baseline.timed_out or baseline.cleanup_error:
            detail = (
                "baseline timed out" if baseline.timed_out else baseline.cleanup_error
            )
            return MutationReport(baseline, detail, (), len(mutants), None)
        if baseline.exit_code != 0 or not _PASSED_SUMMARY.search(
            baseline.stdout + baseline.stderr
        ):
            return MutationReport(
                baseline,
                "PR test baseline must collect and pass tests before mutation scoring",
                (),
                len(mutants),
                None,
            )

        outcomes: list[MutantOutcome] = []
        for mutant in mutants:
            impl_path.write_text(mutant.source, encoding="utf-8")
            try:
                result = run_sandbox(
                    _PYTEST, files=files, source_root=root, image=image, limits=limits
                )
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
            elif result.exit_code == 0:
                outcomes.append(_outcome(mutant, "survived", result.duration_seconds))
            elif _is_assertion_failure(result.stdout + result.stderr):
                outcomes.append(_outcome(mutant, "killed", result.duration_seconds))
            else:
                outcomes.append(
                    _outcome(
                        mutant,
                        "error",
                        result.duration_seconds,
                        "non-assertion test or sandbox failure",
                    )
                )
    resolved = sum(item.status in {"killed", "survived"} for item in outcomes)
    score = (
        sum(item.status == "killed" for item in outcomes) / resolved
        if resolved
        else None
    )
    return MutationReport(baseline, None, tuple(outcomes), 0, score)


def _outcome(
    mutant: Mutant, status: str, duration: float | None, detail: str | None = None
) -> MutantOutcome:
    return MutantOutcome(
        mutant.mutation_id, mutant.line, mutant.description, status, duration, detail
    )


def _is_assertion_failure(output: str) -> bool:
    """Count only a failed test whose traceback contains AssertionError."""
    return bool(_FAILED_TEST.search(output) and _ASSERTION_ERROR.search(output))
