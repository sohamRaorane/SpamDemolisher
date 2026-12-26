from __future__ import annotations

import hashlib
from types import SimpleNamespace

from specoracle.delivery.cli_runner import CliReviewEvaluator, ensure_commit
from specoracle.delivery.identity import JobIdentity


def test_cli_runner_scrubs_credentials_and_checks_report_identity(
    tmp_path, monkeypatch
):
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-secret")
    observed = {}
    git_environments = []
    ticket = b"approved ticket"

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            git_environments.append(env)
            return SimpleNamespace(
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
                returncode=0,
            )
        observed.update(command=command, cwd=cwd, env=env)
        report_path = command[command.index("--report") + 1]
        from pathlib import Path

        Path(report_path).write_text(
            "# SpecOracle check report\n\n**Status:** WARN\n"
            "**Checked revision:** `bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`\n"
            "\n## Mutation results\n\n- Killed: 0\n- Survived: 1\n"
            "- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", fake_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
        report_path=repo / "review.md",
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )

    assert result["status"] == "WARN"
    assert result["checked_revision"] == "b" * 40
    assert (repo / "review.md").is_file()
    assert "GITHUB_TOKEN" not in observed["env"]
    assert "synthetic-secret" not in repr(observed["env"])
    assert observed["env"]["PYTHONNOUSERSITE"] == "1"
    assert git_environments and all(
        "GITHUB_TOKEN" not in child_env for child_env in git_environments
    )


def test_cli_runner_rejects_case_directory_outside_trusted_repo(tmp_path):
    repo = tmp_path / "repo"
    case = tmp_path / "external"
    repo.mkdir()
    case.mkdir()

    try:
        CliReviewEvaluator(
            repository_root=repo,
            case_directory=case,
            image="trusted-image:latest",
            repository="acme/widgets",
        )
    except ValueError as exc:
        assert "inside the trusted repository" in str(exc)
    else:
        raise AssertionError("external case directory was accepted")


def test_cli_runner_rejects_unapproved_plan_before_starting_cli(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    calls = []

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        calls.append(command)
        return SimpleNamespace(
            stdout=b"ticket" if command[2].endswith("ticket.md") else b"changed plan",
            returncode=0,
        )

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", fake_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(b"ticket").hexdigest(),
            hashlib.sha256(b"approved plan").hexdigest(),
            "p5-demo-v1",
            "evt-1",
        )
    )
    assert result["status"] == "INCOMPLETE"
    assert "plan digest" in result["tests"]
    assert len(calls) == 4


def test_summary_extracts_failure_and_requirement_evidence_without_guessing():
    report = (
        "- Clause states: satisfied 1; missing 1\n"
        "- Unmatched changed callables: none\n"
        "- `age=18`: expected `True`, observed `False`, status `mismatch`, "
        "replay `confirmed`, mismatch reproduced: yes\n"
    )
    requirements = CliReviewEvaluator._requirement_summary(report)
    strongest = CliReviewEvaluator._strongest_example(
        report, "FAIL", "Specification test result was not a pass."
    )
    assert "satisfied 1; missing 1" in requirements
    assert "surviving" not in requirements
    assert "age=18" in strongest
    assert "expected True, observed False" in strongest


def test_missing_approved_commit_is_fetched_from_its_canonical_remote(
    tmp_path, monkeypatch
):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if (
            command[1] == "cat-file"
            and len([item for item in calls if item[1] == "cat-file"]) == 1
        ):
            return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", fake_run)
    assert ensure_commit(tmp_path, "acme/widgets", "a" * 40)
    assert calls[1] == [
        "git",
        "fetch",
        "--no-tags",
        "https://github.com/acme/widgets.git",
        "a" * 40,
    ]


def test_failed_replay_does_not_reuse_or_replace_a_previous_report(
    tmp_path, monkeypatch
):
    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    old_report = repo / "artifacts" / "review.md"
    old_report.parent.mkdir()
    old_report.write_text(
        "**Status:** FAIL\n**Checked revision:** `" + "b" * 40 + "`\n",
        encoding="utf-8",
    )
    ticket = b"approved ticket"

    def failed_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        return SimpleNamespace(returncode=2)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", failed_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
        report_path=old_report,
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )

    assert result["status"] == "INCOMPLETE"
    assert evaluator.last_report_promoted is False
    assert old_report.read_text(encoding="utf-8").startswith("**Status:** FAIL")


def test_cli_runner_does_not_promote_report_with_invalid_identity_exit_or_counts(
    tmp_path, monkeypatch
):
    import subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    old_report = repo / "artifacts" / "review.md"
    old_report.parent.mkdir()
    old_content = "**Status:** PASS\n**Checked revision:** `" + "b" * 40 + "`\n"
    old_report.write_text(old_content, encoding="utf-8")
    ticket = b"approved ticket"
    ident = JobIdentity(
        "acme/widgets",
        8,
        "a" * 40,
        "b" * 40,
        hashlib.sha256(ticket).hexdigest(),
        hashlib.sha256(b"{}").hexdigest(),
        "p5-demo-v1",
        "event-1",
    )
    bad_cases = [
        (
            0,
            "# SpecOracle check report\n\n**Status:** WARN\n"
            "**Checked revision:** `" + "c" * 40 + "`\n"
            "- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
        ),
        (
            0,
            "# SpecOracle check report\n\n**Status:** FAIL\n"
            "**Checked revision:** `" + "b" * 40 + "`\n"
            "- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
        ),
        (
            0,
            "# SpecOracle check report\n\n**Status:** WARN\n"
            "**Checked revision:** `" + "b" * 40 + "`\n",
        ),
        ("timeout", ""),
    ]

    for returncode, report_body in bad_cases:

        def fake_run(
            command,
            *,
            cwd,
            capture_output,
            timeout,
            check,
            env=None,
            _rc=returncode,
            _body=report_body,
        ):
            if command[0] == "git":
                if command[1] == "cat-file":
                    return SimpleNamespace(returncode=0, stdout=b"")
                return SimpleNamespace(
                    returncode=0,
                    stdout=ticket if command[2].endswith("ticket.md") else b"{}",
                )
            if _rc == "timeout":
                raise subprocess.TimeoutExpired(command, timeout)
            Path(command[command.index("--report") + 1]).write_text(
                _body, encoding="utf-8"
            )
            return SimpleNamespace(returncode=_rc)

        monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", fake_run)
        evaluator = CliReviewEvaluator(
            repository_root=repo,
            case_directory=case,
            image="trusted-image:latest",
            repository="acme/widgets",
            report_path=old_report,
        )
        result = evaluator(ident)
        assert result["status"] == "INCOMPLETE"
        assert evaluator.last_report_promoted is False
        assert old_report.read_text(encoding="utf-8") == old_content
        assert list(old_report.parent.glob("*.tmp")) == []


def test_cli_runner_sets_last_report_promoted_only_after_valid_atomic_replace(
    tmp_path, monkeypatch
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    report_file = repo / "artifacts" / "review.md"
    ticket = b"approved ticket"

    def ok_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            "# SpecOracle check report\n\n**Status:** WARN\n"
            "**Checked revision:** `" + "b" * 40 + "`\n"
            "- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", ok_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
        report_path=report_file,
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )
    assert result["status"] == "WARN"
    assert evaluator.last_report_promoted is True
    assert report_file.is_file()
    assert list(report_file.parent.glob("*.tmp")) == []


def test_cli_runner_preserves_partial_evidence_and_promotes_incomplete_report(
    tmp_path, monkeypatch
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    report_file = repo / "artifacts" / "review.md"
    ticket = b"approved ticket"
    report_text = (
        "# SpecOracle check report\n\n"
        "**Status:** INCOMPLETE\n"
        "**Checked revision:** `" + "b" * 40 + "`\n\n"
        "## Completion\n\n"
        "Checks complete: **no**\n"
        "Specification tests: **passed**\n\n"
        "## Mutation results\n\n"
        "Mutation results are unavailable.\n\n"
        "## Requirement coverage\n\n"
        "- Clause states: satisfied 1, unknown 1\n"
        "- Unmatched changed callables: none\n"
    )

    def incomplete_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            report_text, encoding="utf-8"
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", incomplete_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
        report_path=report_file,
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )
    assert result["status"] == "INCOMPLETE"
    assert result["tests"] == "Specification tests passed."
    assert result["mutation_counts"] == "unavailable"
    assert "killed=0" not in str(result["mutation_counts"])
    assert "satisfied 1, unknown 1" in str(result["unresolved_requirements"])
    assert "mutation evidence is missing" not in str(result["tests"])
    assert evaluator.last_report_promoted is True
    assert report_file.read_text(encoding="utf-8") == report_text
    assert list(report_file.parent.glob("*.tmp")) == []


def test_cli_runner_rejects_incomplete_report_with_truncated_mutation_counts(
    tmp_path, monkeypatch
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    report_file = repo / "artifacts" / "review.md"
    ticket = b"approved ticket"

    def truncated_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            "# SpecOracle check report\n\n"
            "**Status:** INCOMPLETE\n"
            "**Checked revision:** `" + "b" * 40 + "`\n"
            "Specification tests: **passed**\n"
            "## Mutation results\n\n- Killed: 1\n",
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", truncated_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="trusted-image:latest",
        repository="acme/widgets",
        report_path=report_file,
    )
    result = evaluator(
        JobIdentity(
            "acme/widgets",
            8,
            "a" * 40,
            "b" * 40,
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )
    assert result["status"] == "INCOMPLETE"
    assert result["mutation_counts"] == "unavailable"
    assert "malformed" in str(result["tests"])
    assert evaluator.last_report_promoted is False
    assert not report_file.exists()
