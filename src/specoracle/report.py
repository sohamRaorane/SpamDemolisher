"""Render reproducible check results as Markdown."""

from __future__ import annotations

import math
import html
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .generate.cost import UsageMetrics
from .requirements import RequirementEvidence
from .verify.boundary_witness import BoundaryWitnessResult
from .verify.mutation_runner import MutationReport
from .verify.adapter_result import AdapterOutcome, render_adapter_outcome
from .extract.changes import ChangeInventory, ResolvedChangeRange, render_path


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
    base: str | None = None
    ticket_digest: str | None = None
    ticket_source: str | None = None
    plan_source: str | None = None
    accepted_plan_json: str | None = None
    resolved_model: str | None = None
    outcome_reason: str | None = None
    attempt_count: int | None = None
    boundary_witness: BoundaryWitnessResult | None = None
    extra_boundary_witnesses: Sequence[BoundaryWitnessResult] = ()
    compiler: str | None = None
    image: str | None = None
    image_id: str | None = None
    stage_states: Sequence[tuple[str, str]] = ()
    plan_digest: str | None = None
    generated_digest: str | None = None
    requirement_evidence: RequirementEvidence | None = None
    pr_status: str | None = None
    target_status: str | None = None
    pr_reason: str | None = None
    pr_inventory: ChangeInventory | None = None
    pr_revision: ResolvedChangeRange | None = None
    selected_path_coverage: bool | None = None
    pr_target_statuses: Sequence[tuple[str, str]] = ()


@dataclass(frozen=True)
class ScopeReport:
    """Inventory-only report data; it contains no behavioral verdict."""

    base_ref: str
    head_ref: str
    revision: ResolvedChangeRange | None
    inventory: ChangeInventory | None
    inventory_complete: bool
    reason: str | None = None


def _table_text(value: str) -> str:
    """Escape untrusted one-line text for a Markdown table cell."""
    return _safe_inline(value).replace("|", "&#124;")


def render_scope_markdown(result: ScopeReport) -> str:
    """Render an inventory without claiming changed behavior was checked."""
    if type(result) is not ScopeReport:
        raise TypeError("result must be a ScopeReport")
    inventory = result.inventory
    complete = result.inventory_complete and inventory is not None
    counts: dict[str, int] = {}
    disposition_counts: dict[str, int] = {}
    if inventory is not None:
        for entry in inventory.entries:
            for endpoint in entry.endpoints:
                counts[endpoint.category] = counts.get(endpoint.category, 0) + 1
                disposition_counts[endpoint.disposition] = (
                    disposition_counts.get(endpoint.disposition, 0) + 1
                )
    lines = [
        "# SpecOracle scope report",
        "",
        "**Behavior status:** `NOT CHECKED`",
        f"**Inventory status:** `{'COMPLETE' if complete else 'INCOMPLETE'}`",
        f"**Inventory result:** `{'NOT CHECKED' if complete else 'INCOMPLETE'}`",
        "",
        "## Revisions",
        "",
        f"- Requested base: <code>{_table_text(result.base_ref)}</code>",
        f"- Requested head: <code>{_table_text(result.head_ref)}</code>",
    ]
    if result.revision is not None:
        revision = result.revision
        lines.extend(
            [
                f"- Resolved base: <code>{_table_text(revision.base_sha)}</code>",
                f"- Resolved head: <code>{_table_text(revision.head_sha)}</code>",
                f"- Merge base: <code>{_table_text(revision.merge_base_sha)}</code>",
                f"- Changed endpoints: {inventory.endpoint_count if inventory is not None else 'unavailable'}",
            ]
        )
    if result.reason:
        lines.append(f"- Inventory note: {_table_text(result.reason)}")
    lines.extend(["", "## Category counts", ""])
    if counts:
        lines.extend(
            f"- `{_table_text(category)}`: {count}"
            for category, count in sorted(counts.items())
        )
        lines.extend(["", "## Disposition counts", ""])
        lines.extend(
            f"- `{_table_text(disposition)}`: {count}"
            for disposition, count in sorted(disposition_counts.items())
        )
    else:
        lines.append("No changed endpoints were inventoried.")
    lines.extend(
        [
            "",
            "## Changed endpoints",
            "",
            "| Change | Modes | Copy source | Record disposition | Side | Path | Category | Disposition | Reason |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    if inventory is None:
        lines.append(
            "| none | - | - | - | - | - | - | - | Inventory failed; endpoint details are unavailable. |"
        )
    elif not inventory.entries:
        lines.append(
            "| none | - | - | - | - | - | - | - | No committed changes in the resolved range. |"
        )
    else:
        for entry in inventory.entries:
            for endpoint in entry.endpoints:
                path = _table_text(render_path(endpoint.path))
                lines.append(
                    "| "
                    + " | ".join(
                        (
                            _table_text(entry.change.status),
                            _table_text(
                                f"{entry.change.old_mode} -> {entry.change.new_mode}"
                            ),
                            (
                                f"<code>{_table_text(render_path(entry.change.old_path))}</code>"
                                if entry.change.status == "C"
                                and entry.change.old_path is not None
                                else "-"
                            ),
                            _table_text(entry.disposition),
                            _table_text(endpoint.side),
                            f"<code>{path}</code>",
                            _table_text(endpoint.category),
                            _table_text(endpoint.disposition),
                            _table_text(endpoint.reason),
                        )
                    )
                    + " |"
                )
    lines.extend(
        [
            "",
            "This inventory does not execute PR code or establish behavioral correctness. "
            "Documentation and assets remain unverified because they may be runtime inputs.",
            "",
        ]
    )
    return "\n".join(lines)


def render_adapter_markdown(
    outcome: AdapterOutcome | None,
    *,
    adapter_kind: str,
    reason: str | None = None,
    image: str | None = None,
    image_id: str | None = None,
) -> str:
    """Render standalone adapter evidence for the `check-adapter` command."""
    if type(adapter_kind) is not str or adapter_kind not in {
        "wsgi",
        "sqlite",
        "unknown",
    }:
        raise ValueError("unsupported adapter kind")
    status = "INCOMPLETE" if outcome is None else outcome.status.value
    lines = [
        "# SpecOracle adapter check",
        "",
        f"**Status:** {status}",
        f"**Adapter:** `{adapter_kind}`",
        "",
        "## Evidence",
        "",
    ]
    if outcome is None:
        lines.append(
            f"Reason: {_safe_inline(reason or 'adapter plan was not checked')}"
        )
    else:
        lines.extend(render_adapter_outcome(outcome).splitlines())
    if image is not None or image_id is not None:
        lines.extend(["", "## Sandbox", ""])
        if image is not None:
            lines.append(f"- Image: `{_safe_inline(image)}`")
        if image_id is not None:
            lines.append(f"- Docker image ID: `{_safe_inline(image_id)}`")
    return "\n".join(lines) + "\n"


def _safe_inline(value: str) -> str:
    """Render untrusted text without active Markdown or HTML syntax."""
    cleaned = "".join(
        ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in value
    ).strip()
    escaped = html.escape(cleaned, quote=True)
    return (
        escaped.replace("`", "&#96;")
        .replace("[", "&#91;")
        .replace("]", "&#93;")
        .replace("*", "&#42;")
        .replace("__", "&#95;&#95;")
        .replace("~", "&#126;")
    )


def _mutation_location(implementation: str | None, item: object) -> str:
    target = getattr(item, "target", None) or implementation
    line = getattr(item, "line")
    return f"{target}:{line}" if target else f"line {line}"


def _append_boundary_witness(
    lines: list[str], witness: BoundaryWitnessResult, heading: str
) -> None:
    lines.extend(
        [
            "",
            heading,
            "",
            f"- Outcome: `{witness.outcome.value}`",
            f"- Target: `{_safe_inline(witness.target)}`",
            f"- Argument: `{_safe_inline(witness.argument)}`",
            f"- Threshold: {witness.threshold}",
        ]
    )
    if not witness.cases:
        lines.append("- No in-bounds boundary inputs were observed.")
    for case in witness.cases:
        initial = case.initial
        observed_str = (
            "unavailable"
            if initial.observed_bool is None
            else str(initial.observed_bool)
        )
        reproduced = "yes" if case.is_confirmed_mismatch else "no"
        replay_detail = ""
        if case.replay is not None:
            replay_obs_str = (
                "unavailable"
                if case.replay.observed_bool is None
                else str(case.replay.observed_bool)
            )
            replay_detail = (
                f" (replay observed `{replay_obs_str}`, "
                f"replay status `{case.replay.status.value}`)"
            )
        lines.append(
            f"- `{_safe_inline(initial.argument)}={initial.value}`: "
            f"expected `{initial.expected_bool}`, "
            f"observed `{observed_str}`, "
            f"status `{initial.status.value}`, "
            f"replay `{case.replay_status.value}`"
            f"{replay_detail}, "
            f"mismatch reproduced: {reproduced}"
        )


def _assess_check_result(result: CheckResult) -> tuple[bool, str, bool]:
    mutation = result.mutation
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
    all_witnesses = (
        (result.boundary_witness,) if result.boundary_witness is not None else ()
    ) + tuple(result.extra_boundary_witnesses)
    witness_complete = all(item.complete for item in all_witnesses)
    witness_confirmed_mismatch = any(
        item.has_confirmed_mismatch for item in all_witnesses
    )
    unreproduced_spec_failure = (
        result.spec_passed is False and baseline_ok and not witness_confirmed_mismatch
    )
    requirement_evidence = result.requirement_evidence
    complete = (
        result.checks_complete
        and not unresolved
        and result.spec_passed is not None
        and not unreproduced_spec_failure
        and witness_complete
        and (
            requirement_evidence is None
            or requirement_evidence.complete
            or witness_confirmed_mismatch
        )
    )
    if not complete:
        verdict = "INCOMPLETE"
    elif result.spec_passed is False or witness_confirmed_mismatch:
        verdict = "FAIL"
    elif mutation is not None and mutation.survived:
        verdict = "WARN"
    else:
        verdict = "PASS"
    return complete, verdict, baseline_ok


def target_check_verdict(result: CheckResult) -> str:
    """Return the existing checker verdict without applying PR-wide policy."""
    if type(result) is not CheckResult:
        raise TypeError("result must be a CheckResult")
    return _assess_check_result(result)[1]


def _append_pr_inventory(
    lines: list[str],
    inventory: ChangeInventory,
    *,
    selected_path: str | None = None,
    target_verdict: str | None = None,
    selected_path_coverage: bool | None = None,
    target_statuses: Sequence[tuple[str, str]] = (),
) -> None:
    category_counts: dict[str, int] = {}
    disposition_counts: dict[str, int] = {}
    evidence_counts: dict[str, int] = {}
    coverage_counts: dict[str, int] = {}
    target_evidence_by_path: dict[bytes, list[str]] = {}
    for identifier, status in target_statuses:
        path, separator, name = identifier.partition("::")
        if separator:
            target_evidence_by_path.setdefault(
                path.replace("\\", "/").encode("utf-8", errors="surrogateescape"),
                [],
            ).append(f"target {status.lower()} ({name})")
    for entry in inventory.entries:
        for endpoint in entry.endpoints:
            category_counts[endpoint.category] = (
                category_counts.get(endpoint.category, 0) + 1
            )
            disposition_counts[endpoint.disposition] = (
                disposition_counts.get(endpoint.disposition, 0) + 1
            )
            selected = (
                selected_path is not None
                and endpoint.path
                == selected_path.encode("utf-8", errors="surrogateescape")
            )
            target_evidence = target_evidence_by_path.get(endpoint.path)
            evidence = (
                ", ".join(sorted(target_evidence))
                if target_evidence
                else f"target {target_verdict.lower()}"
                if selected and target_verdict is not None
                else "unverified"
            )
            evidence_counts[evidence] = evidence_counts.get(evidence, 0) + 1
            path_coverage = (
                "not assessed"
                if not selected or selected_path_coverage is None
                else "covered"
                if selected_path_coverage
                else "uncovered"
            )
            coverage_counts[path_coverage] = coverage_counts.get(path_coverage, 0) + 1
    lines.extend(
        [
            "",
            "## PR-wide inventory",
            "",
            "Inventory complete: **yes**",
            f"Changed endpoints: **{inventory.endpoint_count}**",
            "Category counts: "
            + (
                ", ".join(
                    f"{_safe_inline(key)} {count}"
                    for key, count in sorted(category_counts.items())
                )
                or "none"
            ),
            "Disposition counts: "
            + (
                ", ".join(
                    f"{_safe_inline(key)} {count}"
                    for key, count in sorted(disposition_counts.items())
                )
                or "none"
            ),
            "Evidence counts: "
            + (
                ", ".join(
                    f"{_safe_inline(key)} {count}"
                    for key, count in sorted(evidence_counts.items())
                )
                or "none"
            ),
            "Path coverage counts: "
            + (
                ", ".join(
                    f"{_safe_inline(key)} {count}"
                    for key, count in sorted(coverage_counts.items())
                )
                or "none"
            ),
            "",
            "| Change | Modes | Copy source | Inventory disposition | Target evidence | Path coverage | Side | Path | Category | Reason |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    if not inventory.entries:
        lines.append(
            "| none | - | - | - | - | - | - | - | - | No committed changes in the resolved range. |"
        )
        return
    for entry in inventory.entries:
        for endpoint in entry.endpoints:
            selected = (
                selected_path is not None
                and endpoint.path
                == selected_path.encode("utf-8", errors="surrogateescape")
            )
            path = _table_text(render_path(endpoint.path))
            target_evidence = target_evidence_by_path.get(endpoint.path)
            evidence = (
                ", ".join(sorted(target_evidence))
                if target_evidence
                else f"target {target_verdict.lower()}"
                if selected and target_verdict is not None
                else "unverified"
            )
            lines.append(
                "| "
                + " | ".join(
                    (
                        _table_text(entry.change.status),
                        _table_text(
                            f"{entry.change.old_mode} -> {entry.change.new_mode}"
                        ),
                        (
                            f"<code>{_table_text(render_path(entry.change.old_path))}</code>"
                            if entry.change.status == "C"
                            and entry.change.old_path is not None
                            else "—"
                        ),
                        _table_text(entry.disposition),
                        _table_text(evidence),
                        (
                            "not assessed"
                            if not selected or selected_path_coverage is None
                            else "covered"
                            if selected_path_coverage
                            else "uncovered"
                        ),
                        _table_text(endpoint.side),
                        f"<code>{path}</code>",
                        _table_text(endpoint.category),
                        _table_text(endpoint.reason),
                    )
                )
                + " |"
            )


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
    allowed_pr_statuses = {"INCOMPLETE", "FAIL", "NOT CHECKED", "WARN", "PASS"}
    if result.pr_status is not None and result.pr_status not in allowed_pr_statuses:
        raise ValueError("pr_status is not a supported PR-wide result")
    if (
        result.selected_path_coverage is not None
        and type(result.selected_path_coverage) is not bool
    ):
        raise TypeError("selected_path_coverage must be a bool or None")
    if not isinstance(result.pr_target_statuses, Sequence) or isinstance(
        result.pr_target_statuses, (str, bytes)
    ):
        raise TypeError("pr_target_statuses must be a sequence of target statuses")
    if any(
        type(item) is not tuple
        or len(item) != 2
        or type(item[0]) is not str
        or not item[0]
        or item[1] not in allowed_pr_statuses
        for item in result.pr_target_statuses
    ):
        raise ValueError("pr_target_statuses contains an invalid target status")
    if (
        result.target_status is not None
        and result.target_status not in allowed_pr_statuses
    ):
        raise ValueError("target_status is not a supported check result")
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

    if result.attempt_count is not None and (
        type(result.attempt_count) is not int or result.attempt_count < 0
    ):
        raise ValueError("attempt_count must be a nonnegative integer")

    for label, value in (
        ("compiler", result.compiler),
        ("image", result.image),
        ("image_id", result.image_id),
        ("plan_digest", result.plan_digest),
        ("generated_digest", result.generated_digest),
    ):
        if value is not None and type(value) is not str:
            raise TypeError(f"{label} must be a string or None")

    allowed_stages = {"property", "mutation", "witness"}
    allowed_states = {"pending", "running", "complete", "incomplete", "not_applicable"}
    for transition in result.stage_states:
        if (
            type(transition) is not tuple
            or len(transition) != 2
            or transition[0] not in allowed_stages
            or transition[1] not in allowed_states
        ):
            raise ValueError("stage_states must contain valid stage transitions")

    boundary_witness = result.boundary_witness
    if (
        boundary_witness is not None
        and type(boundary_witness) is not BoundaryWitnessResult
    ):
        raise TypeError("boundary_witness must be a BoundaryWitnessResult or None")
    raw_extra_witnesses = result.extra_boundary_witnesses
    if isinstance(raw_extra_witnesses, (str, bytes)):
        raise TypeError(
            "extra_boundary_witnesses must be a sequence of BoundaryWitnessResult"
        )
    extra_witnesses = tuple(raw_extra_witnesses)
    if any(type(item) is not BoundaryWitnessResult for item in extra_witnesses):
        raise TypeError(
            "extra_boundary_witnesses must contain BoundaryWitnessResult values"
        )
    requirement_evidence = result.requirement_evidence
    if (
        requirement_evidence is not None
        and type(requirement_evidence) is not RequirementEvidence
    ):
        raise TypeError("requirement_evidence must be a RequirementEvidence or None")

    complete, calculated_target_verdict, baseline_ok = _assess_check_result(result)
    witness_confirmed_mismatch = any(
        witness.has_confirmed_mismatch
        for witness in (
            ((result.boundary_witness,) if result.boundary_witness is not None else ())
            + tuple(result.extra_boundary_witnesses)
        )
    )
    target_verdict = result.target_status or calculated_target_verdict
    verdict = result.pr_status or calculated_target_verdict

    lines = [
        "# SpecOracle check report",
        "",
        f"**Status:** {verdict}",
        f"**Checked revision:** `{head}`",
        *([f"**Target status:** {target_verdict}"] if result.pr_status else []),
        "**Ticket:**",
        "",
        f"<pre>{html.escape(ticket.strip())}</pre>",
        "",
    ]
    if result.pr_revision is not None:
        lines.extend(
            [
                f"**Requested base:** `{_safe_inline(result.pr_revision.base_ref)}`",
                f"**Requested head:** `{_safe_inline(result.pr_revision.head_ref)}`",
                f"**PR base:** `{result.pr_revision.base_sha}`",
                f"**PR head:** `{result.pr_revision.head_sha}`",
                f"**PR merge base:** `{result.pr_revision.merge_base_sha}`",
            ]
        )
    if result.pr_inventory is not None:
        _append_pr_inventory(
            lines,
            result.pr_inventory,
            selected_path=result.implementation,
            target_verdict=result.target_status,
            selected_path_coverage=result.selected_path_coverage,
            target_statuses=result.pr_target_statuses,
        )
        if result.pr_reason:
            lines.extend(
                ["", f"PR result reason: <code>{_table_text(result.pr_reason)}</code>"]
            )
    elif result.pr_status is not None:
        lines.extend(
            [
                "",
                "## PR-wide inventory",
                "",
                "Inventory complete: **no**",
                f"Inventory failure: <code>{_safe_inline(result.pr_reason or 'inventory unavailable')}</code>",
            ]
        )
    lines.extend(
        [
            "## Completion",
            "",
            f"Checks complete: **{'yes' if complete else 'no'}**",
        ]
    )
    if spec_passed is False and baseline_ok and not witness_confirmed_mismatch:
        lines.append(
            "The specification failure was not reproduced by the passing mutation baseline; this result is incomplete."
        )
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
        replay_mode = (
            "reviewer-approved plan replay"
            if result.plan_source == "approved-plan-replay"
            else "committed-plan replay"
        )
        lines.extend(
            [
                f"- Mode: {replay_mode}",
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
    if any(
        value is not None
        for value in (
            result.base,
            result.ticket_digest,
            result.ticket_source,
            result.plan_source,
            result.resolved_model,
            result.outcome_reason,
            result.attempt_count,
            result.compiler,
            result.image,
            result.image_id,
            bool(result.stage_states),
            result.plan_digest,
            result.generated_digest,
        )
    ):
        lines.extend(["## Provenance", ""])
        if result.base is not None:
            lines.append(f"- Base revision: `{_safe_inline(result.base)}`")
        lines.append(f"- Head revision: `{_safe_inline(head)}`")
        if result.ticket_source is not None:
            lines.append(f"- Ticket source: `{_safe_inline(result.ticket_source)}`")
        if result.ticket_digest is not None:
            lines.append(f"- Ticket digest: `{_safe_inline(result.ticket_digest)}`")
        if result.plan_source is not None:
            lines.append(f"- Plan source: `{_safe_inline(result.plan_source)}`")
        if result.outcome_reason is not None:
            lines.append(f"- Plan outcome: `{_safe_inline(result.outcome_reason)}`")
        if result.resolved_model is not None:
            lines.append(f"- Resolved model: `{_safe_inline(result.resolved_model)}`")
        if result.attempt_count is not None:
            lines.append(f"- Generation attempts: {result.attempt_count}")
        if result.compiler is not None:
            lines.append(f"- Compiler: `{_safe_inline(result.compiler)}`")
        if result.image is not None:
            lines.append(f"- Image: `{_safe_inline(result.image)}`")
        if result.image_id is not None:
            lines.append(f"- Docker image ID: `{_safe_inline(result.image_id)}`")
        if result.stage_states:
            lines.append("- Coordinator stages:")
            lines.extend(
                f"  - `{stage}`: `{state}`" for stage, state in result.stage_states
            )
        if result.plan_digest is not None:
            lines.append(f"- Plan digest: `{_safe_inline(result.plan_digest)}`")
        if result.generated_digest is not None:
            lines.append(
                f"- Generated test digest: `{_safe_inline(result.generated_digest)}`"
            )
        lines.append("")
    if result.accepted_plan_json is not None:
        lines.extend(
            [
                "## Accepted plan",
                "",
                "```json",
                result.accepted_plan_json.strip(),
                "```",
                "",
            ]
        )
    if mutation is None:
        lines.append("Mutation evaluation was not run.")
    elif not baseline_ok:
        lines.append(
            "The PR test baseline did not complete successfully; mutation results are not accepted."
        )
        if mutation.baseline_error:
            lines.append(f"Baseline error: {_safe_inline(mutation.baseline_error)}")
        if mutation.baseline is not None:
            lines.append(
                f"Baseline exit code: {mutation.baseline.exit_code}; "
                f"timeout: {mutation.baseline.timed_out}; "
                f"cleanup error: {_safe_inline(mutation.baseline.cleanup_error or 'none')}"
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
                location = _mutation_location(implementation, item)
                lines.append(
                    f"- `{_safe_inline(location)}` `{_safe_inline(item.mutation_id)}` "
                    f"— {_table_text(item.description)}"
                )
        errors = [
            item for item in mutation.outcomes if item.status in {"error", "timeout"}
        ]
        if errors:
            lines.extend(["", "### Unresolved mutants", ""])
            for item in errors:
                location = _mutation_location(implementation, item)
                detail = f" — {_table_text(item.detail)}" if item.detail else ""
                lines.append(
                    f"- `{_safe_inline(location)}` `{_safe_inline(item.mutation_id)}`: "
                    f"{_safe_inline(item.status)}{detail}"
                )
    else:
        lines.append("Mutation results are unavailable.")

    if boundary_witness is not None:
        _append_boundary_witness(lines, boundary_witness, "## Boundary observations")
    for index, witness in enumerate(extra_witnesses, start=1):
        _append_boundary_witness(
            lines, witness, f"## Boundary observations (additional {index})"
        )

    if requirement_evidence is not None:
        lines.extend(
            [
                "",
                "## Requirement coverage",
                "",
                f"- Executed target: `{_safe_inline(requirement_evidence.executed_target)}`",
                "- Executed targets: "
                + (
                    ", ".join(
                        f"`{_safe_inline(identifier)}`"
                        for identifier in requirement_evidence.executed_targets
                    )
                    if requirement_evidence.executed_targets
                    else "none"
                ),
                f"- Clauses: {len(requirement_evidence.clauses)}",
                "- Clause states: "
                + (
                    ", ".join(
                        f"{state} {count}"
                        for state, count in requirement_evidence.state_counts
                    )
                    if requirement_evidence.state_counts
                    else "none"
                ),
                f"- Coverage complete: {'yes' if requirement_evidence.complete else 'no'}",
                "- Unmatched changed callables: "
                + (
                    ", ".join(
                        f"`{_safe_inline(identifier)}`"
                        for identifier in requirement_evidence.unmatched_callables
                    )
                    if requirement_evidence.unmatched_callables
                    else "none"
                ),
            ]
        )
        for clause in requirement_evidence.clauses:
            lines.extend(
                [
                    "",
                    f"### {_safe_inline(clause.requirement_id)}: {clause.state}",
                    "",
                    f"- Clause: {_safe_inline(clause.text)}",
                    "- Linked changed callables: "
                    + (
                        ", ".join(
                            f"`{_safe_inline(identifier)}`"
                            for identifier in clause.linked
                        )
                        if clause.linked
                        else "none"
                    ),
                    "- Missing links: "
                    + (
                        ", ".join(
                            f"`{_safe_inline(identifier)}`"
                            for identifier in clause.missing
                        )
                        if clause.missing
                        else "none"
                    ),
                ]
            )
        for identifier, reason in requirement_evidence.uncertain_links:
            lines.append(
                f"- Uncertain link `{_safe_inline(identifier)}`: {_safe_inline(reason)}"
            )

    lines.extend(["", "## Limitations", ""])
    if limitations:
        lines.extend(f"- {_table_text(item)}" for item in limitations)
    else:
        lines.append("No additional limitations were recorded.")
    lines.append("")
    return "\n".join(lines)
