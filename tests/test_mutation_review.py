"""Regression tests for mutator token and source-offset handling."""

from __future__ import annotations

from src.specoracle.verify.mutation import generate_mutants


def test_form_feed_does_not_redirect_edit_into_unchanged_comment() -> None:
    source = "# unchanged >= comment\f\nvalue = age >= 18\n"

    mutants = generate_mutants(source, {2})

    assert mutants
    assert all(
        mutant.source.startswith("# unchanged >= comment\f\n") for mutant in mutants
    )
    assert all(mutant.source.endswith("\n") for mutant in mutants)
    assert all("value = age > 18" in mutant.source for mutant in mutants)


def test_non_ascii_prefix_still_finds_comparison_operator() -> None:
    source = "def eligible(âge):\n    return âge >= 18\n"

    mutants = generate_mutants(source, {2})

    assert len(mutants) == 1
    assert mutants[0].source == "def eligible(âge):\n    return âge > 18\n"


def test_chained_comparison_mutants_have_unique_ids() -> None:
    source = "def ordered(a, b, c):\n    return a < b < c\n"

    mutants = generate_mutants(source, {2})

    assert mutants
    assert len({mutant.mutation_id for mutant in mutants}) == len(mutants)
