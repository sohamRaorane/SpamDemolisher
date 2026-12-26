"""CLI and report tests for the no-execution scope command."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.specoracle import cli
from src.specoracle.extract.changes import resolve_change_range, read_change_inventory
from src.specoracle.report import ScopeReport, render_scope_markdown


def run_git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout


def write(repo: Path, relative: str, text: str) -> Path:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(tmp_path, "src/app.py", "def run() -> int:\n    return 1\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(tmp_path, "src/app.py", "def run() -> int:\n    return 2\n")
    write(tmp_path, "docs/prompt.md", "runtime prompt\n")
    write(tmp_path, "README-runtime.txt", "not a root doc allowlist item\n")
    write(tmp_path, "assets/logo.png", "not automatically skipped\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")
    return tmp_path


def test_scope_command_writes_complete_inventory_without_execution(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)

    def unexpected(*args: object, **kwargs: object) -> None:
        raise AssertionError("scope must not execute PR code or resolve Docker")

    monkeypatch.setattr(cli, "run_sandbox", unexpected)
    monkeypatch.setattr(cli, "_resolve_image_id", unexpected)
    report_path = repo / "scope-report.md"

    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", str(report_path)]
    )

    assert exit_code == 2
    assert "NOT CHECKED" in capsys.readouterr().out
    report = report_path.read_text(encoding="utf-8")
    assert "**Behavior status:** `NOT CHECKED`" in report
    assert "**Inventory status:** `COMPLETE`" in report
    assert "&quot;src/app.py&quot;" in report
    assert "&quot;docs/prompt.md&quot;" in report
    assert "&quot;README-runtime.txt&quot;" in report
    assert "&quot;assets/logo.png&quot;" in report
    assert "documentation_candidate" in report
    assert "unknown" in report
    assert "runtime inputs" in report


def test_scope_rejects_report_aliasing_tracked_file_before_inventory(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)
    source_path = repo / "src/app.py"
    original = source_path.read_bytes()

    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", "src/app.py"]
    )

    assert exit_code == 1
    assert source_path.read_bytes() == original
    assert "trusted reviewer input" in capsys.readouterr().err


def test_scope_rejects_git_metadata_destination(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)

    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", ".git"]
    )

    assert exit_code == 1
    assert "regular file" in capsys.readouterr().err


def test_scope_rejects_linked_worktree_git_pointer(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    linked = repo.parent / f"{repo.name}-linked"
    run_git(repo, "worktree", "add", "-b", "linked-scope-test", str(linked), "HEAD")
    pointer = linked / ".git"
    original = pointer.read_bytes()
    monkeypatch.chdir(linked)

    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", ".git"]
    )

    assert exit_code == 1
    assert pointer.read_bytes() == original
    assert "trusted reviewer input" in capsys.readouterr().err


def test_scope_reports_committed_cyclic_symlink_without_aborting(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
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
    report_path = repo / "scope-report.md"
    report_path.write_text("stale report", encoding="utf-8")

    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", str(report_path)]
    )

    assert exit_code == 2
    assert "NOT CHECKED" in capsys.readouterr().out
    report = report_path.read_text(encoding="utf-8")
    assert "stale report" not in report
    assert "src/cyclic-link" in report
    assert "symlink" in report


def test_scope_writes_safe_incomplete_report_after_inventory_failure(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo)
    report_path = repo / "incomplete-scope.md"

    def fail_inventory(*args: object, **kwargs: object) -> None:
        raise cli.ChangeInventoryError("injected malformed inventory")

    monkeypatch.setattr(cli, "read_change_inventory", fail_inventory)
    exit_code = cli.main(
        ["scope", "--base", "main", "--head", "HEAD", "--report", str(report_path)]
    )

    assert exit_code == 1
    report = report_path.read_text(encoding="utf-8")
    assert "**Inventory status:** `INCOMPLETE`" in report
    assert "injected malformed inventory" in report
    assert "Merge base:" in report
    assert "INCOMPLETE" in capsys.readouterr().err


def test_incomplete_scope_report_preserves_resolved_range() -> None:
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        repo = Path(directory)
        run_git(repo, "init", "-b", "main")
        run_git(repo, "config", "user.email", "test@example.com")
        run_git(repo, "config", "user.name", "Test User")
        write(repo, "file.txt", "body\n")
        run_git(repo, "add", "-A")
        run_git(repo, "commit", "-m", "base")
        revision = resolve_change_range(repo, "main", "HEAD")
        report = render_scope_markdown(
            ScopeReport(
                base_ref="main",
                head_ref="HEAD",
                revision=revision,
                inventory=None,
                inventory_complete=False,
                reason="malformed raw diff",
            )
        )

    assert "**Inventory status:** `INCOMPLETE`" in report
    assert revision.base_sha in report
    assert revision.head_sha in report
    assert "malformed raw diff" in report


def test_scope_renderer_treats_hostile_table_text_as_inert(repo: Path) -> None:
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)
    report = render_scope_markdown(
        ScopeReport(
            base_ref="main`</code>|**forged**",
            head_ref="HEAD",
            revision=revision,
            inventory=inventory,
            inventory_complete=True,
        )
    )

    assert "**forged**" not in report
    assert "|**forged**|" not in report
