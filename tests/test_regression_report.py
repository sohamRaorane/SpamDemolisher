from __future__ import annotations

import pytest

from src.specoracle.verify.regression_report import render_regression_markdown


def _confirmed_probe(**overrides: object) -> dict[str, object]:
    probe: dict[str, object] = {
        "target": "shipping.is_eligible",
        "classification": "confirmed",
        "input": {"quantity": 50},
        "base_outcome": {"kind": "return", "value": False},
        "head_outcome": {"kind": "return", "value": True},
        "stable": True,
        "repeats": 3,
        "detail": "threshold changed at 50",
        "repro": {"command": "python repro.py --quantity 50"},
    }
    probe.update(overrides)
    return probe


def _unchanged_probe(**overrides: object) -> dict[str, object]:
    probe: dict[str, object] = {
        "target": "shipping.is_eligible",
        "classification": "unchanged",
        "input": {"quantity": 51},
        "base_outcome": {"kind": "return", "value": True},
        "head_outcome": {"kind": "return", "value": True},
        "stable": True,
    }
    probe.update(overrides)
    return probe


def _section(report: str, start: str, end: str) -> str:
    start_at = report.index(start)
    return report[start_at : report.index(end, start_at)]


def test_empty_evidence_renders_every_section_as_missing() -> None:
    report = render_regression_markdown({})

    assert "**Status:** INCOMPLETE" in report
    assert "## Ticket evidence" in report
    assert "Ticket evidence was not provided." in report
    assert "## Regression evidence" in report
    assert "Regression evidence was not provided." in report
    assert "## Mutation evidence" in report
    assert "Mutation evidence was not provided." in report
    assert "confirmed regression" not in report.lower()


def test_sections_stay_separate_and_independently_readable() -> None:
    report = render_regression_markdown(
        {
            "ticket": "Age 18 is eligible.",
            "regression": {"probes": [_unchanged_probe()]},
            "mutation": {"status": "passed", "score": 1.0, "killed": 3},
        }
    )

    ticket_at = report.index("## Ticket evidence")
    regression_at = report.index("## Regression evidence")
    mutation_at = report.index("## Mutation evidence")
    assert ticket_at < regression_at < mutation_at
    assert "Age 18 is eligible." in report[ticket_at:regression_at]
    assert "Unchanged probes" in report[regression_at:mutation_at]
    assert "- Score: 1.0" in report[mutation_at:]
    assert "- Killed: 3" in report[mutation_at:]


def test_confirmed_difference_renders_target_input_outcomes_and_repro() -> None:
    report = render_regression_markdown(
        {"regression": {"probes": [_confirmed_probe()]}}
    )

    assert "**Status:** FAIL" in report
    assert "Confirmed stable differences: 1" in report
    confirmed = _section(
        report, "### Confirmed stable differences", "### Incomplete probes"
    )
    assert "- `shipping.is_eligible`" in confirmed
    assert '- Input: `{"quantity":50}`' in confirmed
    assert "Base outcome: returned `false`" in confirmed
    assert "Head outcome: returned `true`" in confirmed
    assert "Repeats: 3" in confirmed
    assert "Reproduce locally: `python repro.py --quantity 50`" in confirmed


def test_probe_input_renders_as_minimal_json_without_reordering() -> None:
    probe = _confirmed_probe(input={"b": 2, "a": 1, "c": [1, 2]})

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert '- Input: `{"b":2,"a":1,"c":[1,2]}`' in report
    assert '{"b": 2' not in report


def test_intended_probe_is_not_a_regression_alarm() -> None:
    probe = {
        "target": "shipping.is_eligible",
        "classification": "intended",
        "input": {"quantity": 51},
        "base_outcome": {"kind": "return", "value": True},
        "head_outcome": {"kind": "return", "value": False},
        "stable": True,
        "repeats": 1,
        "detail": "ticket-approved threshold change",
    }

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** PASS" in report
    assert "Confirmed stable differences: 0" in report
    confirmed = _section(
        report, "### Confirmed stable differences", "### Incomplete probes"
    )
    assert "quantity" not in confirmed
    intended = _section(report, "### Intended changes", "### Unchanged probes")
    assert "ticket-approved threshold change" in intended
    assert "Intended changes: 1" in report


def test_unchanged_probe_passes_without_alarm() -> None:
    report = render_regression_markdown(
        {"regression": {"probes": [_unchanged_probe()]}}
    )

    assert "**Status:** PASS" in report
    assert "Unchanged probes: 1" in report
    assert "Confirmed stable differences: 0" in report


@pytest.mark.parametrize(
    "classification", ["unstable", "flaky", "incompatible", "failed"]
)
def test_incomplete_classifications_are_never_confirmed(
    classification: str,
) -> None:
    probe = {
        "target": "mod.func",
        "classification": classification,
        "detail": "repeated runs disagreed",
    }

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    confirmed = _section(
        report, "### Confirmed stable differences", "### Incomplete probes"
    )
    assert "mod.func" not in confirmed
    incomplete = _section(report, "### Incomplete probes", "### Intended changes")
    assert f"— {classification}: repeated runs disagreed" in incomplete


def test_unknown_classification_stays_unclassified_and_incomplete() -> None:
    probe = {"target": "mod.func", "classification": "banana"}

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    incomplete = _section(report, "### Incomplete probes", "### Intended changes")
    assert "— unclassified" in incomplete


def test_confirmed_without_stability_is_rejected() -> None:
    probe = _confirmed_probe()
    del probe["stable"]

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    assert "confirmed classification rejected (stability not established)" in report


def test_confirmed_with_identical_outcomes_is_rejected() -> None:
    probe = _confirmed_probe(head_outcome={"kind": "return", "value": False})

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    assert "identical normalized outcomes" in report


def test_confirmed_requires_a_successful_replay_and_observed_outcomes() -> None:
    for overrides in (
        {"repeats": 0},
        {"base_outcome": {"kind": "error", "message": "timed out"}},
        {"head_outcome": None},
        {"head_outcome": {"kind": "return"}},
    ):
        report = render_regression_markdown(
            {"regression": {"probes": [_confirmed_probe(**overrides)]}}
        )
        assert "**Status:** INCOMPLETE" in report
        assert "Confirmed stable differences: 0" in report


def test_unstable_unchanged_classification_is_incomplete() -> None:
    report = render_regression_markdown(
        {
            "regression": {
                "probes": [_unchanged_probe(stable=False)],
            }
        }
    )

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    assert "unchanged: observations or stability are incomplete" in report


def test_unchanged_without_observations_is_incomplete_without_raising() -> None:
    report = render_regression_markdown(
        {"regression": {"probes": [{"classification": "unchanged", "stable": True}]}}
    )

    assert "**Status:** INCOMPLETE" in report
    assert "unchanged: observations or stability are incomplete" in report


def test_outcome_comparison_uses_values_before_markdown_escaping() -> None:
    base = {"kind": "return", "value": "a`"}
    head = {"kind": "return", "value": "a'"}
    report = render_regression_markdown(
        {
            "ticket": {
                "expected_checks": [
                    {"target": "m.f", "input": {}, "expected": head, "observed": base}
                ]
            },
            "regression": {
                "probes": [_confirmed_probe(base_outcome=base, head_outcome=head)]
            },
        }
    )

    assert "**Status:** FAIL" in report
    assert "Expected-outcome mismatches: 1" in report
    assert "Confirmed stable differences: 1" in report


def test_reported_input_preserves_keyword_and_nested_mapping_order() -> None:
    probe = _confirmed_probe(
        input={"args": [], "kwargs": {"second": {"z": 1, "a": 2}, "first": 3}}
    )
    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert '{"args":[],"kwargs":{"second":{"z":1,"a":2},"first":3}}' in report


def test_expected_exception_without_message_uses_type_only_match() -> None:
    report = render_regression_markdown(
        {
            "ticket": {
                "expected_checks": [
                    {
                        "target": "m.f",
                        "input": {},
                        "expected": {"kind": "exception", "type": "ValueError"},
                        "observed": {
                            "kind": "exception",
                            "type": "ValueError",
                            "message": "bad input",
                        },
                    }
                ]
            },
            "regression": {"probes": [_unchanged_probe()]},
        }
    )

    assert "**Status:** PASS" in report
    assert "Expected-outcome mismatches: 0" in report
    assert "Incomplete checks: 0" in report


def test_confirmed_without_reproduction_is_rejected() -> None:
    probe = _confirmed_probe()
    del probe["repro"]

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    assert "missing local reproduction guidance" in report


def test_confirmed_without_input_or_outcomes_is_rejected() -> None:
    probe = _confirmed_probe()
    del probe["input"]
    del probe["base_outcome"]

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report
    assert "missing probe input" in report
    assert "missing normalized outcomes" in report


def test_confirmed_probe_requires_json_serializable_input() -> None:
    probe = _confirmed_probe()
    probe["input"] = object()

    with pytest.raises(ValueError, match="JSON-serializable"):
        render_regression_markdown({"regression": {"probes": [probe]}})


@pytest.mark.parametrize(
    "outcome",
    [
        {"kind": "exception", "type": " "},
        {"kind": "exception", "type": "ValueError!"},
        {"kind": "exception", "type": "ValueError", "message": 3},
        {"kind": "exception", "type": "ValueError", "unexpected": True},
    ],
)
def test_malformed_exception_outcome_cannot_confirm_difference(
    outcome: dict[str, object],
) -> None:
    probe = _confirmed_probe()
    probe["head_outcome"] = outcome

    report = render_regression_markdown({"regression": {"probes": [probe]}})

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 0" in report


def test_markdown_and_control_characters_are_escaped() -> None:
    sensitive = "# Fake heading\n**not bold** | pipe | `tick` [link](u) <tag>\x07"
    probe = _confirmed_probe(detail="uses `code` and | pipe", input={"note": "a`b"})

    report = render_regression_markdown(
        {
            "ticket": {"status": "failed", "summary": sensitive},
            "regression": {"probes": [probe]},
        }
    )

    assert (
        "\\# Fake heading \\*\\*not bold\\*\\* \\| pipe \\| \\`tick\\` "
        "\\[link\\](u) \\<tag\\>" in report
    )
    assert "\x07" not in report
    assert not any(line.startswith("# Fake") for line in report.splitlines())
    assert "uses \\`code\\` and \\| pipe" in report
    input_line = next(
        line for line in report.splitlines() if line.startswith("  - Input:")
    )
    assert '``{"note":"a`b"}``' in input_line


def test_caller_marked_incomplete_run_stays_incomplete() -> None:
    report = render_regression_markdown(
        {"complete": False, "regression": {"probes": [_confirmed_probe()]}}
    )

    assert "**Status:** INCOMPLETE" in report
    assert "The caller marked this evidence run incomplete" in report
    assert "Confirmed stable differences: 1" in report


def test_evidence_without_probes_is_incomplete() -> None:
    report = render_regression_markdown(
        {
            "ticket": "Age 18 is eligible.",
            "regression": {"probes": []},
            "mutation": {"status": "passed"},
        }
    )

    assert "**Status:** INCOMPLETE" in report
    assert "Probes: 0" in report
    assert "No regression probes were provided." in report


def test_incomplete_probe_forces_incomplete_over_confirmed_difference() -> None:
    report = render_regression_markdown(
        {
            "regression": {
                "probes": [
                    _confirmed_probe(),
                    {"target": "mod.func", "classification": "failed"},
                ]
            }
        }
    )

    assert "**Status:** INCOMPLETE" in report
    assert "Confirmed stable differences: 1" in report
    assert "Incomplete probes: 1" in report


def test_ticket_clauses_render_in_ticket_section() -> None:
    report = render_regression_markdown(
        {
            "ticket": {
                "status": "passed",
                "clauses": [
                    {
                        "id": "AGE-1",
                        "state": "executed",
                        "text": "Age 18 is eligible.",
                    }
                ],
            }
        }
    )

    assert "- Status: passed" in report
    assert "- `AGE-1` (executed): Age 18 is eligible." in report


def test_ticket_expected_mismatch_renders_in_ticket_section() -> None:
    evidence = {
        "ticket": {
            "status": "failed",
            "expected_checks": [
                {
                    "target": "shipping.is_eligible",
                    "input": {"quantity": 50},
                    "expected": {"kind": "return", "value": True},
                    "observed": {"kind": "return", "value": False},
                    "detail": "ticket requires eligible at 50",
                },
                {
                    "target": "shipping.is_eligible",
                    "input": {"quantity": 51},
                    "expected": {"kind": "return", "value": True},
                    "observed": {"kind": "return", "value": True},
                },
            ],
        },
        "regression": {"probes": [_unchanged_probe(input={"quantity": 50})]},
    }

    report = render_regression_markdown(evidence)

    assert "**Status:** FAIL" in report
    ticket = _section(report, "## Ticket evidence", "## Regression evidence")
    assert "### Approved expected outcomes" in ticket
    assert "Expected-outcome checks: 2" in ticket
    assert "Expected-outcome mismatches: 1" in ticket
    assert "Incomplete checks: 0" in ticket
    assert (
        '- `shipping.is_eligible` input `{"quantity":50}`: '
        "expected `true`, observed `false` — "
        "mismatch with approved ticket (ticket requires eligible at 50)" in ticket
    )
    assert "matches the approved ticket" in ticket
    regression = _section(report, "## Regression evidence", "## Mutation evidence")
    assert "Confirmed stable differences: 0" in regression
    assert "Unchanged probes: 1" in regression


def test_matching_expected_check_does_not_alarm() -> None:
    report = render_regression_markdown(
        {
            "ticket": {
                "expected_checks": [
                    {
                        "target": "shipping.is_eligible",
                        "input": {"quantity": 51},
                        "expected": {"kind": "return", "value": True},
                        "observed": {"kind": "return", "value": True},
                    }
                ]
            },
            "regression": {"probes": [_unchanged_probe()]},
        }
    )

    assert "**Status:** PASS" in report
    assert "Expected-outcome mismatches: 0" in report
    assert "matches the approved ticket" in report


def test_expected_check_without_observation_is_incomplete() -> None:
    report = render_regression_markdown(
        {
            "ticket": {
                "expected_checks": [
                    {
                        "target": "shipping.is_eligible",
                        "input": {"quantity": 50},
                        "expected": {"kind": "return", "value": True},
                    }
                ]
            },
            "regression": {"probes": [_confirmed_probe()]},
        }
    )

    assert "**Status:** INCOMPLETE" in report
    assert "observed unavailable — check incomplete" in report
    assert "Incomplete checks: 1" in report
    assert "Confirmed stable differences: 1" in report


def test_shipping_fixture_sections_and_classifications() -> None:
    evidence = {
        "ticket": {
            "status": "failed",
            "expected_checks": [
                {
                    "target": "shipping.is_eligible",
                    "input": {"quantity": 50},
                    "expected": {"kind": "return", "value": True},
                    "observed": {"kind": "return", "value": False},
                }
            ],
        },
        "regression": {
            "base": "base-rev",
            "head": "head-rev",
            "probes": [
                {
                    "target": "shipping.is_eligible",
                    "classification": "unchanged",
                    "input": {"quantity": 50},
                    "base_outcome": {"kind": "return", "value": False},
                    "head_outcome": {"kind": "return", "value": False},
                    "stable": True,
                },
                {
                    "target": "shipping.is_eligible",
                    "classification": "intended",
                    "input": {"quantity": 51},
                    "base_outcome": {"kind": "return", "value": True},
                    "head_outcome": {"kind": "return", "value": False},
                    "stable": True,
                    "repeats": 1,
                    "detail": "ticket-approved threshold change",
                },
                {
                    "target": "shipping.is_eligible",
                    "classification": "confirmed",
                    "input": {"quantity": 120},
                    "base_outcome": {"kind": "return", "value": True},
                    "head_outcome": {"kind": "return", "value": False},
                    "stable": True,
                    "repeats": 3,
                    "repro": {
                        "command": "python repro.py --quantity 120",
                        "steps": ["checkout base", "run probe"],
                    },
                },
            ],
        },
        "mutation": {"status": "passed", "score": 1.0, "killed": 4},
    }

    report = render_regression_markdown(evidence)

    assert "**Status:** FAIL" in report
    assert "**Base revision:** `base-rev`" in report
    assert "**Head revision:** `head-rev`" in report

    ticket = _section(report, "## Ticket evidence", "## Regression evidence")
    assert 'input `{"quantity":50}`' in ticket
    assert "mismatch with approved ticket" in ticket

    confirmed = _section(
        report, "### Confirmed stable differences", "### Incomplete probes"
    )
    assert '`{"quantity":120}`' in confirmed
    assert "Step 1: checkout base" in confirmed
    assert "Step 2: run probe" in confirmed
    assert '{"quantity":50}' not in confirmed

    intended = _section(report, "### Intended changes", "### Unchanged probes")
    assert "ticket-approved threshold change" in intended
    assert '{"quantity":51}' not in intended

    unchanged = _section(report, "### Unchanged probes", "## Mutation evidence")
    assert "- `shipping.is_eligible`" in unchanged
    assert "Confirmed stable differences: 1" in report
    assert "- Score: 1.0" in report


@pytest.mark.parametrize(
    ("evidence", "error"),
    [
        ([], TypeError),
        ("evidence", TypeError),
        ({"ticket": 5}, TypeError),
        ({"ticket": {"clauses": "x"}}, TypeError),
        ({"ticket": {"expected_checks": "x"}}, TypeError),
        ({"ticket": {"expected_checks": [5]}}, TypeError),
        ({"regression": []}, TypeError),
        ({"regression": {"probes": "abc"}}, TypeError),
        ({"regression": {"probes": ["probe"]}}, TypeError),
        ({"regression": {"probes": [{"target": 5}]}}, TypeError),
        ({"regression": {"probes": [{"classification": 5}]}}, TypeError),
        ({"regression": {"probes": [{"repeats": -1}]}}, ValueError),
        ({"regression": {"probes": [{"repeats": 1.5}]}}, ValueError),
        ({"regression": {"probes": [{"repro": "x"}]}}, TypeError),
        ({"regression": {"probes": [{"repro": {"steps": [5]}}]}}, TypeError),
        ({"mutation": 5}, TypeError),
        ({"mutation": {"score": float("nan")}}, ValueError),
        ({"mutation": {"killed": -1}}, ValueError),
        ({"mutation": {"survivors": "x"}}, TypeError),
        ({"complete": 1}, TypeError),
    ],
)
def test_invalid_evidence_structure_raises(
    evidence: object, error: type[Exception]
) -> None:
    with pytest.raises(error):
        render_regression_markdown(evidence)  # type: ignore[arg-type]


def test_mutation_section_renders_summary_and_survivors() -> None:
    report = render_regression_markdown(
        {
            "mutation": {
                "status": "passed",
                "baseline": "passed",
                "score": 0.75,
                "killed": 3,
                "survived": 1,
                "errors": 0,
                "timeouts": 0,
                "unrun": 0,
                "summary": "weak suite survived one edit",
                "survivors": [
                    {
                        "target": "mod.py:6",
                        "mutation_id": "L6",
                        "description": "replace >= with >",
                    }
                ],
            }
        }
    )

    assert "- Status: passed" in report
    assert "- Baseline: passed" in report
    assert "- Score: 0.75" in report
    assert "- Killed: 3" in report
    assert "- Survived: 1" in report
    assert "- Errors: 0" in report
    assert "- Timeouts: 0" in report
    assert "- Unrun: 0" in report
    assert "- Summary: weak suite survived one edit" in report
    assert "- `mod.py:6` `L6` — replace \\>= with \\>" in report
