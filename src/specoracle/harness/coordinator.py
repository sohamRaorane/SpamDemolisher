"""Run the selected verification stages and retain their separate evidence."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Generic, TypeVar

from ..extract import PublicFunction
from ..generate.compiler import expected_test_identities
from ..generate.plan import StructuredTestPlan, TestPlan
from ..verify.boundary_witness import (
    BoundaryWitnessResult,
    ObservationStatus,
    SandboxRunner,
)
from ..verify.mutation_runner import (
    MutationReport,
    _unrecognized_outcomes,
    _valid_scored_evidence,
)
from ..verify.sandbox import DEFAULT_IMAGE, SandboxError, SandboxLimits, SandboxResult
from ..verify.spec_runner import _PYTEST_PLUGIN_SOURCE, _classify_spec_result
from ..verify.staging import StagedSources, flat_sources
from .limits import BudgetExhausted, ReviewBudget

_Evidence = TypeVar("_Evidence", covariant=True)
_MUTATION_INCOMPLETE = "mutation baseline or mutation run is incomplete"


def _preflight_stage_states(has_witness: bool) -> tuple[tuple[str, str], ...]:
    states = [
        ("property", "pending"),
        ("property", "incomplete"),
        ("mutation", "pending"),
        ("mutation", "incomplete"),
    ]
    states.extend(
        (("witness", "pending"), ("witness", "incomplete"))
        if has_witness
        else (("witness", "not_applicable"),)
    )
    return tuple(states)


@dataclass(frozen=True)
class StageResult(Generic[_Evidence]):
    evidence: _Evidence | None
    complete: bool
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class VerificationResult:
    property_check: StageResult[bool]
    mutation: StageResult[MutationReport]
    witness: StageResult[BoundaryWitnessResult] | None
    stage_states: tuple[tuple[str, str], ...] = ()

    @property
    def checks_complete(self) -> bool:
        return all(stage.complete for stage in self._stages())

    @property
    def exit_code(self) -> int:
        witness = self.witness.evidence if self.witness is not None else None
        passed = (
            self.checks_complete
            and self.property_check.evidence is True
            and (witness is None or not witness.has_confirmed_mismatch)
        )
        return 0 if passed else 1

    @property
    def limitations(self) -> tuple[str, ...]:
        return tuple(detail for stage in self._stages() for detail in stage.limitations)

    def _stages(self) -> tuple[StageResult[object], ...]:
        stages = (self.property_check, self.mutation)
        return (*stages, self.witness) if self.witness is not None else stages


def _stage_sources(
    scratch: Path, staged: StagedSources, extra: Mapping[str, str]
) -> dict[str, Path]:
    collisions = sorted(set(dict(staged.files)) & set(extra))
    if collisions:
        raise ValueError(
            "staged source collides with reserved file: " + ", ".join(collisions)
        )
    files: dict[str, str] = dict(staged.files)
    files.update(extra)
    staged_paths: dict[str, Path] = {}
    for name, content in files.items():
        destination = scratch.joinpath(*name.split("/"))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        staged_paths[name] = destination
    return staged_paths


def _is_package(staged: StagedSources) -> bool:
    return staged.layout != "flat" or staged.target_path != "impl.py"


def _property_check(
    source: str,
    generated: str,
    expected: tuple[str, ...],
    image: str,
    limits: SandboxLimits,
    runner: SandboxRunner,
    staged: StagedSources | None = None,
) -> StageResult[bool]:
    try:
        with tempfile.TemporaryDirectory(prefix="specoracle-check-") as directory:
            scratch = Path(directory)
            staged_sources = staged if staged is not None else flat_sources(source)
            staged_paths = _stage_sources(
                scratch,
                staged_sources,
                {
                    "test_spec.py": generated,
                    "specoracle_pytest_plugin.py": _PYTEST_PLUGIN_SOURCE,
                },
            )
            result = runner(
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
                files=staged_paths,
                source_root=scratch,
                image=image,
                limits=limits,
            )
    except (OSError, SandboxError, BudgetExhausted) as exc:
        return StageResult(None, False, (f"spec sandbox failed: {exc}",))

    complete, passed = _classify_spec_result(result, expected)
    if not complete:
        return StageResult(
            None,
            False,
            (
                "specification test outcomes were skipped, missing, or did not complete cleanly",
            ),
        )
    return StageResult(
        passed, True, () if passed else ("generated specification tests failed",)
    )


def _mutation_check(
    source: str,
    test_source: str,
    changed_lines: set[int],
    image: str,
    limits: SandboxLimits,
    evaluate: Callable[..., MutationReport],
    sandbox_runner: SandboxRunner | None = None,
    mutant_runner: SandboxRunner | None = None,
    staged: StagedSources | None = None,
) -> StageResult[MutationReport]:
    try:
        with tempfile.TemporaryDirectory(prefix="specoracle-check-") as directory:
            scratch = Path(directory)
            staged_sources = staged if staged is not None else flat_sources(source)
            staged_paths = _stage_sources(
                scratch,
                staged_sources,
                {"pr_tests.py": test_source},
            )
            implementation = staged_paths[staged_sources.target_path]
            tests = staged_paths["pr_tests.py"]
            options: dict[str, object] = {}
            if sandbox_runner is not None:
                options["sandbox_runner"] = sandbox_runner
                options["mutant_runner"] = mutant_runner
            if _is_package(staged_sources):
                options["staged"] = staged_sources
            result = evaluate(
                implementation,
                tests,
                changed_lines,
                image=image,
                limits=limits,
                **options,
            )
    except (OSError, SandboxError, ValueError) as exc:
        return StageResult(
            None, False, (f"mutation evaluation failed: {exc}", _MUTATION_INCOMPLETE)
        )
    if result is None or result.baseline is None or result.baseline_error is not None:
        return StageResult(result, False, (_MUTATION_INCOMPLETE,))
    baseline_ok = (
        result.baseline.exit_code == 0
        and not result.baseline.timed_out
        and result.baseline.cleanup_error is None
    )
    zero_mutants = (
        baseline_ok
        and not result.outcomes
        and not result.unrun
        and not result.errors
        and not result.timeouts
        and not result.incomplete_reason
        and result.score is None
    )
    inconsistent_score = (
        baseline_ok and not result.outcomes and result.score is not None
    )
    malformed_outcomes = _unrecognized_outcomes(result.outcomes)
    complete = baseline_ok and not (
        result.unrun
        or result.errors
        or result.timeouts
        or result.incomplete_reason
        or inconsistent_score
        or malformed_outcomes
        or (not zero_mutants and not _valid_scored_evidence(result))
    )
    if malformed_outcomes:
        return StageResult(
            result,
            False,
            (
                "mutation outcomes include an unrecognized status",
                _MUTATION_INCOMPLETE,
            ),
        )
    if inconsistent_score:
        return StageResult(
            result,
            False,
            (
                "mutation score reported without mutant outcomes; "
                "actual mutant evidence is missing",
                _MUTATION_INCOMPLETE,
            ),
        )
    if zero_mutants:
        return StageResult(
            result,
            True,
            ("zero mutants generated for these changed lines; no mutation score",),
        )
    return StageResult(
        result,
        complete,
        (result.incomplete_reason,) if result.incomplete_reason else (),
    )


def _witness_check(
    source: str,
    plan: StructuredTestPlan,
    interface: PublicFunction,
    image: str,
    limits: SandboxLimits,
    runner: SandboxRunner,
    observe: Callable[..., BoundaryWitnessResult],
    staged: StagedSources | None = None,
) -> StageResult[BoundaryWitnessResult]:
    try:
        options: dict[str, object] = {}
        if staged is not None and _is_package(staged):
            options["staged"] = staged
        result = observe(
            source=source,
            plan=plan,
            approved_interface=interface,
            image=image,
            limits=limits,
            runner=runner,
            **options,
        )
    except (OSError, SandboxError, ValueError):
        return StageResult(None, False, ("boundary witness execution failed",))
    if not result.complete:
        budget_limits = tuple(
            dict.fromkeys(
                point.detail
                for case in result.cases
                for point in (case.initial, case.replay)
                if point is not None
                and point.status is ObservationStatus.BUDGET_EXHAUSTED
                and point.detail is not None
            )
        )
        return StageResult(
            result,
            False,
            ("boundary witness observations were incomplete, non-boolean, or unstable",)
            + budget_limits,
        )
    if result.has_confirmed_mismatch:
        return StageResult(
            result,
            True,
            ("boundary witness reproduced a mismatch on a fresh sandbox run",),
        )
    return StageResult(result, True)


def run_verification(
    *,
    source: str,
    test_source: str,
    generated: str,
    plan: TestPlan,
    changed_lines: set[int],
    image: str,
    timeout: float,
    run_sandbox: SandboxRunner,
    evaluate_mutants: Callable[..., MutationReport],
    run_boundary_witness: Callable[..., BoundaryWitnessResult],
    accepted_local_interface: PublicFunction | None = None,
    budget: ReviewBudget | None = None,
    expected_tests: tuple[str, ...] | None = None,
    staged: StagedSources | None = None,
) -> VerificationResult:
    """Coordinate tests and mutations, with a witness for confirmed local plans."""
    if expected_tests is None:
        expected = expected_test_identities(plan)
    else:
        expected = expected_tests
    if (
        not expected
        or any(type(name) is not str or not name.strip() for name in expected)
        or len(set(expected)) != len(expected)
    ):
        return VerificationResult(
            StageResult(
                None, False, ("compiler-declared test identities are invalid",)
            ),
            StageResult(
                None,
                False,
                (
                    "mutation evaluation failed: invalid expected tests",
                    _MUTATION_INCOMPLETE,
                ),
            ),
            StageResult(None, False, ("boundary witness execution failed",))
            if accepted_local_interface is not None and type(plan) is StructuredTestPlan
            else None,
            _preflight_stage_states(
                accepted_local_interface is not None
                and type(plan) is StructuredTestPlan
            ),
        )
    if staged is not None and type(staged) is not StagedSources:
        raise ValueError("staged must be StagedSources or None")
    staged_sources = staged if staged is not None else flat_sources(source)
    try:
        limits = SandboxLimits(timeout_seconds=timeout)
    except SandboxError as exc:
        return VerificationResult(
            StageResult(None, False, (f"spec sandbox failed: {exc}",)),
            StageResult(
                None,
                False,
                (f"mutation evaluation failed: {exc}", _MUTATION_INCOMPLETE),
            ),
            StageResult(None, False, ("boundary witness execution failed",))
            if accepted_local_interface is not None and type(plan) is StructuredTestPlan
            else None,
            _preflight_stage_states(
                accepted_local_interface is not None
                and type(plan) is StructuredTestPlan
            ),
        )

    def budgeted_runner(mutant: bool) -> SandboxRunner:
        if budget is None:
            return run_sandbox
        review_budget = budget

        def run(
            command: Sequence[str],
            *,
            files: Mapping[str, Path] | None = None,
            source_root: Path | None = None,
            image: str = DEFAULT_IMAGE,
            limits: SandboxLimits = SandboxLimits(),
            docker_executable: str = "docker",
        ) -> SandboxResult:
            timeout = review_budget.start_sandbox(limits.timeout_seconds, mutant=mutant)
            return run_sandbox(
                command,
                files=files,
                source_root=source_root,
                image=image,
                limits=replace(limits, timeout_seconds=timeout),
                docker_executable=docker_executable,
            )

        return run

    stage_states: list[tuple[str, str]] = [("property", "pending")]
    if accepted_local_interface is not None and type(plan) is StructuredTestPlan:
        stage_states.append(("witness", "pending"))
    else:
        stage_states.append(("witness", "not_applicable"))
    stage_states.append(("mutation", "pending"))

    runner = budgeted_runner(False)
    stage_states.append(("property", "running"))
    property_result = _property_check(
        source, generated, expected, image, limits, runner, staged_sources
    )
    stage_states.append(
        ("property", "complete" if property_result.complete else "incomplete")
    )
    stage_states.append(("mutation", "running"))
    mutation_result = _mutation_check(
        source,
        test_source,
        changed_lines,
        image,
        limits,
        evaluate_mutants,
        runner if budget is not None else None,
        budgeted_runner(True) if budget is not None else None,
        staged_sources,
    )
    stage_states.append(
        ("mutation", "complete" if mutation_result.complete else "incomplete")
    )
    witness_result = None
    if accepted_local_interface is not None and type(plan) is StructuredTestPlan:
        stage_states.append(("witness", "running"))
        witness_result = _witness_check(
            source,
            plan,
            accepted_local_interface,
            image,
            limits,
            runner,
            run_boundary_witness,
            staged_sources,
        )
        stage_states.append(
            ("witness", "complete" if witness_result.complete else "incomplete")
        )
    return VerificationResult(
        property_result, mutation_result, witness_result, tuple(stage_states)
    )
