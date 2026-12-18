from __future__ import annotations

import shutil
import subprocess
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.specoracle import cli
from src.specoracle.verify.mutation_runner import MutationReport
from src.specoracle.verify.sandbox import SandboxResult
from src.specoracle.verify.fixture import BOUNDARY_CASE_DIR


@pytest.mark.parametrize("exit_code", [2, 3, 4, 5, 125, 126, 127, 137])
def test_spec_command_execution_errors_are_incomplete(exit_code: int) -> None:
    result = SandboxResult(
        exit_code=exit_code,
        timed_out=False,
        stdout="",
        stderr="pytest failed to run",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert cli._spec_completed(result) is False


def test_assertion_failure_is_a_completed_spec_result() -> None:
    result = SandboxResult(
        exit_code=1,
        timed_out=False,
        stdout="1 failed",
        stderr="",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert cli._spec_completed(result) is True


def test_successful_spec_command_is_a_completed_result() -> None:
    result = SandboxResult(
        exit_code=0,
        timed_out=False,
        stdout="2 passed",
        stderr="",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert cli._spec_completed(result) is True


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


def test_check_reads_head_blobs_when_case_files_are_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    filenames = ("good_impl.py", "pr_tests.py", "ticket.md", "spec_plan.json")
    for filename in filenames:
        shutil.copy2(BOUNDARY_CASE_DIR / filename, case / filename)

    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "specoracle@example.invalid")
    _git(repo, "config", "user.name", "SpecOracle tests")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "commit case inputs")
    head = _git(repo, "rev-parse", "HEAD")
    for filename in filenames:
        (case / filename).unlink()

    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        cli,
        "extract_changes",
        lambda **kwargs: SimpleNamespace(
            head_sha=head,
            changed_lines={"evals/case/good_impl.py": (2,)},
        ),
    )
    sandbox_ok = SandboxResult(
        exit_code=0,
        timed_out=False,
        stdout="",
        stderr="",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )
    monkeypatch.setattr(cli, "run_sandbox", lambda *args, **kwargs: sandbox_ok)
    monkeypatch.setattr(
        cli,
        "evaluate_mutants",
        lambda *args, **kwargs: MutationReport(
            baseline=sandbox_ok,
            baseline_error=None,
            outcomes=(),
            unrun=0,
            score=1.0,
        ),
    )
    args = Namespace(
        case_dir=str(case),
        implementation="good_impl.py",
        tests="pr_tests.py",
        ticket="ticket.md",
        plan="spec_plan.json",
        head=head,
        base=head,
        target="is_eligible",
        image="specoracle-test",
        timeout=2.0,
    )

    result, exit_code = cli._run_check(args)

    assert exit_code == 0
    assert result.head == head
    assert result.spec_passed is True
    assert result.checks_complete is True
