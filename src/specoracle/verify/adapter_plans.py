"""Versioned, strict plans for the bounded Phase 6 adapters."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TypeAlias

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_PATH = re.compile(r"^/[A-Za-z0-9_./-]{0,255}$")


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate adapter plan field: {key}")
        result[key] = value
    return result


@dataclass(frozen=True)
class WsgiPlan:
    app: str
    method: str
    path: str
    expected_status: int
    expected_body: str
    body: str = ""

    @classmethod
    def from_mapping(cls, raw: object) -> WsgiPlan:
        data = _mapping(raw, "WSGI plan")
        _keys(
            data,
            {
                "version",
                "kind",
                "app",
                "method",
                "path",
                "expected_status",
                "expected_body",
                "body",
            },
            "WSGI plan",
        )
        if (
            type(data["version"]) is not int
            or data["version"] != 1
            or data["kind"] != "wsgi"
        ):
            raise ValueError("unsupported WSGI plan version or kind")
        app, method, path = data["app"], data["method"], data["path"]
        if type(app) is not str or not _NAME.fullmatch(app):
            raise ValueError("app must be a Python identifier")
        if type(method) is not str or method not in {
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            raise ValueError("unsupported HTTP method")
        if (
            type(path) is not str
            or not _PATH.fullmatch(path)
            or ".." in path.split("/")
        ):
            raise ValueError("path must be a bounded local URL path")
        status = data["expected_status"]
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError("expected_status must be an HTTP status code")
        body, expected = data["body"], data["expected_body"]
        if (
            type(body) is not str
            or type(expected) is not str
            or max(len(body.encode()), len(expected.encode())) > 16384
        ):
            raise ValueError(
                "WSGI body values must be strings no larger than 16384 bytes"
            )
        return cls(app, method, path, status, expected, body)


@dataclass(frozen=True)
class SqlitePlan:
    setup: tuple[str, ...]
    query: str
    expected_rows: tuple[tuple[object, ...], ...]

    @classmethod
    def from_mapping(cls, raw: object) -> SqlitePlan:
        data = _mapping(raw, "SQLite plan")
        _keys(
            data, {"version", "kind", "setup", "query", "expected_rows"}, "SQLite plan"
        )
        if (
            type(data["version"]) is not int
            or data["version"] != 1
            or data["kind"] != "sqlite"
        ):
            raise ValueError("unsupported SQLite plan version or kind")
        setup, query, rows = data["setup"], data["query"], data["expected_rows"]
        if (
            type(setup) is not list
            or len(setup) > 32
            or any(
                type(item) is not str
                or not item.strip()
                or len(item) > 4096
                or "\x00" in item
                for item in setup
            )
        ):
            raise ValueError("setup must contain at most 32 bounded SQL statements")
        if (
            type(query) is not str
            or not query.strip()
            or len(query) > 4096
            or not re.match(r"(?is)^select\b", query.lstrip())
        ):
            raise ValueError("query must be a bounded SELECT statement")
        if type(rows) is not list:
            raise ValueError("expected_rows must be a list")
        try:
            encoded = json.dumps(rows, allow_nan=False, separators=(",", ":"))
            decoded = json.loads(encoded)
        except (TypeError, ValueError) as exc:
            raise ValueError("expected_rows must contain JSON values") from exc
        if any(type(row) is not list for row in decoded):
            raise ValueError("expected_rows must contain row lists")
        return cls(
            tuple(item.strip() for item in setup),
            query.strip(),
            tuple(tuple(row) for row in decoded),
        )


def parse_adapter_plan(source: str) -> AdapterPlan:
    if type(source) is not str or len(source) > 65536:
        raise ValueError(
            "adapter plan must be JSON text no larger than 65536 characters"
        )
    try:
        raw = json.loads(source, object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("invalid adapter plan JSON") from exc
    if not isinstance(raw, dict):
        raise ValueError("adapter plan must be an object")
    if raw.get("kind") == "wsgi":
        return WsgiPlan.from_mapping(raw)
    if raw.get("kind") == "sqlite":
        return SqlitePlan.from_mapping(raw)
    raise ValueError("unsupported adapter plan kind")


AdapterPlan: TypeAlias = WsgiPlan | SqlitePlan


def _mapping(value: object, label: str) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise ValueError(f"{label} must be an object with string keys")
    return value


def _keys(data: dict[str, object], expected: set[str], label: str) -> None:
    if set(data) != expected:
        raise ValueError(
            f"{label} fields must be exactly: {', '.join(sorted(expected))}"
        )
