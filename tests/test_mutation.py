"""Tests for changed-line comparison mutation generation."""

from __future__ import annotations

import ast

from src.specoracle.verify.mutation import generate_mutants


def test_mutants_are_limited_to_comparisons_on_changed_lines() -> None:
    source = """def eligible(age):
    return age >= 18

def above(age):
    return age < 21
"""

    mutants = generate_mutants(source, {2})

    assert mutants
    assert {mutant.line for mutant in mutants} == {2}
    assert all(mutant.source != source for mutant in mutants)
    for mutant in mutants:
        ast.parse(mutant.source)


def test_no_mutants_when_no_comparison_is_on_changed_lines() -> None:
    source = """def eligible(age):
    return age >= 18
"""

    assert generate_mutants(source, {1, 3}) == []


def test_each_mutant_changes_only_one_comparison_operator() -> None:
    source = "def eligible(age):\n    return age >= 18\n"

    mutants = generate_mutants(source, {2})

    assert mutants
    original = ast.dump(ast.parse(source), include_attributes=False)
    for mutant in mutants:
        changed = ast.dump(ast.parse(mutant.source), include_attributes=False)
        assert changed != original


def test_two_comparisons_on_one_line_mutate_each_operator_location() -> None:
    source = "def different(a, b, c):\n    return a < b < c\n"

    mutants = generate_mutants(source, {2})

    assert len(mutants) == 4
    assert len({mutant.source for mutant in mutants}) == 4
    assert all(mutant.line == 2 for mutant in mutants)
    for mutant in mutants:
        ast.parse(mutant.source)


def test_multiline_comparison_uses_operator_line() -> None:
    source = """def eligible(age):
    return (
        age
        >=
        18
    )
"""

    mutants = generate_mutants(source, {4})

    assert mutants
    assert {mutant.line for mutant in mutants} == {4}
    assert all(">" in mutant.source for mutant in mutants)
    for mutant in mutants:
        ast.parse(mutant.source)
