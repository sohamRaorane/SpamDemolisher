"""Tests for the M1 spec extractor: leak safety and committed-head reads."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.specoracle.extract import (  # noqa: E402
    ExtractError,
    extract_changes,
    parse_public_functions,
    to_payload,
)

BODY_MARKER = "DISTINCTIVE_BODY_MARKER_9f27"
LAMBDA_MARKER = "DISTINCTIVE_LAMBDA_MARKER_41c8"
DECORATOR_MARKER = "DISTINCTIVE_DECORATOR_MARKER_77d1"
ANNOTATION_MARKER = "DISTINCTIVE_ANNOTATION_MARKER_03ae"
DIRTY_MARKER = "DIRTY_WORKTREE_MARKER_55e0"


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
    write(
        tmp_path,
        "mod.py",
        '"""Module."""\n'
        "\n"
        "\n"
        "def unchanged(a: int) -> int:\n"
        '    """Unchanged docstring."""\n'
        "    return a + 1\n"
        "\n"
        "\n"
        "def target(x: int = 1) -> int:\n"
        '    """Target docstring."""\n'
        "    return x + 1\n"
        "\n"
        "\n"
        "def gone() -> int:\n"
        '    """Deleted function."""\n'
        "    return 0\n"
        "\n"
        "\n"
        "def _private(x: int) -> int:\n"
        "    return x\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "mod.py",
        '"""Module."""\n'
        "\n"
        "\n"
        "def unchanged(a: int) -> int:\n"
        '    """Unchanged docstring."""\n'
        "    return a + 1\n"
        "\n"
        "\n"
        "def target(x: int = 1) -> int:\n"
        '    """Target docstring."""\n'
        f"    marker = '{BODY_MARKER}'\n"
        "    return x + 2 + len(marker)\n"
        "\n"
        "\n"
        "def _private(x: int) -> int:\n"
        f"    y = '{BODY_MARKER}'\n"
        "    return x + len(y)\n",
    )
    write(
        tmp_path,
        "added.py",
        "def fresh(value: str = 'ok') -> str:\n"
        '    """Fresh docstring."""\n'
        f"    return value + '{BODY_MARKER}'\n",
    )
    write(
        tmp_path,
        "test_mod.py",
        f"def helper() -> int:\n    return len('{BODY_MARKER}')\n",
    )
    write(
        tmp_path,
        "tests/test_thing.py",
        f"def helper() -> int:\n    return len('{BODY_MARKER}')\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")
    # Dirty the worktree after committing: extraction must use the
    # committed head blob, never this uncommitted edit.
    write(
        tmp_path,
        "mod.py",
        '"""Module."""\n'
        "\n\n"
        "def unchanged(a: int) -> int:\n"
        '    """Unchanged docstring."""\n'
        "    return a + 1\n"
        "\n\n"
        f"def target(x: int = 99, dirty: str = '{DIRTY_MARKER}') -> int:\n"
        '    """Dirty docstring."""\n'
        f"    return x + len('{DIRTY_MARKER}')\n",
    )
    return tmp_path


def test_parser_preserves_literals_masks_complex_and_renders_none() -> None:
    source = (
        f"@{DECORATOR_MARKER}\n"
        f"def rich(a: int, b: str = 'hi', c: float = -1.5, "
        f"d={ANNOTATION_MARKER}(), e=lambda: '{LAMBDA_MARKER}', "
        f"f: {ANNOTATION_MARKER}() = 3, g: str | None = None, "
        "*args: int, flag: bool = True, "
        "**kw: str) -> None:\n"
        '    """Rich docstring."""\n'
        f"    return len('{BODY_MARKER}')\n"
    )
    functions = parse_public_functions(source, "mod.py")
    assert len(functions) == 1
    fn = functions[0]
    assert fn.docstring == "Rich docstring."
    assert "b: str = 'hi'" in fn.signature
    assert "c: float = -1.5" in fn.signature
    assert "g: str | None = None" in fn.signature
    assert fn.signature.endswith(") -> None:")
    assert "flag: bool = True" in fn.signature
    assert "**kw: str" in fn.signature
    serialized = json.dumps({"signature": fn.signature, "docstring": fn.docstring})
    for marker in (BODY_MARKER, LAMBDA_MARKER, DECORATOR_MARKER, ANNOTATION_MARKER):
        assert marker not in serialized


def test_parser_skips_private_async_nested_and_methods() -> None:
    source = (
        "def _hidden() -> None:\n"
        "    pass\n"
        "\n"
        "async def afunc() -> None:\n"
        "    pass\n"
        "\n"
        "def outer() -> None:\n"
        "    def inner() -> None:\n"
        "        pass\n"
        "\n"
        "class Thing:\n"
        "    def method(self) -> None:\n"
        "        pass\n"
    )
    names = [fn.name for fn in parse_public_functions(source, "mod.py")]
    assert names == ["outer"]


def test_parser_syntax_error_is_explicit() -> None:
    with pytest.raises(ExtractError, match="syntax error"):
        parse_public_functions("def broken(:\n", "mod.py")


def test_parser_caps_docstring_length() -> None:
    long_doc = "A" * 500
    source = f'def f() -> int:\n    """{long_doc}"""\n    return 1\n'
    fn = parse_public_functions(source, "mod.py")[0]
    assert len(fn.docstring) <= 400
    assert fn.docstring.endswith(" [...]")
    assert "A" * 380 in fn.docstring


def test_git_extraction_excludes_bodies_and_unchanged(repo: Path) -> None:
    extraction = extract_changes("main", "HEAD", "ticket body", repo=repo)
    payload = to_payload(extraction)
    serialized = json.dumps(payload)

    assert set(payload) == {"ticket", "functions"}
    for record in payload["functions"]:
        assert set(record) == {"path", "name", "signature", "docstring"}

    names = [record["name"] for record in payload["functions"]]
    assert "target" in names  # true body-only change at head
    assert "fresh" in names  # added file
    assert "unchanged" not in names
    assert "_private" not in names
    assert "helper" not in names  # test files skipped
    assert "gone" not in names  # deleted function

    for marker in (BODY_MARKER, LAMBDA_MARKER, DIRTY_MARKER):
        assert marker not in serialized
    # Committed-head signature, not the dirty worktree signature.
    target = next(r for r in payload["functions"] if r["name"] == "target")
    assert target["signature"] == "def target(x: int = 1) -> int:"
    assert target["docstring"] == "Target docstring."

    # Changed lines stay internal and separate from the payload.
    assert extraction.changed_lines["mod.py"]
    assert extraction.changed_lines["added.py"]
    assert {d.name for d in extraction.deleted_functions} == {"gone"}


def test_deletion_only_hunk_inside_function_selects_function_not_next(
    tmp_path: Path,
) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    a = 1\n"
        "    b = 2\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 10\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    # Pure deletion inside first(); second() is unchanged and adjacent.
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    a = 1\n"
        "    return a + 2\n"
        "\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 10\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)
    names = [fn.name for fn in extraction.functions]
    assert names == ["first"]
    assert extraction.deleted_functions == ()
    assert extraction.deleted_callable_ranges == {("mod.py", "first"): ((4, 4), (5, 5))}


def test_diff_lines_starting_with_triple_signs_are_counted_inside_hunks(
    tmp_path: Path,
) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """\n'
        "-- old doc\n"
        '    """\n'
        "    return value >= 5\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """\n'
        "++ new doc\n"
        '    """\n'
        "    return value >= 6\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)

    assert [function.name for function in extraction.functions] == ["first"]
    assert extraction.changed_lines["mod.py"] == (3, 5)
    assert extraction.deleted_callable_ranges == {("mod.py", "first"): ((3, 3), (5, 5))}


def test_diff_parser_keeps_triple_sign_docstring_changes_in_hunks(
    tmp_path: Path,
) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """\n'
        "-- old doc\n"
        '    """\n'
        "    return value >= 5\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """\n'
        "++ new doc\n"
        '    """\n'
        "    return value >= 6\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)

    assert [function.name for function in extraction.functions] == ["first"]
    assert extraction.changed_lines["mod.py"] == (3, 5)
    assert extraction.deleted_callable_ranges == {("mod.py", "first"): ((3, 3), (5, 5))}


def test_diff_parser_does_not_split_vertical_tabs_inside_source_lines(
    tmp_path: Path,
) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """prefix\v-old suffix"""\n'
        "    return value >= 5\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "mod.py",
        "def first(value: int) -> bool:\n"
        '    """prefix\v+new suffix"""\n'
        "    return value >= 5\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)

    assert [function.name for function in extraction.functions] == ["first"]
    assert extraction.changed_lines["mod.py"] == (2,)
    assert extraction.deleted_callable_ranges == {("mod.py", "first"): ((2, 2),)}


def test_deletion_between_functions_does_not_select_adjacent(tmp_path: Path) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    return 1\n"
        "\n"
        "# gap comment\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    # Delete only the gap line between functions.
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    return 1\n"
        "\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)
    assert [fn.name for fn in extraction.functions] == []
    assert extraction.deleted_functions == ()


def test_deleted_function_not_confused_with_adjacent_next(tmp_path: Path) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    return 1\n"
        "\n"
        "\n"
        "def removed() -> int:\n"
        '    """Removed docstring."""\n'
        "    return 99\n"
        "\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        "mod.py",
        "def first() -> int:\n"
        '    """First docstring."""\n'
        "    return 1\n"
        "\n"
        "\n"
        "def second() -> int:\n"
        '    """Second docstring."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)
    assert [fn.name for fn in extraction.functions] == []
    assert [(d.path, d.name) for d in extraction.deleted_functions] == [
        ("mod.py", "removed")
    ]


def test_renamed_file_deletion_gap_attributes_base_functions(
    tmp_path: Path,
) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    write(
        tmp_path,
        "pkg/old.py",
        "def kept_a() -> int:\n"
        '    """Kept A."""\n'
        "    return 1\n"
        "\n"
        "\n"
        "def target() -> int:\n"
        '    """Target docstring."""\n'
        "    a = 1\n"
        "    unused = 5\n"
        "    b = 2\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def removed() -> int:\n"
        '    """Removed docstring."""\n'
        "    return 99\n"
        "\n"
        "\n"
        "def kept_b() -> int:\n"
        '    """Kept B."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    run_git(tmp_path, "mv", "pkg/old.py", "pkg/new.py")
    write(
        tmp_path,
        "pkg/new.py",
        "def kept_a() -> int:\n"
        '    """Kept A."""\n'
        "    return 1\n"
        "\n"
        "\n"
        "def target() -> int:\n"
        '    """Target docstring."""\n'
        "    a = 1\n"
        "    b = 2\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def kept_b() -> int:\n"
        '    """Kept B."""\n'
        "    return 2\n",
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)
    assert [(fn.path, fn.name) for fn in extraction.functions] == [
        ("pkg/new.py", "target")
    ]
    assert [(d.path, d.name) for d in extraction.deleted_functions] == [
        ("pkg/new.py", "removed")
    ]


def test_git_quoted_unicode_and_space_paths(tmp_path: Path) -> None:
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    run_git(tmp_path, "config", "core.quotePath", "true")
    path = "pkg/naïve file.py"
    write(tmp_path, path, "def greet() -> str:\n    return 'old'\n")
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "base")
    run_git(tmp_path, "checkout", "-b", "feature")
    write(
        tmp_path,
        path,
        'def greet() -> str:\n    """Greet docstring."""\n    return \'new body\'\n',
    )
    run_git(tmp_path, "add", "-A")
    run_git(tmp_path, "commit", "-m", "head")

    extraction = extract_changes("main", "HEAD", "ticket", repo=tmp_path)
    assert len(extraction.functions) == 1
    fn = extraction.functions[0]
    assert fn.path == path
    assert fn.name == "greet"
    assert fn.docstring == "Greet docstring."
    assert path in extraction.changed_lines


def test_git_extraction_invalid_ref(repo: Path) -> None:
    with pytest.raises(ExtractError, match="invalid"):
        extract_changes("no-such-ref", "HEAD", "ticket", repo=repo)


def test_cli_entry_point_prints_only_ticket_and_interfaces(repo: Path) -> None:
    ticket = repo / "ticket.md"
    ticket.write_text("# Ticket\nDo the thing.\n", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.specoracle.extract",
            "--base",
            "main",
            "--head",
            "HEAD",
            "--ticket",
            str(ticket),
        ],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert set(payload) == {"ticket", "functions"}
    assert payload["ticket"] == "# Ticket\nDo the thing.\n"
    serialized = json.dumps(payload)
    for marker in (BODY_MARKER, LAMBDA_MARKER, DIRTY_MARKER):
        assert marker not in serialized
