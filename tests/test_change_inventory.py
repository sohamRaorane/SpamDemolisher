"""Committed Git inventory tests for the Stage 2 scope classifier."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.specoracle.extract.changes import (
    ChangeInventoryError,
    classify_change,
    classify_path,
    parse_raw_diff,
    read_change_inventory,
    render_path,
    resolve_change_range,
)
from src.specoracle.extract.git_reader import _extract_changes_from_resolved_range


def run_git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return completed.stdout


def write(repo: Path, relative: str, content: str) -> None:
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(tmp_path, "src/app.py", "def run() -> int:\n    return 1\n")
    write(tmp_path, "copy-source.py", "def copied() -> int:\n    return 2\n")
    write(tmp_path, "docs/guide.md", "Guide.\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    return tmp_path


def _raw_record(
    status: bytes,
    paths: tuple[bytes, ...],
    *,
    old_mode: bytes = b"100644",
    new_mode: bytes = b"100644",
    score: bytes = b"",
) -> bytes:
    header = (
        b":"
        + old_mode
        + b" "
        + new_mode
        + b" "
        + b"1" * 40
        + b" "
        + b"2" * 40
        + b" "
        + status
        + score
    )
    return b"\x00".join((header, *paths, b""))


def test_raw_parser_preserves_unusual_and_invalid_path_bytes() -> None:
    path = b"src/line\tbreak\nquote\xff.py"
    parsed = parse_raw_diff(_raw_record(b"M", (path,)))

    assert parsed[0].old_path == path
    assert parsed[0].new_path == path
    assert render_path(path) == '"src/line\\tbreak\\nquote\\udcff.py"'
    assert classify_path(path).category == "unknown"


def test_raw_parser_tracks_rename_copy_and_deletion_endpoints() -> None:
    old, new = b"old.py", b"new.py"
    records = parse_raw_diff(
        _raw_record(b"R", (old, new), score=b"100")
        + _raw_record(b"C", (old, b"copy.py"), score=b"100")
        + _raw_record(b"D", (b"gone.py",), old_mode=b"100644", new_mode=b"000000")
    )

    assert records[0].changed_paths == (old, new)
    assert records[1].changed_paths == (b"copy.py",)
    assert records[1].old_path == old  # provenance is retained
    assert records[2].changed_paths == (b"gone.py",)
    assert records[2].new_path is None


@pytest.mark.parametrize(
    "raw",
    [
        b"not a header\x00path\x00",
        _raw_record(b"M", (b"missing-terminator",))[:-1],
        _raw_record(b"M", ()),
        _raw_record(b"R", (b"only-old",), score=b"100"),
        _raw_record(b"R", (b"old", b"new"), score=b"101"),
    ],
)
def test_raw_parser_fails_closed_on_malformed_records(raw: bytes) -> None:
    with pytest.raises(ChangeInventoryError):
        parse_raw_diff(raw)


@pytest.mark.parametrize(
    ("path", "category", "disposition"),
    [
        (b"config/runtime.py", "configuration_review", "human_review"),
        (b"setup.py", "configuration_review", "human_review"),
        (b"tests/test_app.py", "python_tests", "unverified"),
        (b"src/app.py", "python_behavior", "behavior"),
        (b"docs/prompt.md", "documentation_candidate", "unverified"),
        (b"documentation/logo.png", "asset_candidate", "unverified"),
        (b"assets/logo.png", "unknown", "unknown"),
        (b"README-runtime.txt", "unknown", "unknown"),
        (b"README.md", "documentation_candidate", "unverified"),
        (b"README", "documentation_candidate", "unverified"),
        (b"CHANGELOG", "documentation_candidate", "unverified"),
        (b"CONTRIBUTING", "documentation_candidate", "unverified"),
        (b"LICENSE", "documentation_candidate", "unverified"),
        (b"service.rs", "other_language_unsupported", "unsupported"),
        (b"bad-\xff.py", "unknown", "unknown"),
    ],
)
def test_classifier_uses_priority_and_conservative_categories(
    path: bytes, category: str, disposition: str
) -> None:
    result = classify_path(path)

    assert result.category == category
    assert result.disposition == disposition


def test_target_extraction_ignores_ambient_no_prefix_diff_setting(repo: Path) -> None:
    write(repo, "src/app.py", "def run() -> int:\n    return 3\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "change implementation")
    head = run_git(repo, "rev-parse", "HEAD").strip()
    base = run_git(repo, "rev-parse", "main").strip()
    run_git(repo, "config", "diff.noprefix", "true")
    run_git(repo, "config", "diff.external", "false")

    extraction = _extract_changes_from_resolved_range(
        repo,
        base_sha=base,
        head_sha=head,
        merge_base_sha=base,
        ticket_text="run returns an integer",
    )

    assert extraction.changed_lines["src/app.py"]


def test_target_extraction_pins_rename_detection(repo: Path) -> None:
    run_git(repo, "mv", "src/app.py", "src/renamed.py")
    write(repo, "src/renamed.py", "def run() -> int:\n    return 3\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "rename implementation")
    head = run_git(repo, "rev-parse", "HEAD").strip()
    base = run_git(repo, "rev-parse", "main").strip()
    run_git(repo, "config", "diff.renames", "false")
    without_ambient_renames = _extract_changes_from_resolved_range(
        repo,
        base_sha=base,
        head_sha=head,
        merge_base_sha=base,
        ticket_text="run returns an integer",
    )
    run_git(repo, "config", "diff.renames", "true")
    with_ambient_renames = _extract_changes_from_resolved_range(
        repo,
        base_sha=base,
        head_sha=head,
        merge_base_sha=base,
        ticket_text="run returns an integer",
    )

    assert without_ambient_renames.changed_lines == with_ambient_renames.changed_lines


def test_rename_carries_more_restrictive_endpoint_disposition() -> None:
    old = b"src/app.py"
    new = b"docs/prompt.md"
    change = parse_raw_diff(_raw_record(b"R", (old, new), score=b"100"))[0]

    entry = classify_change(change)

    assert [endpoint.category for endpoint in entry.endpoints] == [
        "python_behavior",
        "documentation_candidate",
    ]
    assert entry.disposition == "unverified"
    assert "most restrictive" in entry.reason


def test_inventory_uses_committed_range_and_pins_local_diff_configuration(
    repo: Path,
) -> None:
    write(repo, "src/app.py", "def run() -> int:\n    return 2\n")
    (repo / "documentation").mkdir()
    run_git(repo, "mv", "docs/guide.md", "documentation/guide.md")
    write(repo, "copy.py", "def copied() -> int:\n    return 2\n")
    write(repo, "tests/test_run.py", "def test_run():\n    assert True\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", "head")

    # These settings would change default rename detection, path quoting, and
    # hunk formatting. Inventory must use the implementation's pinned options.
    run_git(repo, "config", "diff.renames", "false")
    run_git(repo, "config", "diff.renameLimit", "1")
    run_git(repo, "config", "core.quotePath", "false")
    run_git(repo, "config", "diff.noprefix", "true")
    run_git(repo, "config", "diff.interHunkContext", "12")
    run_git(repo, "config", "diff.suppressBlankEmpty", "true")
    write(repo, "src/app.py", "def run() -> int:\n    return 99\n")
    write(repo, "untracked.py", "def ignored() -> None:\n    pass\n")

    revision = resolve_change_range(repo, "main", "HEAD")
    inventory = read_change_inventory(repo, revision)
    changes = {entry.change.status: entry.change for entry in inventory.entries}
    renamed = next(entry for entry in inventory.entries if entry.change.status == "R")
    copied = next(
        entry for entry in inventory.entries if entry.change.new_path == b"copy.py"
    )

    assert revision.base_sha == run_git(repo, "rev-parse", "main").strip()
    assert revision.head_sha == run_git(repo, "rev-parse", "HEAD").strip()
    assert renamed.change.old_path == b"docs/guide.md"
    assert renamed.change.new_path == b"documentation/guide.md"
    assert renamed.disposition == "unverified"
    assert copied.change.status == "C"
    assert copied.change.old_path == b"copy-source.py"
    assert copied.change.changed_paths == (b"copy.py",)
    assert any(
        endpoint.category == "python_tests"
        for entry in inventory.entries
        for endpoint in entry.endpoints
    )
    assert not any(
        endpoint.path == b"untracked.py"
        for entry in inventory.entries
        for endpoint in entry.endpoints
    )
    assert changes


def test_inventory_reports_git_mode_changes(repo: Path) -> None:
    write(repo, "src/app.py", "def run() -> int:\n    return 2\n")
    run_git(repo, "add", "src/app.py")
    run_git(repo, "update-index", "--chmod=+x", "src/app.py")
    run_git(repo, "commit", "-m", "mode change")

    inventory = read_change_inventory(repo, resolve_change_range(repo, "main", "HEAD"))

    entry = inventory.entries[0]
    assert entry.change.old_mode == "100644"
    assert entry.change.new_mode == "100755"
    assert entry.disposition == "human_review"
    assert entry.endpoints[0].category == "special_object"


@pytest.mark.parametrize(
    ("mode", "category", "reason_text"),
    [
        (b"120000", "special_object", "symlink"),
        (b"160000", "special_object", "gitlink/submodule"),
    ],
)
def test_special_git_objects_are_not_classified_by_extension(
    mode: bytes, category: str, reason_text: str
) -> None:
    change = parse_raw_diff(
        _raw_record(b"M", (b"config/runtime.py",), old_mode=mode, new_mode=mode)
    )[0]

    entry = classify_change(change)

    assert entry.endpoints[0].category == category
    assert entry.disposition == "human_review"
    assert reason_text in entry.reason


def test_committed_gitlink_is_reported_even_when_git_config_ignores_submodules(
    repo: Path,
) -> None:
    run_git(repo, "config", "diff.ignoreSubmodules", "all")
    gitlink_oid = "3" * 40
    run_git(
        repo,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{gitlink_oid},src/runtime.py",
    )
    run_git(repo, "commit", "-m", "add runtime gitlink")

    inventory = read_change_inventory(repo, resolve_change_range(repo, "main", "HEAD"))

    matching = [
        entry
        for entry in inventory.entries
        if entry.change.new_path == b"src/runtime.py"
    ]
    assert len(matching) == 1
    assert matching[0].change.new_mode == "160000"
    assert matching[0].disposition == "human_review"
    assert matching[0].endpoints[0].category == "special_object"


def test_python_symlink_blob_is_not_parsed_as_implementation_source(
    repo: Path,
) -> None:
    write(repo, "src/app.py", "def run() -> int:\n    return 3\n")
    linked_path = repo / "src/link.py"
    try:
        linked_path.symlink_to("../module.py")
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"creating a symlink is unavailable: {exc}")
    run_git(repo, "add", "src/app.py", "src/link.py")
    run_git(repo, "commit", "-m", "change implementation and add Python symlink")
    if "120000" not in run_git(repo, "ls-tree", "HEAD", "src/link.py"):
        pytest.skip("Git did not preserve the fixture as a symlink")

    revision = resolve_change_range(repo, "main", "HEAD")
    extraction = _extract_changes_from_resolved_range(
        repo,
        base_sha=revision.base_sha,
        head_sha=revision.head_sha,
        merge_base_sha=revision.merge_base_sha,
        ticket_text="run is an integer calculation",
    )

    assert any(function.path == "src/app.py" for function in extraction.functions)
    assert all(function.path != "src/link.py" for function in extraction.functions)
    assert "src/link.py" not in extraction.changed_lines
