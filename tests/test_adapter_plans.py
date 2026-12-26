"""Strict Phase 6 adapter plan and evidence result tests."""

from __future__ import annotations

import json

import pytest

from src.specoracle.verify.adapter_plans import SqlitePlan, WsgiPlan, parse_adapter_plan
from src.specoracle.verify.adapter_result import (
    AdapterStatus,
    classify_adapter_result,
    render_adapter_outcome,
)
from src.specoracle.verify.sandbox import SandboxResult


def test_wsgi_plan_parses_versioned_request_contract() -> None:
    plan = parse_adapter_plan(
        json.dumps(
            {
                "version": 1,
                "kind": "wsgi",
                "app": "application",
                "method": "GET",
                "path": "/health",
                "expected_status": 200,
                "expected_body": "ok",
                "body": "",
            }
        )
    )
    assert plan == WsgiPlan("application", "GET", "/health", 200, "ok", "")


def test_sqlite_plan_parses_synthetic_setup_and_expected_rows() -> None:
    plan = parse_adapter_plan(
        json.dumps(
            {
                "version": 1,
                "kind": "sqlite",
                "setup": ["CREATE TABLE x (v INTEGER)"],
                "query": "SELECT v FROM x",
                "expected_rows": [[1]],
            }
        )
    )
    assert plan == SqlitePlan(
        ("CREATE TABLE x (v INTEGER)",), "SELECT v FROM x", ((1,),)
    )


@pytest.mark.parametrize(
    "raw",
    [
        {
            "version": 1,
            "kind": "wsgi",
            "app": "application",
            "method": "GET",
            "path": "/",
            "expected_status": 200,
            "expected_body": "",
            "body": "",
            "extra": True,
        },
        {
            "version": 1,
            "kind": "wsgi",
            "app": "application",
            "method": "CONNECT",
            "path": "/",
            "expected_status": 200,
            "expected_body": "",
            "body": "",
        },
        {
            "version": 2,
            "kind": "sqlite",
            "setup": [],
            "query": "SELECT 1",
            "expected_rows": [[1]],
        },
        {
            "version": 1,
            "kind": "sqlite",
            "setup": [],
            "query": "DELETE FROM x",
            "expected_rows": [],
        },
    ],
)
def test_adapter_plan_rejects_unsupported_shapes(raw: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_adapter_plan(json.dumps(raw))


def test_adapter_outcome_requires_clean_exit_and_marker_for_pass() -> None:
    passed = SandboxResult(0, False, "SPECORACLE_WSGI:passed", "", 0.1, "test")
    missing_marker = SandboxResult(0, False, "", "", 0.1, "test")
    mismatch = SandboxResult(1, False, "SPECORACLE_WSGI:mismatch", "", 0.1, "test")
    timed_out = SandboxResult(None, True, "", "", 2.0, "test")
    pass_outcome = classify_adapter_result(passed, marker="SPECORACLE_WSGI:passed")
    assert pass_outcome.status is AdapterStatus.PASS
    assert "Adapter status: PASS" in render_adapter_outcome(pass_outcome)
    assert (
        classify_adapter_result(missing_marker, marker="SPECORACLE_WSGI:passed").status
        is AdapterStatus.INCOMPLETE
    )
    assert (
        classify_adapter_result(
            mismatch,
            marker="SPECORACLE_WSGI:passed",
            mismatch_marker="SPECORACLE_WSGI:mismatch",
        ).status
        is AdapterStatus.FAIL
    )
    assert (
        classify_adapter_result(timed_out, marker="SPECORACLE_WSGI:passed").status
        is AdapterStatus.INCOMPLETE
    )
