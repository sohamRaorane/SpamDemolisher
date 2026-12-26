"""Tests for safe construction of the disposable SQLite sandbox check."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.specoracle.verify import database_adapter as adapter
from src.specoracle.verify.sandbox import SandboxResult


def test_sqlite_adapter_stages_each_run_in_private_container_tempdir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run(command: list[str], **kwargs: object) -> SandboxResult:
        captured["command"] = command
        captured.update(kwargs)
        return SandboxResult(0, False, "SPECORACLE_SQLITE:passed\n", "", 0.1, "test")

    monkeypatch.setattr(adapter, "run_sandbox", fake_run)
    result = adapter.run_sqlite_check(
        setup=[
            "CREATE TABLE orders (total INTEGER)",
            "INSERT INTO orders VALUES (501)",
        ],
        query="SELECT total FROM orders",
        expected_rows=[[501]],
    )

    assert result.exit_code == 0
    command = captured["command"]
    assert isinstance(command, list)
    assert command[:3] == ["python", "-B", "-c"]
    assert "TemporaryDirectory" in command[3]
    assert "read-only SELECT" in adapter.run_sqlite_check.__doc__
    assert captured["files"] == {}
    assert isinstance(captured["source_root"], Path)


@pytest.mark.parametrize(
    ("setup", "query", "expected", "message"),
    [
        ("not-a-sequence", "SELECT 1", [], "setup must be a sequence"),
        ([""], "SELECT 1", [], "setup statement must be a non-empty"),
        ([], "DELETE FROM orders", [], "one read-only SELECT"),
        ([], "SELECT 1; SELECT 2", [], "one read-only SELECT"),
        (
            ["/* plan comment */ ATTACH DATABASE '/tmp/external.db' AS external"],
            "SELECT 1",
            [],
            "unsupported file or extension",
        ),
        ([], "SELECT 1", [float("nan")], "JSON values"),
    ],
)
def test_sqlite_adapter_rejects_unsafe_or_invalid_inputs(
    setup: object,
    query: str,
    expected: object,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        adapter.run_sqlite_check(
            setup=setup,  # type: ignore[arg-type]
            query=query,
            expected_rows=expected,  # type: ignore[arg-type]
        )


def test_sqlite_adapter_rejects_excessive_setup() -> None:
    with pytest.raises(ValueError, match="too many SQL statements"):
        adapter.run_sqlite_check(
            setup=["SELECT 1"] * 33,
            query="SELECT 1",
            expected_rows=[[1]],
        )
