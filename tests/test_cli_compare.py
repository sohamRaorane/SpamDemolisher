from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from specoracle import cli
from specoracle.verify.compare import CompareResult


def _git_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)


def _result(status: str) -> CompareResult:
    return CompareResult(
        status,
        "a" * 40,
        "b" * 40,
        "sha256:" + "c" * 64,
        "sha256:" + "d" * 64,
        5,
        (),
        (),
        (),
        (),
    )


def test_compare_cli_writes_limited_no_difference_report(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("print('trusted')\n", encoding="utf-8")
    report = tmp_path / "report.md"
    calls: list[tuple[object, ...]] = []

    def compare(*args, **kwargs):
        calls.append((*args, kwargs))
        return _result("NO DIFFERENCE OBSERVED")

    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
            "--seed",
            "5",
        ]
    )

    assert code == 0
    assert "No difference observed for these inputs only." in report.read_text(
        encoding="utf-8"
    )
    assert "does not establish behavioral equivalence" in report.read_text(
        encoding="utf-8"
    )
    assert calls and calls[0][-2] == ("httpx",)


def test_compare_cli_writes_incomplete_report_when_revision_is_invalid(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "missing-base",
            "--head",
            "missing-head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert "**Status:** INCOMPLETE" in report.read_text(encoding="utf-8")
    assert "No comparison evidence was produced." in report.read_text(encoding="utf-8")


def test_compare_cli_writes_report_when_harness_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "missing-base",
            "--head",
            "missing-head",
            "--harness",
            str(tmp_path / "missing-harness.py"),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    markdown = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in markdown
    assert "missing-harness.py" in markdown


def test_git_root_ignores_inherited_repository_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    redirected = tmp_path / "redirected"
    _git_repo(repo)
    _git_repo(redirected)
    monkeypatch.setenv("GIT_DIR", str(redirected / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(redirected))

    assert cli._resolve_git_root(repo) == repo.resolve()


def test_compare_cli_rejects_report_inside_checkout(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = repo / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not report.exists()


def test_compare_cli_rejects_report_inside_common_git_directory(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = repo / ".git" / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not report.exists()


def test_report_write_stays_anchored_after_parent_path_is_replaced(
    tmp_path: Path, monkeypatch
) -> None:
    if os.name == "nt":
        pytest.skip("POSIX directory handles are platform-specific")
    repo = tmp_path / "repo"
    _git_repo(repo)
    report = tmp_path / "out" / "report.md"
    report.parent.mkdir()
    moved = tmp_path / "moved-report-parent"
    original_open = cli._open_posix_directory_chain

    def replace_after_open(parent: Path) -> int:
        parent_fd = original_open(parent)
        parent.rename(moved)
        parent.mkdir()
        return parent_fd

    monkeypatch.setattr(cli, "_open_posix_directory_chain", replace_after_open)

    cli._write_local_report_atomic(
        repo=repo,
        raw_report=str(report),
        content="report",
        base_dir=repo,
        protected_paths=(),
        forbid_inside_repo=True,
    )

    assert not report.exists()
    assert (moved / report.name).read_text(encoding="utf-8") == "report"
    assert not tuple(moved.glob(".specoracle-report-*.tmp"))


def test_compare_cli_does_not_overwrite_oversized_harness_with_error_report(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    original = b"x" * (64 * 1024 + 1)
    harness.write_bytes(original)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(harness),
        ]
    )

    assert code == 2
    assert harness.read_bytes() == original


def test_compare_cli_rejects_harness_inside_checkout_before_reading(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = repo / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert harness.read_text(encoding="utf-8") == "pass\n"
    assert "INCOMPLETE" in report.read_text(encoding="utf-8")


def test_compare_cli_passes_unresolved_harness_path_to_compare_revisions(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    target = tmp_path / "real_harness.py"
    target.write_text("pass\n", encoding="utf-8")
    link = tmp_path / "link_harness.py"
    try:
        link.symlink_to(target)
    except OSError:
        # Windows without Developer Mode or symlink privilege cannot create symlinks.
        return
    report = tmp_path / "report.md"
    seen_harness: list[object] = []

    def compare(*args, **kwargs):
        seen_harness.append(args[3])
        return _result("INCOMPLETE")

    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(link),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert seen_harness == [link.absolute()]


def test_compare_cli_blocks_report_redirected_into_checkout_during_compare(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    parent_link = tmp_path / "parent_link"
    report = parent_link / "report.md"
    use_symlink = False
    try:
        parent_link.symlink_to(outside, target_is_directory=True)
        use_symlink = True
    except OSError:
        parent_link.mkdir()

    redirected = {"active": False}
    original_resolve = Path.resolve

    def patched_resolve(self: Path, strict: bool = False) -> Path:
        if not use_symlink and redirected["active"] and self == parent_link:
            return repo.resolve(strict=False)
        return original_resolve(self, strict=strict)

    def compare(*_args, **_kwargs):
        if use_symlink:
            parent_link.unlink()
            parent_link.symlink_to(repo, target_is_directory=True)
        else:
            redirected["active"] = True
        return _result("NO DIFFERENCE OBSERVED")

    monkeypatch.setattr(Path, "resolve", patched_resolve)
    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not (repo / "report.md").exists()
