from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from evals.run import _read_case

_SAMPLE = Path(__file__).resolve().parents[1] / "evals" / "cases" / "adult_eligibility"


@pytest.fixture
def case_dir(tmp_path: Path) -> Path:
    target = tmp_path / "case-a"
    target.mkdir()
    for filename in (
        "case.json",
        "ticket.md",
        "spec_plan.json",
        "good_impl.py",
        "buggy_impl_off_by_one.py",
        "pr_tests.py",
    ):
        shutil.copy2(_SAMPLE / filename, target / filename)
    manifest = _manifest(target)
    manifest["case_id"] = target.name
    _write_manifest(target, manifest)
    return target


def _manifest(case_dir: Path) -> dict[str, object]:
    return json.loads((case_dir / "case.json").read_text(encoding="utf-8"))


def _write_manifest(case_dir: Path, manifest: dict[str, object]) -> None:
    (case_dir / "case.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_rejects_case_id_that_differs_from_directory(case_dir: Path) -> None:
    manifest = _manifest(case_dir)
    manifest["case_id"] = "different-case"
    _write_manifest(case_dir, manifest)

    with pytest.raises(ValueError, match="directory name"):
        _read_case(case_dir)


def test_rejects_non_basename_implementation_path(case_dir: Path) -> None:
    manifest = _manifest(case_dir)
    manifest["good_implementation"] = "../good_impl.py"
    _write_manifest(case_dir, manifest)

    with pytest.raises(ValueError, match="good_implementation"):
        _read_case(case_dir)


@pytest.mark.parametrize(
    ("field", "value"),
    [("target", "different_target"), ("argument", "other_arg"), ("threshold", 19)],
)
def test_rejects_plan_that_disagrees_with_manifest(
    case_dir: Path, field: str, value: object
) -> None:
    manifest = _manifest(case_dir)
    manifest[field] = value
    _write_manifest(case_dir, manifest)

    with pytest.raises(ValueError, match="plan does not match"):
        _read_case(case_dir)
