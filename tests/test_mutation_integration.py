from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from src.specoracle.verify.fixture import BOUNDARY_CASE_DIR
from src.specoracle.verify.mutation_runner import evaluate_mutants

IMAGE = "specoracle-boundary-eligibility:latest"


def test_boundary_suite_scores_higher_than_weak_suite(tmp_path: Path) -> None:
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI is unavailable")
    try:
        engine = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        image = subprocess.run(
            ["docker", "image", "inspect", IMAGE],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine or mutation image is unavailable")
    if engine.returncode != 0 or image.returncode != 0:
        pytest.skip("Docker engine or mutation image is unavailable")

    strong_tests = tmp_path / "strong_tests.py"
    strong_tests.write_text(
        "from impl import is_eligible\n\n"
        "def test_boundary_is_inclusive():\n"
        "    assert is_eligible(18) is True\n",
        encoding="utf-8",
    )
    implementation = BOUNDARY_CASE_DIR / "good_impl.py"
    weak = evaluate_mutants(
        implementation, BOUNDARY_CASE_DIR / "pr_tests.py", {6}, image=IMAGE
    )
    strong = evaluate_mutants(implementation, strong_tests, {6}, image=IMAGE)

    assert weak.baseline is not None and weak.baseline.exit_code == 0
    assert strong.baseline is not None and strong.baseline.exit_code == 0
    assert weak.score == 0.0
    assert strong.score == 1.0
    assert weak.survived > strong.survived
    assert strong.killed > weak.killed
