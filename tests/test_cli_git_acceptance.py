from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.specoracle.verify.fixture import BOUNDARY_CASE_DIR

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return result.stdout.strip()


def test_check_uses_committed_snapshot_and_fails_closed(tmp_path: Path) -> None:
    try:
        engine = subprocess.run(
            ["docker", "info"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"Docker engine prerequisite unavailable: {exc}")
    if engine.returncode != 0:
        pytest.skip("Docker engine prerequisite unavailable")
    image = subprocess.run(
        ["docker", "image", "inspect", "specoracle-boundary-eligibility:latest"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if image.returncode != 0:
        pytest.skip("acceptance image prerequisite unavailable")

    repo = tmp_path / "demo"
    case = repo / "evals" / "cases" / "boundary_eligibility"
    case.mkdir(parents=True)
    for filename in ("good_impl.py", "pr_tests.py", "ticket.md", "spec_plan.json"):
        shutil.copy2(BOUNDARY_CASE_DIR / filename, case / filename)

    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "specoracle-test@example.invalid")
    _git(repo, "config", "user.name", "SpecOracle test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "baseline")
    base = _git(repo, "rev-parse", "HEAD")

    implementation = case / "good_impl.py"
    implementation.write_text(
        implementation.read_text(encoding="utf-8").replace(
            "return age >= 18", "return age > 18"
        ),
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "introduce boundary bug")
    head = _git(repo, "rev-parse", "HEAD")

    # Dirty worktree decoys would make the report look healthy if read instead
    # of the committed head snapshot.
    implementation.write_text(
        "def is_eligible(age: int) -> bool:\n    return age >= 18\n",
        encoding="utf-8",
    )
    (case / "pr_tests.py").write_text(
        "from impl import is_eligible\n\ndef test_boundary():\n    assert is_eligible(18) is True\n",
        encoding="utf-8",
    )
    (case / "ticket.md").write_text("DIRTY TICKET DECOY\n", encoding="utf-8")
    plan = json.loads((case / "spec_plan.json").read_text(encoding="utf-8"))
    plan["criterion"] = "DIRTY PLAN DECOY"
    (case / "spec_plan.json").write_text(json.dumps(plan), encoding="utf-8")

    report = tmp_path / "report.md"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = (
        str(PROJECT_ROOT) + os.pathsep + environment.get("PYTHONPATH", "")
    )
    command = [
        sys.executable,
        "-m",
        "src.specoracle.cli",
        "check",
        "--base",
        base,
        "--head",
        head,
        "--case-dir",
        str(case),
        "--ticket",
        "ticket.md",
        "--plan",
        "spec_plan.json",
        "--implementation",
        "good_impl.py",
        "--tests",
        "pr_tests.py",
        "--target",
        "is_eligible",
        "--image",
        "specoracle-boundary-eligibility:latest",
        "--report",
        str(report),
    ]
    completed = subprocess.run(
        command,
        cwd=repo,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode != 0
    output = report.read_text(encoding="utf-8")
    assert head in output
    assert "DIRTY TICKET DECOY" not in output
    assert "DIRTY PLAN DECOY" not in output
    if "INCOMPLETE" in output:
        assert "**Status:** INCOMPLETE" in output, output
        assert "Checks complete: **no**" in output, output
        if "Docker image identity could not be resolved" in output:
            assert "Specification tests: **unknown**" in output, output
            return
        assert "Docker image ID: `sha256:" in output, output
        assert "- `property`: `complete`" in output, output
        assert "- `mutation`: `incomplete`" in output, output
        assert "Specification tests: **failed**" in output, output
        assert "Baseline exit code: 1" in output, output
    else:
        assert "**Status:** FAIL" in output
        assert "50.0%" in output
        assert "Killed: 1" in output
        assert "Survived: 1" in output
