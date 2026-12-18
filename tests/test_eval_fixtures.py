"""Tests that the first labeled evaluation fixture matches its labels."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CASE_DIR = PROJECT_ROOT / "evals" / "cases" / "boundary_eligibility"


def load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_pr_tests(impl_path: Path) -> None:
    sys.modules["impl"] = load_module("impl", impl_path)
    try:
        pr_tests = load_module("pr_tests_under_test", CASE_DIR / "pr_tests.py")
        tests = [
            getattr(pr_tests, name)
            for name in dir(pr_tests)
            if name.startswith("test_") and callable(getattr(pr_tests, name))
        ]
        assert tests
        for test in tests:
            test()
    finally:
        sys.modules.pop("impl", None)


def test_good_implementation_includes_boundary_age() -> None:
    good = load_module("good_impl", CASE_DIR / "good_impl.py")
    assert good.is_eligible(17) is False
    assert good.is_eligible(18) is True
    assert good.is_eligible(21) is True


def test_buggy_implementation_rejects_boundary_age() -> None:
    buggy = load_module("buggy_impl_off_by_one", CASE_DIR / "buggy_impl_off_by_one.py")
    assert buggy.is_eligible(17) is False
    assert buggy.is_eligible(18) is False
    assert buggy.is_eligible(21) is True


def test_weak_pr_suite_passes_good_implementation() -> None:
    run_pr_tests(CASE_DIR / "good_impl.py")


def test_weak_pr_suite_passes_buggy_implementation() -> None:
    run_pr_tests(CASE_DIR / "buggy_impl_off_by_one.py")
