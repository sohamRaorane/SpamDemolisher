"""Parse approved numbered requirement clauses from a reviewer ticket."""

from __future__ import annotations

import re
from dataclasses import dataclass

_MAX_CLAUSES = 200
_MAX_CLAUSE_CHARS = 2_000

_NUMBERED_RE = re.compile(r"^\((\d+)\)\s+(.+)$")
_PLAIN_NUMBERED_RE = re.compile(r"^(\d+)[.)]\s+(.+)$")
_LABELED_RE = re.compile(r"^([A-Z][A-Z0-9_-]*\d[A-Z0-9_-]*):\s+(.+)$")


class ClauseParseError(ValueError):
    """The approved ticket does not contain usable numbered clauses."""


@dataclass(frozen=True)
class RequirementClause:
    """One approved clause with a stable identifier and exact ticket text."""

    requirement_id: str
    text: str


def parse_requirement_clauses(ticket: str) -> tuple[RequirementClause, ...]:
    """Extract top-level numbered clauses, preserving their exact text.

    Indented lines continue the preceding clause. A blank line ends it.
    """
    if type(ticket) is not str or not ticket.strip():
        raise ClauseParseError("ticket must be a non-empty string")

    clauses: list[tuple[str, list[str]]] = []
    seen_ids: set[str] = set()
    current_index: int | None = None

    for line in ticket.splitlines():
        if not line.strip():
            current_index = None
            continue
        candidate = line.rstrip()
        labeled = _LABELED_RE.fullmatch(candidate)
        numbered = _NUMBERED_RE.fullmatch(candidate)
        plain_numbered = _PLAIN_NUMBERED_RE.fullmatch(candidate)
        if labeled is not None:
            requirement_id = labeled.group(1).strip()
            body = labeled.group(2)
        elif numbered is not None:
            requirement_id = f"R{numbered.group(1)}"
            body = numbered.group(2)
        elif plain_numbered is not None:
            requirement_id = f"R{plain_numbered.group(1)}"
            body = plain_numbered.group(2)
        else:
            if current_index is not None and line[:1] in (" ", "\t"):
                clauses[current_index][1].append(candidate)
            else:
                current_index = None
            continue

        if requirement_id in seen_ids:
            raise ClauseParseError(f"duplicate requirement id: {requirement_id}")
        seen_ids.add(requirement_id)
        if len(clauses) >= _MAX_CLAUSES:
            raise ClauseParseError("ticket contains too many numbered clauses")
        clauses.append((requirement_id, [body]))
        current_index = len(clauses) - 1

    parsed: list[RequirementClause] = []
    for requirement_id, parts in clauses:
        body = "\n".join(parts)
        if len(body) > _MAX_CLAUSE_CHARS:
            raise ClauseParseError(
                f"requirement {requirement_id} exceeds the clause length limit"
            )
        parsed.append(RequirementClause(requirement_id, body))
    return tuple(parsed)
