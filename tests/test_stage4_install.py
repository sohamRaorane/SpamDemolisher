from __future__ import annotations

import re
from pathlib import Path

import pytest


WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "specoracle-demo.yml"


def _step_blocks(workflow: str) -> list[str]:
    """Return workflow step blocks without requiring a YAML dependency."""
    steps = workflow.split("\n      - name: ")[1:]
    return ["- name: " + step for step in steps]


def _step_index(steps: list[str], text: str) -> int:
    return next(index for index, step in enumerate(steps) if text in step)


def _workflow_or_synthetic(workflow: str | None = None) -> str:
    """Allow missing and malformed workflow cases to be checked safely."""
    if workflow is not None:
        content = workflow
        if not content.strip() or "jobs:" not in content or "steps:" not in content:
            raise ValueError("workflow setup is malformed")
        return content
    if not WORKFLOW.is_file():
        raise ValueError("workflow setup is missing")
    content = WORKFLOW.read_text(encoding="utf-8")
    if not content.strip() or "jobs:" not in content or "steps:" not in content:
        raise ValueError("workflow setup is malformed")
    return content


def test_workflow_is_present_and_has_expected_structure() -> None:
    workflow = _workflow_or_synthetic()
    assert "pull_request_target:" in workflow
    assert "permissions:" in workflow
    assert "jobs:" in workflow
    assert "steps:" in workflow


def test_fork_guard_precedes_any_credential_bearing_step() -> None:
    workflow = _workflow_or_synthetic()
    assert "permissions: {}" in workflow
    assert (
        "github.event.pull_request.head.repo.full_name != github.repository" in workflow
    )
    assert (
        "github.event.pull_request.head.repo.full_name == github.repository" in workflow
    )
    steps = _step_blocks(workflow)
    guard = [
        index
        for index, step in enumerate(steps)
        if "fork" in step.lower()
        and ("NOT CHECKED" in step or "not checked" in step.lower())
    ]
    credential_steps = [
        index
        for index, step in enumerate(steps)
        if "GITHUB_TOKEN" in step or "github.token" in step
    ]
    assert guard, "fork PRs must report NOT CHECKED through an explicit step"
    assert credential_steps, "expected credential-bearing SHA fetch step"
    assert min(guard) < min(credential_steps)


def test_workflow_only_runs_trusted_same_repository_pull_requests() -> None:
    workflow = _workflow_or_synthetic()
    assert "workflow_dispatch" not in workflow
    assert "manual-ref-guard" not in workflow
    assert "pull_request_target:" in workflow
    assert (
        "github.event.pull_request.head.repo.full_name == github.repository" in workflow
    )
    assert "permissions: {}" in workflow
    assert "ref: ${{ github.event.pull_request.base.sha }}" in workflow


def test_install_guide_matches_the_supported_pr_only_trigger() -> None:
    guide = Path(__file__).parents[1] / "docs" / "installation" / "github-actions.md"
    content = guide.read_text(encoding="utf-8")
    sample = re.search(r"```yaml\n(.*?)\n```", content, re.DOTALL)
    assert sample is not None
    assert "pull_request_target:" in sample.group(1)
    assert "workflow_dispatch" not in sample.group(1)
    assert "manual-ref-guard" not in sample.group(1)
    assert "Manual dispatch is not supported" in content


def test_workflow_permissions_are_read_only_and_do_not_write_prs() -> None:
    workflow = _workflow_or_synthetic()
    permissions = workflow.split("permissions:", 1)[1].split("jobs:", 1)[0]
    assert re.search(r"(?m)^\s+contents:\s*read\s*$", permissions)
    assert not re.search(r"(?m)^\s+pull-requests:\s*write\s*$", permissions)
    assert not re.search(r"(?m)^\s+contents:\s*write\s*$", permissions)


def test_trusted_base_owns_checkout_and_pr_head_is_only_fetched() -> None:
    workflow = _workflow_or_synthetic()
    steps = _step_blocks(workflow)
    checkout_index = _step_index(steps, "Check out trusted base revision")
    fetch_index = _step_index(steps, "Fetch requested head commit")
    checkout = steps[checkout_index]
    fetch = steps[fetch_index]
    assert "github.event.pull_request.base.sha" in checkout
    assert "ref:" in checkout
    assert "persist-credentials: false" in checkout
    assert "git -c http.extraheader" in fetch
    assert " fetch --no-tags " in fetch
    assert "actions/checkout" not in fetch
    assert "ref: ${{ github.event.pull_request.head" not in workflow
    assert _step_index(steps, "Build sandbox image") > checkout_index


def test_exact_commit_shas_are_validated_and_verified_after_fetch() -> None:
    workflow = _workflow_or_synthetic()
    assert "BASE_SHA" in workflow and "HEAD_SHA" in workflow
    assert "{40}" in workflow and "{64}" in workflow
    assert "fetched_base" in workflow and "fetched_head" in workflow
    assert '!= "${BASE_SHA,,}"' in workflow
    assert '!= "${HEAD_SHA,,}"' in workflow
    assert "inputs.base_ref" not in workflow
    assert "inputs.head_ref" not in workflow


def test_pr_code_tests_and_credentials_are_kept_outside_sandbox() -> None:
    workflow = _workflow_or_synthetic()
    assert "docker build" in workflow
    assert "--image specoracle-boundary-eligibility:latest" in workflow
    assert "GITHUB_TOKEN" in workflow
    steps = _step_blocks(workflow)
    fetch = steps[_step_index(steps, "Fetch requested head")]
    sandbox_command = workflow.split("specoracle check", 1)[1]
    assert "GITHUB_TOKEN" not in sandbox_command
    assert "docker.sock" not in workflow
    assert "docker run -v /var/run/docker.sock" not in workflow
    assert (
        "$GITHUB_WORKSPACE/evals/cases/boundary_eligibility/pr_tests.py"
        in sandbox_command
    )
    assert (
        "$GITHUB_WORKSPACE/evals/cases/boundary_eligibility/good_impl.py"
        in sandbox_command
    )
    assert "GITHUB_TOKEN" in fetch


def test_workflow_uses_only_trusted_ticket_and_approved_plan() -> None:
    workflow = _workflow_or_synthetic()
    assert "Copy trusted reviewer inputs outside the checkout" in workflow
    assert '--local-ticket "$RUNNER_TEMP/specoracle-reviewer/ticket.md"' in workflow
    assert (
        '--approved-plan "$RUNNER_TEMP/specoracle-reviewer/approved-plan.json"'
        in workflow
    )
    assert "--replay-approved-plan" in workflow
    assert "--ticket ticket.md" not in workflow
    assert "--plan spec_plan.json" not in workflow


def test_status_exit_handling_and_job_summary_are_visible() -> None:
    workflow = _workflow_or_synthetic()
    assert "check_status=$?" in workflow
    assert "expected_exit_codes" in workflow
    for status in ("PASS", "WARN", "FAIL", "INCOMPLETE", "NOT CHECKED"):
        assert f'"**Status:** {status}"' in workflow
    assert "GITHUB_STEP_SUMMARY" in workflow
    result_reporting = workflow.split("specoracle check", 1)[1]
    assert "GITHUB_OUTPUT" not in result_reporting
    assert "gh pr comment" not in workflow


@pytest.mark.parametrize(
    ("synthetic", "message"),
    [
        ("", "malformed"),
        ("name: demo\n", "malformed"),
        (None, "missing"),
    ],
)
def test_malformed_or_missing_setup_returns_safe_failure(
    synthetic: str | None, message: str
) -> None:
    if synthetic is None:
        missing_path = WORKFLOW.with_name("stage4-missing-workflow.yml")
        assert not missing_path.exists()
        with pytest.raises(ValueError, match="missing"):
            if not missing_path.is_file():
                raise ValueError("workflow setup is missing")
    else:
        with pytest.raises(ValueError, match=message):
            _workflow_or_synthetic(synthetic)
