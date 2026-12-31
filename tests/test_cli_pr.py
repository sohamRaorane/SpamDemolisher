from dataclasses import replace
from hashlib import sha256
import subprocess
from unittest.mock import Mock

import pytest

from specoracle import cli
from specoracle.verify import project_runs, sandbox
from specoracle.verify.compare import CompareResult
from specoracle.verify.differential import RunObservation, reduce_differential
from specoracle.verify.project_runs import DifferentialReport

IMAGE = "sha256:" + "a" * 64
LOCK = b"pytest==8.3.5\n"
DIGEST = "sha256:" + sha256(LOCK).hexdigest()


@pytest.fixture
def case(tmp_path, git_identity, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    git("init", "-q")
    (repo / "pkg.py").write_text("n=1\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    (repo / "pkg.py").write_text("n=2\n")
    git("commit", "-qam", "head")
    head = git("rev-parse", "HEAD")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "review.lock").write_bytes(LOCK)
    (tmp_path / "h.py").write_text("pass\n")
    return [
        "pr",
        "--repo",
        "repo",
        "--base",
        base,
        "--head",
        head,
        "--image",
        IMAGE,
        "--lock",
        "review.lock",
        "--expected-import",
        "pkg",
        "--report",
        "out/report.md",
        "--trusted-author",
    ]


def fake_runner(monkeypatch, status):
    b = RunObservation((("tests/a", "passed"),), executed=1)
    decision = reduce_differential(b, b, b)
    decision = replace(
        decision, status=status, regressions=("tests/a",) if status == "FAIL" else ()
    )
    run = DifferentialReport(
        decision,
        (b, b, b),
        (),
        IMAGE,
        DIGEST,
        sandbox.SandboxLimits(),
        ("python", "-m", "pytest"),
    )
    mock = Mock(return_value=run)
    monkeypatch.setattr(cli, "run_differential", mock)
    monkeypatch.setattr(cli, "_image_lock_digest", lambda *_: DIGEST)
    return mock


@pytest.mark.parametrize(
    "status,code", [("PASS", 0), ("FAIL", 1), ("INCOMPLETE", 2), ("WARN", 3)]
)
def test_pr_verdict(case, status, code, monkeypatch, tmp_path, capsys):
    runner = fake_runner(monkeypatch, status)
    assert cli.main(case) == code
    assert capsys.readouterr().out.strip() == status
    assert status in (tmp_path / "out/report.md").read_text(encoding="utf-8")
    assert runner.call_args.kwargs["image"] == IMAGE


@pytest.mark.parametrize("trust", [[], ["--trusted-author", "--fork"]])
def test_pr_no_trust(case, trust, monkeypatch, tmp_path):
    runner = fake_runner(monkeypatch, "PASS")
    assert cli.main(case[:-1] + trust) == 4
    assert "NOT CHECKED" in (tmp_path / "out/report.md").read_text(encoding="utf-8")
    runner.assert_not_called()


@pytest.mark.parametrize("path", ["repo/report.md", "review.lock", "h.py"])
def test_pr_protects_inputs(case, path, monkeypatch, tmp_path):
    runner = fake_runner(monkeypatch, "PASS")
    case[-2] = path
    assert cli.main(case + ["--harness", "h.py"]) == 2
    runner.assert_not_called()
    assert (tmp_path / "review.lock").read_bytes() == LOCK


@pytest.mark.parametrize("label", [None, "sha256:" + "b" * 64])
def test_unavailable_daemon_or_different_lock(case, label, monkeypatch):
    runner = fake_runner(monkeypatch, "PASS")
    monkeypatch.setattr(cli, "_image_lock_digest", lambda *_: label)
    assert cli.main(case) == 2
    runner.assert_not_called()


@pytest.mark.parametrize(
    "original,comparison,code",
    [
        ("PASS", "DIFFERENT", 3),
        ("FAIL", "INCOMPLETE", 1),
        ("PASS", "INCOMPLETE", 2),
        ("PASS", "NO DIFFERENCE OBSERVED", 0),
    ],
)
def test_pr_harness_precedence(case, original, comparison, code, monkeypatch):
    fake_runner(monkeypatch, original)

    def compare(repo, base, head, harness, image, seed, *args, **kwargs):
        assert image == IMAGE and seed == 0
        return CompareResult(
            comparison,
            base,
            head,
            image,
            "sha256:" + sha256(harness.read_bytes()).hexdigest(),
            seed,
            (),
            (),
            (),
            (),
        )

    monkeypatch.setattr(cli, "compare_revisions", compare)
    assert cli.main(case + ["--harness", "h.py"]) == code


def test_pr_write_failure(case, monkeypatch, capsys):
    fake_runner(monkeypatch, "FAIL")
    monkeypatch.setattr(
        cli, "_write_local_report_atomic", Mock(side_effect=OSError("write denied"))
    )
    assert cli.main(case) == 2
    streams = capsys.readouterr()
    assert streams.out.strip() == "FAIL"
    assert "write denied" in streams.err


def test_empty_harness(case, monkeypatch):
    runner = fake_runner(monkeypatch, "PASS")
    assert cli.main(case + ["--harness="]) == 2
    runner.assert_not_called()


def test_native_handle_cleanup(tmp_path, monkeypatch):
    closed = []
    deleted = []
    monkeypatch.setattr(cli, "_create_windows_file_relative", lambda *_: 123)
    monkeypatch.setattr(cli, "_open_windows_os_handle", lambda *_: 3)
    monkeypatch.setattr(
        cli, "_write_windows_report_chunk", Mock(side_effect=OSError("write failed"))
    )
    monkeypatch.setattr(
        cli, "_windows_os_handle", Mock(side_effect=OSError("lookup failed"))
    )
    monkeypatch.setattr(cli, "_delete_windows_file_handle", deleted.append)
    monkeypatch.setattr(cli.os, "close", closed.append)
    with pytest.raises(OSError, match="write failed"):
        cli._write_report_windows_locked(tmp_path, "report.md", "report", [1])
    assert closed == [3] and deleted == [123]


def test_pr_interrupted(case, monkeypatch, tmp_path):
    runner = fake_runner(monkeypatch, "PASS")
    runner.side_effect = KeyboardInterrupt
    assert cli.main(case) == 2
    assert "INCOMPLETE" in (tmp_path / "out/report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("value", [DIGEST, DIGEST[7:]])
def test_image_label_formats(value, monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        Mock(
            return_value=subprocess.CompletedProcess(
                [], 0, '{"org.specoracle.requirements-lock-sha256":"' + value + '"}'
            )
        ),
    )
    assert project_runs._image_lock_digest(IMAGE, "docker") == DIGEST


@pytest.mark.parametrize("safe", [True, False])
def test_harness_after_evidence_rejection(case, monkeypatch, safe):
    runner = fake_runner(monkeypatch, "INCOMPLETE")
    runner.return_value = replace(runner.return_value, allow_independent_trace=safe)
    compare = Mock(
        return_value=CompareResult(
            "NO DIFFERENCE OBSERVED", "b", "h", IMAGE, DIGEST, 0, (), (), (), ()
        )
    )
    monkeypatch.setattr(cli, "compare_revisions", compare)
    assert cli.main(case + ["--harness", "h.py"]) == 2
    assert compare.called == safe


@pytest.mark.parametrize("initial", ["INCOMPLETE", "PASS", "WARN"])
def test_reviewed_rule_regression(case, tmp_path, monkeypatch, initial):
    import json
    from specoracle.verify.compare import CompareRun

    runner = fake_runner(monkeypatch, initial)
    runner.return_value = replace(runner.return_value, allow_independent_trace=True)
    digest = "sha256:" + sha256((tmp_path / "h.py").read_bytes()).hexdigest()
    rule = dict(case_id="slice", input=[1], result=1)
    spec = dict(schema_version=1, harness_digest=digest, cases=[rule])
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(spec))
    b = dict(rule, exception_type=None, visible_state={})
    run = CompareRun("PASS", 1, digest, (), (("pkg", "pkg.py"),))
    comparison = CompareResult(
        "DIFFERENT",
        "b",
        "h",
        IMAGE,
        digest,
        0,
        (run, run),
        (run, run),
        (),
        (),
        case_observations=(("slice", b, dict(b, result=2)),),
    )
    monkeypatch.setattr(cli, "compare_revisions", Mock(return_value=comparison))
    assert cli.main(case + ["--harness", "h.py", "--expectations", str(path)]) == 1
    report = (tmp_path / "out/report.md").read_text(encoding="utf8")
    assert "slice (regression)" in report and "--expectations" in report
    assert sha256(path.read_bytes()).hexdigest() in report


def test_reviewed_environment_replay(case, tmp_path, monkeypatch):
    runner = fake_runner(monkeypatch, "PASS")
    head = case[case.index("--head") + 1]
    args = case + ["--approve-dependencies", head, "--writable-dir", "logs"]
    assert cli.main(args) == 0
    assert runner.call_args.kwargs["approved_head"] == head
    assert runner.call_args.kwargs["writable_dirs"] == ("logs",)
    report = (tmp_path / "out/report.md").read_text(encoding="utf8")
    assert "--approve-dependencies" in report and "--writable-dir" in report


def test_reviewed_environment_rejects_stale_approval(case, monkeypatch):
    runner = fake_runner(monkeypatch, "PASS")
    assert cli.main(case + ["--approve-dependencies", "0" * 40]) == 2
    runner.assert_not_called()
