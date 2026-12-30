"""WP7 end-to-end checks using the reviewed local pytest image."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess

import pytest

from specoracle import cli
from specoracle.verify import sandbox
from specoracle.verify.differential import EVIDENCE_CAVEAT

LOCK = (
    Path(__file__).resolve().parents[1]
    / "artifacts/phase-2/httpx-test-requirements.lock"
)


@pytest.fixture(scope="module")
def reviewer_image() -> str:
    if not shutil.which("docker"):
        pytest.skip("Docker CLI unavailable")
    image = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            "specoracle-httpx-test:phase2",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if image.returncode:
        pytest.skip("Docker engine or reviewed HTTPX image unavailable")
    return image.stdout.strip()


def _commit(repo: Path, module: Path, expression: str) -> str:
    module.write_text(
        f"def eligible(age):\n    return {expression}\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=repo, check=True)
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()


@pytest.mark.parametrize("layout", ["flat", "src"])
@pytest.mark.parametrize(
    "expression, verdict, exit_code, attempts",
    [("18 <= age", "PASS", 0, 3), ("age > 18", "FAIL", 1, 7)],
)
def test_pr_boundary_in_docker(
    tmp_path,
    git_identity,
    reviewer_image,
    monkeypatch,
    capsys,
    layout,
    expression,
    verdict,
    exit_code,
    attempts,
):
    repo = tmp_path / "project"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    module = repo / ("pkg.py" if layout == "flat" else "src/pkg/__init__.py")
    module.parent.mkdir(parents=True, exist_ok=True)
    (repo / "tests").mkdir()
    (repo / "tests/test_age.py").write_text(
        "from pkg import eligible\n"
        "def test_boundary(): assert eligible(18)\n"
        "def test_minor(): assert not eligible(17)\n",
        encoding="utf-8",
    )
    base = _commit(repo, module, "age >= 18")
    head = _commit(repo, module, expression)
    # A dirty checkout must never supply the evaluated project code.
    module.write_text("raise RuntimeError('checkout was imported')\n", encoding="utf-8")
    report = tmp_path / "report.md"
    names: list[str] = []
    generate = sandbox._new_container_name

    def track_name() -> str:
        name = generate()
        names.append(name)
        return name

    monkeypatch.setattr(sandbox, "_new_container_name", track_name)
    result = cli.main(
        [
            "pr",
            "--repo",
            str(repo),
            "--base",
            base,
            "--head",
            head,
            "--image",
            reviewer_image,
            "--lock",
            str(LOCK),
            "--python",
            "3.12",
            "--test-path",
            "tests",
            "--expected-import",
            "pkg",
            "--trusted-author",
            "--report",
            str(report),
        ]
    )
    captured = capsys.readouterr()
    assert result == exit_code, captured
    assert verdict in captured.out
    content = report.read_text(encoding="utf-8")
    assert verdict in content
    assert base in content and head in content
    assert reviewer_image in content
    assert sha256(LOCK.read_bytes()).hexdigest() in content
    assert EVIDENCE_CAVEAT in content
    if verdict == "FAIL":
        assert "test_boundary" in content
    assert len(names) == len(set(names)) == attempts
    remaining = subprocess.check_output(
        ["docker", "ps", "-a", "--format", "{{.Names}}"], text=True, timeout=15
    ).splitlines()
    assert set(names).isdisjoint(remaining)
