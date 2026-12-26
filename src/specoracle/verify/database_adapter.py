"""Run a bounded SQLite behavior check in the restricted sandbox.

The adapter accepts only static setup statements and a read-only SELECT query.
It creates the database under the container's temporary directory for every
run, so state is neither persisted to nor shared with the host.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

from .sandbox import (
    DEFAULT_IMAGE,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)
from .adapter_plans import SqlitePlan

_MAX_STATEMENTS = 32
_MAX_SQL_LENGTH = 4096
_SQL_COMMENT_RE = re.compile(r"(?s)/\*.*?\*/|--[^\r\n]*")
_HARNESS = r"""import json, os, sqlite3, tempfile
setup = json.loads(__import__("sys").argv[1])
query = json.loads(__import__("sys").argv[2])
expected = json.loads(__import__("sys").argv[3])
with tempfile.TemporaryDirectory(prefix="specoracle-db-") as root:
    path = os.path.join(root, "review.sqlite3")
    with sqlite3.connect(path) as connection:
        def authorize_setup(action, arg1, arg2, database, trigger):
            if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA):
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_FUNCTION and (arg2 or arg1 or "").lower() == "load_extension":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        connection.set_authorizer(authorize_setup)
        for statement in setup:
            connection.execute(statement)
        connection.set_authorizer(None)
        actual = [list(row) for row in connection.execute(query).fetchall()]
    if actual != expected:
        raise AssertionError("SQLite result did not match the expected rows")
print("SPECORACLE_SQLITE:passed")
"""


def _validate_sql(statement: object, field: str) -> str:
    if type(statement) is not str or not statement.strip():
        raise ValueError(f"{field} must be a non-empty SQL string")
    if len(statement) > _MAX_SQL_LENGTH or "\x00" in statement:
        raise ValueError(f"{field} is too large or contains a null byte")
    return statement.strip()


def run_sqlite_check(
    *,
    setup: Sequence[str],
    query: str,
    expected_rows: Sequence[Sequence[object]],
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Execute synthetic SQLite setup and compare one query result.

    Every invocation gets a new file in the container's private temporary
    directory. The query must be a single read-only SELECT statement.
    """
    if isinstance(setup, (str, bytes)) or not isinstance(setup, Sequence):
        raise ValueError("setup must be a sequence of SQL statements")
    if len(setup) > _MAX_STATEMENTS:
        raise ValueError("setup has too many SQL statements")
    safe_setup = [_validate_sql(item, "setup statement") for item in setup]
    for statement in safe_setup:
        normalized = _SQL_COMMENT_RE.sub(" ", statement).lstrip().upper()
        if re.match(r"^(?:ATTACH|DETACH)\b", normalized) or re.search(
            r"\bLOAD_EXTENSION\b", normalized
        ):
            raise ValueError("setup uses unsupported file or extension access")
    safe_query = _validate_sql(query, "query")
    if not re.match(r"(?is)^select\b", safe_query) or ";" in safe_query.rstrip(";"):
        raise ValueError("query must be one read-only SELECT statement")
    if type(expected_rows) not in (list, tuple):
        raise ValueError("expected_rows must be a list or tuple")
    try:
        expected = json.dumps(expected_rows, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError("expected_rows must contain JSON values") from exc
    return run_sandbox(
        [
            "python",
            "-B",
            "-c",
            _HARNESS,
            json.dumps(safe_setup, separators=(",", ":")),
            json.dumps(safe_query),
            expected,
        ],
        files={},
        source_root=Path(__file__).resolve().parents[3],
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )


def run_sqlite_plan(
    *,
    plan: SqlitePlan,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Execute a validated SQLite plan in a fresh container-local database."""
    if type(plan) is not SqlitePlan:
        raise ValueError("validated SqlitePlan required")
    plan = SqlitePlan.from_mapping(
        {
            "version": 1,
            "kind": "sqlite",
            "setup": list(plan.setup),
            "query": plan.query,
            "expected_rows": [list(row) for row in plan.expected_rows],
        }
    )
    return run_sqlite_check(
        setup=plan.setup,
        query=plan.query,
        expected_rows=plan.expected_rows,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )
