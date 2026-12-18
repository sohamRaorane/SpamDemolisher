"""Tests for bounded generation and local validation."""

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
VALID = '{"version":1,"target":"eligible","criterion":"Age is at least 18","input":{"kind":"integer_range","argument":"age","minimum":0,"maximum":100},"assertion":{"kind":"true_at_or_above","argument":"age","threshold":18}}'
TICKET = "Age is at least 18"


def test_recovers_malformed_response_without_echoing_it(request_stub: None) -> None:
    calls: list[tuple[str, str]] = []
    outputs = iter(("bad private output", VALID))

    def provider(system: str, user: str) -> str:
        calls.append((system, user))
        return next(outputs)

    outcome = generate_plan(TICKET, INTERFACE, provider)
    assert outcome.disposition == "success" and outcome.plan is not None
    assert outcome.attempt_count == 2
    assert calls[0][1] == calls[1][1]
    assert "bad private output" not in calls[1][0]


@pytest.mark.parametrize(
    "response",
    [
        '{"unsupported": true}',
        VALID.replace('"eligible"', '"invented"'),
        VALID.replace('"Age is at least 18"', '"fabricated"'),
    ],
)
def test_terminal_and_invalid_outputs(request_stub: None, response: str) -> None:
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        return response

    outcome = generate_plan(TICKET, INTERFACE, provider)
    expected = "unsupported" if response == '{"unsupported": true}' else "invalid"
    assert outcome.disposition == expected
    assert calls == (1 if expected == "unsupported" else 3)


def test_provider_error_is_safe_and_terminal(request_stub: None) -> None:
    def provider(system: str, user: str) -> str:
        raise RuntimeError("secret provider details")

    outcome = generate_plan(TICKET, INTERFACE, provider)
    assert outcome.disposition == "provider_error"
    assert "secret" not in (outcome.diagnostic or "")
