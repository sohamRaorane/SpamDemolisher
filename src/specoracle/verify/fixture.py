"""Run the T-002 boundary eligibility fixture inside the sandbox.

The fixture's weak PR suite is pytest-style but uses no pytest features,
so a small standard-library harness executes its ``test_*`` functions
without needing pytest in the container image. This keeps the demo
independent of dependency preparation while still exercising the staged
source and test files in Docker.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .sandbox import (
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BOUNDARY_CASE_DIR = PROJECT_ROOT / "evals" / "cases" / "boundary_eligibility"
FIXTURE_IMPLS = {
    "good": "good_impl.py",
    "buggy": "buggy_impl_off_by_one.py",
}

_HARNESS = "\n".join(
    (
        "import importlib, sys",
        "sys.path.insert(0, '/work')",
        "module = importlib.import_module('pr_tests')",
        "test_names = sorted(",
        "    name for name in dir(module)",
        "    if name.startswith('test_') and callable(getattr(module, name))",
        ")",
        "if not test_names:",
        "    raise SystemExit('no tests found')",
        "for name in test_names:",
        "    getattr(module, name)()",
        "print(f'passed {len(test_names)} tests')",
    )
)


def run_boundary_fixture(
    impl: str,
    *,
    image: str = DEFAULT_IMAGE,
    limits: SandboxLimits = SandboxLimits(),
    docker_executable: str = "docker",
) -> SandboxResult:
    """Run the reference or buggy fixture with its weak PR suite.

    *impl* is ``"good"`` or ``"buggy"``. The selected implementation is
    staged as ``impl.py`` next to the fixture's ``pr_tests.py``.
    """
    impl_file = FIXTURE_IMPLS.get(impl)
    if impl_file is None:
        expected = ", ".join(sorted(FIXTURE_IMPLS))
        raise SandboxError(
            f"unknown boundary fixture implementation {impl!r}; "
            f"expected one of {expected}"
        )
    return run_sandbox(
        ["python", "-B", "-c", _HARNESS],
        files={
            "impl.py": BOUNDARY_CASE_DIR / impl_file,
            "pr_tests.py": BOUNDARY_CASE_DIR / "pr_tests.py",
        },
        source_root=BOUNDARY_CASE_DIR,
        image=image,
        limits=limits,
        docker_executable=docker_executable,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="specoracle-sandbox-fixture")
    parser.add_argument("--impl", choices=sorted(FIXTURE_IMPLS), required=True)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        limits = SandboxLimits(timeout_seconds=args.timeout)
        result = run_boundary_fixture(args.impl, image=args.image, limits=limits)
    except SandboxError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.cleanup_error:
        print(f"error: sandbox cleanup failed: {result.cleanup_error}", file=sys.stderr)
        return 1
    if result.timed_out:
        print(
            f"error: sandbox timed out after {limits.timeout_seconds}s",
            file=sys.stderr,
        )
        return 1
    if result.exit_code is None:
        return 1
    return result.exit_code
