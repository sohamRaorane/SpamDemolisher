from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from evals.phase4_regression_probes import (
    SHIPPING_FIXTURE_DIR,
    create_shipping_revisions,
    read_committed_source,
    run_shipping_acceptance,
    verify_shipping_fixture_sources,
)


def test_shipping_acceptance_reads_committed_revisions_not_dirty_files(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "synthetic-shipping"
    revisions = create_shipping_revisions(repository)

    verify_shipping_fixture_sources(revisions)
    working_tree_source = repository / "shipping.py"
    working_tree_source.write_text("def qualifies(total): return 'dirty decoy'\n")
    committed_paths = subprocess.run(
        ["git", "-C", str(repository), "ls-tree", "-r", "--name-only", revisions.buggy],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    ).stdout.splitlines()

    assert "total >= 100" in read_committed_source(
        repository, revisions.base, "shipping.py"
    )
    assert "total > 50" in read_committed_source(
        repository, revisions.buggy, "shipping.py"
    )
    assert "total >= 50" in read_committed_source(
        repository, revisions.corrected, "shipping.py"
    )
    assert "total != 120" in read_committed_source(
        repository, revisions.lost_at_120, "shipping.py"
    )
    assert "dirty decoy" not in read_committed_source(
        repository, revisions.buggy, "shipping.py"
    )
    assert committed_paths == ["shipping.py"]


def test_reviewer_ticket_is_outside_the_synthetic_head() -> None:
    ticket = (SHIPPING_FIXTURE_DIR / "reviewer" / "ticket.md").read_text(
        encoding="utf-8"
    )
    assert "50 or greater qualifies" in ticket
    assert "The lower boundary is inclusive" in ticket


def test_docker_acceptance_renders_ticket_intent_and_regression(
    tmp_path: Path,
) -> None:
    try:
        docker = subprocess.run(
            ["docker", "info"], capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker engine is unavailable")
    if docker.returncode != 0:
        pytest.skip("Docker engine is unavailable")

    evidence, markdown = run_shipping_acceptance(tmp_path / "synthetic-shipping")

    assert evidence["complete"] is True
    assert "**Status:** FAIL" in markdown
    assert "Expected-outcome mismatches: 1" in markdown
    assert "Expected-outcome checks: 3" in markdown
    assert 'input `{"args":[49],"kwargs":{}}`' in markdown
    assert "intended" in markdown.lower()
    assert "Confirmed stable differences: 1" in markdown
    assert "impl.qualifies" in markdown
    assert "120" in markdown
    assert "Mutation evidence remains separate" in markdown
