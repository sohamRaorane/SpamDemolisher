"""Tests for the Docker sandbox: exact isolation flags and timeout cleanup."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.specoracle.verify import (  # noqa: E402
    DEFAULT_IMAGE,
    SandboxError,
    SandboxLimits,
    SandboxResult,
    build_docker_command,
    run_boundary_fixture,
    run_sandbox,
)
from src.specoracle.verify import fixture as fixture_module  # noqa: E402
from src.specoracle.verify import sandbox as sandbox_module  # noqa: E402


class FakeProcess:
    """Minimal Popen stand-in for timeout and success paths."""

    def __init__(self, *, times_out: bool, stdout: str = "", stderr: str = "") -> None:
        self.returncode: int | None = None
        self.times_out = times_out
        self.stdout = stdout
        self.stderr = stderr
        self.communicate_calls = 0
        self.killed = False

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        self.communicate_calls += 1
        if self.times_out and self.communicate_calls == 1:
            raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout)
        if self.times_out:
            self.returncode = -9
            return "", ""
        self.returncode = 0
        return self.stdout, self.stderr

    def kill(self) -> None:
        self.killed = True


def test_build_docker_command_uses_only_restricted_options(tmp_path: Path) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    limits = SandboxLimits(
        timeout_seconds=3.0,
        cpus=0.5,
        memory="128m",
        pids=32,
        tmpfs_size="16m",
    )
    argv = build_docker_command(
        image="python:3.12-slim",
        command=("python", "-B", "-c", "print('hi')"),
        stage_dir=stage_dir,
        container_name="specoracle-test",
        limits=limits,
    )

    assert argv == (
        "docker",
        "run",
        "--rm",
        "--name",
        "specoracle-test",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--cpus",
        "0.5",
        "--memory",
        "128m",
        "--memory-swap",
        "128m",
        "--pids-limit",
        "32",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--tmpfs",
        "/var/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--mount",
        f"type=bind,source={stage_dir},target=/work,readonly",
        "--workdir",
        "/work",
        "--env",
        "HOME=/tmp",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "TMPDIR=/tmp",
        "--env",
        "PYTHONUNBUFFERED=1",
        "python:3.12-slim",
        "python",
        "-B",
        "-c",
        "print('hi')",
    )
    joined = " ".join(argv)
    assert "docker.sock" not in joined
    assert "--privileged" not in argv
    assert "--volume" not in argv
    assert argv.count("--mount") == 1
    env_values = [
        argv[index + 1] for index, value in enumerate(argv) if value == "--env"
    ]
    assert set(env_values) == {
        "HOME=/tmp",
        "PYTHONDONTWRITEBYTECODE=1",
        "TMPDIR=/tmp",
        "PYTHONUNBUFFERED=1",
    }


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        ".",
        "..",
        "../escape.py",
        "/absolute.py",
        "C:/drive.py",
        "dir\\file.py",
        "a/../../b.py",
        "a//b.py",
        "a/./b.py",
    ],
)
def test_staged_paths_must_stay_relative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_path: str
) -> None:
    source = tmp_path / "source.py"
    source.write_text("value = 1\n", encoding="utf-8")

    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for invalid staged paths")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="staged path|invalid staged path"):
        run_sandbox(["python", "-V"], files={bad_path: source})


def test_missing_staged_source_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for a missing source")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="not a readable file"):
        run_sandbox(["python", "-V"], files={"impl.py": tmp_path / "missing.py"})


def test_invalid_image_and_empty_command_are_rejected(tmp_path: Path) -> None:
    limits = SandboxLimits()
    with pytest.raises(SandboxError, match="image"):
        build_docker_command(
            image="--privileged",
            command=("python", "-V"),
            stage_dir=tmp_path,
            container_name="specoracle-test",
            limits=limits,
        )
    with pytest.raises(SandboxError, match="command"):
        build_docker_command(
            image="python:3.12-slim",
            command=(),
            stage_dir=tmp_path,
            container_name="specoracle-test",
            limits=limits,
        )


def test_timeout_force_removes_container_and_cleans_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    process = FakeProcess(times_out=True)
    popen_calls: list[tuple[tuple[str, ...], dict[str, object]]] = []
    remove_calls: list[tuple[tuple[str, ...], dict[str, object]]] = []

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> FakeProcess:
        popen_calls.append((tuple(argv), kwargs))
        return process

    def fake_run(
        argv: tuple[str, ...], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        remove_calls.append((tuple(argv), kwargs))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sandbox_module, "_new_container_name", lambda: "specoracle-timeout"
    )
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)

    result = run_sandbox(
        ["python", "-B", "-c", "while True: pass"],
        limits=SandboxLimits(timeout_seconds=0.01),
    )

    assert result.timed_out is True
    assert result.exit_code is None
    assert result.cleanup_error is None
    assert result.container_name == "specoracle-timeout"
    assert process.killed is True
    assert len(remove_calls) == 1
    remove_argv, remove_kwargs = remove_calls[0]
    assert remove_argv == ("docker", "rm", "-f", "specoracle-timeout")
    assert remove_kwargs["timeout"] == 10
    assert popen_calls[0][0][popen_calls[0][0].index("--name") + 1] == (
        "specoracle-timeout"
    )
    assert not stage_dir.exists()


def test_success_stages_files_read_only_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "good_impl.py"
    source.write_text(
        "def is_eligible(age: int) -> bool:\n    return age >= 18\n", encoding="utf-8"
    )
    stage_dir = (tmp_path / "stage").resolve()
    staged_seen: dict[str, str] = {}
    process = FakeProcess(times_out=False, stdout="passed 2 tests\n")

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> FakeProcess:
        mount = argv[argv.index("--mount") + 1]
        staged_seen["source"] = mount.split("source=", 1)[1].split(",", 1)[0]
        staged_file = Path(staged_seen["source"]) / "impl.py"
        staged_seen["content"] = staged_file.read_text(encoding="utf-8")
        return process

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)

    result = run_sandbox(
        ["python", "-B", "-c", "import impl"],
        files={"impl.py": source},
    )

    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.cleanup_error is None
    assert result.stdout == "passed 2 tests\n"
    assert staged_seen["content"] == source.read_text(encoding="utf-8")
    assert Path(staged_seen["source"]).name == "stage"
    assert not stage_dir.exists()


def test_missing_docker_executable_is_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage_dir = (tmp_path / "stage").resolve()

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def missing_popen(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("docker")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", missing_popen)

    with pytest.raises(SandboxError, match="docker executable"):
        run_sandbox(["python", "-V"])
    assert not stage_dir.exists()


@pytest.mark.parametrize(
    ("impl", "expected_file"),
    [("good", "good_impl.py"), ("buggy", "buggy_impl_off_by_one.py")],
)
def test_boundary_fixture_stages_impl_and_pr_tests(
    impl: str,
    expected_file: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run_sandbox(
        command: object,
        *,
        files: object,
        image: object,
        limits: object,
        docker_executable: object,
    ) -> SandboxResult:
        captured.update(
            command=command,
            files=files,
            image=image,
            limits=limits,
            docker_executable=docker_executable,
        )
        return SandboxResult(
            exit_code=0,
            timed_out=False,
            stdout="passed 2 tests\n",
            stderr="",
            duration_seconds=0.1,
            container_name="fixture",
        )

    monkeypatch.setattr(fixture_module, "run_sandbox", fake_run_sandbox)
    result = run_boundary_fixture(impl)

    assert result.stdout == "passed 2 tests\n"
    files = captured["files"]
    assert isinstance(files, dict)
    assert set(files) == {"impl.py", "pr_tests.py"}
    assert files["impl.py"].name == expected_file
    assert files["pr_tests.py"].name == "pr_tests.py"
    command = captured["command"]
    assert isinstance(command, list)
    assert command[:2] == ["python", "-B"]


def test_unknown_boundary_fixture_is_rejected() -> None:
    with pytest.raises(SandboxError, match="unknown boundary fixture"):
        run_boundary_fixture("missing")


def docker_available() -> bool:
    try:
        completed = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def require_docker(image: str = DEFAULT_IMAGE) -> None:
    if not docker_available():
        pytest.skip("Docker engine is unavailable")
    inspected = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        timeout=15,
        check=False,
    )
    if inspected.returncode != 0:
        pytest.skip(f"Docker image {image!r} is not available locally")


def test_integration_infinite_loop_is_killed_and_removed() -> None:
    require_docker()
    result = run_sandbox(
        ["python", "-B", "-c", "while True: pass"],
        limits=SandboxLimits(timeout_seconds=2.0),
    )

    assert result.timed_out is True
    assert result.exit_code is None
    assert result.cleanup_error is None
    assert result.duration_seconds < 20.0
    inspected = subprocess.run(
        ["docker", "container", "inspect", result.container_name],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert inspected.returncode != 0


def test_integration_network_is_disabled() -> None:
    require_docker()
    code = "import socket; socket.create_connection(('1.1.1.1', 80), timeout=1)"
    result = run_sandbox(
        ["python", "-B", "-c", code],
        limits=SandboxLimits(timeout_seconds=10.0),
    )

    assert result.timed_out is False
    assert result.exit_code != 0


def test_integration_boundary_fixture_runs_in_sandbox() -> None:
    require_docker()
    for impl in ("good", "buggy"):
        result = run_boundary_fixture(impl)
        assert result.timed_out is False
        assert result.exit_code == 0, result.stderr
        assert "passed 2 tests" in result.stdout
