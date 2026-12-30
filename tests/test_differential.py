import pytest

from specoracle.verify.differential import Outcome, RunObservation, reduce_differential


def suite(outcome: Outcome | None) -> RunObservation:
    anchor: tuple[str, Outcome] = ("anchor", "passed")
    return RunObservation((anchor, ("target", outcome)) if outcome else (anchor,))


PASS = suite("passed")
FAIL = suite("failed")
SYNTAX = RunObservation(collection_error="SyntaxError: test_api.py")
TIMEOUT = RunObservation(incomplete_reason="timeout")


@pytest.mark.parametrize(
    "old,new,status,field",
    [
        ("passed", "failed", "FAIL", "regressions"),
        ("passed", "error", "FAIL", "regressions"),
        (None, "failed", "FAIL", "new_failures"),
        (None, "error", "FAIL", "new_failures"),
        ("failed", "passed", "PASS", "fixed"),
        ("error", "passed", "PASS", "fixed"),
        ("failed", "failed", "PASS", "preexisting"),
        ("failed", "error", "PASS", "preexisting"),
    ],
)
def test_repeatable_transitions(
    old: Outcome | None, new: Outcome, status: str, field: str
) -> None:
    pair = suite(old), suite(new)
    result = reduce_differential(*pair, reruns=(pair, pair))
    assert result.status == status
    assert getattr(result, field) == ("target",)


@pytest.mark.parametrize("new", [None, "skipped", "xfail"])
def test_disabled(new: Outcome | None) -> None:
    result = reduce_differential(PASS, suite(new))
    assert result.status == "WARN"
    assert result.warnings == (f"test disabled: target ({new or 'absent'})",)


@pytest.mark.parametrize(
    "cross,warning",
    [
        (FAIL, "base expectation changed: target"),
        (SYNTAX, "cross collection error: SyntaxError: test_api.py"),
    ],
)
def test_cross(cross: RunObservation, warning: str) -> None:
    result = reduce_differential(PASS, PASS, cross)
    assert result.status == "WARN"
    assert result.warnings == (warning,)


@pytest.mark.parametrize(
    "base,head,reason",
    [
        (RunObservation(), PASS, "no tests collected"),
        (PASS, RunObservation(), "no tests collected"),
        (RunObservation((("only", "skipped"),)), PASS, "no tests executed"),
        (RunObservation((("only", "xfail"),)), PASS, "no tests executed"),
        (SYNTAX, PASS, "base collection"),
        (
            PASS,
            RunObservation(FAIL.tests, incomplete_reason="wrong import"),
            "wrong import",
        ),
        (PASS, RunObservation(FAIL.tests * 2), "duplicate test ID"),
        (
            PASS,
            RunObservation(
                collection_error="ImportError", incomplete_reason="missing third-party"
            ),
            "missing third-party",
        ),
    ],
)
def test_invalid_runs(base: RunObservation, head: RunObservation, reason: str) -> None:
    pair = base, head
    result = reduce_differential(*pair, reruns=(pair, pair))
    assert result.status == "INCOMPLETE"
    assert reason in result.incomplete_reasons[0]
    assert not result.regressions
    assert result.collection_failure is None


@pytest.mark.parametrize("second", [(PASS, PASS), (FAIL, FAIL), (suite(None), FAIL)])
def test_flaky(second: tuple[RunObservation, RunObservation]) -> None:
    result = reduce_differential(PASS, FAIL, reruns=((PASS, FAIL), second))
    assert result.status == "WARN"
    assert result.warnings == ("flaky failure: target",)


@pytest.mark.parametrize(
    "head,status", [(SYNTAX, "FAIL"), (PASS, "WARN"), (TIMEOUT, "INCOMPLETE")]
)
def test_collection_candidate(head: RunObservation, status: str) -> None:
    result = reduce_differential(PASS, SYNTAX, reruns=((PASS, SYNTAX), (PASS, head)))
    assert result.status == status
    assert result.collection_failure == (
        SYNTAX.collection_error if status == "FAIL" else None
    )


@pytest.mark.parametrize(
    "reruns",
    [
        (),
        ((PASS, FAIL),),
        ((PASS, FAIL), (PASS, TIMEOUT)),
        ((PASS, FAIL), (PASS, SYNTAX)),
    ],
)
def test_missing_repetition(
    reruns: tuple[tuple[RunObservation, RunObservation], ...],
) -> None:
    result = reduce_differential(PASS, FAIL, FAIL, reruns=reruns)
    assert result.status == "INCOMPLETE"
    assert result.incomplete_reasons
    assert not result.regressions


def test_confirmed_failure_survives_incomplete_cross_and_flaky_neighbor() -> None:
    both = RunObservation((("anchor", "failed"), ("target", "failed")))
    result = reduce_differential(
        PASS, both, TIMEOUT, reruns=((PASS, both), (PASS, FAIL))
    )
    assert result.status == "FAIL"
    assert result.regressions == ("target",)
    assert result.warnings == ("flaky failure: anchor",)
    assert result.incomplete_reasons == ("cross: timeout",)


def test_incomplete_beats_warning() -> None:
    assert reduce_differential(PASS, suite(None), TIMEOUT).status == "INCOMPLETE"


@pytest.mark.parametrize("identity", ["", "   ", "\t"])
def test_blank_collection_identity_is_incomplete(identity: str) -> None:
    head = RunObservation(collection_error=identity)
    result = reduce_differential(PASS, head, reruns=((PASS, head), (PASS, head)))
    assert result.status == "INCOMPLETE"
    assert result.collection_failure is None
    assert result.incomplete_reasons == ("head: blank collection error identity",)


def test_failure_and_error_are_mixed_outcomes() -> None:
    result = reduce_differential(
        PASS, FAIL, reruns=((PASS, suite("error")), (PASS, FAIL))
    )
    assert result.status == "WARN"
    assert result.warnings == ("flaky failure: target",)
    assert not result.regressions


def test_confirmed_regression_survives_collection_error_on_rerun() -> None:
    partial = RunObservation(FAIL.tests, collection_error="SyntaxError")
    result = reduce_differential(PASS, FAIL, reruns=((PASS, partial), (PASS, FAIL)))
    assert result.status == "FAIL"
    assert result.regressions == ("target",)
    assert result.incomplete_reasons


def test_collection_and_test_candidates_are_independent() -> None:
    partial = RunObservation((("target", "failed"),), collection_error="SyntaxError")
    result = reduce_differential(PASS, partial, reruns=((PASS, partial), (PASS, FAIL)))
    assert result.status == "FAIL"
    assert result.regressions == ("target",)
    assert result.warnings == ("flaky head collection error",)
    assert result.collection_failure is None


def observed(outcome: Outcome, identity: str = "") -> RunObservation:
    return RunObservation(
        tests=suite(outcome).tests,
        executed=1 if outcome == "skipped" else 2,
        failure_ids=(("target", identity),) if identity else (),
    )


@pytest.mark.parametrize("old", ["skipped", "xfail", "xpass"])
def test_previously_nonfailing_test_requires_confirmation(old: Outcome) -> None:
    from specoracle.verify.differential import needs_reruns

    pair = observed(old), observed("failed", "assert a")
    assert needs_reruns(*pair)
    result = reduce_differential(*pair, PASS, reruns=(pair, pair))
    assert result.status == "FAIL"
    assert result.regressions == ("target",)
    mixed = reduce_differential(*pair, PASS, reruns=(pair, (PASS, pair[1])))
    assert mixed.status == "WARN"


@pytest.mark.parametrize("outcome", ["skipped", "xfail", "xpass"])
def test_partial_execution_warns(outcome: Outcome) -> None:
    run = observed(outcome)
    result = reduce_differential(run, run, run)
    assert result.status == "WARN"
    if outcome != "xpass":
        assert "target" in result.unchecked


@pytest.mark.parametrize("outcome", ["skipped", "xfail"])
def test_no_comparison_on_head(outcome: Outcome) -> None:
    head = RunObservation((("target", outcome),), executed=0)
    assert reduce_differential(PASS, head, PASS).status == "INCOMPLETE"


def test_failed_tests_must_match_identity() -> None:
    first = observed("failed", "assert a")
    assert reduce_differential(first, first, first).preexisting == ("target",)
    for other in (
        observed("error", "assert a"),
        observed("failed", "b"),
        observed("failed"),
    ):
        result = reduce_differential(first, other, PASS)
        assert result.status == "WARN"
        assert not result.preexisting
        result = reduce_differential(
            PASS, first, PASS, reruns=((PASS, first), (PASS, other))
        )
        assert result.status == "WARN"
        assert not result.regressions


def test_deselections_and_instability_outside_candidate() -> None:
    from dataclasses import replace

    head = replace(observed("failed", "assert a"), deselected=("disabled",))
    changed = replace(head, tests=(*head.tests, ("extra", "passed")), executed=3)
    result = reduce_differential(
        PASS, head, PASS, reruns=((PASS, changed), (PASS, head))
    )
    assert result.status == "FAIL"
    assert "disabled" in result.unchecked
    assert any("extra" in msg for msg in result.warnings)
    assert result.caveat == (
        "Evidence is process-reported by the project's pytest run; valid only for trusted authors."
    )


def test_structured_observations_require_cross_evidence() -> None:
    run = observed("passed")
    missing = reduce_differential(run, run)
    assert missing.status == "INCOMPLETE"
    assert missing.incomplete_reasons == ("cross: missing observation",)
    narrower = reduce_differential(
        run, run, RunObservation((("anchor", "passed"),), executed=1)
    )
    assert narrower.status == "WARN"
    assert "target" in narrower.unchecked


def test_invalid_deselection_is_not_a_new_failure() -> None:
    from dataclasses import replace

    base = replace(observed("passed"), deselected=("target",))
    head = observed("failed", "assert a")
    result = reduce_differential(base, head, PASS, reruns=((base, head), (base, head)))
    assert result.status == "INCOMPLETE"
    assert not result.regressions
