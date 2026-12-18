"""Tests for bounded generation and local validation."""

from __future__ import annotations

import pytest
from unittest.mock import Mock
from decimal import Decimal
import json

from src.specoracle.extract import parse_public_functions  # noqa: E402
from src.specoracle.generate import request as request_module
from src.specoracle.generate.cache import PlanCache
from src.specoracle.generate.cost import TokenPricing
from src.specoracle.generate.generator import generate_plan
from src.specoracle.generate.provider import ProviderResponse


INTERFACE = parse_public_functions(
    "def eligible(age: int) -> bool:\n    pass\n", "x.py"
)[0]
VALID = '{"version":1,"target":"eligible","criterion":"Age is at least 18","input":{"kind":"integer_range","argument":"age","minimum":0,"maximum":100},"assertion":{"kind":"true_at_or_above","argument":"age","threshold":18}}'
TICKET = "Age is at least 18"


def test_recovers_malformed_response_without_echoing_it() -> None:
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
def test_terminal_and_invalid_outputs(response: str) -> None:
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        return response

    outcome = generate_plan(TICKET, INTERFACE, provider)
    expected = "unsupported" if response == '{"unsupported": true}' else "invalid"
    assert outcome.disposition == expected
    assert calls == (1 if expected == "unsupported" else 3)


def test_provider_error_is_safe_and_terminal() -> None:
    def provider(system: str, user: str) -> str:
        raise RuntimeError("secret provider details")

    outcome = generate_plan(TICKET, INTERFACE, provider)
    assert outcome.disposition == "provider_error"
    assert "secret" not in (outcome.diagnostic or "")


def test_mock_provider_without_cache_uses_its_string_result() -> None:
    provider = Mock(return_value=VALID)

    outcome = generate_plan(TICKET, INTERFACE, provider)

    assert outcome.disposition == "success"
    provider.assert_called_once()


def test_mock_provider_model_is_not_mistaken_for_declared_identity(tmp_path) -> None:
    provider = Mock(return_value=VALID)

    outcome = generate_plan(
        TICKET,
        INTERFACE,
        provider,
        cache=PlanCache(tmp_path),
        model="model-a",
    )

    assert outcome.disposition == "success"


def test_metered_retries_sum_token_usage_and_cost() -> None:
    class MeteredProvider:
        model = "model-x"

        def __init__(self) -> None:
            self.responses = iter(
                (
                    ProviderResponse("bad", 11, 4, 0.1, self.model),
                    ProviderResponse(VALID, 13, 5, 0.2, self.model),
                )
            )

        def complete_metered(self, system: str, user: str) -> ProviderResponse:
            return next(self.responses)

        def __call__(self, system: str, user: str) -> str:
            raise AssertionError("metered method should be used")

    pricing = TokenPricing(Decimal("2"), Decimal("10"))
    outcome = generate_plan(TICKET, INTERFACE, MeteredProvider(), pricing=pricing)

    assert outcome.disposition == "success"
    assert outcome.attempt_count == 2
    assert outcome.usage.input_tokens == 24
    assert outcome.usage.output_tokens == 9
    assert outcome.usage.cost_usd == Decimal("0.000138")
    assert outcome.usage.latency_seconds >= 0
    assert outcome.usage.cache_hit is False


def test_static_metered_provider_method_is_supported() -> None:
    class Provider:
        @staticmethod
        def complete_metered(system: str, user: str) -> ProviderResponse:
            return ProviderResponse(VALID, 4, 2, 0.01, "model-x")

        def __call__(self, system: str, user: str) -> str:
            raise AssertionError("metered method should be used")

    outcome = generate_plan(TICKET, INTERFACE, Provider())

    assert outcome.disposition == "success"
    assert outcome.usage.input_tokens == 4
    assert outcome.usage.output_tokens == 2


def test_uninitialized_metered_slot_falls_back_to_provider_callable() -> None:
    class Provider:
        __slots__ = ("complete_metered",)

        def __call__(self, system: str, user: str) -> str:
            return VALID

    outcome = generate_plan(TICKET, INTERFACE, Provider())

    assert outcome.disposition == "success"
    assert outcome.usage.input_tokens is None
    assert outcome.usage.output_tokens is None


def test_identical_valid_request_hits_cache_without_provider_call(tmp_path) -> None:
    cache = PlanCache(tmp_path / "cache")

    class Provider:
        calls = 0
        forbidden = False

        def __call__(self, system: str, user: str) -> str:
            if self.forbidden:
                raise AssertionError("cache hit must not call a provider")
            self.calls += 1
            return VALID

    provider = Provider()

    first = generate_plan(TICKET, INTERFACE, provider, cache=cache, model="test-model")
    provider.forbidden = True
    second = generate_plan(TICKET, INTERFACE, provider, cache=cache, model="test-model")

    assert first.disposition == second.disposition == "success"
    assert first.attempt_count == 1
    assert second.attempt_count == 0
    assert second.raw_responses == ()
    assert second.usage.input_tokens == second.usage.output_tokens == 0
    assert second.usage.cost_usd == Decimal("0")
    assert second.usage.cache_hit is True
    assert second.usage.latency_seconds >= 0
    assert provider.calls == 1


def test_plan_cache_requires_a_model_identity(tmp_path) -> None:
    cache = PlanCache(tmp_path / "cache")

    def provider(system: str, user: str) -> str:
        return VALID

    with pytest.raises(ValueError, match="model is required"):
        generate_plan(TICKET, INTERFACE, provider, cache=cache)

    assert not cache.directory.exists()


def test_explicit_model_cannot_override_provider_identity(tmp_path) -> None:
    class Provider:
        model = "model-b"

        def __call__(self, system: str, user: str) -> str:
            return VALID

    with pytest.raises(ValueError, match="conflicts"):
        generate_plan(
            TICKET, INTERFACE, Provider(), cache=PlanCache(tmp_path), model="model-a"
        )


def test_provider_generation_settings_are_part_of_cache_identity(tmp_path) -> None:
    class Provider:
        model = "model-a"
        generation_settings = {"temperature": 0}
        calls = 0

        def __call__(self, system: str, user: str) -> str:
            self.calls += 1
            return VALID

    provider = Provider()
    cache = PlanCache(tmp_path)
    first = generate_plan(TICKET, INTERFACE, provider, cache=cache)
    provider.generation_settings = {"temperature": 1}
    second = generate_plan(TICKET, INTERFACE, provider, cache=cache)

    assert first.disposition == second.disposition == "success"
    assert first.usage.cache_hit is False
    assert second.usage.cache_hit is False
    assert provider.calls == 2


def test_slotted_provider_generation_settings_are_part_of_cache_identity(
    tmp_path,
) -> None:
    class Provider:
        __slots__ = ("generation_settings", "calls")
        model = "model-a"

        def __init__(self) -> None:
            self.generation_settings = {"temperature": 0}
            self.calls = 0

        def __call__(self, system: str, user: str) -> str:
            self.calls += 1
            return VALID

    provider = Provider()
    cache = PlanCache(tmp_path)
    first = generate_plan(TICKET, INTERFACE, provider, cache=cache)
    provider.generation_settings = {"temperature": 1}
    second = generate_plan(TICKET, INTERFACE, provider, cache=cache)

    assert first.usage.cache_hit is False
    assert second.usage.cache_hit is False
    assert provider.calls == 2


@pytest.mark.parametrize(
    "response", ['{"unsupported":true}', VALID.replace('"eligible"', '"other"')]
)
def test_unsuccessful_generation_is_not_cached(tmp_path, response: str) -> None:
    cache = PlanCache(tmp_path / "cache")

    def provider(system: str, user: str) -> str:
        return response

    outcome = generate_plan(
        TICKET, INTERFACE, provider, cache=cache, model="test-model"
    )

    assert outcome.disposition in {"unsupported", "invalid"}
    assert not cache.directory.exists()


def test_cached_plan_is_revalidated_before_use(tmp_path) -> None:
    cache = PlanCache(tmp_path / "cache")
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        return VALID

    generate_plan(TICKET, INTERFACE, provider, cache=cache, model="test-model")
    entry_path = next(cache.directory.glob("*.json"))
    entry = json.loads(entry_path.read_text(encoding="utf-8"))
    entry["plan"] = VALID.replace('"eligible"', '"unapproved"')
    entry_path.write_text(json.dumps(entry), encoding="utf-8")

    outcome = generate_plan(
        TICKET, INTERFACE, provider, cache=cache, model="test-model"
    )

    assert outcome.disposition == "success"
    assert outcome.usage.cache_hit is False
    assert calls == 2


def test_cache_key_changes_for_prompt_ticket_interface_model_and_schema(
    tmp_path, monkeypatch
) -> None:
    cache = PlanCache(tmp_path / "cache")
    calls = 0

    def provider(system: str, user: str) -> str:
        nonlocal calls
        calls += 1
        payload = json.loads(user)
        plan = json.loads(VALID)
        plan["target"] = payload["interface"]["name"]
        plan["criterion"] = payload["ticket"]
        return json.dumps(plan)

    base = generate_plan(TICKET, INTERFACE, provider, cache=cache, model="m1")
    assert base.disposition == "success"

    runs = [
        generate_plan(
            TICKET,
            INTERFACE,
            provider,
            cache=cache,
            model="m2",
        ),
        generate_plan(
            "Age is at least 19",
            INTERFACE,
            provider,
            cache=cache,
            model="m1",
        ),
        generate_plan(
            TICKET,
            parse_public_functions(
                "def allowed(age: int) -> bool:\n    pass\n", "y.py"
            )[0],
            provider,
            cache=cache,
            model="m1",
        ),
        generate_plan(
            TICKET,
            INTERFACE,
            provider,
            cache=cache,
            model="m1",
            provider_name="provider-next",
        ),
        generate_plan(
            TICKET,
            INTERFACE,
            provider,
            cache=cache,
            model="m1",
            schema_version="schema-next",
        ),
        generate_plan(
            TICKET,
            INTERFACE,
            provider,
            cache=cache,
            model="m1",
            prompt_version="prompt-next",
        ),
        generate_plan(
            TICKET,
            INTERFACE,
            provider,
            cache=cache,
            model="m1",
            max_attempts=2,
        ),
    ]
    monkeypatch.setattr(
        request_module,
        "_SYSTEM",
        request_module._SYSTEM + " Changed instructions invalidate the request.",
    )
    runs.append(generate_plan(TICKET, INTERFACE, provider, cache=cache, model="m1"))

    assert all(item.disposition == "success" for item in runs)
    assert all(item.attempt_count == 1 for item in runs)
    assert calls == 9


def test_cache_key_never_contains_provider_credentials(tmp_path) -> None:
    cache = PlanCache(tmp_path / "cache")

    class KeyedProvider:
        model = "model-x"

        def __init__(self, secret: str) -> None:
            self.secret = secret
            self.calls = 0

        def complete_metered(self, system: str, user: str) -> ProviderResponse:
            self.calls += 1
            return ProviderResponse(VALID, 5, 2, 0.1, self.model)

        def __call__(self, system: str, user: str) -> str:
            raise AssertionError("metered method should be used")

    first_provider = KeyedProvider("secret-one")
    second_provider = KeyedProvider("secret-two")
    first = generate_plan(TICKET, INTERFACE, first_provider, cache=cache)
    second = generate_plan(TICKET, INTERFACE, second_provider, cache=cache)

    assert first.disposition == second.disposition == "success"
    assert first_provider.calls == 1
    assert second_provider.calls == 0
    assert second.usage.cache_hit is True
    assert all(
        "secret-" not in path.read_text(encoding="utf-8")
        for path in cache.directory.glob("*.json")
    )
