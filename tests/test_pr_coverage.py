"""Two-sided patch accounting and conservative PR aggregation tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.specoracle.coverage import (
    PatchEvidenceError,
    PatchHunk,
    assess_pr_decision,
    hunk_ranges_fit_function,
    parse_patch_output,
    reconcile_patch,
)
from src.specoracle.cli import _coverage_for_selected_target
from src.specoracle.extract.changes import (
    ChangeInventory,
    GitChange,
    InventoryEntry,
    ResolvedChangeRange,
    classify_change,
    read_change_inventory,
    resolve_change_range,
)
from src.specoracle.extract.parser import PublicFunction
from src.specoracle.report import _append_pr_inventory


def run_git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout


def write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "src/app.py",
        "def run(value: int) -> int:\n"
        '    """Run with a value."""\n'
        "    result = value + 1\n"
        "    return result\n",
    )
    write(tmp_path, "docs/guide.md", "Guide text.\n")
    write(tmp_path, "copy-source.py", "VALUE = 1\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "src/app.py",
        "def run(value: int) -> int:\n"
        '    """Run with a value."""\n'
        "    result = value + 2\n"
        "    return result\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")
    return tmp_path


def test_patch_parser_preserves_quoted_paths_and_both_hunk_sides() -> None:
    patch = (
        b'diff --git "src/a b|c.py" "src/a b|c.py"\n'
        b'--- "src/a b|c.py"\n'
        b'+++ "src/a b|c.py"\n'
        b"@@ -3 +3 @@\n"
        b"-    return a\n"
        b"+    return b\n"
    )

    blocks = parse_patch_output(patch)

    assert blocks[0].old_path == b"src/a b|c.py"
    assert blocks[0].new_path == b"src/a b|c.py"
    assert blocks[0].hunks == (PatchHunk(3, 1, 3, 1),)


def test_patch_parser_fails_closed_on_malformed_path_or_hunk() -> None:
    with pytest.raises(PatchEvidenceError, match="quoted"):
        parse_patch_output(b'diff --git "unterminated\n')
    with pytest.raises(PatchEvidenceError, match="hunk"):
        parse_patch_output(b"diff --git a.py a.py\n--- a.py\n+++ a.py\n@@ broken @@\n")
    with pytest.raises(PatchEvidenceError, match="hunk"):
        parse_patch_output(
            b"diff --git a.py a.py\n--- a.py\n+++ a.py\n@@ -1 +1 @@bad\n-x\n+y\n"
        )
    with pytest.raises(PatchEvidenceError, match="outside Git patch"):
        parse_patch_output(b"leading garbage\ndiff --git a.py a.py\n")


def test_reconciliation_uses_same_resolved_git_range(repo: Path) -> None:
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)

    coverage = reconcile_patch(repo, revision, inventory)

    assert coverage.complete is True
    assert coverage.blocks[0].old_path == b"src/app.py"
    assert coverage.blocks[0].new_path == b"src/app.py"
    assert coverage.blocks[0].hunks


def test_reconciliation_accepts_paths_with_spaces(repo: Path) -> None:
    write(repo, "src/a file.py", "def other() -> int:\n    return 1\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "add spaced path")
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)

    coverage = reconcile_patch(repo, revision, inventory)

    assert coverage.complete, (inventory.entries, coverage.blocks, coverage.reason)


@pytest.mark.parametrize("metadata_change", ["rename", "mode"])
def test_metadata_only_change_preserves_selected_path_coverage(
    repo: Path, metadata_change: str
) -> None:
    if metadata_change == "rename":
        (repo / "docs/guide.md").rename(repo / "docs/guide-renamed.md")
        run_git(repo, "add", "-A")
    else:
        run_git(repo, "update-index", "--chmod=+x", "copy-source.py")
    run_git(repo, "commit", "-m", f"metadata-only {metadata_change}")
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)

    patch = reconcile_patch(repo, revision, inventory)
    pr_complete, reason, selected_path_covered = _coverage_for_selected_target(
        repo,
        revision,
        inventory,
        selected_path="src/app.py",
        target="run",
    )
    decision = assess_pr_decision(
        inventory,
        selected_path=b"src/app.py",
        target_verdict="PASS",
        checks_complete=True,
        target_selection_valid=True,
        coverage_complete=pr_complete,
    )

    assert patch.complete, (
        patch.reason,
        [
            (entry.change.status, entry.change.old_path, entry.change.new_path)
            for entry in inventory.entries
        ],
        patch.blocks,
    )
    assert any(block.metadata_only for block in patch.blocks)
    assert not pr_complete
    assert "more than the selected implementation path" in reason
    assert selected_path_covered is True
    assert decision.status == "WARN"


def test_type_change_does_not_discard_selected_path_coverage(repo: Path) -> None:
    link_path = repo / "copy-source.py"
    link_path.unlink()
    try:
        link_path.symlink_to("src/app.py")
    except OSError as exc:
        pytest.skip(f"creating a symlink is unavailable: {exc}")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "replace regular file with symlink")
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)

    patch = reconcile_patch(repo, revision, inventory)
    pr_complete, _reason, selected_path_covered = _coverage_for_selected_target(
        repo,
        revision,
        inventory,
        selected_path="src/app.py",
        target="run",
    )

    assert any(entry.change.status == "T" for entry in inventory.entries)
    assert patch.complete, (
        patch.reason,
        len(inventory.entries),
        len(patch.blocks),
        [
            (entry.change.status, entry.change.old_path, entry.change.new_path)
            for entry in inventory.entries
        ],
        patch.blocks,
    )
    assert not pr_complete
    assert selected_path_covered is True


def test_target_evidence_requires_exact_inventory_path() -> None:
    paths = (b"shipping.py", b"case/shipping.py")
    inventory = ChangeInventory(
        ResolvedChangeRange("base", "head", "a" * 40, "b" * 40, "a" * 40),
        tuple(
            classify_change(
                GitChange("M", "100644", "100644", "a" * 40, "b" * 40, None, path, path)
            )
            for path in paths
        ),
    )
    lines: list[str] = []

    _append_pr_inventory(
        lines,
        inventory,
        selected_path="case/shipping.py",
        target_verdict="PASS",
        selected_path_coverage=True,
        target_statuses=(("case/shipping.py::qualifies", "PASS"),),
    )

    rows = [line for line in lines if line.startswith("| M |")]
    assert len(rows) == 2
    assert "target pass (qualifies)" not in rows[0]
    assert "| unverified |" in rows[0]
    assert "target pass (qualifies)" in rows[1]


@pytest.mark.parametrize(
    "patch",
    [
        b"diff --git src/app.py src/app.py\n--- unrelated.py\n+++ unrelated.py\n@@ -3 +3 @@\n-a\n+b\n",
        b"diff --git src/app.py src/app.py\nBinary files src/app.py and src/app.py differ\n",
        b"diff --git a/src/app.py b/src/app.py\n--- a/src/app.py\n+++ b/src/app.py\n@@ -3 +3 @@\n",
    ],
)
def test_reconciliation_rejects_unified_identity_conflict_and_binary_patch(
    repo: Path, monkeypatch: pytest.MonkeyPatch, patch: bytes
) -> None:
    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)
    monkeypatch.setattr("src.specoracle.coverage.read_patch_diff", lambda *_: patch)

    coverage = reconcile_patch(repo, revision, inventory)

    assert not coverage.complete


def test_nested_callable_change_is_not_credited_to_outer_public_function() -> None:
    function = PublicFunction("src/app.py", "run", "def run():", "", 1, 5)
    source = "def run():\n    def _helper():\n        return 1\n    return 2\n"

    assert not hunk_ranges_fit_function(
        (PatchHunk(3, 1, 3, 1),),
        base_function=function,
        head_function=function,
        base_source=source,
        head_source=source,
    )


def test_bare_carriage_return_line_endings_are_not_credited_to_callable() -> None:
    function = PublicFunction("src/app.py", "run", "def run():", "", 2, 4)
    source = "module_setting = 1\rdef run():\r    return 2\r"

    assert not hunk_ranges_fit_function(
        (PatchHunk(2, 1, 2, 1),),
        base_function=function,
        head_function=function,
        base_source=source,
        head_source=source,
    )


def test_hunk_ranges_require_old_and_new_side_callable_coverage() -> None:
    function = PublicFunction("src/app.py", "run", "def run():", "", 2, 6)

    assert hunk_ranges_fit_function(
        (PatchHunk(3, 1, 3, 1),),
        base_function=function,
        head_function=function,
    )
    assert not hunk_ranges_fit_function(
        (PatchHunk(1, 1, 3, 1),),
        base_function=function,
        head_function=function,
    )
    assert not hunk_ranges_fit_function(
        (PatchHunk(3, 1, 8, 1),),
        base_function=function,
        head_function=function,
    )
    assert not hunk_ranges_fit_function(
        (PatchHunk(2, 0, 3, 1),),
        base_function=None,
        head_function=function,
    )


def _inventory(*paths: tuple[bytes, str, str]) -> ChangeInventory:
    sha = "a" * 40
    revision = ResolvedChangeRange("base", "head", sha, sha, sha)
    entries = []
    for path, category, disposition in paths:
        change = GitChange(
            status="M",
            old_mode="100644",
            new_mode="100644",
            old_oid="1" * 40,
            new_oid="2" * 40,
            score=None,
            old_path=path,
            new_path=path,
        )
        classified = classify_change(change)
        if category != "python_behavior" or disposition != "behavior":
            endpoint = classified.endpoints[0]
            classified = InventoryEntry(
                change=change,
                endpoints=(
                    endpoint.__class__(
                        path=path,
                        side="new",
                        category=category,
                        disposition=disposition,
                        reason="test fixture",
                    ),
                ),
                disposition=disposition,
                reason="test fixture",
            )
        entries.append(classified)
    return ChangeInventory(revision, tuple(entries))


@pytest.mark.parametrize(
    ("inventory", "selected", "target_status", "checks", "coverage", "expected"),
    [
        (
            _inventory((b"README.md", "documentation_candidate", "unverified")),
            b"src/a.py",
            "PASS",
            True,
            True,
            ("NOT CHECKED", 2),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/b.py",
            "PASS",
            True,
            True,
            ("INCOMPLETE", 1),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/a.py",
            None,
            False,
            False,
            ("INCOMPLETE", 1),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/a.py",
            "FAIL",
            True,
            True,
            ("FAIL", 1),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/a.py",
            "WARN",
            True,
            True,
            ("WARN", 2),
        ),
        (
            _inventory(
                (b"src/a.py", "python_behavior", "behavior"),
                (b"docs/prompt.md", "documentation_candidate", "unverified"),
            ),
            b"src/a.py",
            "PASS",
            True,
            True,
            ("WARN", 2),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/a.py",
            "PASS",
            True,
            False,
            ("WARN", 2),
        ),
        (
            _inventory((b"src/a.py", "python_behavior", "behavior")),
            b"src/a.py",
            "PASS",
            True,
            True,
            ("PASS", 0),
        ),
    ],
)
def test_pr_result_and_exit_are_computed_together(
    inventory: ChangeInventory,
    selected: bytes,
    target_status: str | None,
    checks: bool,
    coverage: bool,
    expected: tuple[str, int],
) -> None:
    decision = assess_pr_decision(
        inventory,
        selected_path=selected,
        target_verdict=target_status,
        checks_complete=checks,
        target_selection_valid=True,
        coverage_complete=coverage,
    )

    assert (decision.status, decision.exit_code) == expected
