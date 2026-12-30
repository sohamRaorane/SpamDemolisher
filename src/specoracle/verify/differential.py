"""Reduce process-reported WP6 observations without executing project code."""

from dataclasses import dataclass
from typing import Literal

Outcome = Literal["passed", "failed", "error", "skipped", "xfail", "xpass"]
_FAILURES = {"failed", "error"}
_PASSES = {"passed", "xpass"}


@dataclass(frozen=True)
class RunObservation:
    """One suite run. Collection errors need a stable identity across reruns.

    Transport failures, invalid origins and missing dependencies belong in
    incomplete_reason, even when pytest also reported a collection error.
    """

    tests: tuple[tuple[str, Outcome], ...] = ()
    collection_error: str | None = None
    incomplete_reason: str | None = None


@dataclass(frozen=True)
class DifferentialResult:
    status: Literal["PASS", "WARN", "INCOMPLETE", "FAIL"]
    regressions: tuple[str, ...]
    new_failures: tuple[str, ...]
    collection_failure: str | None
    fixed: tuple[str, ...]
    preexisting: tuple[str, ...]
    warnings: tuple[str, ...]
    incomplete_reasons: tuple[str, ...]


def _invalid(run: RunObservation, role: str) -> str | None:
    if run.incomplete_reason is not None:
        return f"{role}: {run.incomplete_reason}"
    if len(dict(run.tests)) != len(run.tests):
        return f"{role}: duplicate test ID"
    if any(
        outcome not in _PASSES | _FAILURES | {"skipped", "xfail"} or not name
        for name, outcome in run.tests
    ):
        return f"{role}: invalid observation"
    if run.collection_error is not None:
        if not run.collection_error.strip():
            return f"{role}: blank collection error identity"
        if role == "base":
            return f"base collection error: {run.collection_error}"
    elif not run.tests:
        return f"{role}: no tests collected"
    elif role == "base" and not any(
        outcome in _PASSES | _FAILURES for _, outcome in run.tests
    ):
        return "base: no tests executed"
    return None


def reduce_differential(
    base: RunObservation,
    head: RunObservation,
    cross: RunObservation | None = None,
    *,
    reruns: tuple[tuple[RunObservation, RunObservation], ...] = (),
) -> DifferentialResult:
    """Compare B/H and optional X. Reruns are two full (base, head) pairs."""
    regressions: list[str] = []
    new_failures: list[str] = []
    collection_failure = None
    fixed: list[str] = []
    preexisting: list[str] = []
    warnings: list[str] = []
    incomplete: list[str] = []
    candidates: list[str] = []

    def valid_pair(b: RunObservation, h: RunObservation) -> bool:
        errors = [_invalid(b, "base"), _invalid(h, "head")]
        incomplete.extend(error for error in errors if error)
        return not any(errors)

    before = dict(base.tests)
    after = dict(head.tests)
    valid = valid_pair(base, head)
    if valid:
        # Partial collection cannot establish that a test was deleted.
        names = (
            before.keys() | after.keys()
            if head.collection_error is None
            else after.keys()
        )
        for name in sorted(names):
            old, new = before.get(name), after.get(name)
            if old in _FAILURES:
                if new in _FAILURES:
                    preexisting.append(name)
                elif new in _PASSES:
                    fixed.append(name)
            elif new in _FAILURES:
                if old in _PASSES or old is None:
                    candidates.append(name)
                else:
                    warnings.append(
                        f"previously skipped or xfailed test failed: {name}"
                    )
            elif old in _PASSES and new not in _PASSES:
                warnings.append(f"test disabled: {name} ({new or 'absent'})")

    if cross is not None:
        if reason := _invalid(cross, "cross"):
            incomplete.append(reason)
        elif cross.collection_error is not None:
            warnings.append(f"cross collection error: {cross.collection_error}")
        elif valid and head.collection_error is None:
            for name, outcome in sorted(cross.tests):
                if (
                    before.get(name) in _PASSES
                    and outcome in _FAILURES
                    and after.get(name) not in _FAILURES
                ):
                    warnings.append(f"base expectation changed: {name}")

    if valid and (candidates or head.collection_error is not None):
        if len(reruns) != 2:
            incomplete.append("expected two base/head reruns")
        elif all(valid_pair(b, h) for b, h in reruns):
            if head.collection_error is not None:
                if all(h.collection_error == head.collection_error for _, h in reruns):
                    collection_failure = head.collection_error
                else:
                    warnings.append("flaky head collection error")
            elif any(h.collection_error is not None for _, h in reruns):
                incomplete.append("head collection failed during test rerun")
            repeats = [
                (dict(b.tests), dict(h.tests), h.collection_error) for b, h in reruns
            ]
            for name in candidates:
                if any(
                    error and name not in observed for _, observed, error in repeats
                ):
                    incomplete.append(f"collection prevented rerunning: {name}")
                elif not all(
                    b.get(name) == before.get(name) and h.get(name) == after[name]
                    for b, h, _ in repeats
                ):
                    warnings.append(f"flaky failure: {name}")
                elif name in before:
                    regressions.append(name)
                else:
                    new_failures.append(name)

    status: Literal["PASS", "WARN", "INCOMPLETE", "FAIL"]
    if regressions or new_failures or collection_failure is not None:
        status = "FAIL"
    elif incomplete:
        status = "INCOMPLETE"
    elif warnings:
        status = "WARN"
    else:
        status = "PASS"
    return DifferentialResult(
        status,
        tuple(regressions),
        tuple(new_failures),
        collection_failure,
        tuple(fixed),
        tuple(preexisting),
        tuple(warnings),
        tuple(incomplete),
    )
