from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.generate.provider import ProviderError, ProviderResponse
from src.specoracle.harness.coordinator import StageResult, VerificationResult
from src.specoracle.verify.boundary_witness import (
    BoundaryObservation,
    BoundaryWitnessCase,
    BoundaryWitnessResult,
    ObservationStatus,
    ReplayStatus,
)
from src.specoracle.verify.mutation_runner import MutantOutcome, MutationReport
from src.specoracle.verify.sandbox import SandboxError, SandboxLimits, SandboxResult
from src.specoracle.verify.spec_runner import _SPEC_RESULT_PREFIX

_TICKET = (
    "For nonnegative whole-unit totals, shipping is free at 50 or more "
    "and paid below 50.\n"
)
_CRITERION = "shipping is free at 50 or more and paid below 50"
_BASE_IMPL = (
    "def qualifies(total: int) -> bool:\n"
    '    """Return whether an order qualifies for free shipping."""\n'
    "    return total >= 100\n"
)
_BUGGY_IMPL = (
    "def qualifies(total: int) -> bool:\n"
    '    """Return whether an order qualifies for free shipping."""\n'
    "    body_marker = 'IMPL_BODY_SECRET_MARKER'\n"
    "    _ = body_marker\n"
    "    return total > 50\n"
)
_CORRECTED_IMPL = (
    "def qualifies(total: int) -> bool:\n"
    '    """Return whether an order qualifies for free shipping."""\n'
    "    return total >= 50\n"
)
_PR_TESTS = (
    "from impl import qualifies\n\n"
    "PR_TEST_MARKER = 'PR_TESTS_SECRET_MARKER'\n\n"
    "def test_examples():\n"
    "    assert qualifies(40) is False\n"
    "    assert qualifies(80) is True\n"
)
_APPROVED_PLAN_DICT = {
    "version": 1,
    "target": "qualifies",
    "criterion": _CRITERION,
    "input": {
        "kind": "integer_range",
        "argument": "total",
        "minimum": 0,
        "maximum": 1000,
    },
    "assertion": {
        "kind": "true_at_or_above",
        "argument": "total",
        "threshold": 50,
    },
}


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        check=True,
        text=True,
        timeout=20,
    )
    return completed.stdout.strip()


def _spec_stderr(target: str = "qualifies", *, passed: bool = True) -> str:
    reports = {
        f"test_spec.py::test_{target}_true_from_boundary": {
            "setup": "passed",
            "call": "passed" if passed else "failed",
            "teardown": "passed",
        },
        f"test_spec.py::test_{target}_false_below_boundary": {
            "setup": "passed",
            "call": "passed",
            "teardown": "passed",
        },
    }
    return _SPEC_RESULT_PREFIX + json.dumps(reports, sort_keys=True)


def _stage_repo(
    tmp_path: Path,
    *,
    head_impl: str = _BUGGY_IMPL,
    conflict_ticket: bytes = b"HEAD_TICKET_CONFLICT: shipping is free at 51 or more.\n",
    conflict_plan: bytes = b"{INVALID JSON HEAD PLAN_CONFLICT",
) -> tuple[Path, str, str, Path, Path]:
    repo = tmp_path / "repo"
    case = repo / "case"
    case.mkdir(parents=True)
    (case / "shipping.py").write_text(_BASE_IMPL, encoding="utf-8")
    (case / "pr_tests.py").write_text(_PR_TESTS, encoding="utf-8")

    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "specoracle@example.invalid")
    _git(repo, "config", "user.name", "SpecOracle tests")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    (case / "shipping.py").write_text(head_impl, encoding="utf-8")
    (case / "ticket.md").write_bytes(conflict_ticket)
    (case / "spec_plan.json").write_bytes(conflict_plan)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "head")
    head_sha = _git(repo, "rev-parse", "HEAD")

    reviewer = tmp_path / "reviewer"
    reviewer.mkdir()
    ticket_path = reviewer / "ticket.md"
    ticket_path.write_bytes(_TICKET.encode("utf-8"))
    plan_path = reviewer / "approved_plan.json"
    plan_path.write_bytes(json.dumps(_APPROVED_PLAN_DICT).encode("utf-8"))
    return repo, base_sha, head_sha, ticket_path, plan_path


def _agreed_witness(
    *,
    target: str = "qualifies",
    argument: str = "total",
    threshold: int = 50,
    minimum: int = 0,
    maximum: int = 1000,
) -> BoundaryWitnessResult:
    cases = tuple(
        BoundaryWitnessCase(
            initial=BoundaryObservation(
                argument=argument,
                value=value,
                expected_bool=value >= threshold,
                status=ObservationStatus.MATCH,
                observed_bool=value >= threshold,
                exit_code=0,
            )
        )
        for value in (threshold - 1, threshold, threshold + 1)
        if minimum <= value <= maximum
    )
    return BoundaryWitnessResult(
        target=target,
        argument=argument,
        threshold=threshold,
        minimum=minimum,
        maximum=maximum,
        cases=cases,
    )


def _mock_execution(
    monkeypatch: pytest.MonkeyPatch,
    *,
    spec_passed: bool = True,
    witness_result: BoundaryWitnessResult | None = None,
    witness_error: Exception | None = None,
    mutation_survived: int = 0,
) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)

    def fake_sandbox(*args, **kwargs) -> SandboxResult:
        calls.append("sandbox")
        return SandboxResult(
            exit_code=0 if spec_passed else 1,
            timed_out=False,
            stdout="",
            stderr=_spec_stderr(passed=spec_passed),
            duration_seconds=0.1,
            container_name="specoracle-test",
        )

    def fake_mutants(*args, **kwargs) -> MutationReport:
        calls.append("mutation")
        baseline = SandboxResult(0, False, "1 passed", "", 0.1, "baseline")
        outcomes = tuple(
            MutantOutcome(
                mutation_id=f"m{i}",
                line=4,
                description="flip comparison",
                status="survived",
                duration_seconds=0.1,
            )
            for i in range(mutation_survived)
        )
        score = 0.0 if mutation_survived else 1.0
        return MutationReport(
            baseline=baseline,
            baseline_error=None,
            outcomes=outcomes,
            unrun=0,
            score=score,
        )

    def fake_witness(**kwargs) -> BoundaryWitnessResult:
        calls.append("witness")
        if witness_error is not None:
            raise witness_error
        if witness_result is not None:
            return witness_result
        plan: StructuredTestPlan = kwargs["plan"]
        return _agreed_witness(
            target=plan.target,
            argument=plan.input_strategy.argument,
            threshold=plan.assertion.threshold,
            minimum=plan.input_strategy.minimum,
            maximum=plan.input_strategy.maximum,
        )

    monkeypatch.setattr(cli, "run_sandbox", fake_sandbox)
    monkeypatch.setattr(cli, "evaluate_mutants", fake_mutants)
    monkeypatch.setattr(cli, "run_boundary_witness", fake_witness)
    return calls


def _extract_json_block(markdown: str) -> str:
    start = markdown.index("```json\n") + len("```json\n")
    end = markdown.index("\n```", start)
    return markdown[start:end]


def test_local_live_allowlisted_request_ignores_conflicts_and_records_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    captured: list[tuple[str, str]] = []
    created_models: list[str | None] = []

    class FakeOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model
            created_models.append(model)

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            captured.append((system_prompt, user_json))
            return ProviderResponse(
                text=json.dumps(_APPROVED_PLAN_DICT),
                input_tokens=42,
                output_tokens=18,
                latency_seconds=0.25,
                model="qwen3:4b@sha256:deadbeef",
            )

        def __call__(self, system_prompt: str, user_json: str) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", FakeOllama)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 2
    assert exec_calls == ["sandbox", "mutation", "witness"]
    assert created_models == ["qwen3:4b"]
    assert len(captured) == 1

    system_prompt, user_json = captured[0]
    payload = json.loads(user_json)
    assert set(payload) == {"ticket", "interface"}
    assert set(payload["interface"]) == {"name", "signature", "docstring"}
    assert payload["ticket"] == _TICKET
    assert payload["interface"]["name"] == "qualifies"

    combined = system_prompt + "\n" + user_json
    for forbidden in (
        "IMPL_BODY_SECRET_MARKER",
        "PR_TESTS_SECRET_MARKER",
        "HEAD_TICKET_CONFLICT",
        "HEAD PLAN_CONFLICT",
    ):
        assert forbidden not in combined

    report = report_path.read_text(encoding="utf-8")
    lines = report.splitlines()
    assert lines[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** WARN",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** PASS",
    ]
    expected_digest = f"sha256:{hashlib.sha256(_TICKET.encode('utf-8')).hexdigest()}"
    assert base_sha in report
    assert expected_digest in report
    assert "qwen3:4b@sha256:deadbeef" in report
    assert "local-reviewer-file" in report
    assert "local-model-confirmed" in report
    assert "Input tokens: 42" in report
    assert "Output tokens: 18" in report
    assert "Cache: miss" in report

    copied_json = _extract_json_block(report)
    reloaded = StructuredTestPlan.from_json(copied_json)
    assert reloaded == StructuredTestPlan.from_mapping(_APPROVED_PLAN_DICT)


@pytest.mark.parametrize(
    ("candidate_override", "expected_reason"),
    [
        (
            {
                **_APPROVED_PLAN_DICT,
                "assertion": {
                    "kind": "true_at_or_above",
                    "argument": "total",
                    "threshold": 51,
                },
            },
            "unconfirmed",
        ),
        (
            {
                **_APPROVED_PLAN_DICT,
                "input": {
                    "kind": "integer_range",
                    "argument": "total",
                    "minimum": 0,
                    "maximum": 1001,
                },
            },
            "unconfirmed",
        ),
        (
            {
                **_APPROVED_PLAN_DICT,
                "criterion": "not present verbatim in ticket",
            },
            "invalid",
        ),
        ({"unsupported": True}, "unsupported"),
    ],
)
def test_local_live_rejects_bad_or_unconfirmed_plans_before_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    candidate_override: dict[str, object],
    expected_reason: str,
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(monkeypatch)

    class FakeOllama:
        model = "qwen3:4b"

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            return ProviderResponse(
                text=json.dumps(candidate_override),
                input_tokens=10,
                output_tokens=10,
                latency_seconds=0.1,
                model="qwen3:4b@sha256:abc",
            )

    monkeypatch.setattr(cli, "OllamaProvider", FakeOllama)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == []
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert f"Plan outcome: `{expected_reason}`" in report
    assert "## Accepted plan" not in report


def test_local_live_accepts_narrower_sampling_bounds_within_approved_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    narrower = {
        **_APPROVED_PLAN_DICT,
        "input": {
            "kind": "integer_range",
            "argument": "total",
            "minimum": 10,
            "maximum": 100,
        },
    }

    class FakeOllama:
        model = "qwen3:4b"

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            return ProviderResponse(
                text=json.dumps(narrower),
                input_tokens=12,
                output_tokens=14,
                latency_seconds=0.1,
                model="qwen3:4b@sha256:abc",
            )

    monkeypatch.setattr(cli, "OllamaProvider", FakeOllama)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 2
    assert exec_calls == ["sandbox", "mutation", "witness"]
    accepted = json.loads(_extract_json_block(report_path.read_text(encoding="utf-8")))
    assert accepted["input"]["minimum"] == 10
    assert accepted["input"]["maximum"] == 100


def test_local_live_provider_unavailable_is_distinct_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(monkeypatch)

    class UnavailableOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            raise ProviderError("provider request failed")

    monkeypatch.setattr(cli, "OllamaProvider", UnavailableOllama)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--local-model",
            "qwen3:8b",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == []
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "Plan outcome: `provider_error`" in report
    assert "unavailable or failed (provider_error)" in report


def test_replay_approved_plan_makes_no_model_call_and_reuses_saved_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("OllamaProvider must not be called in replay mode")

    monkeypatch.setattr(cli, "OllamaProvider", fail_if_called)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "replay_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 2
    assert exec_calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** WARN" in report
    assert "Mode: reviewer-approved plan replay" in report
    assert "Provider calls: 0" in report
    assert "Plan source: `approved-plan-replay`" in report
    assert "Plan outcome: `replayed`" in report
    assert "Generation attempts: 0" in report
    reloaded = StructuredTestPlan.from_json(_extract_json_block(report))
    assert reloaded == StructuredTestPlan.from_mapping(_APPROVED_PLAN_DICT)


@pytest.mark.parametrize(
    "extra_flags",
    [
        ["--local-ticket", "missing.md"],
        ["--approved-plan", "missing.json"],
        ["--replay-approved-plan"],
        ["--local-model", "qwen3:4b"],
    ],
)
def test_invalid_local_flag_combinations_fail_closed(
    tmp_path: Path, extra_flags: list[str]
) -> None:
    report_path = tmp_path / "report.md"
    exit_code = cli.main(
        [
            "check",
            "--base",
            "HEAD",
            "--head",
            "HEAD",
            *extra_flags,
            "--report",
            str(report_path),
        ]
    )
    assert exit_code == 2


def test_local_model_rejected_in_replay_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"
    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--local-model",
            "qwen3:4b",
            "--report",
            str(report_path),
        ]
    )
    assert exit_code == 2


def test_reviewer_files_must_be_outside_checkout_and_regular_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    # Inside checkout
    inside_ticket = repo / "case" / "ticket.md"
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--local-ticket",
                str(inside_ticket),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )

    # Directory instead of regular file
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--local-ticket",
                str(ticket_path.parent),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )

    # Invalid UTF-8
    bad_utf8 = tmp_path / "bad_ticket.md"
    bad_utf8.write_bytes(b"\xff\xfe\x00")
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--local-ticket",
                str(bad_utf8),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )

    # Oversized ticket
    huge_ticket = tmp_path / "huge_ticket.md"
    huge_ticket.write_text("a" * (cli._MAX_TICKET_CHARS + 1), encoding="utf-8")
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--local-ticket",
                str(huge_ticket),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )


def test_local_mode_from_subdirectory_rejects_parent_tracked_reviewer_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    sub = repo / "sub"
    sub.mkdir()
    parent_ticket = repo / "parent_ticket.md"
    parent_ticket.write_text(_TICKET, encoding="utf-8")
    _git(repo, "add", "parent_ticket.md")
    _git(repo, "commit", "-m", "add parent ticket")
    head_sha = _git(repo, "rev-parse", "HEAD")

    exec_calls = _mock_execution(monkeypatch)
    monkeypatch.chdir(sub)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            "../case",
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(parent_ticket),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == []
    assert report_path.exists()
    assert "**Status:** INCOMPLETE" in report_path.read_text(encoding="utf-8")

    # Valid outside files still succeed when invoked from a subdirectory.
    ok_exit = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            "../case",
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )
    assert ok_exit == 2
    assert exec_calls == ["sandbox", "mutation", "witness"]


def test_local_mode_outside_git_repo_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    outside = tmp_path / "not_a_repo"
    outside.mkdir()
    monkeypatch.chdir(outside)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert not report_path.exists()


def test_reviewer_file_rejects_symlinks_in_both_directions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "report.md"

    inside_link = repo / "link_to_outside_ticket.md"
    outside_link = tmp_path / "link_to_inside_ticket.md"
    try:
        inside_link.symlink_to(ticket_path)
        outside_link.symlink_to(repo / "case" / "ticket.md")
    except OSError as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    # Direction 1: lexical path inside checkout pointing outside.
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--case-dir",
                str(repo / "case"),
                "--implementation",
                "shipping.py",
                "--tests",
                "pr_tests.py",
                "--target",
                "qualifies",
                "--local-ticket",
                str(inside_link),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )

    # Direction 2: lexical path outside checkout pointing inside.
    assert (
        cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--case-dir",
                str(repo / "case"),
                "--implementation",
                "shipping.py",
                "--tests",
                "pr_tests.py",
                "--target",
                "qualifies",
                "--local-ticket",
                str(outside_link),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--report",
                str(report_path),
            ]
        )
        == 1
    )


def test_local_mode_rejects_report_aliasing_before_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    original_ticket = ticket_path.read_bytes()
    original_plan = plan_path.read_bytes()
    exec_calls = _mock_execution(monkeypatch)
    provider_calls = 0

    class FailOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            nonlocal provider_calls
            provider_calls += 1
            self.model = model

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            raise AssertionError("provider must not be called for invalid report path")

    monkeypatch.setattr(cli, "OllamaProvider", FailOllama)
    monkeypatch.chdir(repo)

    for bad_report in (ticket_path, plan_path, tmp_path / "reviewer"):
        exit_code = cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--case-dir",
                str(repo / "case"),
                "--implementation",
                "shipping.py",
                "--tests",
                "pr_tests.py",
                "--target",
                "qualifies",
                "--local-ticket",
                str(ticket_path),
                "--approved-plan",
                str(plan_path),
                "--report",
                str(bad_report),
            ]
        )
        assert exit_code == 1

    assert provider_calls == 0
    assert exec_calls == []
    assert ticket_path.read_bytes() == original_ticket
    assert plan_path.read_bytes() == original_plan


def test_local_mode_rejects_report_symlink_redirection_before_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    original_ticket = ticket_path.read_bytes()
    other_target = tmp_path / "other.md"
    other_target.write_text("KEEP_INTACT\n", encoding="utf-8")

    link_to_ticket = tmp_path / "report_ticket_link.md"
    link_to_other = tmp_path / "report_other_link.md"
    outside_reports = tmp_path / "outside_reports"
    outside_reports.mkdir()
    checkout_link_dir = repo / "checkout_report_link"
    try:
        link_to_ticket.symlink_to(ticket_path)
        link_to_other.symlink_to(other_target)
        checkout_link_dir.symlink_to(outside_reports)
    except OSError as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    provider_calls = 0

    class FailOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            nonlocal provider_calls
            provider_calls += 1
            self.model = model

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            raise AssertionError("provider must not be called")

    monkeypatch.setattr(cli, "OllamaProvider", FailOllama)
    monkeypatch.chdir(repo)

    for bad_report in (
        link_to_ticket,
        link_to_other,
        checkout_link_dir / "report.md",
    ):
        exit_code = cli.main(
            [
                "check",
                "--base",
                base_sha,
                "--head",
                head_sha,
                "--case-dir",
                str(repo / "case"),
                "--implementation",
                "shipping.py",
                "--tests",
                "pr_tests.py",
                "--target",
                "qualifies",
                "--local-ticket",
                str(ticket_path),
                "--approved-plan",
                str(plan_path),
                "--report",
                str(bad_report),
            ]
        )
        assert exit_code == 1

    assert provider_calls == 0
    assert ticket_path.read_bytes() == original_ticket
    assert other_target.read_text(encoding="utf-8") == "KEEP_INTACT\n"
    assert not (outside_reports / "report.md").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX link traversal semantics")
def test_reviewer_path_rejects_checkout_symlink_before_parent_traversal(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    outside = tmp_path / "outside"
    nested = outside / "nested" / "leaf"
    repo.mkdir()
    nested.mkdir(parents=True)
    (outside / "ticket.md").write_text("external ticket", encoding="utf-8")
    (repo / "link").symlink_to(nested, target_is_directory=True)

    with pytest.raises(ValueError, match="checkout-controlled link"):
        cli._read_reviewer_file(
            repo,
            str(repo / "link" / ".." / ".." / "ticket.md"),
            max_bytes=100,
            max_chars=100,
            label="local ticket",
        )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction semantics")
def test_report_path_rejects_checkout_junction(tmp_path: Path) -> None:
    import _winapi

    repo = tmp_path / "repo"
    external_dir = tmp_path / "reports"
    junction = repo / "junction"
    repo.mkdir()
    external_dir.mkdir()
    external_report = external_dir / "report.md"
    external_report.write_text("KEEP_INTACT", encoding="utf-8")
    _winapi.CreateJunction(str(external_dir), str(junction))

    with pytest.raises(ValueError, match="symlink or junction"):
        cli._validate_local_report_path(
            repo=repo,
            raw_report=str(junction / external_report.name),
            base_dir=repo,
            protected_paths=(),
        )
    assert external_report.read_text(encoding="utf-8") == "KEEP_INTACT"


def test_local_mode_rejects_report_hardlink_alias_before_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    original_ticket = ticket_path.read_bytes()
    hardlink = tmp_path / "hardlink_report.md"
    try:
        hardlink.hardlink_to(ticket_path)
    except OSError as exc:
        pytest.skip(f"hard links are unavailable: {exc}")

    provider_calls = 0

    class FailOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            nonlocal provider_calls
            provider_calls += 1
            self.model = model

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            raise AssertionError("provider must not be called")

    monkeypatch.setattr(cli, "OllamaProvider", FailOllama)
    monkeypatch.chdir(repo)

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--report",
            str(hardlink),
        ]
    )

    assert exit_code == 1
    assert provider_calls == 0
    assert ticket_path.read_bytes() == original_ticket


def test_legacy_mode_identifies_head_ticket_and_plan_as_pr_controlled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, _ticket_path, _plan_path = _stage_repo(
        tmp_path,
        conflict_ticket=_TICKET.encode("utf-8"),
        conflict_plan=json.dumps(_APPROVED_PLAN_DICT).encode("utf-8"),
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "legacy_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--ticket",
            "ticket.md",
            "--plan",
            "spec_plan.json",
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 2
    assert exec_calls == ["sandbox", "mutation"]
    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** WARN",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** PASS",
    ]
    assert "- Ticket source: `pr-controlled-head-commit`" in report
    assert "- Plan source: `pr-controlled-head-commit`" in report
    assert "## Boundary observations" not in report


def test_local_replay_confirmed_mismatch_fails_even_when_property_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    captured: list[dict[str, object]] = []
    witness = BoundaryWitnessResult(
        target="qualifies",
        argument="total",
        threshold=50,
        minimum=0,
        maximum=1000,
        cases=(
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=49,
                    expected_bool=False,
                    status=ObservationStatus.MATCH,
                    observed_bool=False,
                    exit_code=0,
                )
            ),
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MISMATCH,
                    observed_bool=False,
                    exit_code=0,
                ),
                replay_status=ReplayStatus.CONFIRMED,
                replay=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MISMATCH,
                    observed_bool=False,
                    exit_code=0,
                ),
            ),
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=51,
                    expected_bool=True,
                    status=ObservationStatus.MATCH,
                    observed_bool=True,
                    exit_code=0,
                )
            ),
        ),
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)

    def capturing_witness(**kwargs) -> BoundaryWitnessResult:
        captured.append(kwargs)
        exec_calls.append("witness")
        return witness

    monkeypatch.setattr(cli, "run_boundary_witness", capturing_witness)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "mismatch_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--image",
            "custom-specoracle:test",
            "--timeout",
            "17.5",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == ["sandbox", "mutation", "witness"]
    assert len(captured) == 1
    assert captured[0]["source"] == _BUGGY_IMPL
    assert captured[0]["image"] == "sha256:" + "a" * 64
    assert captured[0]["limits"] == SandboxLimits(timeout_seconds=17.5)
    assert captured[0]["approved_interface"].name == "qualifies"
    witness_runner = captured[0]["runner"]
    assert callable(witness_runner)
    assert (
        witness_runner(["synthetic-probe"], limits=captured[0]["limits"]).exit_code == 0
    )
    assert exec_calls == ["sandbox", "mutation", "witness", "sandbox"]

    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** FAIL",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** FAIL",
    ]
    assert "Checks complete: **yes**" in report
    assert "Specification tests: **passed**" in report
    assert "- Score: 100.0% (killed / (killed + survived))" in report
    assert "## Boundary observations" in report
    assert "- Outcome: `confirmed_mismatch`" in report
    assert (
        "`total=49`: expected `False`, observed `False`, status `match`, "
        "replay `not_required`, mismatch reproduced: no"
    ) in report
    assert (
        "`total=50`: expected `True`, observed `False`, status `mismatch`, "
        "replay `confirmed` (replay observed `False`, replay status `mismatch`), "
        "mismatch reproduced: yes"
    ) in report
    assert (
        "`total=51`: expected `True`, observed `True`, status `match`, "
        "replay `not_required`, mismatch reproduced: no"
    ) in report


def test_unresolved_image_identity_marks_run_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: None)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "unpinned-image.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    report = report_path.read_text(encoding="utf-8")
    assert exit_code == 1
    assert "**Status:** INCOMPLETE" in report
    assert "no sandbox stage was run" in report
    assert "`property`: `pending`" in report
    assert "`property`: `incomplete`" in report
    assert "`mutation`: `pending`" in report
    assert "`mutation`: `incomplete`" in report
    assert exec_calls == []


def test_local_live_confirmed_mismatch_uses_accepted_plan_and_keeps_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    narrower = {
        **_APPROVED_PLAN_DICT,
        "input": {
            "kind": "integer_range",
            "argument": "total",
            "minimum": 49,
            "maximum": 51,
        },
    }

    class FakeOllama:
        model = "qwen3:4b"

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            return ProviderResponse(
                text=json.dumps(narrower),
                input_tokens=5,
                output_tokens=7,
                latency_seconds=0.1,
                model="qwen3:4b@sha256:abc",
            )

    witness = BoundaryWitnessResult(
        target="qualifies",
        argument="total",
        threshold=50,
        minimum=49,
        maximum=51,
        cases=(
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MISMATCH,
                    observed_bool=False,
                    exit_code=0,
                ),
                replay_status=ReplayStatus.CONFIRMED,
                replay=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MISMATCH,
                    observed_bool=False,
                    exit_code=0,
                ),
            ),
        ),
    )
    captured_plans: list[StructuredTestPlan] = []
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)

    def capturing_witness(**kwargs) -> BoundaryWitnessResult:
        captured_plans.append(kwargs["plan"])
        exec_calls.append("witness")
        return witness

    monkeypatch.setattr(cli, "OllamaProvider", FakeOllama)
    monkeypatch.setattr(cli, "run_boundary_witness", capturing_witness)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "live_mismatch.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == ["sandbox", "mutation", "witness"]
    assert captured_plans[0].input_strategy.minimum == 49
    assert captured_plans[0].input_strategy.maximum == 51
    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** FAIL",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** FAIL",
    ]
    assert "mismatch reproduced: yes" in report


def test_local_replay_agreed_witness_preserves_surviving_mutant_warn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True, mutation_survived=1)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "warn_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 2
    assert exec_calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** WARN",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** WARN",
    ]
    assert "- Outcome: `agreed`" in report
    assert "- Survived: 1" in report


def test_local_replay_witness_sandbox_error_preserves_evidence_and_hides_raw_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    exec_calls = _mock_execution(
        monkeypatch,
        spec_passed=True,
        witness_error=SandboxError("UNTRUSTED_SANDBOX_RAW_ERROR_MARKER"),
    )
    monkeypatch.chdir(repo)
    report_path = tmp_path / "sandbox_err_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** INCOMPLETE",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** INCOMPLETE",
    ]
    assert "Specification tests: **passed**" in report
    assert "- Score: 100.0% (killed / (killed + survived))" in report
    assert "boundary witness execution failed" in report
    assert "UNTRUSTED_SANDBOX_RAW_ERROR_MARKER" not in report


def test_local_replay_unstable_replay_is_incomplete_and_omits_raw_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    witness = BoundaryWitnessResult(
        target="qualifies",
        argument="total",
        threshold=50,
        minimum=0,
        maximum=1000,
        cases=(
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MISMATCH,
                    observed_bool=False,
                    exit_code=0,
                    detail="RAW_DETAIL_SECRET_MARKER",
                ),
                replay_status=ReplayStatus.DISAGREED,
                replay=BoundaryObservation(
                    argument="total",
                    value=50,
                    expected_bool=True,
                    status=ObservationStatus.MATCH,
                    observed_bool=True,
                    exit_code=0,
                    detail="RAW_REPLAY_DETAIL_MARKER",
                ),
            ),
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=51,
                    expected_bool=True,
                    status=ObservationStatus.CALL_EXCEPTION,
                    exception_type="RAW_EXCEPTION_TYPE_MARKER",
                    detail="RAW_EXC_DETAIL_MARKER",
                )
            ),
            BoundaryWitnessCase(
                initial=BoundaryObservation(
                    argument="total",
                    value=49,
                    expected_bool=False,
                    status=ObservationStatus.NON_BOOLEAN,
                    observed_type="RAW_OBSERVED_TYPE_MARKER",
                )
            ),
        ),
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True, witness_result=witness)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "unstable_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert report.splitlines()[:5] == [
        "# SpecOracle check report",
        "",
        "**Status:** INCOMPLETE",
        f"**Checked revision:** `{head_sha}`",
        "**Target status:** INCOMPLETE",
    ]
    assert "Specification tests: **passed**" in report
    assert "- Score: 100.0% (killed / (killed + survived))" in report
    assert "- Outcome: `unresolved`" in report
    assert "replay `disagreed`" in report
    assert "replay observed `True`, replay status `match`" in report
    assert "mismatch reproduced: no" in report
    assert (
        "`total=51`: expected `True`, observed `unavailable`, status `call_exception`"
    ) in report
    assert (
        "`total=49`: expected `False`, observed `unavailable`, status `non_boolean`"
    ) in report
    for secret in (
        "RAW_DETAIL_SECRET_MARKER",
        "RAW_REPLAY_DETAIL_MARKER",
        "RAW_EXCEPTION_TYPE_MARKER",
        "RAW_EXC_DETAIL_MARKER",
        "RAW_OBSERVED_TYPE_MARKER",
    ):
        assert secret not in report


def test_local_replay_empty_witness_is_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    empty_witness = BoundaryWitnessResult(
        target="qualifies",
        argument="total",
        threshold=50,
        minimum=0,
        maximum=10,
        cases=(),
    )
    exec_calls = _mock_execution(
        monkeypatch, spec_passed=True, witness_result=empty_witness
    )
    monkeypatch.chdir(repo)
    report_path = tmp_path / "empty_witness_report.md"

    exit_code = cli.main(
        [
            "check",
            "--base",
            base_sha,
            "--head",
            head_sha,
            "--case-dir",
            str(repo / "case"),
            "--implementation",
            "shipping.py",
            "--tests",
            "pr_tests.py",
            "--target",
            "qualifies",
            "--local-ticket",
            str(ticket_path),
            "--approved-plan",
            str(plan_path),
            "--replay-approved-plan",
            "--report",
            str(report_path),
        ]
    )

    assert exit_code == 1
    assert exec_calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "No in-bounds boundary inputs were observed." in report


def _cached_provider(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    state = {"calls": 0, "identities": 0}

    class CacheOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model

        def resolve_identity(self) -> str:
            state["identities"] += 1
            return "qwen3:4b@sha256:deadbeef"

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            state["calls"] += 1
            return ProviderResponse(
                text=json.dumps(_APPROVED_PLAN_DICT),
                input_tokens=42,
                output_tokens=18,
                latency_seconds=0.25,
                model="qwen3:4b@sha256:deadbeef",
            )

        def __call__(self, system_prompt: str, user_json: str) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", CacheOllama)
    return state


def _local_live_command(
    *,
    repo: Path,
    base_sha: str,
    head_sha: str,
    ticket_path: Path,
    plan_path: Path,
    report_path: Path,
    cache_dir: Path | None = None,
) -> list[str]:
    command = [
        "check",
        "--base",
        base_sha,
        "--head",
        head_sha,
        "--case-dir",
        str(repo / "case"),
        "--implementation",
        "shipping.py",
        "--tests",
        "pr_tests.py",
        "--target",
        "qualifies",
        "--local-ticket",
        str(ticket_path),
        "--approved-plan",
        str(plan_path),
        "--report",
        str(report_path),
    ]
    if cache_dir is not None:
        command.extend(["--plan-cache-dir", str(cache_dir)])
    return command


def test_local_live_cache_hit_skips_inference_and_still_executes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    state = _cached_provider(monkeypatch)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    cache_dir = tmp_path / "plan-cache"
    monkeypatch.chdir(repo)
    first_report = tmp_path / "first.md"
    second_report = tmp_path / "second.md"

    first_exit = cli.main(
        _local_live_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=first_report,
            cache_dir=cache_dir,
        )
    )
    second_exit = cli.main(
        _local_live_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=second_report,
            cache_dir=cache_dir,
        )
    )

    assert (first_exit, second_exit) == (2, 2)
    assert state["calls"] == 1
    assert state["identities"] == 2
    assert exec_calls == ["sandbox", "mutation", "witness"] * 2
    first_text = first_report.read_text(encoding="utf-8")
    second_text = second_report.read_text(encoding="utf-8")
    assert "Cache: miss" in first_text
    assert "Cache: hit" in second_text
    assert "Generation attempts: 0" in second_text
    assert "qwen3:4b@sha256:deadbeef" in second_text
    assert "specoracle-hypothesis-compiler-v1" in second_text
    assert "- Plan digest: `sha256:" in second_text
    assert "- Generated test digest: `sha256:" in second_text


def _add_linked_live_callable(
    repo: Path, ticket_path: Path, *, target: str = "qualifies"
) -> tuple[str, Path]:
    other = repo / "case/other.py"
    other.write_text(
        f"def {target}(total: int) -> bool:\n"
        '    """Linked callable interface marker only."""\n'
        "    implementation_body_marker = 'BODY_MUST_NOT_LEAK'\n"
        "    return total >= 50\n",
        encoding="utf-8",
    )
    _git(repo, "add", "case/other.py")
    _git(repo, "commit", "-m", "add linked callable")
    head_sha = _git(repo, "rev-parse", "HEAD")
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            },
            {
                "requirement_id": "R1",
                "path": "case/other.py",
                "qualified_name": target,
            },
        ],
        ticket_path.parent,
    )
    return head_sha, map_path


def test_local_live_different_name_targets_get_budget_and_distinct_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, _head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    head_sha, map_path = _add_linked_live_callable(
        repo, ticket_path, target="other_qualifies"
    )
    inference_starts: list[float] = []
    generated_targets: list[str] = []

    class BudgetCheckingProvider:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model
            self.budget = None

        def complete_metered(
            self, _system_prompt: str, user_json: str
        ) -> ProviderResponse:
            assert self.budget is not None
            inference_starts.append(self.budget.start_inference(30.0))
            interface_name = json.loads(user_json)["interface"]["name"]
            generated_targets.append(interface_name)
            plan = dict(_APPROVED_PLAN_DICT)
            plan["target"] = interface_name
            return ProviderResponse(json.dumps(plan), 4, 2, 0.2, "qwen3:4b")

        def __call__(self, *_args) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", BudgetCheckingProvider)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    verified_targets: list[str] = []

    def fake_verification(**kwargs) -> VerificationResult:
        verified_targets.append(kwargs["plan"].target)
        witness = _agreed_witness(target=kwargs["plan"].target)
        mutation = MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (),
            0,
            1.0,
        )
        return VerificationResult(
            StageResult(True, True),
            StageResult(mutation, True),
            StageResult(witness, True),
        )

    monkeypatch.setattr(cli, "run_verification", fake_verification)
    monkeypatch.chdir(repo)
    report = tmp_path / "different-linked-target.md"
    command = _local_live_command(
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_path=ticket_path,
        plan_path=plan_path,
        report_path=report,
    )
    command.extend(["--requirement-map", str(map_path)])

    assert cli.main(command) == 2
    assert generated_targets == ["qualifies", "other_qualifies"]
    assert len(inference_starts) == 2
    assert verified_targets == ["qualifies", "other_qualifies"]
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** WARN" in rendered
    assert "case/other.py::other_qualifies" in rendered
    assert "Input tokens: 8" in rendered
    assert "Output tokens: 4" in rendered


def test_primary_generation_failure_keeps_linked_target_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, _head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    head_sha, map_path = _add_linked_live_callable(
        repo, ticket_path, target="other_qualifies"
    )
    calls = 0

    class FirstUnsupportedProvider:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model

        def complete_metered(
            self, _system_prompt: str, user_json: str
        ) -> ProviderResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                return ProviderResponse('{"unsupported":true}', 3, 1, 0.1, self.model)
            plan = dict(_APPROVED_PLAN_DICT)
            plan["target"] = json.loads(user_json)["interface"]["name"]
            return ProviderResponse(json.dumps(plan), 5, 2, 0.2, self.model)

        def __call__(self, *_args) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", FirstUnsupportedProvider)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    verified_targets: list[str] = []

    def fake_verification(**kwargs) -> VerificationResult:
        verified_targets.append(kwargs["plan"].target)
        mutation = MutationReport(
            SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
            None,
            (),
            0,
            1.0,
        )
        return VerificationResult(
            StageResult(True, True),
            StageResult(mutation, True),
            StageResult(_agreed_witness(target=kwargs["plan"].target), True),
        )

    monkeypatch.setattr(cli, "run_verification", fake_verification)
    monkeypatch.chdir(repo)
    report = tmp_path / "primary-generation-failure.md"
    command = _local_live_command(
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_path=ticket_path,
        plan_path=plan_path,
        report_path=report,
    )
    command.extend(["--requirement-map", str(map_path)])

    assert cli.main(command) == 1
    assert calls == 2
    assert verified_targets == ["other_qualifies"]
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in rendered
    assert "target incomplete (qualifies)" in rendered
    assert "target pass (other_qualifies)" in rendered
    assert "Input tokens: 8" in rendered
    assert "Output tokens: 3" in rendered


def test_local_live_generates_distinct_plan_for_each_callable_and_limits_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, _head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    head_sha, map_path = _add_linked_live_callable(repo, ticket_path)
    requests: list[str] = []
    order: list[str] = []
    plans: list[StructuredTestPlan] = []

    class CapturingOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            requests.append(user_json)
            order.append("generation")
            payload = json.loads(user_json)
            document = dict(_APPROVED_PLAN_DICT)
            if (
                payload["interface"]["docstring"]
                == "Linked callable interface marker only."
            ):
                document["input"] = {
                    "kind": "integer_range",
                    "argument": "total",
                    "minimum": 10,
                    "maximum": 100,
                }
            return ProviderResponse(json.dumps(document), 1, 1, 0.01, "qwen3:4b")

        def __call__(self, *_args) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", CapturingOllama)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)

    def fake_verification(**kwargs) -> VerificationResult:
        order.append("sandbox")
        plans.append(kwargs["plan"])
        return VerificationResult(
            StageResult(True, True),
            StageResult(None, False, ("test mutation unavailable",)),
            None,
        )

    monkeypatch.setattr(cli, "run_verification", fake_verification)
    monkeypatch.chdir(repo)
    report = tmp_path / "per-callable.md"
    command = _local_live_command(
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_path=ticket_path,
        plan_path=plan_path,
        report_path=report,
    )
    command.extend(["--requirement-map", str(map_path)])
    assert cli.main(command) == 1

    assert len(requests) == 2
    assert requests[0] != requests[1]
    for request in requests:
        assert "BODY_MUST_NOT_LEAK" not in request
        assert "PR_TESTS_SECRET_MARKER" not in request
        assert "PR_TEST_MARKER" not in request
        assert "ticket" in json.loads(request)
        assert set(json.loads(request)["interface"]) == {
            "name",
            "signature",
            "docstring",
        }
    assert len(plans) == 2
    assert plans[0].input_strategy.maximum == 1000
    assert plans[1].input_strategy.minimum == 10
    assert order[:2] == ["generation", "generation"]
    assert order[2:] == ["sandbox", "sandbox"]


def test_local_live_linked_generation_failure_isolated_after_all_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, _head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    head_sha, map_path = _add_linked_live_callable(repo, ticket_path)
    calls: list[str] = []

    class FailingSecondOllama:
        model = "qwen3:4b"

        def __init__(self, model: str = "qwen3:4b") -> None:
            self.model = model

        def complete_metered(
            self, _system_prompt: str, _user_json: str
        ) -> ProviderResponse:
            calls.append("generation")
            if calls.count("generation") == 2:
                return ProviderResponse('{"unsupported":true}', 1, 1, 0.01, "qwen3:4b")
            return ProviderResponse(
                json.dumps(_APPROVED_PLAN_DICT), 1, 1, 0.01, "qwen3:4b"
            )

        def __call__(self, *_args) -> str:
            raise AssertionError("complete_metered should be called")

    monkeypatch.setattr(cli, "OllamaProvider", FailingSecondOllama)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)

    def fake_verification(**_kwargs) -> VerificationResult:
        calls.append("sandbox")
        return VerificationResult(
            StageResult(True, True),
            StageResult(None, False, ("test mutation unavailable",)),
            None,
        )

    monkeypatch.setattr(cli, "run_verification", fake_verification)
    monkeypatch.chdir(repo)
    report = tmp_path / "per-callable-generation-failure.md"
    command = _local_live_command(
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_path=ticket_path,
        plan_path=plan_path,
        report_path=report,
    )
    command.extend(["--requirement-map", str(map_path)])
    assert cli.main(command) == 1
    assert calls == ["generation", "generation", "sandbox"]
    assert "**Status:** INCOMPLETE" in report.read_text(encoding="utf-8")


def test_local_live_cache_hit_replays_with_real_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker CLI is unavailable")
    image_name = "specoracle-boundary-eligibility:latest"
    try:
        engine = subprocess.run(
            [docker, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=10,
            check=False,
        )
        image = subprocess.run(
            [docker, "image", "inspect", image_name],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine or test image is unavailable")
    if engine.returncode or image.returncode:
        pytest.skip("Docker engine or test image is unavailable")

    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    state = _cached_provider(monkeypatch)
    cache_dir = tmp_path / "plan-cache"
    monkeypatch.chdir(repo)

    reports = (tmp_path / "docker-first.md", tmp_path / "docker-second.md")
    exits = []
    for report_path in reports:
        command = _local_live_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            cache_dir=cache_dir,
        )
        command.extend(["--image", image_name])
        exits.append(cli.main(command))

    assert exits == [2, 2]
    assert state["calls"] == 1
    first = reports[0].read_text(encoding="utf-8")
    second = reports[1].read_text(encoding="utf-8")
    assert "Cache: miss" in first
    assert "Cache: hit" in second
    assert "**Status:** WARN" in second
    assert "- Docker image ID: `sha256:" in second
    assert "`property`: `complete`" in second
    assert "`mutation`: `complete`" in second


def test_plan_cache_directory_is_namespaced_by_checkout(tmp_path: Path) -> None:
    from src.specoracle.cli import _repository_cache_directory

    first_repo = tmp_path / "checkout-a"
    second_repo = tmp_path / "checkout-b"
    first_repo.mkdir()
    second_repo.mkdir()
    shared = tmp_path / "shared-cache"

    assert _repository_cache_directory(
        first_repo, shared
    ) != _repository_cache_directory(second_repo, shared)


def test_local_live_cache_invalidated_when_ticket_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    state = _cached_provider(monkeypatch)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    cache_dir = tmp_path / "plan-cache"
    monkeypatch.chdir(repo)

    assert (
        cli.main(
            _local_live_command(
                repo=repo,
                base_sha=base_sha,
                head_sha=head_sha,
                ticket_path=ticket_path,
                plan_path=plan_path,
                report_path=tmp_path / "first.md",
                cache_dir=cache_dir,
            )
        )
        == 2
    )
    ticket_path.write_text(
        _TICKET + "\nOrders are reviewed within 2 days.\n", encoding="utf-8"
    )
    assert (
        cli.main(
            _local_live_command(
                repo=repo,
                base_sha=base_sha,
                head_sha=head_sha,
                ticket_path=ticket_path,
                plan_path=plan_path,
                report_path=tmp_path / "second.md",
                cache_dir=cache_dir,
            )
        )
        == 2
    )

    assert state["calls"] == 2
    assert exec_calls == ["sandbox", "mutation", "witness"] * 2
    assert "Cache: miss" in (tmp_path / "second.md").read_text(encoding="utf-8")


def test_local_live_revalidates_poisoned_cache_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    state = _cached_provider(monkeypatch)
    _mock_execution(monkeypatch, spec_passed=True)
    cache_dir = tmp_path / "plan-cache"
    monkeypatch.chdir(repo)

    assert (
        cli.main(
            _local_live_command(
                repo=repo,
                base_sha=base_sha,
                head_sha=head_sha,
                ticket_path=ticket_path,
                plan_path=plan_path,
                report_path=tmp_path / "first.md",
                cache_dir=cache_dir,
            )
        )
        == 2
    )
    repo_cache_dir = cli._repository_cache_directory(repo, cache_dir)
    entries = list(repo_cache_dir.glob("*.json"))
    assert len(entries) == 1
    entries[0].write_text(
        entries[0]
        .read_text(encoding="utf-8")
        .replace('\\"qualifies\\"', '\\"unknown_target\\"'),
        encoding="utf-8",
    )

    assert (
        cli.main(
            _local_live_command(
                repo=repo,
                base_sha=base_sha,
                head_sha=head_sha,
                ticket_path=ticket_path,
                plan_path=plan_path,
                report_path=tmp_path / "second.md",
                cache_dir=cache_dir,
            )
        )
        == 2
    )

    assert state["calls"] == 2
    assert "Cache: miss" in (tmp_path / "second.md").read_text(encoding="utf-8")


def test_local_live_rejects_plan_cache_inside_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    state = _cached_provider(monkeypatch)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)

    exit_code = cli.main(
        _local_live_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=tmp_path / "report.md",
            cache_dir=repo / "plan-cache",
        )
    )

    assert exit_code == 1
    assert state["calls"] == 0
    assert exec_calls == []
    assert not (repo / "plan-cache").exists()


def test_local_live_identity_failure_is_incomplete_without_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(tmp_path)
    calls: list[str] = []

    class FailingIdentityOllama:
        model = "qwen3:4b"

        def resolve_identity(self) -> str:
            raise ProviderError("provider request failed")

        def complete_metered(
            self, system_prompt: str, user_json: str
        ) -> ProviderResponse:
            calls.append("inference")
            raise AssertionError("inference must not run when identity fails")

    monkeypatch.setattr(cli, "OllamaProvider", FailingIdentityOllama)
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "identity_failure.md"

    exit_code = cli.main(
        _local_live_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            cache_dir=tmp_path / "plan-cache",
        )
    )

    assert exit_code == 1
    assert calls == []
    assert exec_calls == []
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "provider_error" in report


def _replay_command(
    *,
    repo: Path,
    base_sha: str,
    head_sha: str,
    ticket_path: Path,
    plan_path: Path,
    report_path: Path,
    extra: tuple[str, ...] = (),
) -> list[str]:
    return [
        "check",
        "--base",
        base_sha,
        "--head",
        head_sha,
        "--case-dir",
        str(repo / "case"),
        "--implementation",
        "shipping.py",
        "--tests",
        "pr_tests.py",
        "--target",
        "qualifies",
        "--local-ticket",
        str(ticket_path),
        "--approved-plan",
        str(plan_path),
        "--replay-approved-plan",
        "--report",
        str(report_path),
        *extra,
    ]


def _write_numbered_ticket(ticket_path: Path, *clauses: str) -> None:
    criterion = (
        "For nonnegative whole-unit totals, shipping is free at 50 or more "
        "and paid below 50.\n"
    )
    numbered = "\n".join(f"{index}. {text}" for index, text in enumerate(clauses, 1))
    ticket_path.write_text(f"{criterion}{numbered}\n", encoding="utf-8")


def _requirement_map(links: list[dict[str, str]], directory: Path) -> Path:
    path = directory / "requirement_map.json"
    path.write_text(json.dumps({"version": 1, "links": links}), encoding="utf-8")
    return path


def test_local_replay_requirement_map_links_clause_and_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            }
        ],
        ticket_path.parent,
    )
    _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "requirement_complete.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 2
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** WARN" in report
    assert "## Requirement coverage" in report
    assert "Coverage complete: yes" in report
    assert "### R1: executed" in report
    assert "Linked changed callables: `case/shipping.py::qualifies`" in report


def test_local_replay_does_not_execute_ineligible_linked_configuration_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    setup = repo / "setup.py"
    setup.write_text(
        "def qualifies(total: int) -> bool:\n    return False\n", encoding="utf-8"
    )
    _git(repo, "add", "setup.py")
    _git(repo, "commit", "-m", "add configuration target")
    head_sha = _git(repo, "rev-parse", "HEAD")
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            },
            {
                "requirement_id": "R1",
                "path": "setup.py",
                "qualified_name": "qualifies",
            },
        ],
        ticket_path.parent,
    )
    calls = _mock_execution(monkeypatch, spec_passed=True)
    executed_paths: list[str] = []
    original_verify = cli._verify_one_target

    def trace_verify(**kwargs):
        executed_paths.append(kwargs["relative_path"])
        return original_verify(**kwargs)

    monkeypatch.setattr(cli, "_verify_one_target", trace_verify)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "ineligible-linked-target.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 1
    assert executed_paths == ["case/shipping.py"]
    assert calls == ["sandbox", "mutation", "witness"]
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "### R1: partial" in report
    assert "setup.py::qualifies" in report


@pytest.mark.parametrize(
    ("selected_incomplete", "unmatched_requirement", "status", "selected_status"),
    [
        (False, False, "FAIL", "PASS"),
        (True, False, "INCOMPLETE", "INCOMPLETE"),
        (False, True, "INCOMPLETE", "PASS"),
    ],
)
def test_linked_target_failure_is_reported_on_linked_path_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    selected_incomplete: bool,
    unmatched_requirement: bool,
    status: str,
    selected_status: str,
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    ticket_clauses = ["shipping is free at 50 or more and paid below 50"]
    if unmatched_requirement:
        ticket_clauses.append("express shipping remains available")
    _write_numbered_ticket(ticket_path, *ticket_clauses)
    other = repo / "case/other.py"
    other.write_text(
        "def qualifies(total: int) -> bool:\n    return total >= 100\n",
        encoding="utf-8",
    )
    _git(repo, "add", "case/other.py")
    _git(repo, "commit", "-m", "add linked implementation")
    head_sha = _git(repo, "rev-parse", "HEAD")
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            },
            {
                "requirement_id": "R1",
                "path": "case/other.py",
                "qualified_name": "qualifies",
            },
        ],
        ticket_path.parent,
    )
    baseline = MutationReport(
        SandboxResult(0, False, "1 passed", "", 0.1, "baseline"),
        None,
        (),
        0,
        1.0,
    )
    mismatch = BoundaryObservation(
        "total", 50, True, ObservationStatus.MISMATCH, observed_bool=False
    )
    mismatch_witness = BoundaryWitnessResult(
        "qualifies",
        "total",
        50,
        0,
        1000,
        (BoundaryWitnessCase(mismatch, ReplayStatus.CONFIRMED, mismatch),),
    )
    passing_witness = _agreed_witness()

    def fake_verification(**kwargs) -> VerificationResult:
        failed = "return total >= 100" in kwargs["source"]
        if selected_incomplete and not failed:
            return VerificationResult(
                StageResult(True, True),
                StageResult(None, False, ("simulated mutation timeout",)),
                StageResult(passing_witness, True),
            )
        witness = mismatch_witness if failed else passing_witness
        return VerificationResult(
            StageResult(True, True),
            StageResult(baseline, True),
            StageResult(witness, True),
        )

    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "run_verification", fake_verification)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "linked-target-failure.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 1
    report = report_path.read_text(encoding="utf-8")
    assert f"**Status:** {status}" in report
    assert f"**Target status:** {selected_status}" in report
    if selected_incomplete:
        assert "target incomplete (qualifies) | covered" in report
    elif not unmatched_requirement:
        assert "target pass (qualifies) | covered" in report
    if unmatched_requirement:
        assert "### R2: unmatched" in report
    assert "target fail (qualifies) | not assessed" in report
    assert "case/shipping.py" in report
    assert "case/other.py" in report


def test_local_replay_requirement_map_marks_unexecuted_clause_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path,
        "shipping is free at 50 or more and paid below 50",
        "shipping is paid below 50",
    )
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            }
        ],
        ticket_path.parent,
    )
    _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "requirement_unmatched.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 1
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "Checks complete: **no**" in report
    assert "Coverage complete: no" in report
    assert "### R2: unmatched" in report
    assert "requirement R2 has no linked changed callable" in report


def test_local_replay_requirement_map_missing_callable_link_is_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    map_path = _requirement_map(
        [
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "qualifies",
            },
            {
                "requirement_id": "R1",
                "path": "case/shipping.py",
                "qualified_name": "missing",
            },
        ],
        ticket_path.parent,
    )
    _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "requirement_partial.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 1
    report = report_path.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in report
    assert "### R1: partial" in report
    assert "Missing links: `case/shipping.py::missing`" in report


def test_local_replay_requirement_map_inside_checkout_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo, base_sha, head_sha, ticket_path, plan_path = _stage_repo(
        tmp_path, head_impl=_CORRECTED_IMPL
    )
    _write_numbered_ticket(
        ticket_path, "shipping is free at 50 or more and paid below 50"
    )
    map_path = repo / "case" / "requirement_map.json"
    map_path.write_text(
        json.dumps(
            {
                "version": 1,
                "links": [
                    {
                        "requirement_id": "R1",
                        "path": "case/shipping.py",
                        "qualified_name": "qualifies",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    exec_calls = _mock_execution(monkeypatch, spec_passed=True)
    monkeypatch.chdir(repo)
    report_path = tmp_path / "requirement_inside.md"

    exit_code = cli.main(
        _replay_command(
            repo=repo,
            base_sha=base_sha,
            head_sha=head_sha,
            ticket_path=ticket_path,
            plan_path=plan_path,
            report_path=report_path,
            extra=("--requirement-map", str(map_path)),
        )
    )

    assert exit_code == 1
    assert "**Status:** INCOMPLETE" in report_path.read_text(encoding="utf-8")
    assert exec_calls == []


def test_requirement_map_without_local_ticket_and_plan_is_rejected(
    tmp_path: Path,
) -> None:
    exit_code = cli.main(
        [
            "check",
            "--base",
            "HEAD",
            "--head",
            "HEAD",
            "--requirement-map",
            str(tmp_path / "map.json"),
            "--report",
            str(tmp_path / "report.md"),
        ]
    )
    assert exit_code == 2
