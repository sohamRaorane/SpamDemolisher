"""Map approved clauses to changed public callables and assess coverage."""

from __future__ import annotations

import json
import keyword
import re
from collections.abc import Mapping
from dataclasses import dataclass

from ..extract import PublicFunction
from .clauses import RequirementClause

_MAX_MAP_CHARS = 65_536
_MAX_LINKS = 500
_MAX_FIELD_CHARS = 512
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_STATE_ORDER = (
    "executed",
    "partial",
    "unmatched",
    "failed",
    "incomplete",
    "linked_not_executed",
)


class RequirementMappingError(ValueError):
    """The reviewer mapping is malformed or oversized."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise RequirementMappingError("duplicate mapping field")
        result[key] = value
    return result


def _bounded_string(value: object, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise RequirementMappingError(f"{label} must be a non-empty string")
    if len(value) > _MAX_FIELD_CHARS:
        raise RequirementMappingError(f"{label} exceeds the length limit")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise RequirementMappingError(f"{label} contains control characters")
    return value


def _validated_path(value: object) -> str:
    path = _bounded_string(value, "path").replace("\\", "/")
    if path.startswith("/") or ":" in path:
        raise RequirementMappingError("path must be a relative Python file path")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise RequirementMappingError("path contains an invalid segment")
    if not parts[-1].endswith(".py") or len(parts[-1]) <= 3:
        raise RequirementMappingError("path must name a Python module file")
    return path


def _validated_qualified_name(value: object) -> str:
    name = _bounded_string(value, "qualified_name")
    parts = name.split(".")
    if any(
        not _IDENTIFIER_RE.fullmatch(part)
        or keyword.iskeyword(part)
        or part == "__debug__"
        for part in parts
    ):
        raise RequirementMappingError(
            "qualified_name must be a dotted Python identifier"
        )
    return name


@dataclass(frozen=True)
class ChangedCallable:
    """One changed public callable identified by internal path and qualified name."""

    path: str
    qualified_name: str

    @property
    def identifier(self) -> str:
        return f"{self.path}::{self.qualified_name}"

    @classmethod
    def from_public_function(cls, function: PublicFunction) -> ChangedCallable:
        return cls(function.path, function.name)


@dataclass(frozen=True)
class RequirementLink:
    """A reviewer-approved link between a clause and one changed callable."""

    requirement_id: str
    path: str
    qualified_name: str

    @property
    def callable_identifier(self) -> str:
        return f"{self.path}::{self.qualified_name}"


def parse_requirement_map(raw_json: str) -> tuple[RequirementLink, ...]:
    """Parse a strict version 1 reviewer mapping document."""
    if type(raw_json) is not str or not raw_json.strip():
        raise RequirementMappingError("requirement map must be non-empty JSON")
    if len(raw_json) > _MAX_MAP_CHARS:
        raise RequirementMappingError("requirement map exceeds the size limit")
    try:
        document = json.loads(raw_json, object_pairs_hook=_unique_object)
    except RequirementMappingError:
        raise
    except (ValueError, RecursionError) as exc:
        raise RequirementMappingError("requirement map is not valid JSON") from exc
    if type(document) is not dict or set(document) != {"version", "links"}:
        raise RequirementMappingError(
            "requirement map must contain exactly version and links"
        )
    if type(document.get("version")) is not int or document.get("version") != 1:
        raise RequirementMappingError("requirement map version must be 1")
    raw_links = document.get("links")
    if type(raw_links) is not list:
        raise RequirementMappingError("requirement map links must be a list")
    if len(raw_links) > _MAX_LINKS:
        raise RequirementMappingError("requirement map contains too many links")
    links: list[RequirementLink] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in raw_links:
        if type(entry) is not dict or set(entry) != {
            "requirement_id",
            "path",
            "qualified_name",
        }:
            raise RequirementMappingError(
                "each link must contain exactly requirement_id, path and qualified_name"
            )
        link = RequirementLink(
            requirement_id=_bounded_string(entry["requirement_id"], "requirement_id"),
            path=_validated_path(entry["path"]),
            qualified_name=_validated_qualified_name(entry["qualified_name"]),
        )
        identity = (link.requirement_id, link.path, link.qualified_name)
        if identity in seen:
            raise RequirementMappingError("duplicate requirement link")
        seen.add(identity)
        links.append(link)
    return tuple(links)


@dataclass(frozen=True)
class ClauseCoverage:
    """Resolved and unresolved links for one approved clause."""

    clause: RequirementClause
    linked: tuple[ChangedCallable, ...]
    missing: tuple[str, ...]


@dataclass(frozen=True)
class RequirementCoverage:
    """Deterministic coverage of clauses against changed public callables."""

    clauses: tuple[RequirementClause, ...]
    callables: tuple[ChangedCallable, ...]
    links: tuple[RequirementLink, ...]
    clause_coverages: tuple[ClauseCoverage, ...]
    unmatched_callables: tuple[ChangedCallable, ...]
    uncertain_links: tuple[tuple[RequirementLink, str], ...]


def build_requirement_coverage(
    clauses: tuple[RequirementClause, ...],
    callables: tuple[ChangedCallable, ...],
    links: tuple[RequirementLink, ...],
) -> RequirementCoverage:
    """Link clauses to changed callables, preserving unmatched entries on both sides."""
    clause_ids = {clause.requirement_id for clause in clauses}
    callable_index = {item.identifier: item for item in callables}
    linked: dict[str, list[ChangedCallable]] = {
        clause.requirement_id: [] for clause in clauses
    }
    missing: dict[str, list[str]] = {clause.requirement_id: [] for clause in clauses}
    uncertain: list[tuple[RequirementLink, str]] = []
    referenced: set[str] = set()

    for link in links:
        if link.requirement_id not in clause_ids:
            uncertain.append((link, "unknown requirement id"))
            continue
        target = callable_index.get(link.callable_identifier)
        if target is None:
            missing[link.requirement_id].append(link.callable_identifier)
            continue
        if target not in linked[link.requirement_id]:
            linked[link.requirement_id].append(target)
        referenced.add(target.identifier)

    clause_coverages = tuple(
        ClauseCoverage(
            clause=clause,
            linked=tuple(linked[clause.requirement_id]),
            missing=tuple(missing[clause.requirement_id]),
        )
        for clause in clauses
    )
    unmatched_callables = tuple(
        item for item in callables if item.identifier not in referenced
    )
    return RequirementCoverage(
        clauses=clauses,
        callables=callables,
        links=links,
        clause_coverages=clause_coverages,
        unmatched_callables=unmatched_callables,
        uncertain_links=tuple(uncertain),
    )


@dataclass(frozen=True)
class ClauseEvidence:
    """Per-clause state for one executed target."""

    requirement_id: str
    text: str
    state: str
    linked: tuple[str, ...]
    missing: tuple[str, ...]


@dataclass(frozen=True)
class RequirementEvidence:
    """Per-clause evidence and gaps for one local check."""

    executed_target: str
    clauses: tuple[ClauseEvidence, ...]
    unmatched_callables: tuple[str, ...]
    uncertain_links: tuple[tuple[str, str], ...]
    complete: bool
    limitations: tuple[str, ...]
    executed_targets: tuple[str, ...] = ()
    state_counts: tuple[tuple[str, int], ...] = ()

    def __post_init__(self) -> None:
        if not self.executed_targets:
            object.__setattr__(self, "executed_targets", (self.executed_target,))
        if not self.state_counts:
            counts = {state: 0 for state in _STATE_ORDER}
            for clause in self.clauses:
                counts[clause.state] = counts.get(clause.state, 0) + 1
            object.__setattr__(
                self,
                "state_counts",
                tuple((state, counts[state]) for state in _STATE_ORDER),
            )


def assess_requirement_coverage(
    coverage: RequirementCoverage,
    *,
    executed_identifier: str | None = None,
    executed_outcomes: Mapping[str, str] | None = None,
    evidenced_requirement_ids: frozenset[str] | None = None,
    evidenced_target_ids_by_requirement: Mapping[str, frozenset[str]] | None = None,
) -> RequirementEvidence:
    """Report per-clause evidence for single- or multi-target execution."""
    if executed_outcomes is None:
        if executed_identifier is None or type(executed_identifier) is not str:
            raise TypeError("an executed identifier or outcomes mapping is required")
        executions: dict[str, str] = {executed_identifier: "passed"}
    else:
        if executed_identifier is not None:
            raise TypeError(
                "provide either executed_identifier or executed_outcomes, not both"
            )
        executions = dict(executed_outcomes)
        if any(
            type(identifier) is not str
            or not identifier
            or outcome not in {"passed", "failed", "incomplete"}
            for identifier, outcome in executions.items()
        ):
            raise ValueError(
                "executed outcomes must map callable identifiers to "
                "passed, failed, or incomplete"
            )
    clauses: list[ClauseEvidence] = []
    limitations: list[str] = []
    if not coverage.clauses:
        limitations.append("ticket has no approved numbered clauses")
    any_executed_linked = False
    passed_clauses = 0
    for item in coverage.clause_coverages:
        linked_ids = tuple(entry.identifier for entry in item.linked)
        if (
            evidenced_requirement_ids is not None
            and item.clause.requirement_id not in evidenced_requirement_ids
        ):
            state = "linked_not_executed" if linked_ids else "unmatched"
        elif item.missing:
            state = "partial"
        elif not linked_ids:
            state = "unmatched"
        else:
            evidenced_targets = (
                evidenced_target_ids_by_requirement.get(
                    item.clause.requirement_id, frozenset()
                )
                if evidenced_target_ids_by_requirement is not None
                else None
            )
            executed_for_clause = [
                identifier
                for identifier in linked_ids
                if identifier in executions
                and (evidenced_targets is None or identifier in evidenced_targets)
            ]
            if not executed_for_clause:
                state = "linked_not_executed"
            elif any(
                executions[identifier] == "incomplete"
                for identifier in executed_for_clause
            ):
                state = "incomplete"
            elif len(executed_for_clause) < len(linked_ids):
                state = "partial"
            elif any(
                executions[identifier] == "failed" for identifier in executed_for_clause
            ):
                state = "failed"
            else:
                state = "executed"
                passed_clauses += 1
            if executed_for_clause:
                any_executed_linked = True
        clauses.append(
            ClauseEvidence(
                requirement_id=item.clause.requirement_id,
                text=item.clause.text,
                state=state,
                linked=linked_ids,
                missing=item.missing,
            )
        )
        if state == "partial" and item.missing:
            limitations.append(
                f"requirement {item.clause.requirement_id} has missing links: "
                f"{', '.join(item.missing)}"
            )
        elif state == "partial":
            limitations.append(
                f"requirement {item.clause.requirement_id} has linked callables "
                "that were not executed by this run"
            )
        elif state == "unmatched":
            limitations.append(
                f"requirement {item.clause.requirement_id} has no linked changed callable"
            )
        elif state == "linked_not_executed":
            limitations.append(
                f"requirement {item.clause.requirement_id} was not executed by this run"
            )
        elif state == "failed":
            limitations.append(
                f"requirement {item.clause.requirement_id} failed during execution"
            )
        elif state == "incomplete":
            limitations.append(
                f"requirement {item.clause.requirement_id} has incomplete execution evidence"
            )
    if coverage.clauses and not any_executed_linked:
        executed_text = ", ".join(sorted(executions)) or "none"
        limitations.append(
            f"executed target {executed_text} is not linked to an approved requirement"
        )
    for link, reason in coverage.uncertain_links:
        limitations.append(
            f"uncertain mapping for requirement {link.requirement_id}: {reason}"
        )
    complete = (
        bool(coverage.clauses)
        and passed_clauses == len(coverage.clauses)
        and not coverage.uncertain_links
    )
    targets = tuple(sorted(executions)) or (
        (executed_identifier,) if executed_identifier is not None else ()
    )
    return RequirementEvidence(
        executed_target=targets[0] if targets else "",
        executed_targets=targets,
        clauses=tuple(clauses),
        unmatched_callables=tuple(
            item.identifier for item in coverage.unmatched_callables
        ),
        uncertain_links=tuple(
            (link.callable_identifier, reason)
            for link, reason in coverage.uncertain_links
        ),
        complete=complete,
        limitations=tuple(limitations),
    )
