from pathlib import Path
import shutil
import subprocess

import pytest

from specoracle.verify.project_runs import run_differential

IMAGE = "specoracle-httpx-test:phase2"
LOCK = (
    Path(__file__).resolve().parents[1]
    / "artifacts/phase-2/httpx-test-requirements.lock"
)
GOOD = "def eligible(age): return age >= 18\n"
BAD = GOOD.replace(">=", ">")
TESTS = "from pkg import eligible\ndef test_other(): assert eligible(19)\ndef test_age(): assert eligible(18)\n"


def test_reject_pytest_argument_file(tmp_path):
    report = run_differential(
        tmp_path,
        "a" * 40,
        "b" * 40,
        image=IMAGE,
        external_lockfile=LOCK,
        expected_imports=("pkg",),
        test_path="@selection",
    )
    assert not report.observations
    assert report.result.status == "INCOMPLETE"
    assert "invalid test selection" in report.result.incomplete_reasons[0]


def commit(repo, source, tests):
    (repo / "pkg.py").write_text(source)
    (repo / "tests/test_age.py").write_text(tests)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        ["git", "commit", "-qm", "fixture", "--allow-empty"], cwd=repo, check=True
    )
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()


@pytest.mark.parametrize(
    "before,after,tests,status,count,field",
    [
        (GOOD, GOOD, TESTS, "PASS", 3, None),
        (GOOD, BAD, TESTS, "FAIL", 7, "regressions"),
        (BAD, GOOD, TESTS, "PASS", 3, "fixed"),
        (BAD, BAD, TESTS, "PASS", 3, "preexisting"),
        (GOOD, BAD, TESTS.replace("(18)", "(20)"), "WARN", 3, "warnings"),
        (GOOD, GOOD, TESTS.split("def test_age")[0], "WARN", 3, "warnings"),
        (
            GOOD,
            GOOD,
            TESTS + "def test_new(): assert False\n",
            "FAIL",
            7,
            "new_failures",
        ),
        (GOOD, "def invalid(:\n", TESTS, "FAIL", 7, "collection_failure"),
        (
            GOOD,
            GOOD,
            "import pytest\n@pytest.fixture(autouse=True)\ndef cleanup():\n yield\n assert False\n"
            + TESTS,
            "FAIL",
            7,
            "regressions",
        ),
        (
            GOOD,
            GOOD,
            "import pytest\npytestmark=pytest.mark.skip\n" + TESTS,
            "INCOMPLETE",
            3,
            "incomplete_reasons",
        ),
    ],
)
def test_differential_docker(
    tmp_path, before, after, tests, status, count, field, reviewed_image
):
    base = commit(tmp_path, before, TESTS)
    head = commit(tmp_path, after, tests)
    report = run_differential(
        tmp_path,
        base,
        head,
        image=IMAGE,
        external_lockfile=LOCK,
        expected_imports=("pkg",),
    )
    assert report.result.status == status, report
    assert len(report.observations) == count
    assert report.observations[2].source_sha == head
    assert report.observations[2].test_sha == base
    assert "trusted authors" in report.result.caveat
    if field:
        assert getattr(report.result, field)
    if after == BAD and tests != TESTS:
        assert any("expectation" in w for w in report.result.warnings)


@pytest.fixture
def reviewed_image(tmp_path, git_identity):
    if (
        not shutil.which("docker")
        or subprocess.run(
            ["docker", "image", "inspect", IMAGE], capture_output=True
        ).returncode
    ):
        pytest.skip("requires reviewed HTTPX Docker image")
    (tmp_path / "tests").mkdir()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)


def test_collection_skip_and_changed_hex_message_in_docker(tmp_path, reviewed_image):
    tests = TESTS + "def test_status(): raise AssertionError('status 0x1234')\n"
    base = commit(tmp_path, GOOD, tests)
    (tmp_path / "tests/test_optional.py").write_text(
        "import pytest\npytest.skip('optional', allow_module_level=True)\n"
    )
    head = commit(tmp_path, GOOD, tests.replace("0x1234", "0x5678"))
    report = run_differential(
        tmp_path,
        base,
        head,
        image=IMAGE,
        external_lockfile=LOCK,
        expected_imports=("pkg",),
    )
    assert report.result.status == "WARN", report
    assert "tests/test_optional.py" in report.result.unchecked
    assert not report.result.preexisting
    assert any("0x1234" in w and "0x5678" in w for w in report.result.warnings)


def test_approved_drift_and_empty_runtime_dirs_in_docker(tmp_path, reviewed_image):
    tests = (
        TESTS
        + """
def test_runtime():
    import os
    from pathlib import Path
    assert os.getuid() == 65534
    assert not os.access("pkg.py", os.W_OK)
    assert not os.access(".", os.W_OK)
    for name in ("logs", "data"):
        directory = Path(name)
        assert not list(directory.iterdir())
        (directory / "probe").write_text("ok")
"""
    )
    base = commit(tmp_path, GOOD, tests)
    (tmp_path / "requirements.txt").write_text("pytest==8.4.1\n")
    head = commit(tmp_path, GOOD, tests)
    report = run_differential(
        tmp_path,
        base,
        head,
        image=IMAGE,
        external_lockfile=LOCK,
        expected_imports=("pkg",),
        approved_head=head,
        writable_dirs=("logs", "data"),
    )
    assert report.result.status == "PASS", report
    assert len(report.observations) == 3
