from pathlib import Path

import pytest

from src.specoracle.extract import parse_public_functions
from src.specoracle.generate import ollama as ollama_module
from src.specoracle.generate.generator import generate_plan
from src.specoracle.generate.ollama import OllamaProvider
from src.specoracle.harness.limits import (
    BudgetExhausted,
    ReviewBudget,
    estimated_context_units,
)
from src.specoracle.verify import mutation_runner
from src.specoracle.verify.sandbox import SandboxResult


def test_limit_checks_charge_only_started_work() -> None:
    now = [10.0]
    budget = ReviewBudget(
        clock=lambda: now[0], wall_seconds=5, sandbox_limit=3, mutant_limit=1
    )
    assert budget.start_inference(30) == 5
    with pytest.raises(BudgetExhausted, match="inference"):
        budget.start_inference(30)
    assert budget.inference_attempts == 1
    now[0] = 13.0
    assert budget.start_sandbox(30) == 2
    assert budget.start_sandbox(1, mutant=True) == 1
    with pytest.raises(BudgetExhausted, match="mutation"):
        budget.start_sandbox(30, mutant=True)
    now[0] = 15.0
    with pytest.raises(BudgetExhausted, match="deadline"):
        budget.start_sandbox(30)
    assert (budget.sandbox_starts, budget.mutations) == (2, 1)


def test_estimate_accounts_for_full_multibyte_messages_and_answer() -> None:
    assert estimated_context_units(("é", "漢", "except"), reserve=10) == 21


def test_mutation_budget_retains_resolved_outcomes(tmp_path: Path) -> None:
    implementation = tmp_path / "impl.py"
    tests = tmp_path / "pr_tests.py"
    implementation.write_text(
        "def qualifies(total):\n    return total >= 50 and total < 100\n",
        encoding="utf-8",
    )
    tests.write_text("test marker", encoding="utf-8")
    budget = ReviewBudget(mutant_limit=1)
    output = (
        'SPECORACLE_RESULT:{"collected":1,"passed":1,"assertion_failures":0,'
        '"call_errors":0,"setup_errors":0,"teardown_errors":0,"skipped":0}'
    )

    def baseline(*_args, **_kwargs) -> SandboxResult:
        return SandboxResult(0, False, output, "", 0.0, "synthetic")

    def mutant(*args, **kwargs) -> SandboxResult:
        budget.start_sandbox(10, mutant=True)
        return baseline(*args, **kwargs)

    report = mutation_runner.evaluate_mutants(
        implementation, tests, {2}, sandbox_runner=baseline, mutant_runner=mutant
    )
    assert report.baseline_error is None
    assert report.survived == 1
    assert report.unrun >= 1
    assert report.incomplete_reason == "mutation budget exhausted"


def test_remaining_timeout_shrinks_to_deadline() -> None:
    now = [100.0]
    budget = ReviewBudget(clock=lambda: now[0], wall_seconds=10)
    assert budget.remaining_timeout(30) == 10
    now[0] = 104.5
    assert budget.remaining_timeout(30) == pytest.approx(5.5)
    now[0] = 110.0
    with pytest.raises(BudgetExhausted, match="deadline"):
        budget.remaining_timeout(30)


def test_inference_deadline_blocks_provider_before_transport(monkeypatch) -> None:
    now = [0.0]
    budget = ReviewBudget(clock=lambda: now[0], wall_seconds=1.0)
    now[0] = 2.0
    provider = OllamaProvider(model="qwen3:4b", budget=budget)
    monkeypatch.setattr(
        ollama_module,
        "_resolve_installed_model",
        lambda *_args, **_kwargs: pytest.fail(
            "provider must not be contacted after the deadline"
        ),
    )
    interface = parse_public_functions(
        "def qualifies(total: int) -> bool:\n    return total >= 50\n",
        "shipping.py",
    )[0]
    outcome = generate_plan(
        "Shipping is free at 50 or more.", interface, provider, max_attempts=1
    )
    assert outcome.disposition == "budget_exhausted"
    assert outcome.plan is None
    assert outcome.attempt_count == 0
    assert budget.inference_attempts == 0
