"""Render reproducible check results as Markdown."""

from __future__ import annotations

import html
import json
import math
import shlex
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .generate.cost import UsageMetrics
from .requirements import RequirementEvidence
from .verify.boundary_witness import BoundaryWitnessResult
from .verify.mutation_runner import (
    MutationReport,
    _unrecognized_outcomes,
    _valid_scored_evidence,
)
from .verify.adapter_result import AdapterOutcome, render_adapter_outcome
from .verify.compare import CompareResult, _dumps_json
from .verify.differential import EVIDENCE_CAVEAT
from .verify.project_runs import DifferentialReport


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

    @property
    def has_confirmed_mismatch(self) -> bool:
        return (
            self.spec_passed is False
            or (
                self.boundary_witness is not None
                and self.boundary_witness.has_confirmed_mismatch
            )
            or any(
                item.has_confirmed_mismatch for item in self.extra_boundary_witnesses
            )
        )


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


def _pr_value(value: str | tuple[str, ...]) -> str:
    """Keep one code span per value and make replay arrays valid JSON."""
    encoded = json.dumps(value, ensure_ascii=True)
    if isinstance(value, str):
        encoded = encoded[1:-1]
    for char in ("`", "<", ">", "&"):
        encoded = encoded.replace(char, f"\\u{ord(char):04x}")
    return f"`{encoded or '(empty)'}`"


_PR_GUIDANCE = {
    "PASS": (
        "The tests that ran showed no new failures.",
        "Review any existing failures and the areas listed under Not checked.",
    ),
    "FAIL": (
        "A new failure repeated on the pull request.",
        "Open the failing test or file below. Compare its result with the base revision, then rerun after the fix.",
    ),
    "WARN": (
        "The comparison needs a closer look.",
        "Review Warnings for changed tests or inconsistent results. Check any differences in the reviewer’s cases.",
    ),
    "INCOMPLETE": (
        "The check stopped before it could give a reliable verdict.",
        "Resolve the issue shown in the reason or Diagnostics, then rerun the check.",
    ),
    "NOT CHECKED": (
        "The project tests did not run for this request.",
        "Check the reason below and confirm whether this change is eligible for review.",
    ),
}


def _pr_replay(replay: tuple[str, ...]) -> list[str]:
    lines = ["", "## How to rerun", ""]
    if all(arg.isprintable() and not any(c in arg for c in "‘’“”") for arg in replay):
        powershell = " ".join("'" + arg.replace("'", "''") + "'" for arg in replay)
        lines.extend(
            [
                "From the original working directory, run one of these commands with the same reviewer files and Docker image.",
                "",
                "Linux, macOS or WSL",
                "",
                "~~~sh",
                shlex.join(replay),
                "~~~",
                "",
                "PowerShell",
                "",
                "~~~powershell",
                "& " + powershell,
                "~~~",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "Some arguments contain special characters. Use the JSON array below with a process runner that accepts separate arguments.",
                "",
            ]
        )
    lines.append(f"Replay argv: {_pr_value(replay)}")
    return lines


def render_pr_markdown(
    *,
    status: str,
    reason: str,
    base: str,
    head: str,
    effective_base: str | None,
    changed: tuple[str, ...],
    run: DifferentialReport | None,
    comparison: CompareResult | None,
    replay: tuple[str, ...],
    notes: tuple[str, ...],
    image_digest: str | None,
    lock_digest: str | None,
) -> str:
    """Render the trusted PR decision, including incomplete and unexecuted checks."""
    if status not in _PR_GUIDANCE:
        raise ValueError("unknown PR verdict")
    result = run.result if run else None
    observations = run.observations if run else ()
    primary = {obs.side: obs for obs in observations if obs.attempt == 0}
    complete = (
        status in {"PASS", "WARN", "FAIL"}
        and result is not None
        and result.status != "INCOMPLETE"
        and not result.incomplete_reasons
        and result.collection_failure is None
        and {"B", "H", "X"} <= primary.keys()
        and all(
            obs.collection_error is None
            and obs.incomplete_reason is None
            and obs.executed is not None
            and obs.executed > 0
            and any(
                outcome in {"passed", "failed", "error", "xpass"}
                for _, outcome in obs.tests
            )
            for obs in observations
        )
        and (
            comparison is None
            or (comparison.status != "INCOMPLETE" and not comparison.incomplete_reason)
        )
    )
    completion = (
        "COMPLETE"
        if complete
        else "NOT CHECKED"
        if status == "NOT CHECKED"
        else "INCOMPLETE"
    )
    changed_expectations = tuple(
        warning.removeprefix("base expectation changed: ")
        for warning in (result.warnings if result else ())
        if warning.startswith("base expectation changed: ")
    )
    summary, next_step = _PR_GUIDANCE[status]
    if changed_expectations and status == "WARN":
        count = len(changed_expectations)
        summary = (
            f"{count} original test{'s' if count != 1 else ''} failed on the new code. "
            "The PR suite did not show the same failure. This may be an intentional change."
        )
        next_step = "Check whether the changed expectation is intentional. Compare the original assertion below with the updated tests."
    if status == "FAIL" and reason.startswith("The head repeatedly violated"):
        next_step = "Compare the expected value with the base and head values in Diagnostics. Replay with the same harness and expectations."
    lines = [
        "# SpecOracle PR check",
        "",
        f"**Status:** {completion}",
        "",
        f"**Verdict:** {status}",
        "",
        summary,
        "",
        f"Reason: {_pr_value(reason)}",
        "",
        f"**Next step:** {next_step}",
        "",
    ]
    if complete and result:
        initial_counts = Counter(
            value for obs in primary.values() for _, value in obs.tests
        )
        lines.extend(
            [
                "## What happened",
                "",
                f"Across the three main runs: **{initial_counts['passed']} passed, {initial_counts['failed']} failed**, "
                f"{initial_counts['error']} errors, {initial_counts['skipped']} skipped. A test can appear in more than one run. "
                "Retries and expected-failure outcomes are listed separately below.",
                "",
                "| Finding | Count | What it means |",
                "|---|---:|---|",
                f"| Regressions | {len(result.regressions)} | Tests that passed before and repeatedly failed in the PR suite. |",
                f"| New test failures | {len(result.new_failures)} | Tests added by the PR that repeatedly failed. |",
                f"| Changed expectations | {len(changed_expectations)} | Original tests that failed on the new code without the same failure in the PR suite. |",
                f"| Pre-existing failures | {len(result.preexisting)} | Tests that failed before and after the change. |",
                f"| Fixed failures | {len(result.fixed)} | Tests that failed before and now pass. |",
                "",
                "COMPLETE means the requested checks finished. It does not guarantee every feature works.",
                "",
            ]
        )
    lines.extend(
        [
            "## What this command covers",
            "",
            "Regression testing compares the original code (base) with the proposed code (head). "
            "A reviewer can also supply custom examples (a harness) to compare behavior.",
            "",
            "- Mutation testing (introducing small bugs to check whether tests catch them): Not performed.",
            "- AI test generation and automatic verification of ticket text: Not performed.",
            "- Live services and desktop behavior: No separate check by SpecOracle.",
            "",
            "<details><summary>Inputs and changed paths</summary>",
            "",
            "## Inputs",
            "",
            f"- Requested base: {_pr_value(base)}",
            f"- Effective base: {_pr_value(effective_base or 'unavailable')}",
            f"- Head: {_pr_value(head)}",
            f"- Image digest: {_pr_value(image_digest or 'unavailable')}",
            f"- Lock digest: {_pr_value(lock_digest or 'unavailable')}",
        ]
    )

    def empty_message(title: str) -> str:
        if title == "Diagnostics":
            return "No additional technical notes."
        if title == "Changed paths":
            return "No changed files listed."
        if not complete:
            return (
                "Not checked."
                if status == "NOT CHECKED"
                else "Unavailable because the check did not finish."
            )
        return {
            "Regressions": "0 confirmed regressions.",
            "New test failures": "0 new test failures.",
            "Pre-existing failures (PREEXISTING)": "0 tests failed in both suites.",
            "Fixed failures (FIXED)": "0 previously failing tests now pass.",
            "Warnings": "0 test warnings.",
            "Not checked": "No additional gaps reported.",
        }.get(title, "No entries.")

    def section(title: str, values: Sequence[str]) -> None:
        lines.extend(["", f"## {title}", ""])
        if values:
            lines.extend(f"- {_pr_value(value)}" for value in sorted(values))
        else:
            lines.append(f"*{empty_message(title)}*")

    if run:
        limits = run.limits
        lines.extend(
            [
                f"- Command argv: {_pr_value(run.command)}",
                f"- Limits: {limits.timeout_seconds}s, {limits.cpus} CPUs, memory {_pr_value(limits.memory)}, "
                f"{limits.pids} PIDs, tmpfs {_pr_value(limits.tmpfs_size)}, {limits.output_bytes} bytes per stream",
            ]
        )
    section("Changed paths", changed)
    lines.extend(["", "</details>", ""])
    changed_tests = sorted(
        path
        for path in changed
        if path.endswith(".py")
        and (
            path.split("/")[-1].startswith("test_")
            or path.endswith("_test.py")
            or "tests" in path.split("/")
            or path.endswith("/conftest.py")
            or path == "conftest.py"
        )
    )
    if changed_tests:
        section("Changed test files", changed_tests[:5])
        if len(changed_tests) > 5:
            lines.append(f"- {len(changed_tests) - 5} more in Changed paths.")
    if primary:
        lines.extend(["", "## Test summary", ""])
        for side, label in (
            ("B", "Original"),
            ("H", "Proposed"),
            ("X", "Original tests on proposed code"),
        ):
            if side not in primary:
                lines.append(f"- {label} ({side}): no result available")
            elif (
                primary[side].collection_error is not None
                or primary[side].incomplete_reason is not None
            ):
                lines.append(f"- {label} ({side}): incomplete (see run totals)")
            else:
                counts = Counter(outcome for _, outcome in primary[side].tests)
                lines.append(
                    f"- {label} ({side}): "
                    + ", ".join(
                        f"{counts[key]} {key}"
                        for key in (
                            "passed",
                            "failed",
                            "error",
                            "skipped",
                            "xfail",
                            "xpass",
                        )
                        if counts[key] or key in ("passed", "failed")
                    )
                )
    lines.extend(["", "<details><summary>Run totals and environment</summary>"])
    lines.extend(
        [
            "",
            "## B/H/X totals",
            "",
            "B shows what worked before the change. H runs the pull request’s tests on its code. "
            "X runs the original tests on the new code to catch bugs that weaker tests might miss.",
            "",
        ]
    )
    unchecked = []
    if not run or not run.observations:
        unchecked.append("No project tests have recorded evidence.")
        lines.append("No observations available.")
    else:
        for obs in run.observations:
            counts = Counter(outcome for _, outcome in obs.tests)
            totals = ", ".join(
                f"{name}={counts[name]}"
                for name in ("passed", "failed", "error", "skipped", "xfail", "xpass")
            )
            lines.append(
                f"- {_pr_value(obs.side)} attempt {obs.attempt}: "
                f"executed={obs.executed if obs.executed is not None else 'unavailable'}, "
                f"{totals}, deselected={len(obs.deselected)}"
            )
            if obs.python_version:
                lines.append(f"  - Python {_pr_value(obs.python_version)}")
            for name, path in sorted(obs.origins):
                lines.append(f"  - {_pr_value(name)} from {_pr_value(path)}")
            for detail in (obs.collection_error, obs.incomplete_reason):
                if detail:
                    lines.append(f"  - {_pr_value(detail)}")
    lines.extend(["", "</details>"])

    def failing_tests(title: str, nodes: Sequence[str], side: str = "H") -> None:
        failures = dict(primary[side].failure_ids) if side in primary else {}
        if not nodes:
            lines.extend(
                ["", f"<details><summary>{title}: {empty_message(title)}</summary>"]
            )
            section(title, ())
            lines.extend(["", "</details>"])
            return
        lines.extend(["", f"## {title}", ""])
        for node in sorted(nodes):
            lines.append(f"- {_pr_value(node)}")
            try:
                detail = json.loads(failures[node])
            except (KeyError, ValueError, RecursionError):
                continue
            if (
                isinstance(detail, list)
                and len(detail) == 4
                and all(isinstance(item, str) for item in detail)
            ):
                phase, error, location, message = detail
                lines.extend(
                    [
                        f"  - {_pr_value(error)} at {_pr_value(location)} during {_pr_value(phase)}",
                        f"  - {_pr_value(message)}",
                    ]
                )

    failing_tests("Regressions", result.regressions if result else ())
    failing_tests("New test failures", result.new_failures if result else ())
    if changed_expectations:
        lines.extend(
            [
                "",
                "## Why this matters",
                "",
                "The old test still expects the earlier behavior. "
                "Check the failing line below against the intended requirement before accepting the new behavior. "
                "An AssertionError means the observed result did not meet the test's expectation.",
            ]
        )
        failing_tests("Base expectation changed (X only)", changed_expectations, "X")
    if result and result.collection_failure:
        section("Confirmed collection failure", (result.collection_failure,))
    if replay:
        lines.extend(["", "<details><summary>Replay commands</summary>", ""])
        lines.extend(_pr_replay(replay))
        lines.extend(["", "</details>"])
    lines.extend(
        [
            "",
            "<details><summary>Existing failures, fixes and harness evidence</summary>",
        ]
    )
    section("Pre-existing failures (PREEXISTING)", result.preexisting if result else ())
    section("Fixed failures (FIXED)", result.fixed if result else ())
    if comparison:
        lines.extend(
            [
                "",
                "## Harness",
                "",
                f"- {_pr_value(comparison.status)}, digest {_pr_value(comparison.harness_digest)}, seed={comparison.seed}",
            ]
        )
        for case_id in sorted(diff.case_id for diff in comparison.differences):
            lines.append(f"- Different case: {_pr_value(case_id)}")
        if comparison.incomplete_reason:
            unchecked.append(comparison.incomplete_reason)
        if comparison.status == "INCOMPLETE":
            unchecked.append("Harness line evidence unavailable.")
        else:
            lines.append(
                f"- Executable changed head lines missed by the harness: {len(comparison.unexecuted_changed_head_lines)} (not pytest coverage)."
            )
            lines.extend(
                f"- Non-executable: {_pr_value(path)}:{number}"
                for path, number in comparison.non_executable_changed_head_lines
            )
            unchecked.extend(
                f"Outside harness tracing: {path} ({why})"
                for path, why in comparison.omitted_changes
            )
        unchecked.extend(
            f"Unexecuted changed line: {path}:{line}"
            for path, line in comparison.unexecuted_changed_head_lines
        )
    else:
        unchecked.append(
            "Custom examples (reviewer harness): no results available."
            if not replay or "--harness" in replay
            else "Custom examples (reviewer harness): not performed because no harness was supplied."
        )
    lines.extend(["", "</details>"])
    warnings = result.warnings if result else ()
    if not warnings or len(warnings) > 5:
        lines.extend(["", f"<details><summary>Warnings ({len(warnings)})</summary>"])
        section("Warnings", warnings)
        lines.extend(["", "</details>"])
    else:
        section("Warnings", warnings)
    lines.extend(
        [
            "",
            "<details><summary>Diagnostics, unchecked items and test outcomes</summary>",
        ]
    )
    section("Diagnostics", (*notes, *(run.diagnostics if run else ())))
    if result:
        unchecked.extend(result.unchecked)
        unchecked.extend(result.incomplete_reasons)
    section("Not checked", unchecked)
    if run and any(obs.tests for obs in run.observations):
        lines.extend(["", "## Test outcomes", ""])
        for obs in run.observations:
            for node, outcome in sorted(obs.tests):
                lines.append(
                    f"- {_pr_value(obs.side)} attempt {obs.attempt}: "
                    f"{_pr_value(node)} = {_pr_value(outcome)}"
                )
    lines.extend(
        [
            "",
            "</details>",
            "",
            "## Limitations",
            "",
            EVIDENCE_CAVEAT,
            "",
            "Only selected tests and any recorded harness cases were evaluated. Untested behavior remains unknown.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_compare_markdown(result: CompareResult) -> str:
    """Render repeatable behavior evidence without claiming equivalence."""
    if type(result) is not CompareResult:
        raise TypeError("result must be a CompareResult")
    lines = [
        "# SpecOracle behavior comparison",
        "",
        f"**Status:** {result.status}",
        f"**Base:** `{_safe_inline(result.base_revision)}`",
        f"**Head:** `{_safe_inline(result.head_revision)}`",
        f"**Image ID:** `{_safe_inline(result.image_digest or 'unavailable')}`",
        f"**Harness SHA-256:** `{_safe_inline(result.harness_digest)}`",
        f"**Seed:** {result.seed}",
        "",
        "## Execution",
        "",
    ]
    for side, runs in (("Base", result.base_runs), ("Head", result.head_runs)):
        lines.append(f"### {side}")
        lines.append("")
        if not runs:
            lines.append("- No runs completed.")
        for index, run in enumerate(runs, 1):
            lines.append(
                f"- Run {index}: `{run.status}`, {run.case_count} cases, "
                f"output `{_safe_inline(run.output_digest or 'unavailable')}`"
            )
            for name, origin in run.import_origins:
                lines.append(
                    f"  - Import `{_safe_inline(name)}` from `{_safe_inline(origin)}`"
                )
        lines.append("")
    if result.incomplete_reason:
        lines.extend(
            [
                "## Incomplete reason",
                "",
                "<pre><code>" + html.escape(result.incomplete_reason) + "</code></pre>",
                "",
            ]
        )
    if result.limits is not None:
        lines.extend(
            [
                "## Effective sandbox limits",
                "",
                f"- Timeout: {result.limits.timeout_seconds} seconds",
                f"- CPUs: {result.limits.cpus}",
                f"- Memory: `{_safe_inline(result.limits.memory)}`",
                f"- PIDs: {result.limits.pids}",
                f"- Temporary filesystem: `{_safe_inline(result.limits.tmpfs_size)}`",
                "",
            ]
        )
    if result.case_observations:
        lines.extend(["## Case observations", ""])
        for case_id, base_observation, head_observation in result.case_observations:
            base_text = (
                _dumps_json(base_observation, sort_keys=True)
                if base_observation is not None
                else "missing"
            )
            head_text = (
                _dumps_json(head_observation, sort_keys=True)
                if head_observation is not None
                else "missing"
            )
            lines.append(
                f"- `{_safe_inline(case_id)}`\n\n  <pre><code>base: {html.escape(base_text)}; head: {html.escape(head_text)}</code></pre>"
            )
        lines.append("")
    if result.run_observations:
        lines.extend(["## Observations retained from completed runs", ""])
        for side, run_index, records in result.run_observations:
            lines.append(f"### {side.title()} run {run_index}")
            lines.append("")
            for case_id, observation in sorted(records.items()):
                encoded = _dumps_json(observation, sort_keys=True)
                lines.append(
                    f"- `{_safe_inline(case_id)}`\n\n  <pre><code>{html.escape(encoded)}</code></pre>"
                )
            lines.append("")
    if result.differences:
        lines.extend(["## Stable case differences", ""])
        for item in result.differences:
            base = (
                _dumps_json(item.base, sort_keys=True)
                if item.base is not None
                else "missing"
            )
            head = (
                _dumps_json(item.head, sort_keys=True)
                if item.head is not None
                else "missing"
            )
            lines.append(
                f"- `{_safe_inline(item.case_id)}`\n\n  <pre><code>base: {html.escape(base)}; head: {html.escape(head)}</code></pre>"
            )
    elif result.status == "NO DIFFERENCE OBSERVED":
        lines.extend(
            ["## Observed result", "", "No difference observed for these inputs only."]
        )
    if result.status != "INCOMPLETE" and result.head_runs:
        lines.extend(
            [
                "",
                "## Changed Python lines",
                "",
                f"- Reached by the harness: {len(result.head_runs[0].executed_lines)}",
                f"- Executable but not reached: {len(result.unexecuted_changed_head_lines)}",
                f"- No executable bytecode: {len(result.non_executable_changed_head_lines)}",
            ]
        )
    if result.omitted_changes:
        lines.extend(["", "## Changes outside line tracing", ""])
        lines.extend(
            f"- `{_safe_inline(path)}` ({reason})"
            for path, reason in result.omitted_changes
        )
    lines.extend(["", "## Changed head lines not exercised", ""])
    if result.unexecuted_changed_head_lines:
        lines.extend(
            f"- `{_safe_inline(path)}:{line}`"
            for path, line in result.unexecuted_changed_head_lines
        )
    else:
        lines.append("- None recorded.")
    lines.extend(["", "## Changed head lines without executable bytecode", ""])
    if result.non_executable_changed_head_lines:
        lines.extend(
            f"- `{_safe_inline(path)}:{line}`"
            for path, line in result.non_executable_changed_head_lines
        )
    else:
        lines.append("- None recorded.")
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            "- The harness and evaluated project code share a process. Hostile project code could forge observations.",
            "- A matching result reports no difference for the recorded inputs only; it does not establish behavioral equivalence.",
            "- Line execution evidence does not account for import-time lines, subprocesses, or already-running threads.",
            "- Reaching a line does not prove every statement on it ran or that a test checked the result.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_compare_error(*, base: str, head: str, reason: str) -> str:
    """Render an incomplete report when request validation fails before runs."""
    return "\n".join(
        [
            "# SpecOracle behavior comparison",
            "",
            "**Status:** INCOMPLETE",
            f"**Base requested:** `{_safe_inline(base)}`",
            f"**Head requested:** `{_safe_inline(head)}`",
            "",
            "## Incomplete reason",
            "",
            "<pre><code>" + html.escape(reason) + "</code></pre>",
            "",
            "## Limitations",
            "",
            "- No comparison evidence was produced.",
            "",
        ]
    )


def _safe_inline(value: str) -> str:
    """Keep single-line markdown values free of control characters and backticks."""
    cleaned = "".join(
        ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in value
    ).strip()
    return cleaned.replace("`", "'")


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

    baseline_ok = (
        mutation is not None
        and mutation.baseline is not None
        and mutation.baseline.exit_code == 0
        and not mutation.baseline.timed_out
        and mutation.baseline.cleanup_error is None
        and mutation.baseline_error is None
    )
    zero_mutants = (
        mutation is not None
        and baseline_ok
        and mutation.unrun == 0
        and mutation.errors == 0
        and mutation.timeouts == 0
        and mutation.incomplete_reason is None
        and not mutation.outcomes
        and mutation.score is None
    )
    inconsistent_score = (
        mutation is not None
        and baseline_ok
        and not mutation.outcomes
        and mutation.score is not None
    )
    malformed_outcomes = mutation is not None and _unrecognized_outcomes(
        mutation.outcomes
    )
    unresolved = (
        mutation is None
        or not baseline_ok
        or mutation.unrun > 0
        or mutation.errors > 0
        or mutation.timeouts > 0
        or mutation.incomplete_reason is not None
        or malformed_outcomes
        or (not zero_mutants and not _valid_scored_evidence(mutation))
    )
    all_witnesses = (
        (boundary_witness,) if boundary_witness is not None else ()
    ) + extra_witnesses
    witness_complete = all(item.complete for item in all_witnesses)
    complete = (
        checks_complete
        and not unresolved
        and spec_passed is not None
        and witness_complete
        and (requirement_evidence is None or requirement_evidence.complete)
    )
    has_mutant_evidence = mutation is not None and bool(mutation.outcomes)
    if result.has_confirmed_mismatch:
        verdict = "FAIL"
    elif not complete or not (zero_mutants or has_mutant_evidence):
        verdict = "INCOMPLETE"
    elif zero_mutants or (mutation is not None and mutation.survived):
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
        score = (
            "not available (zero mutants)"
            if zero_mutants
            else "not available"
            if mutation.score is None or inconsistent_score or malformed_outcomes
            else f"{mutation.score:.1%}"
        )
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
        if inconsistent_score:
            lines.append(
                "A mutation score was reported without mutant outcomes; "
                "actual mutant evidence is missing."
            )
        if malformed_outcomes:
            lines.append(
                "Mutation outcomes include an unrecognized status; "
                "mutation evidence is incomplete."
            )
        if zero_mutants:
            lines.append(
                "Zero mutants were generated for these changed lines; "
                "no mutation score is available, so this is not a pass."
            )
        survivors = [item for item in mutation.outcomes if item.status == "survived"]
        lines.extend(["### Surviving edits", ""])
        if not survivors:
            lines.append("No resolved mutants survived.")
        else:
            for item in survivors:
                location = _mutation_location(implementation, item)
                lines.append(
                    f"- `{location}` `{item.mutation_id}` — {item.description}"
                )
        errors = [
            item for item in mutation.outcomes if item.status in {"error", "timeout"}
        ]
        if errors:
            lines.extend(["", "### Unresolved mutants", ""])
            for item in errors:
                location = _mutation_location(implementation, item)
                detail = f" — {item.detail}" if item.detail else ""
                lines.append(
                    f"- `{location}` `{item.mutation_id}`: {item.status}{detail}"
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
        lines.extend(f"- {item}" for item in limitations)
    else:
        lines.append("No additional limitations were recorded.")
    lines.append("")
    return "\n".join(lines)
