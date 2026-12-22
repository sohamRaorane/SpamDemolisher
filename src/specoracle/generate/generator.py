"""Generate and validate structured test plans through a provider boundary."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from ..extract import PublicFunction
from ..harness.limits import BudgetExhausted
from .cache import PlanCache, cache_key
from .compiler import compile_hypothesis_tests
from .cost import TokenPricing, UsageMetrics, estimate_cost
from .plan import PlanValidationError, StructuredTestPlan, _unique_object
from .provider import ContextBudgetExceeded, ProviderResponse
from .request import build_request

_RETRY_FEEDBACK = "Return exactly one valid supported plan matching the ticket and approved interface."
_PROMPT_VERSION = "specoracle-plan-prompt-v1"
_SCHEMA_VERSION = "structured-test-plan-v1"


@dataclass(frozen=True)
class GenerationOutcome:
    """Auditable result of bounded plan generation and provider usage."""

    disposition: str
    plan: StructuredTestPlan | None
    attempt_count: int
    raw_responses: tuple[str, ...]
    diagnostic: str | None = None
    usage: UsageMetrics = field(
        default_factory=lambda: UsageMetrics(None, None, None, 0.0)
    )
    resolved_model: str | None = None


def _validate_response(
    response: str, ticket: str, approved_interface: PublicFunction
) -> StructuredTestPlan:
    plan = StructuredTestPlan.from_json(response)
    if plan.criterion not in ticket:
        raise PlanValidationError("criterion is not verbatim in ticket")
    compile_hypothesis_tests(plan, approved_interface=approved_interface)
    return plan


def _provider_identity(provider: object, provider_name: str | None) -> str:
    if provider_name is not None:
        return provider_name
    module = getattr(provider, "__module__", type(provider).__module__)
    name = getattr(provider, "__qualname__", type(provider).__qualname__)
    return f"{module}.{name}"


def _declared_provider_value(provider: object, name: str, default: object) -> object:
    """Read only an explicitly declared provider field, avoiding dynamic mocks."""
    instance_values = getattr(provider, "__dict__", {})
    if type(instance_values) is dict and name in instance_values:
        return instance_values[name]
    for provider_type in type(provider).__mro__:
        if name in provider_type.__dict__:
            try:
                return getattr(provider, name)
            except AttributeError:
                return default
    return default


def generate_plan(
    ticket: str,
    approved_interface: PublicFunction,
    provider: Callable[[str, str], str],
    *,
    max_attempts: int = 3,
    cache: PlanCache | None = None,
    pricing: TokenPricing | None = None,
    provider_name: str | None = None,
    model: str | None = None,
    model_revision: str | None = None,
    prompt_version: str = _PROMPT_VERSION,
    schema_version: str = _SCHEMA_VERSION,
) -> GenerationOutcome:
    """Request a plan, optionally reusing a validated local cache entry."""
    if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise ValueError("max_attempts must be between 1 and 3")
    if type(ticket) is not str or type(approved_interface) is not PublicFunction:
        raise TypeError("ticket and approved interface are required")
    if cache is not None and type(cache) is not PlanCache:
        raise TypeError("cache must be a PlanCache or None")
    if pricing is not None and type(pricing) is not TokenPricing:
        raise TypeError("pricing must be TokenPricing or None")
    for value, label in (
        (provider_name, "provider_name"),
        (model, "model"),
        (model_revision, "model_revision"),
        (prompt_version, "prompt_version"),
        (schema_version, "schema_version"),
    ):
        if value is not None and (type(value) is not str or not value.strip()):
            raise ValueError(f"{label} must be a non-empty string")

    started = time.monotonic()
    system_prompt, user_json = build_request(ticket, approved_interface)
    provider_model = _declared_provider_value(provider, "model", None)
    if model is not None and provider_model is not None and model != provider_model:
        raise ValueError("model conflicts with provider model")
    model_name = provider_model if model is None else model
    if cache is not None and (type(model_name) is not str or not model_name.strip()):
        raise ValueError("model is required when plan caching is enabled")
    key = None
    if cache is not None:
        identity = _provider_identity(provider, provider_name)
        provider_settings = _declared_provider_value(
            provider, "generation_settings", {}
        )
        if not isinstance(provider_settings, dict):
            raise ValueError("provider generation_settings must be a dictionary")
        key = cache_key(
            {
                "request": {"system": system_prompt, "user": user_json},
                "provider": identity,
                "model": model_name,
                "model_revision": model_revision,
                "provider_settings": provider_settings,
                "settings": {
                    "max_attempts": max_attempts,
                    "retry_feedback": _RETRY_FEEDBACK,
                },
                "prompt_version": prompt_version,
                "schema_version": schema_version,
            }
        )
        cached_response = cache.get(key)
        if cached_response is not None:
            try:
                cached_plan = _validate_response(
                    cached_response, ticket, approved_interface
                )
            except (PlanValidationError, TypeError, ValueError):
                cached_plan = None
            if cached_plan is not None:
                elapsed = time.monotonic() - started
                return GenerationOutcome(
                    "success",
                    cached_plan,
                    0,
                    (),
                    usage=UsageMetrics(0, 0, Decimal("0"), elapsed, True),
                    resolved_model=model_revision,
                )

    responses: list[str] = []
    input_tokens = 0
    output_tokens = 0
    input_tokens_known = True
    output_tokens_known = True
    provider_calls = 0
    resolved_model: str | None = None

    def outcome(
        disposition: str,
        plan: StructuredTestPlan | None,
        attempts: int,
        diagnostic: str | None = None,
    ) -> GenerationOutcome:
        elapsed = time.monotonic() - started
        total_input = input_tokens if input_tokens_known and provider_calls else None
        total_output = output_tokens if output_tokens_known and provider_calls else None
        usage = UsageMetrics(
            total_input,
            total_output,
            estimate_cost(total_input, total_output, pricing),
            elapsed,
            False,
        )
        return GenerationOutcome(
            disposition,
            plan,
            attempts,
            tuple(responses),
            diagnostic,
            usage,
            resolved_model=resolved_model,
        )

    for attempt in range(1, max_attempts + 1):
        provider_calls += 1
        try:
            metered_call = _declared_provider_value(provider, "complete_metered", None)
            response_value = (
                metered_call(system_prompt, user_json)
                if callable(metered_call)
                else provider(system_prompt, user_json)
            )
        except ContextBudgetExceeded as exc:
            provider_calls -= 1
            return outcome("context_overflow", None, attempt - 1, str(exc))
        except BudgetExhausted as exc:
            provider_calls -= 1
            return outcome("budget_exhausted", None, attempt - 1, str(exc))
        except Exception:
            input_tokens_known = False
            output_tokens_known = False
            return outcome("provider_error", None, attempt, "provider call failed")

        if type(response_value) is ProviderResponse:
            response = response_value.text
            if type(response_value.model) is str and response_value.model.strip():
                resolved_model = response_value.model.strip()
            if (
                type(response_value.input_tokens) is int
                and response_value.input_tokens >= 0
            ):
                input_tokens += response_value.input_tokens
            else:
                input_tokens_known = False
            if (
                type(response_value.output_tokens) is int
                and response_value.output_tokens >= 0
            ):
                output_tokens += response_value.output_tokens
            else:
                output_tokens_known = False
        elif type(response_value) is str:
            response = response_value
            input_tokens_known = False
            output_tokens_known = False
        else:
            input_tokens_known = False
            output_tokens_known = False
            return outcome(
                "provider_error", None, attempt, "provider returned an invalid response"
            )
        if type(response) is not str:
            return outcome(
                "provider_error", None, attempt, "provider returned an invalid response"
            )
        responses.append(response)

        try:
            decoded = json.loads(response, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            decoded = None
        if (
            type(decoded) is dict
            and set(decoded) == {"unsupported"}
            and decoded["unsupported"] is True
        ):
            return outcome("unsupported", None, attempt)
        try:
            plan = _validate_response(response, ticket, approved_interface)
        except (PlanValidationError, TypeError, ValueError):
            if attempt < max_attempts:
                system_prompt = _RETRY_FEEDBACK + "\n" + system_prompt
                continue
            return outcome("invalid", None, attempt, "response failed plan validation")

        diagnostic = None
        if cache is not None:
            try:
                assert key is not None
                cache.put(key, response)
            except OSError:
                diagnostic = "validated plan generated but cache write failed"
        return outcome("success", plan, attempt, diagnostic)
    raise AssertionError("bounded generation loop exhausted")
