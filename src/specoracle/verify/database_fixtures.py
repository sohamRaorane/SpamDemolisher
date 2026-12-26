"""Known-good and labeled-bug SQLite adapter fixtures."""

from __future__ import annotations

from .adapter_plans import SqlitePlan
from .database_adapter import run_sqlite_plan
from .sandbox import SandboxLimits, SandboxResult


def run_database_fixture(
    name: str,
    *,
    image: str,
    limits: SandboxLimits,
    docker_executable: str = "docker",
) -> SandboxResult:
    """Run one explicit synthetic fixture; unknown fixture names fail closed."""
    fixtures = {
        "good": (
            ["CREATE TABLE orders (total INTEGER)", "INSERT INTO orders VALUES (501)"],
            "SELECT total FROM orders",
            [[501]],
        ),
        "buggy": (
            ["CREATE TABLE orders (total INTEGER)", "INSERT INTO orders VALUES (500)"],
            "SELECT total FROM orders",
            [[501]],
        ),
        "isolation": (
            ["CREATE TABLE scratch (value INTEGER)"],
            "SELECT value FROM scratch",
            [],
        ),
    }
    try:
        setup, query, expected = fixtures[name]
    except KeyError as exc:
        raise ValueError(f"unknown SQLite fixture: {name}") from exc
    plan = SqlitePlan.from_mapping(
        {
            "version": 1,
            "kind": "sqlite",
            "setup": setup,
            "query": query,
            "expected_rows": expected,
        }
    )
    return run_sqlite_plan(
        plan=plan,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )
