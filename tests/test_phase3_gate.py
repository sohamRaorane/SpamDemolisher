"""Phase 3 gate: package staging, multi-target coverage, and incomplete evidence."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.generate.generator import GenerationOutcome
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.verify.boundary_witness import (
    BoundaryObservation,
    BoundaryWitnessCase,
    BoundaryWitnessResult,
    ObservationStatus,
)
from src.specoracle.verify.mutation_runner import MutationReport
from src.specoracle.verify.sandbox import SandboxResult
from src.specoracle.verify.spec_runner import _SPEC_RESULT_PREFIX
from src.specoracle.verify.staging import (
    StagingError,
    module_index,
    validate_package_sources,
    validate_standalone_source,
)

_TICKET = (
    "For nonnegative whole-unit totals, shipping is free at 50 or more "
    "and paid below 50.\n"
    "1. Qualifies is true at 50 or more for package A and package B.\n"
    "2. Qualifies rejects negative totals (absent implementation).\n"
    "3. Qualifies is false below 50 for package B.\n"
)
_CRITERION = "Qualifies is true at 50 or more for package A and package B."
_APPROVED_PLAN = {
    "version": 1,
    "target": "qualifies",
    "criterion": _CRITERION,
    "input": {
        "kind": "integer_range",
        "argument": "total",
        "minimum": 0,
        "maximum": 100,
    },
    "assertion": {"kind": "true_at_or_above", "argument": "total", "threshold": 50},
}
_A_IMPL = (
    "from pkg.common import THRESHOLD\n\n"
    "def qualifies(total: int) -> bool:\n"
    "    return total >= THRESHOLD\n"
)
_B_OK = (
    "from pkg.common import THRESHOLD\n\n"
    "def qualifies(total: int) -> bool:\n"
    "    return total >= THRESHOLD\n"
)
_B_BUGGY = (
    "from pkg.common import THRESHOLD\n\n"
    "def qualifies(total: int) -> bool:\n"
    "    return total > THRESHOLD\n"
)
_COMMON = "THRESHOLD = 50\n"
_PR_TESTS = (
    "from pkg.a.rules import qualifies\n\n"
    "def test_examples():\n"
    "    assert qualifies(40) is False\n"
    "    assert qualifies(80) is True\n"
)


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, check=True, text=True, timeout=20
    )
    return r.stdout.strip()


def _spec_stderr(passed: bool = True) -> str:
    reports = {
        "test_spec.py::test_qualifies_true_from_boundary": {
            "setup": "passed",
            "call": "passed" if passed else "failed",
            "teardown": "passed",
        },
        "test_spec.py::test_qualifies_false_below_boundary": {
            "setup": "passed",
            "call": "passed",
            "teardown": "passed",
        },
    }
    return _SPEC_RESULT_PREFIX + json.dumps(reports, sort_keys=True)


def _agreed_witness(**kwargs: object) -> BoundaryWitnessResult:
    threshold = int(kwargs.get("threshold", 50))
    return BoundaryWitnessResult(
        target="qualifies",
        argument="total",
        threshold=threshold,
        minimum=0,
        maximum=100,
        cases=tuple(
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=v,
                    expected_bool=v >= threshold,
                    status=ObservationStatus.MATCH,
                    observed_bool=v >= threshold,
                    exit_code=0,
                )
            )
            for v in (threshold - 1, threshold, threshold + 1)
        ),
    )


def _mock_execution(
    monkeypatch: pytest.MonkeyPatch, *, by_target: dict[str, bool] | None = None
) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    by_target = by_target or {}

    def fake_sandbox(*args, **kwargs):
        files = kwargs.get("files") or {}
        spec = files.get("test_spec.py", "")
        spec_src = (
            spec.read_text(encoding="utf-8") if isinstance(spec, Path) else str(spec)
        )
        target = "pkg_b" if "pkg.b.rules" in spec_src else "pkg_a"
        passed = by_target.get(target, True)
        calls.append(f"sandbox:{target}:{passed}")
        return SandboxResult(
            0 if passed else 1,
            False,
            "",
            _spec_stderr(passed=passed),
            0.1,
            "specoracle-test",
        )

    def fake_mutants(*args, **kwargs):
        calls.append("mutation")
        return MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"), None, (), 0, 1.0
        )

    def fake_witness(**kwargs):
        calls.append("witness")
        plan: StructuredTestPlan = kwargs["plan"]
        return _agreed_witness(threshold=plan.assertion.threshold)

    monkeypatch.setattr(cli, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", fake_mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", fake_witness)
    return calls


def _stage_repo(
    tmp_path: Path, *, b_impl: str = _B_OK
) -> tuple[Path, str, str, Path, Path, Path]:
    repo = tmp_path / "repo"
    for pkg in ("pkg", "pkg/a", "pkg/b"):
        (repo / pkg).mkdir(parents=True)
        (repo / pkg / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "common.py").write_text(_COMMON, encoding="utf-8")
    (repo / "pkg" / "a" / "rules.py").write_text(_A_IMPL, encoding="utf-8")
    (repo / "pkg" / "b" / "rules.py").write_text(
        "def qualifies(total: int) -> bool:\n    return total >= 100\n",
        encoding="utf-8",
    )
    (repo / "pr_tests.py").write_text(_PR_TESTS, encoding="utf-8")
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    # change both implementations (keep semantics for A, buggy for B) so head diff contains changed lines
    (repo / "pkg" / "a" / "rules.py").write_text(
        "from pkg.common import THRESHOLD\n\n"
        "def qualifies(total: int) -> bool:\n"
        "    value = total >= THRESHOLD\n"
        "    return value\n",
        encoding="utf-8",
    )
    (repo / "pkg" / "b" / "rules.py").write_text(b_impl, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "head")
    head_sha = _git(repo, "rev-parse", "HEAD")

    reviewer = tmp_path / "reviewer"
    reviewer.mkdir()
    ticket = reviewer / "ticket.md"
    ticket.write_text(_TICKET, encoding="utf-8")
    plan = reviewer / "approved_plan.json"
    plan.write_text(json.dumps(_APPROVED_PLAN), encoding="utf-8")
    req_map = reviewer / "requirement_map.json"
    req_map.write_text(
        json.dumps(
            {
                "version": 1,
                "links": [
                    {
                        "requirement_id": "R1",
                        "path": "pkg/a/rules.py",
                        "qualified_name": "qualifies",
                    },
                    {
                        "requirement_id": "R1",
                        "path": "pkg/b/rules.py",
                        "qualified_name": "qualifies",
                    },
                    {
                        "requirement_id": "R2",
                        "path": "pkg/a/rules.py",
                        "qualified_name": "missing_impl",
                    },
                    {
                        "requirement_id": "R3",
                        "path": "pkg/b/rules.py",
                        "qualified_name": "qualifies",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return repo, base_sha, head_sha, ticket, plan, req_map


def _stage_repo_three_callables(
    tmp_path: Path,
    *,
    delete_primary_only: bool = False,
    reuse_primary_contract: bool = False,
) -> tuple[Path, str, str, Path, Path, Path, Path, Path]:
    repo = tmp_path / "three-callables"
    for package in ("pkg",):
        (repo / package).mkdir(parents=True)
        (repo / package / "__init__.py").write_text("", encoding="utf-8")
    base_shipping = (
        "def shipping_cost(weight_kg: int) -> bool:\n"
        "    if weight_kg < 0:\n"
        "        return False\n"
        "    return weight_kg >= 6\n\n"
        if delete_primary_only
        else "def shipping_cost(weight_kg: int) -> bool:\n    return weight_kg >= 0\n\n"
    )
    head_shipping = (
        "def shipping_cost(weight_kg: int) -> bool:\n    return weight_kg >= 6\n\n"
    )
    discount_argument = "weight_kg" if reuse_primary_contract else "total_cents"
    (repo / "pkg" / "pricing.py").write_text(
        base_shipping
        + f"def discount_rate({discount_argument}: int) -> bool:\n"
        + f"    return {discount_argument} >= 0\n",
        encoding="utf-8",
    )
    (repo / "pkg" / "eligibility.py").write_text(
        "def is_eligible(age: int) -> bool:\n    return age >= 0\n",
        encoding="utf-8",
    )
    (repo / "pr_tests.py").write_text(
        "from pkg.pricing import shipping_cost\n\n"
        "def test_shipping_examples():\n"
        "    assert shipping_cost(8) is True\n",
        encoding="utf-8",
    )
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")
    (repo / "pkg" / "pricing.py").write_text(
        head_shipping
        + f"def discount_rate({discount_argument}: int) -> bool:\n"
        + f"    return {discount_argument} >= 5000\n",
        encoding="utf-8",
    )
    (repo / "pkg" / "eligibility.py").write_text(
        "def is_eligible(age: int) -> bool:\n    return age >= 18\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "head")
    head_sha = _git(repo, "rev-parse", "HEAD")

    reviewer = tmp_path / "three-callable-reviewer"
    reviewer.mkdir()
    ticket = reviewer / "ticket.md"
    criteria = (
        "Shipping cost is paid at or above 6 kg.",
        "Discount rate applies at 5000 cents or more.",
        "Eligibility begins inclusively at age 18.",
    )
    ticket.write_text("\n".join(f"{i}. {text}" for i, text in enumerate(criteria, 1)))

    def save_plan(
        filename: str,
        target: str,
        argument: str,
        maximum: int,
        threshold: int,
        criterion: str,
    ) -> Path:
        path = reviewer / filename
        path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "target": target,
                    "criterion": criterion,
                    "input": {
                        "kind": "integer_range",
                        "argument": argument,
                        "minimum": 0,
                        "maximum": maximum,
                    },
                    "assertion": {
                        "kind": "true_at_or_above",
                        "argument": argument,
                        "threshold": threshold,
                    },
                }
            ),
            encoding="utf-8",
        )
        return path

    primary_plan = save_plan(
        "shipping-plan.json", "shipping_cost", "weight_kg", 20, 6, criteria[0]
    )
    discount_plan = save_plan(
        "discount-plan.json",
        "discount_rate",
        discount_argument,
        20000,
        5000,
        criteria[1],
    )
    eligibility_plan = save_plan(
        "eligibility-plan.json", "is_eligible", "age", 100, 18, criteria[2]
    )
    requirement_map = reviewer / "requirement-map.json"
    requirement_map.write_text(
        json.dumps(
            {
                "version": 1,
                "links": [
                    {
                        "requirement_id": "R1",
                        "path": "pkg/pricing.py",
                        "qualified_name": "shipping_cost",
                    },
                    {
                        "requirement_id": "R2",
                        "path": "pkg/pricing.py",
                        "qualified_name": "discount_rate",
                    },
                    {
                        "requirement_id": "R3",
                        "path": "pkg/eligibility.py",
                        "qualified_name": "is_eligible",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return (
        repo,
        base_sha,
        head_sha,
        ticket,
        requirement_map,
        primary_plan,
        discount_plan,
        eligibility_plan,
    )


def test_phase3_gate_multi_target_same_name_spanning_absent_and_contradiction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path, b_impl=_B_BUGGY)
    calls = _mock_execution(monkeypatch, by_target={"pkg_a": True, "pkg_b": False})
    monkeypatch.chdir(repo)
    report = tmp_path / "report.md"

    code = cli.main(
        [
            "check",
            "--base",
            base,
            "--head",
            head,
            "--case-dir",
            str(repo),
            "--implementation",
            "pkg/a/rules.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket),
            "--approved-plan",
            str(plan),
            "--requirement-map",
            str(req_map),
            "--replay-approved-plan",
            "--report",
            str(report),
        ]
    )

    assert code == 1
    md = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in md or "**Status:** FAIL" in md
    assert "Coverage complete: no" in md
    assert "## Requirement coverage" in md
    # spanning clause links both same-name callables
    assert "`pkg/a/rules.py::qualifies`" in md
    assert "`pkg/b/rules.py::qualifies`" in md
    # absent implementation preserved
    assert "Missing links: `pkg/a/rules.py::missing_impl`" in md
    # contradictory/failing clause is reported (R3 linked to buggy b target)
    assert "### R3:" in md
    assert "failed" in md.lower()
    assert "### R1: failed" in md
    assert "### R3: linked_not_executed" in md
    # counts reconcile to original ticket
    assert "- Clauses: 3" in md
    assert "R1" in md and "R2" in md and "R3" in md
    # both targets executed (multi-target)
    assert any(c.startswith("sandbox:pkg_a:") for c in calls)
    assert any(c.startswith("sandbox:pkg_b:") for c in calls)


def test_package_staging_rejects_unsupported_dependency_layouts() -> None:
    with pytest.raises(StagingError, match="unsupported dependency requests"):
        validate_package_sources(
            {
                "pkg/__init__.py": "",
                "pkg/mod.py": "import requests\n\ndef f():\n    return 1\n",
            }
        )
    with pytest.raises(StagingError, match="unsupported dynamic import"):
        validate_package_sources(
            {
                "pkg/__init__.py": "",
                "pkg/mod.py": "def f():\n    return __import__('os')\n",
            }
        )
    with pytest.raises(StagingError, match="ambiguous module name|ambiguous"):
        module_index({"pkg/mod.py": "", "pkg/mod/__init__.py": ""})
    with pytest.raises(StagingError, match="relative import escapes"):
        validate_package_sources(
            {
                "pkg/__init__.py": "",
                "pkg/mod.py": "from ..x import y\n",
            }
        )


def test_multi_target_runtime_error_keeps_prior_target_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.specoracle.verify.sandbox import SandboxError

    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path)
    calls = 0

    def sandbox(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise SandboxError("synthetic second target failure")
        return SandboxResult(0, False, "", _spec_stderr(), 0.1, "specoracle-test")

    def mutants(*args, **kwargs):
        return MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (),
            0,
            1.0,
        )

    monkeypatch.setattr(cli, "run_sandbox", sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", lambda **kwargs: _agreed_witness())
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.chdir(repo)
    report = tmp_path / "report.md"

    code = cli.main(
        [
            "check",
            "--base",
            base,
            "--head",
            head,
            "--case-dir",
            str(repo),
            "--implementation",
            "pkg/a/rules.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket),
            "--approved-plan",
            str(plan),
            "--requirement-map",
            str(req_map),
            "--replay-approved-plan",
            "--report",
            str(report),
        ]
    )

    markdown = report.read_text(encoding="utf-8")
    assert code == 1
    assert "pkg/a/rules.py::qualifies" in markdown
    assert "pkg/b/rules.py::qualifies" in markdown
    assert "requirement R1 has incomplete execution evidence" in markdown


def test_mapped_multi_target_check_replays_in_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker_executable = shutil.which("docker")
    if docker_executable is None:
        pytest.skip("Docker CLI is unavailable")
    engine = subprocess.run(
        [docker_executable, "info"], capture_output=True, timeout=10, check=False
    )
    image = subprocess.run(
        [
            docker_executable,
            "image",
            "inspect",
            "specoracle-boundary-eligibility:latest",
        ],
        capture_output=True,
        timeout=10,
        check=False,
    )
    if engine.returncode or image.returncode:
        pytest.skip("Docker engine or Phase 3 replay image is unavailable")

    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path)
    monkeypatch.chdir(repo)
    report = tmp_path / "docker-report.md"
    code = cli.main(
        [
            "check",
            "--base",
            base,
            "--head",
            head,
            "--case-dir",
            str(repo),
            "--implementation",
            "pkg/a/rules.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket),
            "--approved-plan",
            str(plan),
            "--requirement-map",
            str(req_map),
            "--replay-approved-plan",
            "--image",
            "specoracle-boundary-eligibility:latest",
            "--report",
            str(report),
        ]
    )

    markdown = report.read_text(encoding="utf-8")
    assert code == 1  # R2 and R3 intentionally have no evidence from this plan.
    assert "### R1: executed" in markdown
    assert "### R2: unmatched" in markdown
    assert "### R3: linked_not_executed" in markdown


def test_flat_layout_rejects_local_imports() -> None:
    with pytest.raises(
        StagingError, match="unsupported relative import|unsupported dependency"
    ):
        validate_standalone_source("from .util import x\n")


def test_skipped_expected_test_marks_review_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path, b_impl=_B_OK)
    # only link R1 to pkg_a to isolate the skip behavior
    req_map.write_text(
        json.dumps(
            {
                "version": 1,
                "links": [
                    {
                        "requirement_id": "R1",
                        "path": "pkg/a/rules.py",
                        "qualified_name": "qualifies",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    calls: list[str] = []

    def fake_sandbox(*args, **kwargs):
        calls.append("sandbox")
        # missing one expected test report -> incomplete
        reports = {
            "test_spec.py::test_qualifies_true_from_boundary": {
                "setup": "passed",
                "call": "passed",
                "teardown": "passed",
            }
            # false_below_boundary intentionally missing/skipped by omission
        }
        return SandboxResult(
            0,
            False,
            "",
            _SPEC_RESULT_PREFIX + json.dumps(reports, sort_keys=True),
            0.1,
            "specoracle-test",
        )

    def fake_mutants(*args, **kwargs):
        calls.append("mutation")
        return MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"), None, (), 0, 1.0
        )

    def fake_witness(**kwargs):
        calls.append("witness")
        plan_obj: StructuredTestPlan = kwargs["plan"]
        return _agreed_witness(threshold=plan_obj.assertion.threshold)

    monkeypatch.setattr(cli, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", fake_mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", fake_witness)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.chdir(repo)
    report = tmp_path / "report.md"

    code = cli.main(
        [
            "check",
            "--base",
            base,
            "--head",
            head,
            "--case-dir",
            str(repo),
            "--implementation",
            "pkg/a/rules.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket),
            "--approved-plan",
            str(plan),
            "--requirement-map",
            str(req_map),
            "--replay-approved-plan",
            "--report",
            str(report),
        ]
    )

    assert code == 1
    md = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in md
    assert "Checks complete: **no**" in md
    assert "skipped, missing, or did not complete cleanly" in md


@pytest.mark.parametrize(
    (
        "live",
        "swap_linked_criteria",
        "delete_primary_only",
        "reuse_primary_contract",
        "malformed_discount_plan",
        "missing_discount_plan",
        "wrong_primary_target",
    ),
    [
        (False, False, False, False, False, False, False),
        (True, False, False, False, False, False, False),
        (False, True, False, False, False, False, False),
        (False, False, True, False, False, False, False),
        (False, False, False, True, False, False, False),
        (False, False, False, False, True, False, False),
        (False, False, False, False, False, True, False),
        (False, False, False, False, False, False, True),
    ],
)
def test_three_callable_plans_use_target_witnesses_and_mutation_lines(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live: bool,
    swap_linked_criteria: bool,
    delete_primary_only: bool,
    reuse_primary_contract: bool,
    malformed_discount_plan: bool,
    missing_discount_plan: bool,
    wrong_primary_target: bool,
) -> None:
    from src.specoracle.verify import boundary_witness

    (
        repo,
        base,
        head,
        ticket,
        requirement_map,
        shipping_plan,
        discount_plan,
        eligibility_plan,
    ) = _stage_repo_three_callables(
        tmp_path,
        delete_primary_only=delete_primary_only,
        reuse_primary_contract=reuse_primary_contract,
    )
    if swap_linked_criteria:
        discount_data = json.loads(discount_plan.read_text(encoding="utf-8"))
        eligibility_data = json.loads(eligibility_plan.read_text(encoding="utf-8"))
        discount_data["criterion"] = "Eligibility begins inclusively at age 18."
        eligibility_data["criterion"] = "Discount rate applies at 5000 cents or more."
        discount_plan.write_text(json.dumps(discount_data), encoding="utf-8")
        eligibility_plan.write_text(json.dumps(eligibility_data), encoding="utf-8")
    if malformed_discount_plan:
        discount_plan.write_text("{", encoding="utf-8")
    if missing_discount_plan:
        discount_plan.unlink()
    if wrong_primary_target:
        primary_data = json.loads(shipping_plan.read_text(encoding="utf-8"))
        primary_data["target"] = "different_valid_callable"
        shipping_plan.write_text(json.dumps(primary_data), encoding="utf-8")
    approved_by_name = {
        "shipping_cost": StructuredTestPlan.from_json(
            shipping_plan.read_text(encoding="utf-8")
        ),
        "is_eligible": StructuredTestPlan.from_json(
            eligibility_plan.read_text(encoding="utf-8")
        ),
    }
    if not malformed_discount_plan and not missing_discount_plan:
        approved_by_name["discount_rate"] = StructuredTestPlan.from_json(
            discount_plan.read_text(encoding="utf-8")
        )
    generation_calls: list[str] = []
    witness_calls: list[tuple[str, str]] = []
    mutation_runs: list[tuple[str, frozenset[int]]] = []

    def fake_sandbox(command, *, files, source_root, image, limits, **kwargs):
        spec_source = files["test_spec.py"].read_text(encoding="utf-8")
        tree = ast.parse(spec_source)
        reports = {
            f"test_spec.py::{node.name}": {
                "setup": "passed",
                "call": "passed",
                "teardown": "passed",
            }
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        }
        return SandboxResult(
            0,
            False,
            "",
            _SPEC_RESULT_PREFIX + json.dumps(reports, sort_keys=True),
            0.1,
            "specoracle-test",
        )

    def fake_mutants(implementation, tests, changed_lines, **kwargs):
        mutation_runs.append(
            (
                implementation.read_text(encoding="utf-8"),
                frozenset(changed_lines),
            )
        )
        return MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (),
            0,
            1.0,
        )

    def matching_point(*, target, argument, value, expected_bool, **kwargs):
        witness_calls.append((target, argument))
        return BoundaryObservation(
            argument=argument,
            value=value,
            expected_bool=expected_bool,
            status=ObservationStatus.MATCH,
            observed_bool=expected_bool,
            exit_code=0,
        )

    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", fake_mutants)
    monkeypatch.setattr(boundary_witness, "_run_single_point", matching_point)
    if live:

        def fake_generate(ticket_text, approved_interface, provider, **kwargs):
            generation_calls.append(approved_interface.name)
            return GenerationOutcome(
                "success", approved_by_name[approved_interface.name], 1, ()
            )

        monkeypatch.setattr(cli, "generate_plan", fake_generate)
    monkeypatch.chdir(repo)
    report = tmp_path / "three-callable-report.md"

    command = [
        "check",
        "--base",
        base,
        "--head",
        head,
        "--case-dir",
        str(repo),
        "--implementation",
        "pkg/pricing.py",
        "--tests",
        "pr_tests.py",
        "--target",
        "shipping_cost",
        "--local-ticket",
        str(ticket),
        "--approved-plan",
        str(shipping_plan),
    ]
    if not reuse_primary_contract or malformed_discount_plan or missing_discount_plan:
        command.extend(
            [
                "--approved-target-plan",
                f"pkg/pricing.py::discount_rate={discount_plan}",
            ]
        )
    command.extend(
        [
            "--approved-target-plan",
            f"pkg/eligibility.py::is_eligible={eligibility_plan}",
            "--requirement-map",
            str(requirement_map),
            "--report",
            str(report),
        ]
    )
    command.extend(
        ["--local-model", "fixture-model"] if live else ["--replay-approved-plan"]
    )
    code = cli.main(command)

    markdown = report.read_text(encoding="utf-8")
    if swap_linked_criteria:
        assert code == 1
        assert "**Status:** INCOMPLETE" in markdown
        assert "**Target status:** PASS" in markdown
        assert "### R2: linked_not_executed" in markdown
        assert "### R3: linked_not_executed" in markdown
    elif delete_primary_only:
        assert code == 1
        assert "**Status:** INCOMPLETE" in markdown
        assert "**Target status:** INCOMPLETE" in markdown
        assert (
            "mutation evidence is incomplete because deleted callable lines" in markdown
        )
    elif reuse_primary_contract:
        assert code == 1
        assert "**Status:** INCOMPLETE" in markdown
        assert "**Target status:** PASS" in markdown
        assert "### R2: linked_not_executed" in markdown
    elif malformed_discount_plan or missing_discount_plan:
        assert code == 1
        assert "**Status:** INCOMPLETE" in markdown
        assert "**Target status:** PASS" in markdown
        assert "### R2: linked_not_executed" in markdown
        assert (
            "pkg/pricing.py::discount_rate: target preparation incomplete" in markdown
        )
    elif wrong_primary_target:
        assert code == 1
        assert "**Status:** INCOMPLETE" in markdown
        assert "**Target status:** INCOMPLETE" in markdown
        assert (
            "pkg/pricing.py::shipping_cost: target preparation incomplete" in markdown
        )
        assert "discount_rate" in markdown
    else:
        assert code == 2
        assert "**Status:** WARN" in markdown
        assert "**Target status:** PASS" in markdown
    expected_witnesses = {
        ("is_eligible", "age"),
    }
    if not wrong_primary_target:
        expected_witnesses.add(("shipping_cost", "weight_kg"))
    if not malformed_discount_plan and not missing_discount_plan:
        expected_witnesses.add(
            (
                "discount_rate",
                "weight_kg" if reuse_primary_contract else "total_cents",
            )
        )
    assert set(witness_calls) == expected_witnesses
    if live:
        assert generation_calls == ["shipping_cost", "discount_rate", "is_eligible"]
    pricing_mutations = [
        changed_lines
        for source, changed_lines in mutation_runs
        if "def shipping_cost" in source and "def discount_rate" in source
    ]
    if malformed_discount_plan or missing_discount_plan:
        assert len(pricing_mutations) == 1
        assert pricing_mutations[0] == frozenset({2})
    elif wrong_primary_target:
        assert len(pricing_mutations) == 1
        assert pricing_mutations[0] == frozenset({5})
    elif delete_primary_only:
        assert len(pricing_mutations) == 2
        assert frozenset() in pricing_mutations
        assert any(pricing_mutations)
    else:
        assert set(pricing_mutations) == {frozenset({2}), frozenset({5})}


@pytest.mark.parametrize("missing_plan", [False, True])
def test_report_path_cannot_overwrite_linked_approved_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing_plan: bool
) -> None:
    (
        repo,
        base,
        head,
        ticket,
        requirement_map,
        shipping_plan,
        discount_plan,
        eligibility_plan,
    ) = _stage_repo_three_callables(tmp_path)
    original_plan = discount_plan.read_bytes()
    if missing_plan:
        discount_plan.unlink()
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "check",
            "--base",
            base,
            "--head",
            head,
            "--case-dir",
            str(repo),
            "--implementation",
            "pkg/pricing.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "shipping_cost",
            "--local-ticket",
            str(ticket),
            "--approved-plan",
            str(shipping_plan),
            "--approved-target-plan",
            f"pkg/pricing.py::discount_rate={discount_plan}",
            "--approved-target-plan",
            f"pkg/eligibility.py::is_eligible={eligibility_plan}",
            "--requirement-map",
            str(requirement_map),
            "--replay-approved-plan",
            "--report",
            str(discount_plan),
        ]
    )

    assert code == 1
    if missing_plan:
        assert not discount_plan.exists()
    else:
        assert discount_plan.read_bytes() == original_plan
