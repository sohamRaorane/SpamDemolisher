"""Docker-backed Phase 6 API and SQLite acceptance fixtures."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from src.specoracle.verify.adapter_plans import WsgiPlan
from src.specoracle.verify.api_adapter import run_wsgi_plan
from src.specoracle.verify.adapter_result import AdapterStatus, classify_adapter_result
from src.specoracle.verify.database_fixtures import run_database_fixture
from src.specoracle.verify.sandbox import DEFAULT_IMAGE, SandboxLimits

ROOT = Path(__file__).resolve().parent / "fixtures"
API = ROOT / "phase6_api"
IMAGE = DEFAULT_IMAGE


def _require_docker() -> None:
    executable = shutil.which("docker")
    if executable is None:
        pytest.skip("Docker CLI is unavailable")
    try:
        engine = subprocess.run(
            [executable, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=8,
            check=False,
        )
        image = subprocess.run(
            [executable, "image", "inspect", IMAGE],
            capture_output=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine or sandbox image is unavailable")
    if engine.returncode or image.returncode:
        pytest.skip("Docker engine or sandbox image is unavailable")


def test_wsgi_good_fixture_passes_and_labeled_bug_is_caught() -> None:
    _require_docker()
    plan = WsgiPlan.from_mapping(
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
    options = {
        "plan": plan,
        "image": IMAGE,
    }
    good = run_wsgi_plan(app_path=API / "good_app.py", **options)
    buggy = run_wsgi_plan(app_path=API / "buggy_app.py", **options)
    errored = run_wsgi_plan(app_path=API / "error_app.py", **options)
    assert (
        classify_adapter_result(good, marker="SPECORACLE_WSGI:passed").status
        is AdapterStatus.PASS
    )
    assert (
        classify_adapter_result(
            buggy,
            marker="SPECORACLE_WSGI:passed",
            mismatch_marker="SPECORACLE_WSGI:mismatch",
        ).status
        is AdapterStatus.FAIL
    )
    assert (
        classify_adapter_result(
            errored,
            marker="SPECORACLE_WSGI:passed",
            mismatch_marker="SPECORACLE_WSGI:mismatch",
        ).status
        is AdapterStatus.INCOMPLETE
    )


def test_sqlite_good_fixture_passes_and_labeled_bug_is_caught() -> None:
    _require_docker()
    good = run_database_fixture("good", image=IMAGE, limits=SandboxLimits())
    buggy = run_database_fixture("buggy", image=IMAGE, limits=SandboxLimits())
    assert (
        classify_adapter_result(good, marker="SPECORACLE_SQLITE:passed").status
        is AdapterStatus.PASS
    )
    assert (
        classify_adapter_result(
            buggy,
            marker="SPECORACLE_SQLITE:passed",
            mismatch_marker="SPECORACLE_SQLITE:mismatch",
        ).status
        is AdapterStatus.FAIL
    )


def test_sqlite_runs_are_isolated_after_success_and_failure() -> None:
    _require_docker()
    options = {"image": IMAGE, "limits": SandboxLimits()}
    first = run_database_fixture("good", **options)
    absent = run_database_fixture("isolation", **options)
    failed = run_database_fixture("buggy", **options)
    after_failure = run_database_fixture("isolation", **options)
    marker = "SPECORACLE_SQLITE:passed"
    assert classify_adapter_result(first, marker=marker).status is AdapterStatus.PASS
    assert classify_adapter_result(absent, marker=marker).status is AdapterStatus.PASS
    assert (
        classify_adapter_result(
            failed,
            marker=marker,
            mismatch_marker="SPECORACLE_SQLITE:mismatch",
        ).status
        is AdapterStatus.FAIL
    )
    assert (
        classify_adapter_result(after_failure, marker=marker).status
        is AdapterStatus.PASS
    )
