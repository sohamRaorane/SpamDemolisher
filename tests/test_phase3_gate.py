"""Phase 3 gate: package staging, multi-target coverage, and incomplete evidence."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.verify.boundary_witness import (
    BoundaryObservation,
    BoundaryWitnessCase,
    BoundaryWitnessResult,
    ObservationStatus,
    ReplayStatus,
)
from src.specoracle.verify.mutation_runner import MutantOutcome, MutationReport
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
    if not passed:
        reports["test_spec.py::test_qualifies_true_from_boundary"]["call_failure"] = (
            "assertion"
        )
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
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (MutantOutcome("L2C11:>=-to->", 2, ">=", "killed", 0.1),),
            0,
            1.0,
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


@pytest.mark.parametrize("mismatch", ["property", "boundary", None])
def test_linked_mutation_timeout_preserves_confirmed_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mismatch: str | None,
) -> None:
    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path, b_impl=_B_BUGGY)
    _mock_execution(monkeypatch, by_target={"pkg_b": mismatch != "property"})
    original_mutants = cli.evaluate_mutants
    original_witness = cli.run_boundary_witness
    mutation_calls = 0

    def mutants(*args, **kwargs):
        nonlocal mutation_calls
        mutation_calls += 1
        if mutation_calls == 1:
            return original_mutants(*args, **kwargs)
        return MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (MutantOutcome("m", 2, ">=", "timeout", 1.0),),
            0,
            None,
        )

    def witness(**kwargs):
        result = original_witness(**kwargs)
        if mismatch != "boundary" or mutation_calls != 2:
            return result
        point = BoundaryObservation(
            argument="total",
            value=50,
            expected_bool=True,
            observed_bool=False,
            status=ObservationStatus.MISMATCH,
            exit_code=0,
        )
        return replace(
            result,
            cases=(
                result.cases[0],
                BoundaryWitnessCase(
                    initial=point, replay_status=ReplayStatus.CONFIRMED, replay=point
                ),
                result.cases[2],
            ),
        )

    monkeypatch.setattr(cli, "evaluate_mutants", mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", witness)
    monkeypatch.chdir(repo)
    report = tmp_path / "timeout.md"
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
    assert "- Timeouts: 1" in md
    assert "Checks complete: **no**" in md
    assert ("**Status:** FAIL" if mismatch else "**Status:** INCOMPLETE") in md
    assert ("### R1: failed" if mismatch else "### R1: incomplete") in md
    assert capsys.readouterr().err.startswith(
        "CHECK FAILED:" if mismatch else "INCOMPLETE:"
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
            (MutantOutcome("L2C11:>=-to->", 2, ">=", "killed", 0.1),),
            0,
            1.0,
        )

    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "run_sandbox", sandbox)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "evaluate_mutants", mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", lambda **kwargs: _agreed_witness())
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


def test_multi_target_zero_mutant_claim_requires_every_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.specoracle.verify.sandbox import SandboxError

    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path)
    mutation_calls = 0

    def sandbox(*args, **kwargs):
        return SandboxResult(0, False, "", _spec_stderr(), 0.1, "specoracle-test")

    def mutants(*args, **kwargs):
        nonlocal mutation_calls
        mutation_calls += 1
        if mutation_calls == 1:
            return MutationReport(
                SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
                None,
                (),
                0,
                None,
            )
        raise SandboxError("synthetic second target mutation failure")

    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "run_sandbox", sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", lambda **kwargs: _agreed_witness())
    monkeypatch.chdir(repo)
    report = tmp_path / "multi-target-zero-mutant.md"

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
    assert "**Status:** INCOMPLETE" in markdown
    assert "Zero mutants were generated for these changed lines" not in markdown
    assert (
        "zero mutants generated for these changed lines; no mutation score" in markdown
    )
    assert (
        "mutation evaluation failed: synthetic second target mutation failure"
        in markdown
    )
    assert "- Score: not available" in markdown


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
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (MutantOutcome("L2C11:>=-to->", 2, ">=", "killed", 0.1),),
            0,
            1.0,
        )

    def fake_witness(**kwargs):
        calls.append("witness")
        plan_obj: StructuredTestPlan = kwargs["plan"]
        return _agreed_witness(threshold=plan_obj.assertion.threshold)

    monkeypatch.setattr(cli, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "evaluate_mutants", fake_mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", fake_witness)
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
    "b_impl,expected,excluded",
    [
        (
            "from pkg.common import THRESHOLD\n\n"
            "def qualifies(total: int) -> bool:\n"
            "    return total >= THRESHOLD\n\n"
            "def qualifies(total: int) -> bool:\n"
            "    return total > THRESHOLD\n",
            (
                "linked callable pkg/b/rules.py::qualifies is ambiguous in the head snapshot",
                "2 top-level definitions at lines",
            ),
            (" is absent", " unsupported signature"),
        ),
        (
            "from pkg.common import THRESHOLD\n\n"
            "def qualifies(total: int, strict: bool) -> bool:\n"
            "    return total >= THRESHOLD and strict\n",
            (
                "linked callable pkg/b/rules.py::qualifies has an unsupported signature for the approved plan",
                "approved interface requires unsupported additional arguments",
            ),
            (" is absent", " is ambiguous"),
        ),
    ],
)
def test_linked_target_rejection_reason_is_specific_and_never_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    b_impl: str,
    expected: tuple[str, ...],
    excluded: tuple[str, ...],
) -> None:
    repo, base, head, ticket, plan, req_map = _stage_repo(tmp_path, b_impl=b_impl)
    calls = _mock_execution(monkeypatch)
    monkeypatch.chdir(repo)
    report = tmp_path / "linked-rejection.md"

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

    stderr = capsys.readouterr().err
    assert code == 2
    assert calls == []
    assert not report.exists()
    for fragment in expected:
        assert fragment in stderr
    assert "absent or ambiguous" not in stderr
    for fragment in excluded:
        assert fragment not in stderr
