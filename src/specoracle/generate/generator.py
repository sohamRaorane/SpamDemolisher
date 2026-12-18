"""Generate and validate a structured test plan through a provider boundary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..extract import PublicFunction
from .compiler import compile_hypothesis_tests
from .plan import PlanValidationError, StructuredTestPlan, _unique_object

import json

_RETRY_FEEDBACK = "Return exactly one valid supported plan matching the ticket and approved interface."


@dataclass(frozen=True)
class GenerationOutcome:
    """Auditable result of bounded plan generation."""

    disposition: str
    plan: StructuredTestPlan | None
    attempt_count: int
    raw_responses: tuple[str, ...]
    diagnostic: str | None = None


def generate_plan(
    ticket: str,
    approved_interface: PublicFunction,
    provider: Callable[[str, str], str],
    *,
    max_attempts: int = 3,
) -> GenerationOutcome:
    """Request a plan using the isolated request builder and validate it locally."""
    if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise ValueError("max_attempts must be between 1 and 3")
    if type(ticket) is not str or type(approved_interface) is not PublicFunction:
        raise TypeError("ticket and approved interface are required")
    from .request import build_request

    system_prompt, user_json = build_request(ticket, approved_interface)
    responses: list[str] = []
    for attempt in range(1, max_attempts + 1):
        try:
            response = provider(system_prompt, user_json)
        except Exception:
            return GenerationOutcome(
                "provider_error",
                None,
                attempt,
                tuple(responses),
                "provider call failed",
            )
        if type(response) is not str:
            return GenerationOutcome(
                "provider_error",
                None,
                attempt,
                tuple(responses),
                "provider returned a non-string response",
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
            return GenerationOutcome("unsupported", None, attempt, tuple(responses))
        try:
            plan = StructuredTestPlan.from_json(response)
            if plan.criterion not in ticket:
                raise PlanValidationError("criterion is not verbatim in ticket")
            compile_hypothesis_tests(plan, approved_interface=approved_interface)
        except (PlanValidationError, TypeError, ValueError):
            if attempt < max_attempts:
                system_prompt = _RETRY_FEEDBACK + "\n" + system_prompt
                continue
            return GenerationOutcome(
                "invalid",
                None,
                attempt,
                tuple(responses),
                "response failed plan validation",
            )
        return GenerationOutcome("success", plan, attempt, tuple(responses))
    raise AssertionError("bounded generation loop exhausted")
