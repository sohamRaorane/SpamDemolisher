from __future__ import annotations

import json
import shutil
import subprocess
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.specoracle import cli
from src.specoracle.generate.compiler import compile_hypothesis_tests
from src.specoracle.generate.plan import StructuredTestPlan
from src.specoracle.verify.mutation_runner import MutantOutcome, MutationReport
from src.specoracle.verify.sandbox import (
    SandboxError,
    SandboxLimits,
    SandboxResult,
    run_sandbox,
)
from src.specoracle.verify.spec_runner import (
    _PYTEST_PLUGIN_SOURCE,
    _SPEC_RESULT_PREFIX,
    _classify_spec_result,
    _spec_completed,
)
from src.specoracle.verify.fixture import BOUNDARY_CASE_DIR


@pytest.mark.parametrize("exit_code", [2, 3, 4, 5, 125, 126, 127, 137, 139, 143])
def test_spec_command_execution_errors_are_incomplete(exit_code: int) -> None:
    result = SandboxResult(
        exit_code=exit_code,
        timed_out=False,
        stdout="",
        stderr="pytest failed to run",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert _spec_completed(result) is False


def test_assertion_failure_is_a_completed_spec_result() -> None:
    result = SandboxResult(
        exit_code=1,
        timed_out=False,
        stdout="1 failed",
        stderr="",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert _spec_completed(result) is True


def test_successful_spec_command_is_a_completed_result() -> None:
    result = SandboxResult(
        exit_code=0,
        timed_out=False,
        stdout="2 passed",
        stderr="",
        duration_seconds=0.1,
        container_name="specoracle-test",
    )

    assert _spec_completed(result) is True


_EXPECTED_TESTS = (
    "test_is_eligible_true_from_boundary",
    "test_is_eligible_false_below_boundary",
)


def _report_data(
    *,
    second_call: str = "passed",
    second_teardown: str = "passed",
    second_call_failure: str | None = "assertion",
) -> dict[str, dict[str, str]]:
    second_entry: dict[str, str] = {
        "setup": "passed",
        "call": second_call,
        "teardown": second_teardown,
    }
    if second_call == "failed" and second_call_failure is not None:
        second_entry["call_failure"] = second_call_failure
    results = {
        f"test_spec.py::{_EXPECTED_TESTS[0]}": {
            "setup": "passed",
            "call": "passed",
            "teardown": "passed",
        },
        f"test_spec.py::{_EXPECTED_TESTS[1]}": second_entry,
    }
    return results


def _reports(
    *,
    second_call: str = "passed",
    second_teardown: str = "passed",
    second_call_failure: str | None = "assertion",
) -> str:
    return _SPEC_RESULT_PREFIX + json.dumps(
        _report_data(
            second_call=second_call,
            second_teardown=second_teardown,
            second_call_failure=second_call_failure,
        ),
        sort_keys=True,
    )


@pytest.mark.parametrize(
    (
        "exit_code",
        "stdout",
        "stderr",
        "stdout_truncated",
        "stderr_truncated",
        "expected",
    ),
    [
        (0, "", _reports(), False, False, (True, True)),
        (1, "", _reports(second_call="failed"), False, False, (True, False)),
        (
            1,
            "",
            _reports(second_call="failed", second_call_failure="internal_assertion"),
            False,
            False,
            (False, None),
        ),
        (
            1,
            "",
            _reports(second_call="failed", second_call_failure="exception"),
            False,
            False,
            (False, None),
        ),
        (
            1,
            "",
            _reports(second_call="failed", second_call_failure=None),
            False,
            False,
            (False, None),
        ),
        (0, "", _reports(second_call="skipped"), False, False, (False, None)),
        (0, "", _reports(second_call="xfailed"), False, False, (False, None)),
        (0, "", _reports(second_teardown="failed"), False, False, (False, None)),
        (0, "2 passed", _reports(second_call="xfailed"), False, False, (False, None)),
        (0, "", _reports() + "\n" + _reports(), False, False, (False, None)),
        (
            0,
            "",
            _reports().replace(
                '"call": "passed"', '"call": "skipped", "call": "passed"', 1
            ),
            False,
            False,
            (False, None),
        ),
        (
            0,
            "",
            _reports().replace(
                f'"test_spec.py::{_EXPECTED_TESTS[0]}": {{',
                f'"test_spec.py::{_EXPECTED_TESTS[0]}": {{}}, '
                f'"test_spec.py::{_EXPECTED_TESTS[0]}": {{',
                1,
            ),
            False,
            False,
            (False, None),
        ),
        (
            0,
            "",
            _SPEC_RESULT_PREFIX + '{"large":' + "9" * 5000 + "}",
            False,
            False,
            (False, None),
        ),
        (
            0,
            "",
            _reports().replace(_EXPECTED_TESTS[1], "unexpected_test"),
            False,
            False,
            (False, None),
        ),
        (
            0,
            "",
            _SPEC_RESULT_PREFIX + "[]",
            False,
            False,
            (False, None),
        ),
        (
            0,
            "",
            _SPEC_RESULT_PREFIX
            + json.dumps(_report_data()).replace('"call": "passed"', '"call": []', 1),
            False,
            False,
            (False, None),
        ),
        (2, "", _reports(), False, False, (False, None)),
        (0, "", _reports(), True, False, (False, None)),
        (0, "", _reports(), False, True, (False, None)),
    ],
)
def test_spec_classification_requires_complete_property_reports(
    exit_code: int | None,
    stdout: str,
    stderr: str,
    stdout_truncated: bool,
    stderr_truncated: bool,
    expected: tuple[bool, bool | None],
) -> None:
    result = SandboxResult(
        exit_code=exit_code,
        timed_out=False,
        stdout=stdout,
        stderr=stderr,
        duration_seconds=0.1,
        container_name="specoracle-test",
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
    )

    assert _classify_spec_result(result, _EXPECTED_TESTS) == expected


def test_pytest_plugin_rejects_duplicate_phase_reports() -> None:
    namespace: dict[str, object] = {}
    exec(_PYTEST_PLUGIN_SOURCE, namespace)
    log_report = namespace["pytest_runtest_logreport"]
    assert callable(log_report)
    report = SimpleNamespace(
        nodeid=f"test_spec.py::{_EXPECTED_TESTS[0]}",
        when="call",
        wasxfail=None,
        passed=False,
        failed=False,
    )

    log_report(report)
    log_report(report)

    reports = namespace["_reports"]
    assert reports[report.nodeid]["call"] == "duplicate"


def test_repository_input_preserves_requested_path_across_worktree_symlink(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    target = case / "alternate_tests.py"
    target.write_text("def test_decoy(): pass\n", encoding="utf-8")
    link = case / "pr_tests.py"
    try:
        link.symlink_to(target.name)
    except OSError as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    path, relative = cli._repository_input(repo, case, "pr_tests.py")

    assert path == link
    assert relative == "evals/case/pr_tests.py"


@pytest.mark.parametrize("marker", ["skip", "xfail"])
def test_skipped_or_xfailed_generated_property_is_not_accepted_as_pass(
    tmp_path: Path, marker: str
) -> None:
    image = "specoracle-boundary-eligibility:latest"
    if shutil.which("docker") is None:
        pytest.skip("Docker CLI is unavailable")
    try:
        image_check = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker image is unavailable")
    if image_check.returncode != 0:
        pytest.skip("Docker image is unavailable")

    implementation = tmp_path / "impl.py"
    implementation.write_text(
        "import pytest\n\n"
        "def is_eligible(age: int) -> bool:\n"
        "    if age < 18:\n"
        f"        pytest.{marker}('below-boundary property {marker}')\n"
        "    return True\n",
        encoding="utf-8",
    )
    plan = StructuredTestPlan.from_json(
        (BOUNDARY_CASE_DIR / "spec_plan.json").read_text(encoding="utf-8")
    )
    source = (BOUNDARY_CASE_DIR / "good_impl.py").read_text(encoding="utf-8")
    interface = cli.parse_public_functions(source, "impl.py")[0]
    generated = tmp_path / "test_spec.py"
    generated.write_text(
        compile_hypothesis_tests(plan, approved_interface=interface), encoding="utf-8"
    )
    pytest_plugin = tmp_path / "specoracle_pytest_plugin.py"
    pytest_plugin.write_text(_PYTEST_PLUGIN_SOURCE, encoding="utf-8")
    try:
        result = run_sandbox(
            [
                "python",
                "-m",
                "pytest",
                "-q",
                "-rA",
                "-p",
                "specoracle_pytest_plugin",
                "test_spec.py",
            ],
            files={
                "impl.py": implementation,
                "test_spec.py": generated,
                "specoracle_pytest_plugin.py": tmp_path / "specoracle_pytest_plugin.py",
            },
            source_root=tmp_path,
            image=image,
            limits=SandboxLimits(timeout_seconds=30.0),
        )
    except SandboxError as exc:
        pytest.skip(f"Docker sandbox unavailable: {exc}")

    output = result.stdout + result.stderr
    assert result.exit_code == 0, output
    complete, passed = _classify_spec_result(result, _EXPECTED_TESTS)
    assert complete is False
    assert passed is None


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        check=True,
        text=True,
        timeout=20,
    )
    return completed.stdout.strip()


def test_check_reads_head_blobs_when_case_files_are_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    filenames = ("good_impl.py", "pr_tests.py", "ticket.md", "spec_plan.json")
    for filename in filenames:
        shutil.copy2(BOUNDARY_CASE_DIR / filename, case / filename)

    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "specoracle@example.invalid")
    _git(repo, "config", "user.name", "SpecOracle tests")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "commit case inputs")
    head = _git(repo, "rev-parse", "HEAD")
    for filename in filenames:
        (case / filename).unlink()

    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        cli,
        "extract_changes",
        lambda **kwargs: SimpleNamespace(
            head_sha=head,
            changed_lines={"evals/case/good_impl.py": (2,)},
        ),
    )
    sandbox_ok = SandboxResult(
        exit_code=0,
        timed_out=False,
        stdout="",
        stderr=_reports(),
        duration_seconds=0.1,
        container_name="specoracle-test",
    )
    monkeypatch.setattr(cli, "run_sandbox", lambda *args, **kwargs: sandbox_ok)
    monkeypatch.setattr(
        cli,
        "evaluate_mutants",
        lambda *args, **kwargs: MutationReport(
            baseline=sandbox_ok,
            baseline_error=None,
            outcomes=(MutantOutcome("L2C11:>=-to->", 2, ">=", "killed", 0.1),),
            unrun=0,
            score=1.0,
        ),
    )
    args = Namespace(
        case_dir=str(case),
        implementation="good_impl.py",
        tests="pr_tests.py",
        ticket="ticket.md",
        plan="spec_plan.json",
        head=head,
        base=head,
        target="is_eligible",
        image="specoracle-test",
        timeout=2.0,
    )

    result, exit_code = cli._run_check(args)

    assert exit_code == 0
    assert result.head == head
    assert result.spec_passed is True
    assert result.checks_complete is True
    assert result.generation_mode == "replay"
    assert result.elapsed_seconds is not None and result.elapsed_seconds >= 0


def _run_spec_plugin_in_pytest(
    tmp_path: Path, impl_source: str, test_source: str
) -> SandboxResult:
    import sys

    (tmp_path / "impl.py").write_text(impl_source, encoding="utf-8")
    (tmp_path / "test_spec.py").write_text(test_source, encoding="utf-8")
    (tmp_path / "specoracle_pytest_plugin.py").write_text(
        _PYTEST_PLUGIN_SOURCE, encoding="utf-8"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rA",
            "-p",
            "specoracle_pytest_plugin",
            "test_spec.py",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return SandboxResult(
        exit_code=completed.returncode,
        timed_out=False,
        stdout=completed.stdout,
        stderr=completed.stderr,
        duration_seconds=0.1,
        container_name="local-pytest",
    )


def test_spec_plugin_confirms_assertion_even_with_import_error_message(
    tmp_path: Path,
) -> None:
    result = _run_spec_plugin_in_pytest(
        tmp_path,
        "def f(x: int) -> int:\n    return x\n",
        (
            "import impl\n\n"
            "def test_is_eligible_true_from_boundary():\n"
            "    assert impl.f(1) == 1\n\n"
            "def test_is_eligible_false_below_boundary():\n"
            "    assert impl.f(1) == 2, 'ImportError: simulated message'\n"
        ),
    )

    assert _classify_spec_result(result, _EXPECTED_TESTS) == (True, False)


@pytest.mark.parametrize(
    ("impl_source", "test_source"),
    [
        (
            "def f(x: int) -> int:\n    assert x < 0\n    return x\n",
            (
                "import impl\n\n"
                "def test_is_eligible_true_from_boundary():\n"
                "    assert impl.f(-1) == -1\n\n"
                "def test_is_eligible_false_below_boundary():\n"
                "    assert impl.f(1) == 1\n"
            ),
        ),
        (
            "def f(x: int) -> int:\n    raise ValueError('bad input')\n",
            (
                "import impl\n\n"
                "def test_is_eligible_true_from_boundary():\n"
                "    assert True\n\n"
                "def test_is_eligible_false_below_boundary():\n"
                "    assert impl.f(1) == 1\n"
            ),
        ),
        (
            "import nonexistent_module_for_spec_runner_test\n",
            (
                "import impl\n\n"
                "def test_is_eligible_true_from_boundary():\n"
                "    assert True\n\n"
                "def test_is_eligible_false_below_boundary():\n"
                "    assert True\n"
            ),
        ),
        (
            "def f(x: int) -> int:\n    return x\n",
            (
                "import pytest\n\n"
                "@pytest.fixture\n"
                "def broken_teardown():\n"
                "    yield\n"
                "    assert False\n\n"
                "def test_is_eligible_true_from_boundary():\n"
                "    assert True\n\n"
                "def test_is_eligible_false_below_boundary(broken_teardown):\n"
                "    assert True\n"
            ),
        ),
    ],
)
def test_spec_plugin_treats_non_generated_failures_as_incomplete(
    tmp_path: Path, impl_source: str, test_source: str
) -> None:
    result = _run_spec_plugin_in_pytest(tmp_path, impl_source, test_source)

    assert _classify_spec_result(result, _EXPECTED_TESTS) == (False, None)
