from __future__ import annotations

import ast
import json

import pytest

from src.specoracle.extract import PublicFunction
from src.specoracle.generate.compiler import (
    compile_plan_tests,
    expected_test_identities,
)
from src.specoracle.generate.plan import IntegerRange, StructuredTestPlan, TrueAtOrAbove
from src.specoracle.requirements import (
    ChangedCallable,
    ClauseParseError,
    RequirementLink,
    RequirementMappingError,
    assess_requirement_coverage,
    build_requirement_coverage,
    parse_requirement_clauses,
    parse_requirement_map,
)

_TICKET = (
    "Intro sentence.\n"
    "1. First clause\n"
    "   continues here.\n"
    "(2) Second clause\n"
    "REQ_3: Third clause\n"
)
_CALLABLES = (
    ChangedCallable("case/a.py", "one"),
    ChangedCallable("case/a.py", "two"),
    ChangedCallable("case/a.py", "three"),
)


def _map(links: list[dict[str, str]]) -> str:
    return json.dumps({"version": 1, "links": links})


def test_parses_numbered_labeled_and_continued_clauses() -> None:
    clauses = parse_requirement_clauses(_TICKET)
    assert [(clause.requirement_id, clause.text) for clause in clauses] == [
        ("R1", "First clause\n   continues here."),
        ("R2", "Second clause"),
        ("REQ_3", "Third clause"),
    ]


def test_prose_ticket_has_no_numbered_clauses() -> None:
    assert parse_requirement_clauses("Shipping is free at 50 or more.\n") == ()


def test_rejects_duplicate_requirement_ids() -> None:
    with pytest.raises(ClauseParseError):
        parse_requirement_clauses("1. First\n2. Second\n2. Again\n")


def test_parses_strict_requirement_map() -> None:
    links = parse_requirement_map(
        _map(
            [
                {
                    "requirement_id": "R1",
                    "path": "case\\a.py",
                    "qualified_name": "one",
                }
            ]
        )
    )
    assert links == (RequirementLink("R1", "case/a.py", "one"),)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "{",
        json.dumps({"version": 2, "links": []}),
        json.dumps({"version": 1, "links": [], "extra": True}),
        json.dumps({"version": 1, "links": {}}),
        json.dumps({"version": True, "links": []}),
        '{"version": 1, "version": 1, "links": []}',
        _map([{"requirement_id": "R1", "path": "a.py"}]),
        _map(
            [
                {
                    "requirement_id": "R1",
                    "path": "a.py",
                    "qualified_name": "one",
                    "extra": "x",
                }
            ]
        ),
        _map([{"requirement_id": "", "path": "a.py", "qualified_name": "one"}]),
        _map([{"requirement_id": "R1", "path": "a\n.py", "qualified_name": "one"}]),
        _map(
            [
                {"requirement_id": "R1", "path": "a.py", "qualified_name": "one"},
                {"requirement_id": "R1", "path": "a.py", "qualified_name": "one"},
            ]
        ),
    ],
)
def test_rejects_malformed_requirement_maps(raw: str) -> None:
    with pytest.raises(RequirementMappingError):
        parse_requirement_map(raw)


def test_coverage_preserves_unmatched_entries_on_both_sides() -> None:
    clauses = parse_requirement_clauses(_TICKET)
    links = (
        RequirementLink("R1", "case/a.py", "one"),
        RequirementLink("R1", "case/a.py", "missing"),
        RequirementLink("R2", "case/a.py", "two"),
        RequirementLink("R9", "case/a.py", "one"),
    )
    coverage = build_requirement_coverage(clauses, _CALLABLES, links)
    by_id = {item.clause.requirement_id: item for item in coverage.clause_coverages}
    assert tuple(item.identifier for item in by_id["R1"].linked) == ("case/a.py::one",)
    assert by_id["R1"].missing == ("case/a.py::missing",)
    assert tuple(item.identifier for item in by_id["R2"].linked) == ("case/a.py::two",)
    assert by_id["REQ_3"].linked == ()
    assert by_id["REQ_3"].missing == ()
    assert tuple(item.identifier for item in coverage.unmatched_callables) == (
        "case/a.py::three",
    )
    assert len(coverage.uncertain_links) == 1
    assert coverage.uncertain_links[0][1] == "unknown requirement id"


def test_assessment_marks_only_executed_complete_coverage_complete() -> None:
    clauses = parse_requirement_clauses("1. First\n")
    links = (RequirementLink("R1", "case/a.py", "one"),)
    coverage = build_requirement_coverage(clauses, _CALLABLES, links)
    complete = assess_requirement_coverage(
        coverage, executed_identifier="case/a.py::one"
    )
    assert complete.complete is True
    assert [item.state for item in complete.clauses] == ["executed"]
    assert complete.limitations == ()

    wrong_target = assess_requirement_coverage(
        coverage, executed_identifier="case/a.py::two"
    )
    assert wrong_target.complete is False
    assert [item.state for item in wrong_target.clauses] == ["linked_not_executed"]
    assert any("was not executed" in item for item in wrong_target.limitations)
    assert any(
        "is not linked to an approved requirement" in item
        for item in wrong_target.limitations
    )


def test_assessment_preserves_failed_linked_requirement_when_other_evidence_is_incomplete() -> (
    None
):
    coverage = build_requirement_coverage(
        parse_requirement_clauses("1. First\n"),
        (ChangedCallable("case/a.py", "one"),),
        (RequirementLink("R1", "case/a.py", "one"),),
    )
    failed = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::one": "failed"}
    )
    incomplete = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::one": "incomplete"}
    )

    assert [item.state for item in failed.clauses] == ["failed"]
    assert failed.complete is False
    assert [item.state for item in incomplete.clauses] == ["incomplete"]
    assert incomplete.complete is False


def test_failed_linked_requirement_takes_precedence_over_missing_link() -> None:
    coverage = build_requirement_coverage(
        parse_requirement_clauses("1. First\n"),
        (ChangedCallable("case/a.py", "one"),),
        (
            RequirementLink("R1", "case/a.py", "one"),
            RequirementLink("R1", "case/a.py", "missing"),
        ),
    )

    evidence = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::one": "failed"}
    )

    assert [item.state for item in evidence.clauses] == ["failed"]
    assert evidence.clauses[0].missing == ("case/a.py::missing",)
    assert evidence.complete is False
    assert any("failed during execution" in item for item in evidence.limitations)
    assert any("has missing links" in item for item in evidence.limitations)


def test_missing_link_stays_partial_when_resolved_callable_did_not_run() -> None:
    coverage = build_requirement_coverage(
        parse_requirement_clauses("1. First\n"),
        (ChangedCallable("case/a.py", "one"),),
        (
            RequirementLink("R1", "case/a.py", "one"),
            RequirementLink("R1", "case/a.py", "missing"),
        ),
    )

    evidence = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::other": "passed"}
    )

    assert [item.state for item in evidence.clauses] == ["partial"]
    assert evidence.clauses[0].missing == ("case/a.py::missing",)
    assert any("has missing links" in item for item in evidence.limitations)


def test_missing_link_stays_partial_when_resolved_callable_is_incomplete() -> None:
    coverage = build_requirement_coverage(
        parse_requirement_clauses("1. First\n"),
        (ChangedCallable("case/a.py", "one"),),
        (
            RequirementLink("R1", "case/a.py", "one"),
            RequirementLink("R1", "case/a.py", "missing"),
        ),
    )

    evidence = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::one": "incomplete"}
    )

    assert [item.state for item in evidence.clauses] == ["partial"]
    assert evidence.clauses[0].missing == ("case/a.py::missing",)
    assert any("has missing links" in item for item in evidence.limitations)


def test_missing_only_link_remains_partial() -> None:
    coverage = build_requirement_coverage(
        parse_requirement_clauses("1. First\n"),
        (ChangedCallable("case/a.py", "one"),),
        (RequirementLink("R1", "case/a.py", "missing"),),
    )

    evidence = assess_requirement_coverage(
        coverage, executed_outcomes={"case/a.py::one": "passed"}
    )

    assert [item.state for item in evidence.clauses] == ["partial"]
    assert evidence.clauses[0].linked == ()
    assert evidence.clauses[0].missing == ("case/a.py::missing",)
    assert any("has missing links" in item for item in evidence.limitations)


def test_assessment_reports_partial_unmatched_and_uncertain() -> None:
    clauses = parse_requirement_clauses("1. First\n2. Second\n3. Third\n")
    links = (
        RequirementLink("R1", "case/a.py", "one"),
        RequirementLink("R1", "case/a.py", "missing"),
        RequirementLink("R9", "case/a.py", "one"),
    )
    coverage = build_requirement_coverage(clauses, _CALLABLES, links)
    evidence = assess_requirement_coverage(
        coverage, executed_identifier="case/a.py::one"
    )
    states = {item.requirement_id: item.state for item in evidence.clauses}
    assert states == {
        "R1": "partial",
        "R2": "unmatched",
        "R3": "unmatched",
    }
    assert evidence.complete is False
    assert any("missing links" in item for item in evidence.limitations)
    assert any("uncertain mapping" in item for item in evidence.limitations)


def test_empty_clause_list_is_never_complete() -> None:
    coverage = build_requirement_coverage((), _CALLABLES, ())
    evidence = assess_requirement_coverage(
        coverage, executed_identifier="case/a.py::one"
    )
    assert evidence.complete is False
    assert "ticket has no approved numbered clauses" in evidence.limitations


def test_compiler_declares_identities_matching_generated_source() -> None:
    plan = StructuredTestPlan(
        target="qualifies",
        criterion="Free shipping at 50 or greater.",
        input_strategy=IntegerRange("total", 0, 1000),
        assertion=TrueAtOrAbove("total", 50),
    )
    interface = PublicFunction(
        path="shipping.py",
        name="qualifies",
        signature="def qualifies(total: int) -> bool:",
        docstring="",
        line_start=1,
        line_end=2,
    )
    compiled = compile_plan_tests(plan, approved_interface=interface)
    tree = ast.parse(compiled.source)
    declared = tuple(
        node.name for node in tree.body if isinstance(node, ast.FunctionDef)
    )
    assert compiled.expected_tests == expected_test_identities(plan)
    assert declared == compiled.expected_tests
    assert compiled.expected_tests == (
        "test_qualifies_true_from_boundary",
        "test_qualifies_false_below_boundary",
    )
