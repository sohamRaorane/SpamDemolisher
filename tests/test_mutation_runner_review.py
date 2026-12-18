from src.specoracle.verify.mutation_runner import _is_assertion_failure


def test_assertion_failure_is_a_kill_candidate() -> None:
    output = "FAILED pr_tests.py::test_boundary - AssertionError: assert False"

    assert _is_assertion_failure(output)


def test_runtime_exception_is_not_a_kill() -> None:
    output = "FAILED pr_tests.py::test_boundary - TypeError: unsupported operand"

    assert not _is_assertion_failure(output)


def test_fixture_setup_assertion_is_not_a_kill() -> None:
    output = "ERROR pr_tests.py::test_boundary - AssertionError: fixture failed"

    assert not _is_assertion_failure(output)
