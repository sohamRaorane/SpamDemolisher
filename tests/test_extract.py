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
        f"def target(x: int = 1, secret=lambda: '{LAMBDA_MARKER}') -> int:\n"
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


def test_parser_preserves_literals_and_masks_complex() -> None:
    source = (
        f"@{DECORATOR_MARKER}\n"
        f"def rich(a: int, b: str = 'hi', c: float = -1.5, "
        f"d={ANNOTATION_MARKER}(), e=lambda: '{LAMBDA_MARKER}', "
        f"f: {ANNOTATION_MARKER}() = 3, *args: int, flag: bool = True, "
        "**kw: str) -> int:\n"
        '    """Rich docstring."""\n'
        f"    return len('{BODY_MARKER}')\n"
    )
    functions = parse_public_functions(source, "mod.py")
    assert len(functions) == 1
    fn = functions[0]
    assert fn.docstring == "Rich docstring."
    assert "b: str = 'hi'" in fn.signature
    assert "c: float = -1.5" in fn.signature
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


def test_git_extraction_excludes_bodies_and_unchanged(repo: Path) -> None:
    extraction = extract_changes("main", "HEAD", "ticket body", repo=repo)
    payload = to_payload(extraction)
    serialized = json.dumps(payload)

    assert set(payload) == {"ticket", "functions"}
    for record in payload["functions"]:
        assert set(record) == {"path", "name", "signature", "docstring"}

    names = [record["name"] for record in payload["functions"]]
    assert "target" in names  # body-only change at head
    assert "fresh" in names  # added file
    assert "unchanged" not in names
    assert "_private" not in names
    assert "helper" not in names  # test files skipped
    assert "gone" not in names  # deleted function

    for marker in (BODY_MARKER, LAMBDA_MARKER, DIRTY_MARKER):
        assert marker not in serialized
    # Committed-head signature, not the dirty worktree signature.
    target = next(r for r in payload["functions"] if r["name"] == "target")
    assert "x: int = 1" in target["signature"]
    assert "secret = ..." in target["signature"]
    assert target["docstring"] == "Target docstring."

    # Changed lines stay internal and separate from the payload.
    assert extraction.changed_lines["mod.py"]
    assert extraction.changed_lines["added.py"]
    assert {d.name for d in extraction.deleted_functions} == {"gone"}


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
