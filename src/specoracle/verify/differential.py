"""Reduce process-reported WP6 observations without executing project code."""

from dataclasses import dataclass
from typing import Literal

Outcome = Literal["passed", "failed", "error", "skipped", "xfail", "xpass"]
_FAILURES = {"failed", "error"}
_PASSES = {"passed", "xpass"}
EVIDENCE_CAVEAT = "Evidence is process-reported by the project's pytest run; valid only for trusted authors."


@dataclass(frozen=True)
class RunObservation:
    """One suite run. Collection errors need a stable identity across reruns.

    Transport failures, invalid origins and missing dependencies belong in
    incomplete_reason, even when pytest also reported a collection error.
    """

    tests: tuple[tuple[str, Outcome], ...] = ()
    collection_error: str | None = None
    incomplete_reason: str | None = None
    failure_ids: tuple[tuple[str, str], ...] = ()
    deselected: tuple[str, ...] = ()
    executed: int | None = None
    side: str = ""
    attempt: int = 0
    source_sha: str = ""
    test_sha: str = ""
    environment_digest: str = ""
    origins: tuple[tuple[str, str], ...] = ()
    python_version: str = ""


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
    unchecked: tuple[str, ...] = ()
    caveat: str = EVIDENCE_CAVEAT


def _invalid(run: RunObservation, role: str) -> str | None:
    if run.incomplete_reason is not None:
        return f"{role}: {run.incomplete_reason}"
    if len(dict(run.tests)) != len(run.tests):
        return f"{role}: duplicate test ID"
    if len(set(run.deselected)) != len(run.deselected) or set(
        run.deselected
    ).intersection(dict(run.tests)):
        return f"{role}: inconsistent deselected IDs"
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
    elif run.executed == 0 or not any(
        outcome in _PASSES | _FAILURES for _, outcome in run.tests
    ):
        return f"{role}: no tests executed"
    return None


def _candidates(base: RunObservation, head: RunObservation) -> list[str]:
    before = dict(base.tests)
    return sorted(
        name
        for name, result in head.tests
        if result in _FAILURES and before.get(name) not in _FAILURES
    )


def needs_reruns(base: RunObservation, head: RunObservation) -> bool:
    """Request two shared full-suite repeat pairs only for valid candidates."""
    if _invalid(base, "base") or _invalid(head, "head"):
        return False
    return head.collection_error is not None or bool(_candidates(base, head))


def _states(run: RunObservation) -> dict[str, tuple[str, str]]:
    identities = dict(run.failure_ids)
    states = {name: ("deselected", "") for name in run.deselected}
    states.update(
        (name, (outcome, identities.get(name, ""))) for name, outcome in run.tests
    )
    return states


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
    unchecked: set[str] = set()

    def valid_pair(b: RunObservation, h: RunObservation) -> bool:
        errors = [_invalid(b, "base"), _invalid(h, "head")]
        incomplete.extend(error for error in errors if error)
        return not any(errors)

    before = dict(base.tests)
    after = dict(head.tests)
    valid = valid_pair(base, head)
    candidates = _candidates(base, head) if valid else []
    before_states = _states(base)
    after_states = _states(head)
    for role, run in (("base", base), ("head", head), ("cross", cross)):
        if run is None or run.incomplete_reason is not None:
            continue
        if run.deselected:
            unchecked.update(run.deselected)
            warnings.append(f"{role}: {len(run.deselected)} tests deselected")
        for node, outcome in sorted(run.tests):
            if outcome in {"skipped", "xfail"}:
                unchecked.add(node)
                if run.executed is not None:
                    warnings.append(f"{role}: {outcome}: {node}")
            elif outcome == "xpass":
                warnings.append(f"{role}: unexpected pass: {node}")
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
                    if base.executed is None and head.executed is None:
                        # Outcome-only observations predate structured identities.
                        preexisting.append(name)
                    elif (
                        before_states[name] == after_states[name]
                        and after_states[name][1]
                    ):
                        preexisting.append(name)
                    else:
                        warnings.append(
                            f"changed or unknown failure: {name} ({before_states[name]} -> {after_states[name]})"
                        )
                elif new in _PASSES:
                    fixed.append(name)
            if old in _PASSES | _FAILURES and new not in _PASSES | _FAILURES:
                unchecked.add(name)
                warnings.append(f"test disabled: {name} ({new or 'absent'})")
            elif old in {"skipped", "xfail"} and old != new:
                warnings.append(f"skip changed: {name} ({old} -> {new or 'absent'})")

    if cross is None and (base.executed is not None or head.executed is not None):
        incomplete.append("cross: missing observation")
    elif cross is not None:
        if reason := _invalid(cross, "cross"):
            incomplete.append(reason)
        elif cross.collection_error is not None:
            warnings.append(f"cross collection error: {cross.collection_error}")
        elif valid and head.collection_error is None:
            missing = before.keys() - dict(cross.tests).keys() - set(cross.deselected)
            if missing:
                unchecked.update(missing)
                warnings.append(f"cross: {len(missing)} base tests absent")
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
        elif all([valid_pair(b, h) for b, h in reruns]):
            if head.collection_error is not None:
                if all(h.collection_error == head.collection_error for _, h in reruns):
                    collection_failure = head.collection_error
                else:
                    warnings.append("flaky head collection error")
            elif any(h.collection_error is not None for _, h in reruns):
                incomplete.append("head collection failed during test rerun")
            repeats = [(_states(b), _states(h), h.collection_error) for b, h in reruns]
            unstable: set[str] = set()
            for b_states, h_states, error in repeats:
                for original, repeat in (
                    (before_states, b_states),
                    (after_states, h_states),
                ):
                    if original is after_states and (error or head.collection_error):
                        continue
                    unstable.update(
                        node
                        for node in original.keys() | repeat.keys()
                        if original.get(node) != repeat.get(node)
                    )
            warnings.extend(
                f"flaky observation: {node}"
                for node in sorted(unstable.difference(candidates))
            )
            for name in candidates:
                if any(
                    error and name not in observed for _, observed, error in repeats
                ):
                    incomplete.append(f"collection prevented rerunning: {name}")
                elif head.executed is not None and not after_states[name][1]:
                    warnings.append(f"unknown failure identity: {name}")
                elif not all(
                    b.get(name) == before_states.get(name)
                    and h.get(name) == after_states[name]
                    for b, h, _ in repeats
                ):
                    warnings.append(f"flaky failure: {name}")
                elif name in before_states:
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
        tuple(sorted(unchecked)),
    )
