"""Edge cases for strict, bounded generation and plan validation."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.specoracle.extract import parse_public_functions  # noqa: E402
from src.specoracle.generate.generator import generate_plan  # noqa: E402


@pytest.fixture
def request_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("src.specoracle.generate.request")
    module.build_request = lambda ticket, interface: (
        "trusted system",
        '{"ticket":"isolated"}',
    )
    monkeypatch.setitem(sys.modules, module.__name__, module)


INTERFACE = parse_public_functions(
    "def eligible(age: int) -> bool:\n    pass\n", "x.py"
)[0]
TICKET = "Age is at least 18"
VALID = (
    '{"version":1,"target":"eligible","criterion":"Age is at least 18",'
    '"input":{"kind":"integer_range","argument":"age","minimum":0,'
    '"maximum":100},"assertion":{"kind":"true_at_or_above",'
    '"argument":"age","threshold":18}}'
)


@pytest.mark.parametrize(
    "response",
    [
        '{"unsupported": 1}',
        '{"unsupported": true, "extra": 1}',
        '{"unsupported": true, "unsupported": true}',
    ],
)
def test_unsupported_marker_requires_one_boolean_field(
    request_stub: None, response: str
) -> None:
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        return response

    outcome = generate_plan(TICKET, INTERFACE, provider)

    assert outcome.disposition == "invalid"
    assert outcome.attempt_count == 3
    assert calls == 3


def test_unsupported_marker_accepts_surrounding_whitespace(
    request_stub: None,
) -> None:
    outcome = generate_plan(
        TICKET, INTERFACE, lambda system, user: ' \n { "unsupported" : true } \t'
    )

    assert outcome.disposition == "unsupported"
    assert outcome.attempt_count == 1


def test_provider_exception_counts_the_attempt_and_hides_error(
    request_stub: None,
) -> None:
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        raise RuntimeError("sensitive provider response")

    outcome = generate_plan(TICKET, INTERFACE, provider)

    assert calls == 1
    assert outcome.disposition == "provider_error"
    assert outcome.attempt_count == 1
    assert "sensitive" not in (outcome.diagnostic or "")


@pytest.mark.parametrize("response", [None, 17, True])
def test_non_string_provider_result_counts_the_attempt(
    request_stub: None, response: object
) -> None:
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        return response  # type: ignore[return-value]

    outcome = generate_plan(TICKET, INTERFACE, provider)

    assert calls == 1
    assert outcome.disposition == "provider_error"
    assert outcome.attempt_count == 1


@pytest.mark.parametrize(
    "response",
    [
        VALID.replace('"criterion":"Age is at least 18"', '"criterion":""'),
        VALID.replace(
            '"criterion":"Age is at least 18"', f'"criterion":"{"x" * 1001}"'
        ),
        VALID.replace('"minimum":0', '"minimum":-1000001'),
        VALID.replace('"maximum":100', '"maximum":1000001'),
        VALID.replace('"threshold":18', '"threshold":1000001'),
        VALID.replace('"threshold":18', '"threshold":101'),
    ],
)
def test_plan_criterion_and_integer_bounds_are_validated_end_to_end(
    request_stub: None, response: str
) -> None:
    outcome = generate_plan(TICKET, INTERFACE, lambda system, user: response)

    assert outcome.disposition == "invalid"
    assert outcome.attempt_count == 3


def test_retry_prompt_contains_no_raw_response_or_provider_error(
    request_stub: None,
) -> None:
    prompts: list[str] = []
    responses = iter(("private malformed payload", "private provider details"))

    def provider(system: str, user: str) -> str:
        prompts.append(system)
        value = next(responses)
        if value == "private provider details":
            raise RuntimeError(value)
        return value

    outcome = generate_plan(TICKET, INTERFACE, provider)

    assert outcome.disposition == "provider_error"
    assert outcome.attempt_count == 2
    assert len(prompts) == 2
    assert "private malformed payload" not in prompts[1]
    assert "private provider details" not in prompts[1]
