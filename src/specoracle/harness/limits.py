"""Whole-input context estimation and sequential local review budgets."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field


class BudgetExhausted(RuntimeError):
    """A selected operation could not start within the review budget."""


@dataclass
class ReviewBudget:
    """Account for generation, sandbox starts and mutants under one deadline."""

    clock: Callable[[], float] = time.monotonic
    wall_seconds: float = 300.0
    sandbox_limit: int = 64
    mutant_limit: int = 40
    inference_limit: int = 1
    _deadline: float = field(init=False)
    sandbox_starts: int = field(default=0, init=False)
    mutations: int = field(default=0, init=False)
    inference_attempts: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self._deadline = self.clock() + self.wall_seconds

    def remaining_timeout(self, limit: float) -> float:
        remaining = self._deadline - self.clock()
        if remaining <= 0:
            raise BudgetExhausted("review deadline exhausted")
        return min(limit, remaining)

    def start_inference(self, limit: float) -> float:
        if self.inference_attempts >= self.inference_limit:
            raise BudgetExhausted("inference attempt budget exhausted")
        timeout = self.remaining_timeout(limit)
        self.inference_attempts += 1
        return timeout

    def start_sandbox(self, limit: float, *, mutant: bool = False) -> float:
        if self.sandbox_starts >= self.sandbox_limit:
            raise BudgetExhausted("sandbox start budget exhausted")
        if mutant and self.mutations >= self.mutant_limit:
            raise BudgetExhausted("mutation budget exhausted")
        timeout = self.remaining_timeout(limit)
        self.sandbox_starts += 1
        self.mutations += int(mutant)
        return timeout


def estimated_context_units(messages: Sequence[str], *, reserve: int) -> int:
    """Budget UTF-8 message bytes plus answer and framing reserve.

    This intentionally conservative estimate is not a tokenizer measurement.
    """
    return reserve + sum(len(message.encode("utf-8")) for message in messages)
