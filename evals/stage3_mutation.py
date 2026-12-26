"""Run changed-line mutation analysis once per callable and count the outcomes.

The report holds no durations, container names or error text, so that repeated
runs over the same inputs can be compared exactly.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.specoracle.verify.mutation import generate_mutants
from src.specoracle.verify.mutation_runner import evaluate_mutants

_STATUSES = ("killed", "survived", "error", "timeout", "not_run")


@dataclass(frozen=True)
class CallableCase:
    callable_id: str
    implementation: Path  # must pass `tests`, otherwise nothing can be scored
    tests: Path
    changed_lines: frozenset[int]  # only this callable's changed lines


def analyse_callable(case: CallableCase, **runner_options: Any) -> dict[str, Any]:
    """Return one row. A failure here never removes the callable from the report."""
    row: dict[str, Any] = {"callable": case.callable_id, "mutants": []}
    try:
        source = case.implementation.read_text(encoding="utf-8")
        planned = generate_mutants(source, case.changed_lines)
        report = evaluate_mutants(
            case.implementation, case.tests, case.changed_lines, **runner_options
        )
    except Exception as exc:  # noqa: BLE001 - keep the other callables
        row.update(state="failed", reason=type(exc).__name__, counts=None)
        return row

    ran = {outcome.mutation_id: outcome.status for outcome in report.outcomes}
    row["mutants"] = [
        {"id": m.mutation_id, "status": ran.get(m.mutation_id, "not_run")}
        for m in planned
    ]
    counts = {
        status: sum(item["status"] == status for item in row["mutants"])
        for status in _STATUSES
    }
    reason = None
    if report.baseline_error:
        state, reason = "incomplete", "baseline_failed"
    elif report.incomplete_reason:
        state, reason = "incomplete", "budget_exhausted"
    elif counts["error"] or counts["timeout"] or counts["not_run"]:
        state, reason = "incomplete", "unresolved_mutants"
    elif not planned:
        state = "no_mutants"  # nothing was measured; this is not a pass
    else:
        state = "complete"
    row.update(state=state, reason=reason, counts=counts)
    return row


def analyse(cases: Iterable[CallableCase], **runner_options: Any) -> dict[str, Any]:
    ordered = sorted(cases, key=lambda case: case.callable_id)
    if len({case.callable_id for case in ordered}) != len(ordered):
        raise ValueError("callable_id values must be unique")
    rows = [analyse_callable(case, **runner_options) for case in ordered]
    return {"callables": rows, "summary": summarize(rows)}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Count everything, but score only callables whose run was complete."""
    states = ("complete", "incomplete", "no_mutants", "failed")
    complete = [row for row in rows if row["state"] == "complete"]
    killed = sum(row["counts"]["killed"] for row in complete)
    scored = killed + sum(row["counts"]["survived"] for row in complete)
    return {
        "callables": {s: sum(row["state"] == s for row in rows) for s in states},
        "mutants": {
            s: sum(row["counts"][s] for row in rows if row["counts"]) for s in _STATUSES
        },
        "score": {
            "killed": killed,
            "denominator": scored,
            "value": killed / scored if scored else None,
        },
    }
