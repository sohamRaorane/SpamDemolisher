import json

from src.specoracle.verify.mutation_runner import _result_counts


def result(**overrides: int) -> dict[str, int]:
    counts = {
        "passed": 0,
        "assertion_failures": 0,
        "call_errors": 0,
        "setup_errors": 0,
        "teardown_errors": 0,
        "skipped": 0,
        "collected": 1,
    }
    counts.update(overrides)
    return counts


def test_assertion_failure_is_a_kill_candidate() -> None:
    output = "SPECORACLE_RESULT:" + json.dumps(result(assertion_failures=1))

    assert _result_counts(output) == result(assertion_failures=1)


def test_runtime_exception_is_not_a_kill() -> None:
    output = "SPECORACLE_RESULT:" + json.dumps(result(call_errors=1))

    assert _result_counts(output) == result(call_errors=1)


def test_fixture_setup_assertion_is_not_a_kill() -> None:
    output = "SPECORACLE_RESULT:" + json.dumps(result(setup_errors=1))

    assert _result_counts(output) == result(setup_errors=1)
