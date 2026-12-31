from pathlib import Path
import subprocess

import pytest

from specoracle.verify.pr_preflight import preflight


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path: Path, git_identity: None) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "pkg.py").write_text("x = 1")
    git(tmp_path, "add", "pkg.py")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def commit(repo: Path, path: str, data: str) -> str:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(data)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")
    return git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("revision", ["HEAD", "f" * 40, "abc1234", "-q"])
def test_requires_exact_commit(repo, revision):
    base = git(repo, "rev-parse", "HEAD")
    assert preflight(repo, base, revision, None).status == "INCOMPLETE"


def test_rejects_tag_object(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", "-am", "tag", "v1")
    assert (
        preflight(repo, git(repo, "rev-parse", "v1"), base, None).status == "INCOMPLETE"
    )


def test_docs_only_and_uncommitted_changes(repo):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, "docs/readme.md", "docs")
    (repo / "pkg.py").write_text("changed locally")
    output = preflight(repo, base, head, None)
    assert output.status == "NOT CHECKED"
    assert output.changed == ("docs/readme.md",)
    assert preflight(repo, base, base, None).status == "NOT CHECKED"


def test_changed_paths_include_mode_delete_and_rename(repo):
    base = commit(repo, "mode.py", "mode")
    git(repo, "mv", "pkg.py", "renamed.py")
    git(repo, "update-index", "--chmod=+x", "mode.py")
    git(repo, "commit", "-qm", "rename and chmod")
    output = preflight(repo, base, git(repo, "rev-parse", "HEAD"), None)
    assert output.status is None
    assert output.changed == ("mode.py", "pkg.py", "renamed.py")


@pytest.mark.parametrize(
    "path", ["docs/conf.py", "assets/config.json", "tests/data.md"]
)
def test_uncertain_inputs_run(repo, path):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, path, "data")
    assert preflight(repo, base, head, None).status is None


def test_drift_and_config_before_docs_filter(repo):
    base = commit(repo, "requirements.txt", "-r docs/deps.md")
    base = commit(repo, "docs/deps.md", "foo==1")
    head = commit(repo, "docs/deps.md", "foo==2")
    assert preflight(repo, base, head, None).status == "INCOMPLETE"
    latest = commit(repo, "tests/conftest.py", "pass")
    result = preflight(repo, base, latest, None)
    assert result.status == "INCOMPLETE"
    assert "test configuration changed" in result.notes
    assert "docs/deps.md" in result.reason
    assert preflight(repo, head, latest, None).status is None


def test_divergence_requires_effective_base_approval(repo):
    common = git(repo, "rev-parse", "HEAD")
    base = commit(repo, "new.py", "new")
    git(repo, "checkout", "-q", "--detach", common)
    head = commit(repo, "pkg.py", "x=2")
    for approval in (None, base):
        blocked = preflight(repo, base, head, approval)
        assert blocked.status == "INCOMPLETE"
        assert blocked.effective_base == common
    result = preflight(repo, base, head, common)
    assert result.status is None
    assert result.effective_base == common
    assert result.changed == ("pkg.py",)


def test_unrelated_histories(repo):
    base = git(repo, "rev-parse", "HEAD")
    other = git(repo, "commit-tree", "HEAD^{tree}", "-m", "other root")
    assert preflight(repo, base, other, None).status == "INCOMPLETE"


def test_multiple_merge_bases(repo):
    base = git(repo, "rev-parse", "HEAD")
    second = git(repo, "commit-tree", "HEAD^{tree}", "-m", "second")
    left = git(
        repo, "commit-tree", "HEAD^{tree}", "-m", "left", "-p", base, "-p", second
    )
    right = git(
        repo, "commit-tree", "HEAD^{tree}", "-m", "right", "-p", second, "-p", base
    )
    assert preflight(repo, left, right, base).status == "INCOMPLETE"


def test_unsupported_link(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(
        repo,
        "update-index",
        "--add",
        "--cacheinfo",
        f"120000,{git(repo, 'rev-parse', 'HEAD:pkg.py')},link",
    )
    git(repo, "commit", "-qm", "link")
    result = preflight(repo, base, git(repo, "rev-parse", "HEAD"), None)
    assert result.status == "NOT CHECKED"
    assert "link" in result.reason


def test_dependency_approval_bound_to_head(repo):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, "requirements.txt", "pytest==8.4.1\n")
    for invalid in (base, head[:8], "HEAD"):
        assert preflight(repo, base, head, approved_head=invalid).status == "INCOMPLETE"
    result = preflight(repo, base, head, approved_head=head)
    assert result.status is None
    assert any(head in note for note in result.notes)
