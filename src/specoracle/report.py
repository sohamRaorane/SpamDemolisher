"""Render reproducible check results as Markdown."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .generate.cost import UsageMetrics
from .verify.mutation_runner import MutationReport


@dataclass(frozen=True)
class CheckResult:
    """Inputs required to render a single check report."""

    head: str
    ticket: str
    mutation: MutationReport | None
    limitations: Sequence[str] = ()
    checks_complete: bool = True
    implementation: str | None = None
    spec_passed: bool | None = None
    generation_usage: UsageMetrics | None = None
    generation_mode: str | None = None
    elapsed_seconds: float | None = None


def render_markdown(result: CheckResult) -> str:
    """Render check evidence; incomplete runs can never receive PASS."""
    if type(result) is not CheckResult:
        raise TypeError("result must be a CheckResult")
    head = result.head
    ticket = result.ticket
    mutation = result.mutation
    limitations = result.limitations
    checks_complete = result.checks_complete
    implementation = result.implementation
    spec_passed = result.spec_passed
    usage = result.generation_usage
    generation_mode = (
        ("live" if result.generation_usage is not None else "replay")
        if result.generation_mode is None
        else result.generation_mode
    )
    if result.generation_mode == "replay" and result.generation_usage is not None:
        raise ValueError("replay mode cannot include measured generation usage")
    if type(generation_mode) is not str or generation_mode not in {
        "replay",
        "live",
    }:
        raise ValueError("generation_mode must be replay or live")
    if type(head) is not str or not head.strip():
        raise ValueError("head must be a non-empty revision")
    if type(ticket) is not str or not ticket.strip():
        raise ValueError("ticket must be non-empty")
    if type(checks_complete) is not bool:
        raise TypeError("checks_complete must be a bool")
    if spec_passed is not None and type(spec_passed) is not bool:
        raise TypeError("spec_passed must be a bool or None")
    if result.elapsed_seconds is not None and (
        type(result.elapsed_seconds) not in {int, float}
        or not math.isfinite(result.elapsed_seconds)
        or result.elapsed_seconds < 0
    ):
        raise ValueError("elapsed_seconds must be finite and nonnegative")
    if usage is not None:
        if type(usage) is not UsageMetrics:
            raise TypeError("generation_usage must be UsageMetrics or None")
        if any(
            value is not None and (type(value) is not int or value < 0)
            for value in (usage.input_tokens, usage.output_tokens)
        ):
            raise ValueError("usage token counts must be nonnegative integers")
        if usage.cost_usd is not None and (
            type(usage.cost_usd) is not Decimal
            or not usage.cost_usd.is_finite()
            or usage.cost_usd < 0
        ):
            raise ValueError("usage cost must be a finite nonnegative Decimal")
        if (
            type(usage.latency_seconds) not in {int, float}
            or not math.isfinite(usage.latency_seconds)
            or usage.latency_seconds < 0
            or type(usage.cache_hit) is not bool
        ):
            raise ValueError("usage latency and cache status are invalid")

    baseline_ok = (
        mutation is not None
        and mutation.baseline is not None
        and mutation.baseline.exit_code == 0
        and not mutation.baseline.timed_out
        and mutation.baseline.cleanup_error is None
        and mutation.baseline_error is None
    )
    unresolved = (
        mutation is None
        or not baseline_ok
        or mutation.unrun > 0
        or mutation.errors > 0
        or mutation.timeouts > 0
        or mutation.score is None
    )
    complete = checks_complete and not unresolved and spec_passed is not None
    if not complete:
        verdict = "INCOMPLETE"
    elif spec_passed is False:
        verdict = "FAIL"
    elif mutation is not None and mutation.survived:
        verdict = "WARN"
    else:
        verdict = "PASS"

    lines = [
        "# SpecOracle check report",
        "",
        f"**Status:** {verdict}",
        f"**Checked revision:** `{head}`",
        f"**Ticket:** {ticket.strip()}",
        "",
        "## Completion",
        "",
        f"Checks complete: **{'yes' if complete else 'no'}**",
    ]
    if not checks_complete:
        lines.append(
            "The caller marked required checks incomplete; this report cannot pass."
        )
    lines.extend(
        [
            f"Specification tests: **{'passed' if spec_passed is True else 'failed' if spec_passed is False else 'unknown'}**",
            "",
        ]
    )
    lines.extend(["## Generation usage", ""])
    if usage is None and generation_mode == "replay":
        lines.extend(
            [
                "- Mode: committed-plan replay",
                "- Provider calls: 0",
                "- Model token usage: none",
                "- Generation spend: $0.00",
            ]
        )
    elif usage is None:
        lines.extend(
            [
                "- Mode: live",
                "- Provider usage: unavailable",
                "- Generation cost: unavailable",
            ]
        )
    else:
        cost = "unavailable" if usage.cost_usd is None else f"${usage.cost_usd:.6f}"
        cache = "hit" if usage.cache_hit else "miss"
        lines.extend(
            [
                f"- Mode: {generation_mode}",
                f"- Input tokens: {usage.input_tokens if usage.input_tokens is not None else 'unavailable'}",
                f"- Output tokens: {usage.output_tokens if usage.output_tokens is not None else 'unavailable'}",
                f"- Latency: {usage.latency_seconds:.3f}s",
                f"- Cache: {cache}",
                f"- Generation cost: {cost}",
            ]
        )
    elapsed = (
        "unavailable"
        if result.elapsed_seconds is None
        else f"{result.elapsed_seconds:.3f}s"
    )
    lines.extend([f"- Total elapsed: {elapsed}", ""])
    if mutation is None:
        lines.append("Mutation evaluation was not run.")
    elif not baseline_ok:
        lines.append(
            "The PR test baseline did not complete successfully; mutation results are not accepted."
        )
        if mutation.baseline_error:
            lines.append(f"Baseline error: {mutation.baseline_error}")
        if mutation.baseline is not None:
            lines.append(
                f"Baseline exit code: {mutation.baseline.exit_code}; "
                f"timeout: {mutation.baseline.timed_out}; "
                f"cleanup error: {mutation.baseline.cleanup_error or 'none'}"
            )
    lines.extend(
        [
            "",
            "## Mutation results",
            "",
        ]
    )
    if mutation is not None:
        score = "not available" if mutation.score is None else f"{mutation.score:.1%}"
        lines.extend(
            [
                f"- Baseline: {'passed' if baseline_ok else 'not passed'}",
                f"- Score: {score} (killed / (killed + survived))",
                f"- Killed: {mutation.killed}",
                f"- Survived: {mutation.survived}",
                f"- Errors: {mutation.errors}",
                f"- Timeouts: {mutation.timeouts}",
                f"- Unrun: {mutation.unrun}",
                "",
            ]
        )
        survivors = [item for item in mutation.outcomes if item.status == "survived"]
        lines.extend(["### Surviving edits", ""])
        if not survivors:
            lines.append("No resolved mutants survived.")
        else:
            for item in survivors:
                location = (
                    f"{implementation}:{item.line}"
                    if implementation
                    else f"line {item.line}"
                )
                lines.append(
                    f"- `{location}` `{item.mutation_id}` — {item.description}"
                )
        errors = [
            item for item in mutation.outcomes if item.status in {"error", "timeout"}
        ]
        if errors:
            lines.extend(["", "### Unresolved mutants", ""])
            for item in errors:
                location = (
                    f"{implementation}:{item.line}"
                    if implementation
                    else f"line {item.line}"
                )
                detail = f" — {item.detail}" if item.detail else ""
                lines.append(
                    f"- `{location}` `{item.mutation_id}`: {item.status}{detail}"
                )
    else:
        lines.append("Mutation results are unavailable.")

    lines.extend(["", "## Limitations", ""])
    if limitations:
        lines.extend(f"- {item}" for item in limitations)
    else:
        lines.append("No additional limitations were recorded.")
    lines.append("")
    return "\n".join(lines)
