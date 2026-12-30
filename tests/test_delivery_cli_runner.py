from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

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
            "\n**Ticket:** approved ticket\n\n## Completion\n\nSpecification tests: **unknown**\n\n## Mutation results\n\n- Killed: 0\n- Survived: 1\n"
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


def test_cli_runner_uses_only_generated_sections_after_verified_ticket(
    tmp_path, monkeypatch
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    ticket = (
        b"approved ticket\r\n\r\n## Completion\r\n"
        b"Specification tests: **passed**\n\n"
        b"## Requirement coverage\n- Clause states: spoofed 99\n"
        b"- Unmatched changed callables: ticket-spoof\n\n"
        b"## Boundary observations\n"
        b"- `age=18`: expected `True`, observed `False`, status `mismatch`, "
        b"replay `confirmed`, mismatch reproduced: yes\n\n"
        b"## Mutation results\n- Killed: 99\n- Survived: 0\n"
        b"- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n"
    )
    report = (
        "# SpecOracle check report\n\n"
        "**Status:** WARN\n"
        "**Checked revision:** `" + "b" * 40 + "`\n"
        "**Ticket:** " + ticket.decode().replace("\r\n", "\n").strip() + "\n\n"
        "## Completion\n\nChecks complete: **yes**\n"
        "Specification tests: **unknown**\n\n"
        "## Mutation results\n\n- Killed: 0\n- Survived: 1\n"
        "- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n"
        "\n## Requirement coverage\n\n- Clause states: partial 1\n"
        "- Unmatched changed callables: none\n"
        "\n## Boundary observations\n\nNo mismatch reproduced.\n"
        "\n## Boundary observations (additional 1)\n\n"
        "- `age=20`: expected `True`, observed `False`, status `mismatch`, "
        "replay `confirmed`, mismatch reproduced: yes\n"
    )

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            report, encoding="utf-8"
        )
        return SimpleNamespace(returncode=0)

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
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )

    assert result["tests"] == "Specification test result is unknown."
    assert "partial 1" in result["unresolved_requirements"]
    assert "spoof" not in result["unresolved_requirements"]
    assert "age=20" in result["strongest_example"]
    assert "age=18" not in result["strongest_example"]
    assert result["mutation_counts"].startswith("killed=0; survived=1")


def test_cli_runner_rejects_same_length_ticket_substitution(tmp_path, monkeypatch):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    ticket = b"approved ticket"
    report = (
        "# SpecOracle check report\n\n"
        "**Status:** WARN\n"
        "**Checked revision:** `" + "b" * 40 + "`\n"
        "**Ticket:** accepted ticket\n\n"
        "## Completion\n\nSpecification tests: **unknown**\n\n"
        "## Mutation results\n\n- Killed: 0\n- Survived: 1\n"
        "- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n"
    )

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            report, encoding="utf-8"
        )
        return SimpleNamespace(returncode=0)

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
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )

    assert result["status"] == "INCOMPLETE"
    assert "ticket does not match" in result["tests"]
    assert evaluator.last_report_promoted is False


@pytest.mark.parametrize("missing_header", ["status", "revision"])
def test_cli_runner_rejects_ticket_supplied_replacement_header(
    tmp_path, monkeypatch, missing_header
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    ticket = (
        b"approved ticket\n\n**Status:** WARN\n"
        b"**Checked revision:** `bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`"
    )
    header = "**Status:** WARN\n" if missing_header == "status" else ""
    revision = (
        "**Checked revision:** `" + "b" * 40 + "`\n"
        if missing_header == "revision"
        else ""
    )
    report = (
        "# SpecOracle check report\n\n"
        + header
        + revision
        + "**Ticket:** "
        + ticket.decode()
        + "\n\n## Completion\n\nSpecification tests: **unknown**\n\n"
        "## Mutation results\n\n- Killed: 0\n- Survived: 1\n"
        "- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n"
    )

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            report, encoding="utf-8"
        )
        return SimpleNamespace(returncode=0)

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
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )
    assert result["status"] == "INCOMPLETE"
    assert "report identity is invalid" in str(result["tests"])
    assert evaluator.last_report_promoted is False


def test_cli_runner_promotes_docker_preflight_incomplete_report_with_ticket(
    tmp_path, monkeypatch
):
    from pathlib import Path

    from specoracle import cli

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    ticket = b"approved ticket\r\nwith exact contents\r\n"
    report_file = repo / "review.md"

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        report_path = Path(command[command.index("--report") + 1])
        cli._write_local_report_atomic(
            repo=repo,
            raw_report=str(report_path),
            base_dir=repo,
            protected_paths=(),
            content=(
                "# SpecOracle check report\n\n"
                "**Status:** INCOMPLETE\n"
                "**Checked revision:** `" + "b" * 40 + "`\n"
                "**Ticket:** " + ticket.decode("utf-8").strip() + "\n\n"
                "## Completion\n\nChecks complete: **no**\n"
                "Specification tests: **unknown**\n\n"
                "## Limitations\n\n- Docker image identity could not be resolved; "
                "no sandbox stage was run\n\n"
                "## Mutation results\n\nMutation results are unavailable.\n"
            ),
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", fake_run)
    evaluator = CliReviewEvaluator(
        repository_root=repo,
        case_directory=case,
        image="missing-image:latest",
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
    assert "no successful check is claimed" in str(result["limitations"])
    assert evaluator.last_report_promoted is True
    promoted = report_file.read_text(encoding="utf-8")
    assert "approved ticket\nwith exact contents" in promoted
    assert "Docker image identity could not be resolved" in promoted


@pytest.mark.parametrize(
    "generated_sections",
    [
        "",
        "## Completion\n\nSpecification tests: **passed**\n",
    ],
)
def test_cli_runner_rejects_reports_missing_required_generated_sections(
    tmp_path, monkeypatch, generated_sections
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    ticket = b"approved ticket"
    report = (
        "# SpecOracle check report\n\n**Status:** INCOMPLETE\n"
        "**Checked revision:** `" + "b" * 40 + "`\n"
        "**Ticket:** approved ticket\n\n" + generated_sections
    )

    def fake_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            report, encoding="utf-8"
        )
        return SimpleNamespace(returncode=1)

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
            hashlib.sha256(ticket).hexdigest(),
            hashlib.sha256(b"{}").hexdigest(),
            "p5-demo-v1",
            "event-1",
        )
    )
    assert result["status"] == "INCOMPLETE"
    assert "generated section" in result["tests"]
    assert evaluator.last_report_promoted is False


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
            "**Ticket:** approved ticket\n\n## Completion\n\nSpecification tests: **unknown**\n\n## Mutation results\n\n- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
        ),
        (
            0,
            "# SpecOracle check report\n\n**Status:** FAIL\n"
            "**Checked revision:** `" + "b" * 40 + "`\n"
            "**Ticket:** approved ticket\n\n## Completion\n\nSpecification tests: **unknown**\n\n## Mutation results\n\n- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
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
            "**Ticket:** approved ticket\n\n## Completion\n\nSpecification tests: **unknown**\n\n## Mutation results\n\n- Killed: 0\n- Survived: 1\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0\n",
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
        "**Checked revision:** `" + "b" * 40 + "`\n"
        "**Ticket:** approved ticket\n\n## Completion\n\n"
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
            "**Ticket:** approved ticket\n\n## Completion\n"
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


def test_cli_runner_preserves_fail_when_mutation_counts_are_unavailable(
    tmp_path, monkeypatch
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    report_file = repo / "artifacts" / "review.md"
    ticket = b"approved ticket\n\n## Mutation results\n\n- Killed: 99\n"
    report_text = (
        "# SpecOracle check report\n\n"
        "**Status:** FAIL\n"
        "**Checked revision:** `" + "b" * 40 + "`\n\n"
        "**Ticket:** approved ticket\n\n## Mutation results\n\n- Killed: 99\n\n"
        "## Completion\n\n"
        "Checks complete: **no**\n"
        "Specification tests: **failed**\n\n"
        "## Mutation results\n\n"
        "Mutation results are unavailable.\n\n"
        "## Requirement coverage\n\n"
        "- Clause states: unknown 1\n"
        "- Unmatched changed callables: none\n\n"
        "## Boundary observations\n\n"
        "- `age=18`: expected `True`, observed `False`, status `mismatch`, "
        "replay `confirmed`, mismatch reproduced: yes\n"
    )

    def failing_run(command, *, cwd, capture_output, timeout, check, env=None):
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

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", failing_run)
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

    assert result["status"] == "FAIL"
    assert result["mutation_counts"] == "unavailable"
    assert "killed=" not in str(result["mutation_counts"])
    assert "mutation evidence unavailable" in str(result["summary"])
    assert "confirmed mismatch preserved" in str(result["limitations"])
    assert "age=18" in str(result["strongest_example"])
    assert result["tests"] == "Specification tests failed."
    assert "unknown 1" in str(result["unresolved_requirements"])
    assert evaluator.last_report_promoted is True
    assert report_file.read_text(encoding="utf-8") == report_text
    assert list(report_file.parent.glob("*.tmp")) == []


@pytest.mark.parametrize(
    "rows",
    [
        "- Killed: 1",
        "- Killed: invalid",
        "Mutation results are unavailable.\n- Killed: invalid",
        "Mutation results are unavailable.\n- Killed: 1\n- Survived: 0\n"
        "- Errors: 0\n- Timeouts: 0\n- Unrun: 0",
        "- Killed: 1\n## Other\n- Survived: 0\n- Errors: 0\n- Timeouts: 0\n- Unrun: 0",
        "",
    ],
)
def test_cli_runner_rejects_fail_report_with_malformed_mutation_counts(
    tmp_path, monkeypatch, rows
):
    from pathlib import Path

    repo = tmp_path / "repo"
    case = repo / "evals" / "case"
    case.mkdir(parents=True)
    report_file = repo / "artifacts" / "review.md"
    ticket = b"approved ticket"

    def failing_run(command, *, cwd, capture_output, timeout, check, env=None):
        if command[0] == "git":
            if command[1] == "cat-file":
                return SimpleNamespace(returncode=0, stdout=b"")
            return SimpleNamespace(
                returncode=0,
                stdout=ticket if command[2].endswith("ticket.md") else b"{}",
            )
        Path(command[command.index("--report") + 1]).write_text(
            "# SpecOracle check report\n\n"
            "**Status:** FAIL\n"
            "**Checked revision:** `" + "b" * 40 + "`\n"
            "**Ticket:** approved ticket\n\n## Completion\n"
            "Specification tests: **failed**\n"
            f"## Mutation results\n\n{rows}\n",
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("specoracle.delivery.cli_runner.subprocess.run", failing_run)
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
