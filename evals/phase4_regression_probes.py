"""Build committed synthetic revisions for the Phase 4 probe acceptance gate."""

from __future__ import annotations

import subprocess
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from src.specoracle.verify.regression_probe import (
    ProbeCase,
    ProbeOutcome,
    ProbeOutcomeKind,
    run_regression_probes,
)
from src.specoracle.verify.regression_report import render_regression_markdown
from src.specoracle.verify.staging import flat_sources

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHIPPING_FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "phase1_shipping"


@dataclass(frozen=True)
class ShippingRevisions:
    """Synthetic Git revisions and their reviewer-owned ticket evidence."""

    repository: Path
    base: str
    buggy: str
    corrected: str
    lost_at_120: str
    ticket: str


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return completed.stdout.strip()


def read_committed_source(repository: Path, revision: str, path: str) -> str:
    """Read one source blob from an exact committed revision."""
    if not revision or revision.startswith("-"):
        raise ValueError("revision must be a non-empty commit identifier")
    if not path or path.startswith("-") or ".." in Path(path).parts:
        raise ValueError("source path must be a repository-relative path")
    completed = subprocess.run(
        ["git", "-C", str(repository), "show", f"{revision}:{path}"],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return completed.stdout


def create_shipping_revisions(repository: Path) -> ShippingRevisions:
    """Create base and three heads using only public synthetic fixture files."""
    repository.mkdir(parents=True, exist_ok=True)
    _git(repository, "init", "-b", "main")
    _git(repository, "config", "user.email", "specoracle-test@example.invalid")
    _git(repository, "config", "user.name", "SpecOracle synthetic acceptance")

    source_path = repository / "shipping.py"
    source_path.write_text(
        (SHIPPING_FIXTURE_DIR / "base" / "shipping.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    _git(repository, "add", "shipping.py")
    _git(repository, "commit", "-m", "synthetic shipping base")
    base = _git(repository, "rev-parse", "HEAD")

    heads: dict[str, str] = {}
    head_sources = {
        "buggy": SHIPPING_FIXTURE_DIR / "head_buggy" / "shipping.py",
        "corrected": SHIPPING_FIXTURE_DIR / "head_corrected" / "shipping.py",
    }
    for name, fixture in head_sources.items():
        source_path.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
        _git(repository, "add", "shipping.py")
        _git(repository, "commit", "-m", f"synthetic shipping {name}")
        heads[name] = _git(repository, "rev-parse", "HEAD")

    loss_source = (
        '"""Synthetic head that loses the preserved behavior at 120."""\n\n'
        "def qualifies(total: int) -> bool:\n"
        '    """Return True at or above 50 except for the intentional probe loss."""\n'
        "    return total >= 50 and total != 120\n"
    )
    source_path.write_text(loss_source, encoding="utf-8")
    _git(repository, "add", "shipping.py")
    _git(repository, "commit", "-m", "synthetic shipping loss at 120")
    lost_at_120 = _git(repository, "rev-parse", "HEAD")

    ticket = (SHIPPING_FIXTURE_DIR / "reviewer" / "ticket.md").read_text(
        encoding="utf-8"
    )
    return ShippingRevisions(
        repository=repository,
        base=base,
        buggy=heads["buggy"],
        corrected=heads["corrected"],
        lost_at_120=lost_at_120,
        ticket=ticket,
    )


def verify_shipping_fixture_sources(revisions: ShippingRevisions) -> None:
    """Fail if committed sources do not match their synthetic fixture labels."""
    expected = {
        revisions.base: (SHIPPING_FIXTURE_DIR / "base" / "shipping.py").read_text(
            encoding="utf-8"
        ),
        revisions.buggy: (
            SHIPPING_FIXTURE_DIR / "head_buggy" / "shipping.py"
        ).read_text(encoding="utf-8"),
        revisions.corrected: (
            SHIPPING_FIXTURE_DIR / "head_corrected" / "shipping.py"
        ).read_text(encoding="utf-8"),
        revisions.lost_at_120: (
            '"""Synthetic head that loses the preserved behavior at 120."""\n\n'
            "def qualifies(total: int) -> bool:\n"
            '    """Return True at or above 50 except for the intentional probe loss."""\n'
            "    return total >= 50 and total != 120\n"
        ),
    }
    for revision, source in expected.items():
        if (
            read_committed_source(revisions.repository, revision, "shipping.py")
            != source
        ):
            raise AssertionError(f"committed shipping source does not match {revision}")


def _source(revisions: ShippingRevisions, revision: str) -> dict[str, str]:
    return flat_sources(
        read_committed_source(revisions.repository, revision, "shipping.py")
    ).as_mapping()


def _outcome_json(outcome: ProbeOutcome | None) -> dict[str, object] | None:
    if outcome is None:
        return None
    if outcome.kind is ProbeOutcomeKind.RETURN:
        return {"kind": "return", "value": json.loads(outcome.value or "null")}
    return {
        "kind": "exception",
        "type": outcome.exception_type,
        "message": outcome.exception_message,
    }


def _as_report_probe(
    report: object, case_id: str, classification: str
) -> dict[str, object]:
    result = next(case for case in report.cases if case.case_id == case_id)  # type: ignore[attr-defined]
    base = result.base
    head = result.head
    base_outcome = None if base is None else _outcome_json(base.outcome)
    head_outcome = None if head is None else _outcome_json(head.outcome)
    return {
        "target": report.target,  # type: ignore[attr-defined]
        "classification": classification,
        "input": {"args": list(result.args), "kwargs": dict(result.kwargs)},
        "base_outcome": base_outcome,
        "head_outcome": head_outcome,
        "stable": result.classification.value
        not in {"unstable", "execution_failure", "incompatible"},
        "repeats": max(0, len(result.pairs) - 1),
        "detail": result.detail or "",
        "repro": {
            "command": "python -m evals.phase4_regression_probes",
            "steps": [
                "Run the Phase 4 command to recreate a fresh synthetic Git history and rerun all probes.",
                f"Inspect the newly written report for {report.target}({result.args[0]}) and its new temporary revision IDs.",
            ],
            "note": "Reported commit IDs belong to a temporary repository removed after the run; the command creates equivalent new commits.",
        },
    }


def run_shipping_acceptance(repository: Path) -> tuple[dict[str, object], str]:
    """Run reviewer-ticket and regression probes over synthetic committed blobs."""
    from src.specoracle.verify.sandbox import DEFAULT_IMAGE

    revisions = create_shipping_revisions(repository)
    verify_shipping_fixture_sources(revisions)
    expected_true = ProbeOutcome(kind=ProbeOutcomeKind.RETURN, value="true")
    buggy = run_regression_probes(
        base=_source(revisions, revisions.base),
        head=_source(revisions, revisions.buggy),
        target="impl.qualifies",
        cases=[
            ProbeCase(
                "below-boundary-49",
                args=(49,),
                expected=ProbeOutcome(kind=ProbeOutcomeKind.RETURN, value="false"),
            ),
            ProbeCase("boundary-50", args=(50,), expected=expected_true),
            ProbeCase("intended-51", args=(51,), expected=expected_true),
        ],
        image=DEFAULT_IMAGE,
        repeat_differences=1,
    )
    lost = run_regression_probes(
        base=_source(revisions, revisions.base),
        head=_source(revisions, revisions.lost_at_120),
        target="impl.qualifies",
        cases=[ProbeCase("loss-120", args=(120,))],
        image=DEFAULT_IMAGE,
        repeat_differences=1,
    )
    boundary = next(case for case in buggy.cases if case.case_id == "boundary-50")
    below = next(case for case in buggy.cases if case.case_id == "below-boundary-49")
    intended = next(case for case in buggy.cases if case.case_id == "intended-51")
    regression = next(case for case in lost.cases if case.case_id == "loss-120")
    if boundary.classification.value != "ticket_violation":
        raise AssertionError("50 boundary must fail the approved ticket outcome")
    if intended.classification.value != "intended_change":
        raise AssertionError("51 must be classified as an intended change")
    if regression.classification.value != "stable_regression":
        raise AssertionError("120 loss must be a stable confirmed regression")
    if not buggy.complete or not lost.complete:
        raise AssertionError("Docker probe evidence is incomplete")
    if not buggy.image_id or buggy.image_id != lost.image_id:
        raise AssertionError("both runs must resolve the same immutable Docker image")
    if (
        buggy.python_hash_seed != lost.python_hash_seed
        or buggy.random_seed != lost.random_seed
    ):
        raise AssertionError("both runs must use the same deterministic seeds")

    below_head = below.head
    boundary_head = boundary.head
    intended_head = intended.head
    assert (
        below_head is not None
        and boundary_head is not None
        and intended_head is not None
    )
    evidence: dict[str, object] = {
        "complete": True,
        "ticket": {
            "status": "approved ticket checked against synthetic committed heads",
            "summary": (
                "Reviewer-owned free-shipping ticket; all observations used immutable "
                f"Docker image {buggy.image_id}, PYTHONHASHSEED={buggy.python_hash_seed}, "
                f"and random.seed({buggy.random_seed})."
            ),
            "clauses": [
                {
                    "id": "inclusive-boundary",
                    "state": "checked",
                    "text": "Totals >= 50 qualify.",
                },
                {
                    "id": "below-boundary",
                    "state": "checked",
                    "text": "Totals below 50 do not qualify.",
                },
            ],
            "expected_checks": [
                {
                    "target": "impl.qualifies",
                    "input": {"args": [49], "kwargs": {}},
                    "expected": {
                        "kind": "return",
                        "value": False,
                    },
                    "observed": _outcome_json(below_head.outcome),
                    "detail": "The below-boundary ticket clause requires paid shipping.",
                },
                {
                    "target": "impl.qualifies",
                    "input": {"args": [50], "kwargs": {}},
                    "expected": _outcome_json(expected_true),
                    "observed": _outcome_json(boundary_head.outcome),
                    "detail": "The buggy head and base both return false; the approved ticket requires true.",
                },
                {
                    "target": "impl.qualifies",
                    "input": {"args": [51], "kwargs": {}},
                    "expected": _outcome_json(expected_true),
                    "observed": _outcome_json(intended_head.outcome),
                    "detail": "The head's true result matches the approved ticket and is an intended base-to-head change.",
                },
            ],
        },
        "regression": {
            "base": revisions.base,
            "head": f"buggy={revisions.buggy}; loss-at-120={revisions.lost_at_120}",
            "probes": [
                _as_report_probe(buggy, "intended-51", "intended"),
                _as_report_probe(lost, "loss-120", "confirmed"),
            ],
        },
        "mutation": {
            "status": "not run by the Phase 4 regression-probe acceptance command",
            "summary": "Mutation evidence remains separate and is not inferred from these probes.",
        },
    }
    return evidence, render_regression_markdown(evidence)


def main() -> int:
    """Run the complete Docker acceptance path and write Markdown evidence."""
    artifact_dir = PROJECT_ROOT / "artifacts"
    artifact_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="specoracle-phase4-") as temporary:
        evidence, markdown = run_shipping_acceptance(Path(temporary) / "shipping")
    destination = artifact_dir / "phase-4-regression-probes.md"
    destination.write_text(markdown, encoding="utf-8")
    print(f"Phase 4 evidence: {destination.relative_to(PROJECT_ROOT)}")
    print(f"Probe status: {evidence['complete']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
