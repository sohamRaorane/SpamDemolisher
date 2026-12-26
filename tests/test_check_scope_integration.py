"""Normal check inventory ordering and PR-wide status regressions."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.report import CheckResult
from src.specoracle.verify.mutation_runner import MutationReport
from src.specoracle.verify.sandbox import SandboxResult


def run_git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout.strip()


def write(repo: Path, relative: str, text: str) -> Path:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def setup_repo(
    tmp_path: Path, *, behavior_changed: bool, extra_head: bool = False
) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(repo, "init", "-b", "main")
    run_git(repo, "config", "user.email", "test@example.com")
    run_git(repo, "config", "user.name", "Test User")
    write(
        repo,
        "src/impl.py",
        "def run(value: int) -> int:\n"
        '    """Return a small calculation."""\n'
        "    result = value + 1\n"
        "    return result\n",
    )
    write(repo, "ticket.md", "run returns a small calculation")
    write(repo, "spec_plan.json", "{}")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "base")
    run_git(repo, "checkout", "-b", "feature")
    if behavior_changed:
        write(
            repo,
            "src/impl.py",
            "def run(value: int) -> int:\n"
            '    """Return a small calculation."""\n'
            "    result = value + 2\n"
            "    return result\n",
        )
    if extra_head:
        write(repo, "docs/prompt.md", "This may be a runtime prompt.\n")
    if not behavior_changed:
        write(repo, "tests/test_run.py", "def test_run():\n    assert True\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "head")
    return repo


def _passing_result() -> CheckResult:
    baseline = SandboxResult(0, False, "1 passed", "", 0.1, "baseline")
    mutation = MutationReport(
        baseline=baseline,
        baseline_error=None,
        outcomes=(),
        unrun=0,
        score=1.0,
    )
    return CheckResult(
        head="placeholder",
        ticket="safe ticket text",
        mutation=mutation,
        checks_complete=True,
        implementation="impl.py",
        spec_passed=True,
        generation_mode="replay",
    )


def _command(repo: Path, report: Path) -> list[str]:
    return [
        "check",
        "--base",
        "main",
        "--head",
        "HEAD",
        "--case-dir",
        ".",
        "--implementation",
        "src/impl.py",
        "--tests",
        "tests/test_run.py",
        "--ticket",
        "ticket.md",
        "--plan",
        "spec_plan.json",
        "--target",
        "run",
        "--report",
        str(report),
    ]


def test_tests_only_change_is_not_checked_before_docker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=False)
    monkeypatch.chdir(repo)
    calls: list[str] = []
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: calls.append("docker"))
    monkeypatch.setattr(cli, "_run_check", lambda _args: calls.append("check"))
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 2
    assert calls == []
    assert "NOT CHECKED" in capsys.readouterr().out
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** NOT CHECKED" in rendered
    assert "**Inventory complete:**" not in rendered
    assert "python_tests" in rendered


def test_eligible_pr_with_unchanged_selected_path_fails_before_docker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=False)
    # A different implementation path changes; the command's selected path stays unchanged.
    write(repo, "src/other.py", "def other() -> int:\n    return 1\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "unrelated eligible implementation")
    monkeypatch.chdir(repo)
    calls: list[str] = []
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: calls.append("docker"))
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 1
    assert calls == []
    assert "INCOMPLETE" in capsys.readouterr().err
    assert "not a changed eligible" in report.read_text(encoding="utf-8")


def test_matching_changed_target_uses_inventory_and_can_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    observed: list[tuple[str, str, str]] = []

    def fake_check(args) -> tuple[CheckResult, int]:
        revision = args._stage2_revision
        observed.append((revision.base_sha, revision.head_sha, revision.merge_base_sha))
        return _passing_result(), 0

    monkeypatch.setattr(cli, "_run_check", fake_check)
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 0
    assert len(observed) == 1
    assert observed[0][0] == run_git(repo, "rev-parse", "main")
    assert observed[0][1] == run_git(repo, "rev-parse", "HEAD")
    assert observed[0][2] == observed[0][0]
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** PASS" in rendered
    assert "**Target status:** PASS" in rendered
    assert "Evidence counts: target pass 1" in rendered
    assert "| target pass |" in rendered
    assert "PR-wide inventory" in rendered
    assert "COMPLETE: report written" in capsys.readouterr().out


def test_unverified_documentation_caps_passing_target_at_warn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True, extra_head=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "_run_check", lambda _args: (_passing_result(), 0))
    report = repo / "report.md"
    report.write_text("stale report", encoding="utf-8")

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 2
    assert "WARN" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "stale report" not in rendered
    assert "**Status:** WARN" in rendered
    assert "**Target status:** PASS" in rendered
    assert "docs/prompt.md" in rendered


def test_report_separates_target_pass_from_uncovered_same_file_hunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    write(
        repo,
        "src/impl.py",
        "def run(value: int) -> int:\n    return value + 2\n\nMODE = 'safe'\n",
    )
    run_git(repo, "add", "src/impl.py")
    run_git(repo, "commit", "-m", "change selected callable and module setting")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "_run_check", lambda _args: (_passing_result(), 0))
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 2
    assert "WARN" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "Path coverage counts: uncovered 1" in rendered
    assert "| target pass | uncovered |" in rendered


def test_selected_blob_timeout_preserves_completed_inventory_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    monkeypatch.chdir(repo)
    image_calls: list[str] = []
    monkeypatch.setattr(
        cli, "_resolve_image_id", lambda image: image_calls.append(image)
    )

    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(["git", "show"], 30)

    monkeypatch.setattr(cli, "_head_blob", timeout)
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 1
    assert image_calls == []
    assert "INCOMPLETE" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in rendered
    assert "PR-wide inventory" in rendered
    assert "src/impl.py" in rendered


def test_coverage_blob_timeout_keeps_completed_target_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "_run_check", lambda _args: (_passing_result(), 0))
    base = run_git(repo, "rev-parse", "main")
    read_blob = cli._head_blob

    def timeout_base(repo_path: Path, revision: str, path: str) -> str:
        if revision == base and path == "src/impl.py":
            raise subprocess.TimeoutExpired(["git", "show"], 30)
        return read_blob(repo_path, revision, path)

    monkeypatch.setattr(cli, "_head_blob", timeout_base)
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 2
    assert "WARN" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** WARN" in rendered
    assert "target pass" in rendered
    assert "coverage: committed callable evidence is unavailable" in rendered


def test_inventory_is_retained_when_docker_identity_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: None)
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 1
    assert "INCOMPLETE" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in rendered
    assert "PR-wide inventory" in rendered
    assert "src/impl.py" in rendered


def test_check_report_rejects_tracked_file_destination_without_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    monkeypatch.chdir(repo)
    source = repo / "src/impl.py"
    original = source.read_bytes()

    exit_code = cli.main(_command(repo, source))

    assert exit_code == 1
    assert source.read_bytes() == original
    assert "trusted reviewer input" in capsys.readouterr().err


def test_check_report_rejects_linked_worktree_git_pointer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    linked = repo.parent / f"{repo.name}-linked"
    run_git(repo, "worktree", "add", "-b", "linked-check-test", str(linked), "HEAD")
    pointer = linked / ".git"
    original = pointer.read_bytes()
    monkeypatch.chdir(linked)

    exit_code = cli.main(_command(linked, pointer))

    assert exit_code == 1
    assert pointer.read_bytes() == original
    assert "trusted reviewer input" in capsys.readouterr().err


def test_check_reports_committed_cyclic_symlink_without_aborting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = setup_repo(tmp_path, behavior_changed=True)
    loop = repo / "src/cyclic-link"
    try:
        loop.symlink_to("cyclic-link")
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"creating a symlink is unavailable: {exc}")
    run_git(repo, "add", "src/cyclic-link")
    run_git(repo, "commit", "-m", "add cyclic symlink")
    if "120000" not in run_git(repo, "ls-tree", "HEAD", "src/cyclic-link"):
        pytest.skip("Git did not preserve the fixture as a symlink")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:" + "a" * 64)
    monkeypatch.setattr(cli, "_run_check", lambda _args: (_passing_result(), 0))
    report = repo / "report.md"

    exit_code = cli.main(_command(repo, report))

    assert exit_code == 2
    assert "WARN" in capsys.readouterr().err
    rendered = report.read_text(encoding="utf-8")
    assert "src/cyclic-link" in rendered
    assert "symlink" in rendered
