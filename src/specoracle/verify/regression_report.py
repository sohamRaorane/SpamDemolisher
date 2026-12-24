"""Render temporary regression probe evidence as standalone Markdown.

The renderer accepts mapping-like Phase 4 evidence and imports no probe
engine types. Ticket, regression and mutation evidence render as separate
sections. Only a ``confirmed`` probe with established stability and complete
supporting fields becomes a confirmed stable difference; intended, unstable,
flaky, incompatible and failed probes keep explicit classifications and
incomplete evidence never becomes a confirmed regression. Approved-ticket
expected-outcome checks render inside the ticket section and can surface a
violation even when base and head agree.

Evidence mapping contract::

    {
        "complete": bool,            # optional; False marks the run incomplete
        "ticket": str | mapping,     # optional
        "regression": {              # optional
            "base": str,             # optional base revision
            "head": str,             # optional head revision
            "probes": [              # optional sequence of probe mappings
                {
                    "target": str,
                    "classification": str,   # confirmed, unchanged, intended,
                                             # unstable, flaky, incompatible,
                                             # failed
                    "input": <JSON value>,
                    "base_outcome": <outcome>,
                    "head_outcome": <outcome>,
                    "stable": bool,          # True is required for confirmed
                    "repeats": int,
                    "detail": str,
                    "repro": {"command": str, "steps": [str], "note": str},
                },
            ],
        },
        "mutation": mapping,        # optional summary fields and survivors
    }

A ticket mapping may also carry ``expected_checks``: a sequence of
``{"target": str, "input": <JSON>, "expected": <outcome>,
"observed": <outcome>, "detail": str}`` entries where the expected outcome
comes from approved ticket evidence rather than the base revision. An outcome
is ``{"kind": "return", "value": ...}``, ``{"kind": "exception", "type": ...,
"message": ...}`` or ``{"kind": "error", "message": ...}``; any other JSON
value renders as a normalized return value.

Status reflects probe evidence and expected-outcome checks: ``INCOMPLETE``
when evidence is absent, the caller marks the run incomplete, no probes are
present, a probe is incomplete, or a check lacks an observation; ``FAIL``
when a stable confirmed difference or an expected-outcome mismatch exists;
otherwise ``PASS``. Caller-provided ticket status and mutation results render
descriptively. All rendered values escape Markdown structure and control
characters.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence

_MD_SPECIALS = ("\\", "`", "*", "_", "[", "]", "#", "|", "<", ">", "~")
_INCOMPLETE_CLASSIFICATIONS = ("unstable", "flaky", "incompatible", "failed")
_EXCEPTION_TYPE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _strip_control(value: str) -> str:
    """Replace control characters with spaces so values stay single-line."""
    return "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in value)


def _safe_code(value: str) -> str:
    """Sanitize a value for an inline code span."""
    return _strip_control(value).strip().replace("`", "'")


def _safe_text(value: str) -> str:
    """Sanitize a value for plain Markdown text."""
    text = _strip_control(value).strip()
    for char in _MD_SPECIALS:
        text = text.replace(char, "\\" + char)
    return text


def _json_text(value: object, label: str, *, sort_keys: bool = True) -> str:
    """Serialize a value as compact JSON or raise ValueError."""
    try:
        return json.dumps(
            value,
            sort_keys=sort_keys,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be JSON-serializable") from exc


def _inline_code(text: str) -> str:
    """Wrap text in a code span without changing its characters."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    padding = " " if text.startswith(("`", " ")) or text.endswith(("`", " ")) else ""
    return fence + padding + text + padding + fence


def _json_code(value: object, label: str, *, sort_keys: bool = True) -> str:
    """Serialize exact JSON inside a Markdown code span without altering it."""
    return _inline_code(_json_text(value, label, sort_keys=sort_keys))


def _optional_str(label: str, value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise TypeError(f"{label} must be a string or None")
    return value


def _outcome_text(outcome: object) -> str:
    """Render one normalized outcome as escaped Markdown text."""
    if isinstance(outcome, Mapping):
        kind = outcome.get("kind")
        if kind == "return" and "value" in outcome:
            return "returned " + _json_code(outcome["value"], "outcome value")
        if kind == "exception":
            error_type = outcome.get("type", outcome.get("exception_type"))
            if type(error_type) is str and error_type.strip():
                message = outcome.get("message", outcome.get("exception_message"))
                text = "raised `" + _safe_code(error_type) + "`"
                if type(message) is str and message:
                    text += " with message `" + _safe_code(message) + "`"
                return text
            return "normalized " + _json_code(outcome, "outcome value")
        if kind == "error":
            message = outcome.get("message")
            if type(message) is str and message:
                return "failed: " + _safe_text(message)
            return "normalized " + _json_code(outcome, "outcome value")
        return "returned " + _json_code(outcome, "outcome value")
    return "returned " + _json_code(outcome, "outcome value")


def _outcome_identity(outcome: object) -> tuple[str, str] | None:
    """Return a display-independent identity for a normalized outcome."""
    if outcome is None:
        return None
    if isinstance(outcome, Mapping):
        kind = outcome.get("kind")
        if kind == "error":
            return None
        if kind == "return":
            if "value" not in outcome:
                return None
            return "return", _json_text(outcome["value"], "outcome value")
        if kind == "exception":
            error_type = outcome.get("type", outcome.get("exception_type"))
            message = outcome.get("message", outcome.get("exception_message"))
            if (
                set(outcome)
                - {"kind", "type", "exception_type", "message", "exception_message"}
                or ("type" in outcome and "exception_type" in outcome)
                or ("message" in outcome and "exception_message" in outcome)
                or type(error_type) is not str
                or len(error_type) > 128
                or not _EXCEPTION_TYPE_RE.fullmatch(error_type)
                or (message is not None and type(message) is not str)
            ):
                return None
            return "exception", json.dumps([error_type, message], separators=(",", ":"))
    return "return", _json_text(outcome, "outcome value")


def _complete_outcome(outcome: object) -> bool:
    try:
        return _outcome_identity(outcome) is not None
    except (TypeError, ValueError):
        return False


def _short_outcome_text(outcome: object) -> str:
    """Render an outcome without the leading return verb for check lines."""
    text = _outcome_text(outcome)
    if text.startswith("returned "):
        return text[len("returned ") :]
    return text


def _has_reproduction(repro: object) -> bool:
    if not isinstance(repro, Mapping):
        return False
    command = repro.get("command")
    if type(command) is str and command.strip():
        return True
    steps = repro.get("steps")
    if isinstance(steps, Sequence) and not isinstance(steps, (str, bytes)):
        return any(type(step) is str and step.strip() for step in steps)
    return False


def _confirmed_problems(probe: Mapping) -> list[str]:
    """Return reasons a confirmed classification lacks verified evidence."""
    problems: list[str] = []
    target = probe.get("target")
    if type(target) is not str or not target.strip():
        problems.append("missing target")
    if "input" not in probe:
        problems.append("missing probe input")
    base_outcome = probe.get("base_outcome")
    head_outcome = probe.get("head_outcome")
    if (
        "base_outcome" not in probe
        or "head_outcome" not in probe
        or not _complete_outcome(base_outcome)
        or not _complete_outcome(head_outcome)
    ):
        problems.append("missing normalized outcomes")
    if probe.get("stable") is not True:
        problems.append("stability not established")
    repeats = probe.get("repeats")
    if type(repeats) is not int or repeats < 1:
        problems.append("successful replay not established")
    if not _has_reproduction(probe.get("repro")):
        problems.append("missing local reproduction guidance")
    if not problems and _outcome_identity(base_outcome) == _outcome_identity(
        head_outcome
    ):
        problems.append("identical normalized outcomes")
    return problems


def _classify_probe(probe: Mapping) -> tuple[str, str | None]:
    """Return the bucket and explanation for one probe."""
    classification = probe.get("classification")
    label = classification if type(classification) is str else ""
    detail = probe.get("detail")
    detail_text = detail if type(detail) is str and detail else None
    if label in _INCOMPLETE_CLASSIFICATIONS:
        explanation = label
        if detail_text:
            explanation = f"{label}: {detail_text}"
        return "incomplete", explanation
    if label in {"intended", "unchanged"}:
        if (
            probe.get("stable") is not True
            or not _complete_outcome(probe.get("base_outcome"))
            or not _complete_outcome(probe.get("head_outcome"))
        ):
            return "incomplete", f"{label}: observations or stability are incomplete"
        if label == "intended":
            repeats = probe.get("repeats")
            if type(repeats) is not int or repeats < 1:
                return "incomplete", "intended: successful replay not established"
        if _outcome_identity(probe["base_outcome"]) == _outcome_identity(
            probe["head_outcome"]
        ):
            if label == "intended":
                return "incomplete", "intended: normalized outcomes are identical"
            return "unchanged", None
        if label == "unchanged":
            return "incomplete", "unchanged: normalized outcomes differ"
        return "intended", None
    if label == "confirmed":
        problems = _confirmed_problems(probe)
        if problems:
            explanation = (
                "confirmed classification rejected (" + "; ".join(problems) + ")"
            )
            if detail_text:
                explanation += f"; detail: {detail_text}"
            return "incomplete", explanation
        return "confirmed", None
    explanation = "unclassified"
    if detail_text:
        explanation = f"unclassified: {detail_text}"
    return "incomplete", explanation


def _classify_expected_check(check: Mapping) -> str:
    """Classify one approved expected-outcome check."""
    expected = check.get("expected")
    observed = check.get("observed")
    if expected is None or observed is None:
        return "incomplete"
    if not _complete_outcome(expected) or not _complete_outcome(observed):
        return "incomplete"
    if _expected_matches(expected, observed):
        return "match"
    return "mismatch"


def _expected_matches(expected: object, observed: object) -> bool:
    """Match approved outcomes, including the engine's exception-message wildcard."""
    if isinstance(expected, Mapping) and isinstance(observed, Mapping):
        if expected.get("kind") == "exception" and observed.get("kind") == "exception":
            expected_type = expected.get("type", expected.get("exception_type"))
            observed_type = observed.get("type", observed.get("exception_type"))
            expected_message = expected.get(
                "message", expected.get("exception_message")
            )
            observed_message = observed.get(
                "message", observed.get("exception_message")
            )
            return expected_type == observed_type and (
                expected_message is None or expected_message == observed_message
            )
    return _outcome_identity(expected) == _outcome_identity(observed)


def _target_text(probe: Mapping) -> str:
    target = probe.get("target")
    if type(target) is str and target.strip():
        return f"`{_safe_code(target)}`"
    return "(unknown target)"


def _validate_probe(probe: Mapping) -> None:
    _optional_str("probe.target", probe.get("target"))
    _optional_str("probe.classification", probe.get("classification"))
    _optional_str("probe.detail", probe.get("detail"))
    stable = probe.get("stable")
    if stable is not None and type(stable) is not bool:
        raise TypeError("probe.stable must be a bool or None")
    repeats = probe.get("repeats")
    if repeats is not None and (type(repeats) is not int or repeats < 0):
        raise ValueError("probe.repeats must be a nonnegative integer")
    repro = probe.get("repro")
    if repro is None:
        return
    if not isinstance(repro, Mapping):
        raise TypeError("probe.repro must be a mapping or None")
    _optional_str("repro.command", repro.get("command"))
    _optional_str("repro.note", repro.get("note"))
    steps = repro.get("steps")
    if steps is None:
        return
    if isinstance(steps, (str, bytes)) or not isinstance(steps, Sequence):
        raise TypeError("repro.steps must be a sequence of strings")
    if any(type(step) is not str for step in steps):
        raise TypeError("repro.steps must contain strings")


def _validate_ticket(ticket: Mapping) -> None:
    _optional_str("ticket.status", ticket.get("status"))
    _optional_str("ticket.summary", ticket.get("summary"))
    clauses = ticket.get("clauses")
    if clauses is None:
        clauses = ()
    if isinstance(clauses, (str, bytes)) or not isinstance(clauses, Sequence):
        raise TypeError("ticket.clauses must be a sequence of mappings")
    for clause in clauses:
        if not isinstance(clause, Mapping):
            raise TypeError("ticket.clauses must contain mappings")
        _optional_str("clause.id", clause.get("id"))
        _optional_str("clause.state", clause.get("state"))
        _optional_str("clause.text", clause.get("text"))
    checks = ticket.get("expected_checks")
    if checks is None:
        return
    if isinstance(checks, (str, bytes)) or not isinstance(checks, Sequence):
        raise TypeError("ticket.expected_checks must be a sequence of mappings")
    for check in checks:
        if not isinstance(check, Mapping):
            raise TypeError("ticket.expected_checks must contain mappings")
        _optional_str("expected_check.target", check.get("target"))
        _optional_str("expected_check.detail", check.get("detail"))


def _validate_mutation(mutation: Mapping) -> None:
    for label in ("status", "baseline", "summary"):
        _optional_str(f"mutation.{label}", mutation.get(label))
    score = mutation.get("score")
    if score is not None and (
        type(score) not in {int, float} or not math.isfinite(score)
    ):
        raise ValueError("mutation.score must be a finite number")
    for label in ("killed", "survived", "errors", "timeouts", "unrun"):
        value = mutation.get(label)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"mutation.{label} must be a nonnegative integer")
    survivors = mutation.get("survivors")
    if survivors is None:
        return
    if isinstance(survivors, (str, bytes)) or not isinstance(survivors, Sequence):
        raise TypeError("mutation.survivors must be a sequence of mappings")
    for survivor in survivors:
        if not isinstance(survivor, Mapping):
            raise TypeError("mutation.survivors must contain mappings")
        _optional_str("survivor.target", survivor.get("target"))
        _optional_str("survivor.id", survivor.get("id"))
        _optional_str("survivor.mutation_id", survivor.get("mutation_id"))
        _optional_str("survivor.description", survivor.get("description"))


def _append_confirmed(lines: list[str], probe: Mapping) -> None:
    lines.append(f"- {_target_text(probe)}")
    lines.append(
        f"  - Input: {_json_code(probe['input'], 'probe input', sort_keys=False)}"
    )
    lines.append(f"  - Base outcome: {_outcome_text(probe['base_outcome'])}")
    lines.append(f"  - Head outcome: {_outcome_text(probe['head_outcome'])}")
    repeats = probe.get("repeats")
    if type(repeats) is int:
        lines.append(f"  - Repeats: {repeats}")
    detail = probe.get("detail")
    if type(detail) is str and detail:
        lines.append(f"  - Detail: {_safe_text(detail)}")
    repro = probe.get("repro")
    if not isinstance(repro, Mapping):
        return
    command = repro.get("command")
    if type(command) is str and command.strip():
        lines.append(
            f"  - Reproduce locally: {_inline_code(_strip_control(command).strip())}"
        )
    else:
        lines.append("  - Reproduce locally:")
    steps = repro.get("steps")
    if isinstance(steps, Sequence) and not isinstance(steps, (str, bytes)):
        step_number = 0
        for step in steps:
            if type(step) is str and step.strip():
                step_number += 1
                lines.append(f"    - Step {step_number}: {_safe_text(step)}")
    note = repro.get("note")
    if type(note) is str and note.strip():
        lines.append(f"  - Reproduction note: {_safe_text(note)}")


def _append_ticket_clauses(lines: list[str], ticket: Mapping) -> int:
    rendered = 0
    status = ticket.get("status")
    if type(status) is str and status:
        lines.append(f"- Status: {_safe_text(status)}")
        rendered += 1
    summary = ticket.get("summary")
    if type(summary) is str and summary:
        lines.append(f"- Summary: {_safe_text(summary)}")
        rendered += 1
    clauses = ticket.get("clauses")
    if isinstance(clauses, Sequence) and not isinstance(clauses, (str, bytes)):
        for clause in clauses:
            if not isinstance(clause, Mapping):
                continue
            bits: list[str] = []
            clause_id = clause.get("id")
            if type(clause_id) is str and clause_id:
                bits.append(f"`{_safe_code(clause_id)}`")
            state = clause.get("state")
            if type(state) is str and state:
                bits.append(f"({_safe_text(state)})")
            line = ("- " + " ".join(bits)) if bits else "- Clause"
            text = clause.get("text")
            if type(text) is str and text:
                line += (": " if bits else " ") + _safe_text(text)
            lines.append(line)
            rendered += 1
    return rendered


def _append_expected_check(lines: list[str], check: Mapping, status: str) -> None:
    target = check.get("target")
    if type(target) is str and target.strip():
        head = f"`{_safe_code(target)}`"
    else:
        head = "(unknown target)"
    if "input" in check:
        head += f" input {_json_code(check['input'], 'expected check input', sort_keys=False)}"
    expected = check.get("expected")
    observed = check.get("observed")
    if status == "incomplete":
        if expected is None:
            clause = "expected outcome unavailable"
            if observed is not None:
                clause += f", observed {_short_outcome_text(observed)}"
            clause += " — check incomplete"
        else:
            clause = (
                f"expected {_short_outcome_text(expected)}, "
                "observed unavailable — check incomplete"
            )
    elif status == "mismatch":
        clause = (
            f"expected {_short_outcome_text(expected)}, "
            f"observed {_short_outcome_text(observed)} — "
            "mismatch with approved ticket"
        )
    else:
        clause = (
            f"expected {_short_outcome_text(expected)}, "
            f"observed {_short_outcome_text(observed)} — "
            "matches the approved ticket"
        )
    line = f"- {head}: {clause}"
    detail = check.get("detail")
    if type(detail) is str and detail:
        line += f" ({_safe_text(detail)})"
    lines.append(line)


def _append_mutation(lines: list[str], mutation: Mapping) -> int:
    rendered = 0
    for key, label in (("status", "Status"), ("baseline", "Baseline")):
        value = mutation.get(key)
        if type(value) is str and value:
            lines.append(f"- {label}: {_safe_text(value)}")
            rendered += 1
    score = mutation.get("score")
    if score is not None:
        lines.append(f"- Score: {score}")
        rendered += 1
    for key in ("killed", "survived", "errors", "timeouts", "unrun"):
        value = mutation.get(key)
        if value is not None:
            lines.append(f"- {key.capitalize()}: {value}")
            rendered += 1
    summary = mutation.get("summary")
    if type(summary) is str and summary:
        lines.append(f"- Summary: {_safe_text(summary)}")
        rendered += 1
    survivors = mutation.get("survivors")
    if not isinstance(survivors, Sequence) or isinstance(survivors, (str, bytes)):
        return rendered
    for survivor in survivors:
        if not isinstance(survivor, Mapping):
            continue
        bits: list[str] = []
        target = survivor.get("target")
        if type(target) is str and target:
            bits.append(f"`{_safe_code(target)}`")
        survivor_id = survivor.get("mutation_id") or survivor.get("id")
        if type(survivor_id) is str and survivor_id:
            bits.append(f"`{_safe_code(survivor_id)}`")
        line = ("- " + " ".join(bits)) if bits else "- Mutant"
        description = survivor.get("description")
        if type(description) is str and description:
            line += (": " if not bits else " — ") + _safe_text(description)
        lines.append(line)
        rendered += 1
    return rendered


def render_regression_markdown(evidence: Mapping[str, object]) -> str:
    """Render mapping-like Phase 4 evidence as separate Markdown sections.

    Incomplete classifications are never presented as confirmed regressions.
    Raises TypeError or ValueError when the evidence structure is invalid.
    """
    if not isinstance(evidence, Mapping):
        raise TypeError("evidence must be a mapping")
    ticket = evidence.get("ticket")
    if ticket is not None and not isinstance(ticket, (str, Mapping)):
        raise TypeError("ticket must be a string, a mapping or None")
    if isinstance(ticket, Mapping):
        _validate_ticket(ticket)
    regression = evidence.get("regression")
    if regression is not None and not isinstance(regression, Mapping):
        raise TypeError("regression must be a mapping or None")
    mutation = evidence.get("mutation")
    if mutation is not None and not isinstance(mutation, Mapping):
        raise TypeError("mutation must be a mapping or None")
    if isinstance(mutation, Mapping):
        _validate_mutation(mutation)
    complete = evidence.get("complete")
    if complete is not None and type(complete) is not bool:
        raise TypeError("complete must be a bool or None")

    base: str | None = None
    head: str | None = None
    probes: list[Mapping] = []
    if isinstance(regression, Mapping):
        base = _optional_str("regression.base", regression.get("base"))
        head = _optional_str("regression.head", regression.get("head"))
        raw_probes = regression.get("probes")
        if raw_probes is None:
            raw_probes = ()
        if isinstance(raw_probes, (str, bytes)) or not isinstance(raw_probes, Sequence):
            raise TypeError("regression.probes must be a sequence of mappings")
        for item in raw_probes:
            if not isinstance(item, Mapping):
                raise TypeError("regression.probes must contain mappings")
            _validate_probe(item)
            probes.append(item)

    expected_checks: list[tuple[Mapping, str]] = []
    if isinstance(ticket, Mapping):
        raw_checks = ticket.get("expected_checks")
        if raw_checks is not None:
            for check in raw_checks:
                if isinstance(check, Mapping):
                    expected_checks.append((check, _classify_expected_check(check)))

    buckets: dict[str, list[tuple[Mapping, str | None]]] = {
        "confirmed": [],
        "incomplete": [],
        "intended": [],
        "unchanged": [],
    }
    for probe in probes:
        bucket, explanation = _classify_probe(probe)
        buckets[bucket].append((probe, explanation))

    mismatches = sum(1 for _, state in expected_checks if state == "mismatch")
    unavailable = sum(1 for _, state in expected_checks if state == "incomplete")
    has_evidence = ticket is not None or regression is not None or mutation is not None
    if (
        not has_evidence
        or complete is False
        or not probes
        or buckets["incomplete"]
        or unavailable
    ):
        verdict = "INCOMPLETE"
    elif buckets["confirmed"] or mismatches:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    lines = [
        "# Temporary regression probe report",
        "",
        f"**Status:** {verdict}",
    ]
    if base is not None:
        lines.append(f"**Base revision:** `{_safe_code(base)}`")
    if head is not None:
        lines.append(f"**Head revision:** `{_safe_code(head)}`")
    if complete is False:
        lines.append("")
        lines.append(
            "The caller marked this evidence run incomplete; "
            "incomplete evidence cannot confirm a regression."
        )
    lines.append("")

    lines.extend(["## Ticket evidence", ""])
    if ticket is None:
        lines.append("Ticket evidence was not provided.")
    elif isinstance(ticket, str):
        lines.append(f"- Ticket: {_safe_text(ticket)}")
    else:
        rendered = _append_ticket_clauses(lines, ticket)
        if expected_checks:
            lines.extend(
                [
                    f"- Expected-outcome checks: {len(expected_checks)}",
                    f"- Expected-outcome mismatches: {mismatches}",
                    f"- Incomplete checks: {unavailable}",
                ]
            )
            rendered += 3
            lines.extend(["", "### Approved expected outcomes", ""])
            for check, state in expected_checks:
                _append_expected_check(lines, check, state)
        if not rendered:
            lines.append("No ticket evidence details were provided.")
    lines.append("")

    lines.extend(["## Regression evidence", ""])
    if regression is None:
        lines.append("Regression evidence was not provided.")
    else:
        lines.extend(
            [
                f"- Probes: {len(probes)}",
                f"- Confirmed stable differences: {len(buckets['confirmed'])}",
                f"- Incomplete probes: {len(buckets['incomplete'])}",
                f"- Intended changes: {len(buckets['intended'])}",
                f"- Unchanged probes: {len(buckets['unchanged'])}",
            ]
        )
        if not probes:
            lines.append("")
            lines.append("No regression probes were provided.")
        else:
            lines.append("")
            lines.append("Outcomes are normalized before comparison.")
            lines.extend(["", "### Confirmed stable differences", ""])
            if buckets["confirmed"]:
                for probe, _ in buckets["confirmed"]:
                    _append_confirmed(lines, probe)
            else:
                lines.append("No confirmed stable differences.")
            lines.extend(["", "### Incomplete probes", ""])
            if buckets["incomplete"]:
                for probe, explanation in buckets["incomplete"]:
                    lines.append(
                        f"- {_target_text(probe)} — {_safe_text(explanation or '')}"
                    )
            else:
                lines.append("No incomplete probes.")
            lines.extend(["", "### Intended changes", ""])
            if buckets["intended"]:
                for probe, _ in buckets["intended"]:
                    detail = probe.get("detail")
                    if type(detail) is str and detail:
                        lines.append(f"- {_target_text(probe)} — {_safe_text(detail)}")
                    else:
                        lines.append(f"- {_target_text(probe)}")
            else:
                lines.append("No intended changes recorded.")
            lines.extend(["", "### Unchanged probes", ""])
            if buckets["unchanged"]:
                for probe, _ in buckets["unchanged"]:
                    lines.append(f"- {_target_text(probe)}")
            else:
                lines.append("No unchanged probes recorded.")
    lines.append("")

    lines.extend(["## Mutation evidence", ""])
    if mutation is None:
        lines.append("Mutation evidence was not provided.")
    else:
        rendered = _append_mutation(lines, mutation)
        if not rendered:
            lines.append("No mutation evidence details were provided.")
    lines.append("")
    return "\n".join(lines)
