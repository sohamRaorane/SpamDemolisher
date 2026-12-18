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


class FakeStream:
    """Minimal binary pipe stand-in with bounded reads."""

    def __init__(self, data: bytes = b"") -> None:
        self._data = data
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        if self.closed or not self._data:
            return b""
        if size < 0:
            chunk, self._data = self._data, b""
            return chunk
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk

    def close(self) -> None:
        self.closed = True


class FakeProcess:
    """Minimal Popen stand-in for timeout and success paths."""

    def __init__(
        self,
        *,
        times_out: bool,
        stdout: str | bytes = b"",
        stderr: str | bytes = b"",
        events: list[str] | None = None,
    ) -> None:
        self.returncode: int | None = None
        self.times_out = times_out
        self.stdout = FakeStream(stdout.encode() if isinstance(stdout, str) else stdout)
        self.stderr = FakeStream(stderr.encode() if isinstance(stderr, str) else stderr)
        self.events = events if events is not None else []
        self.wait_calls = 0
        self.killed = False

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if self.times_out and not self.killed:
            raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout)
        self.events.append("wait")
        self.returncode = -9 if self.killed else 0
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.events.append("kill")

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        raise AssertionError("communicate must not buffer unbounded output")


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
        run_sandbox(
            ["python", "-V"],
            files={bad_path: source},
            source_root=tmp_path,
        )


def test_missing_staged_source_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for a missing source")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="not a readable file"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": tmp_path / "missing.py"},
            source_root=tmp_path,
        )


def test_trusted_source_root_is_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.py"
    source.write_text("value = 1\n", encoding="utf-8")

    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called without a source root")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="source_root"):
        run_sandbox(["python", "-V"], files={"impl.py": source})


def test_staged_source_outside_trusted_root_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("value = 1\n", encoding="utf-8")

    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for an outside source")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="outside the trusted source root"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": outside},
            source_root=root,
        )
    with pytest.raises(SandboxError, match="outside the trusted source root"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": root / ".." / "outside.py"},
            source_root=root,
        )


def test_staged_symlink_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    real = root / "real.py"
    real.write_text("value = 1\n", encoding="utf-8")
    link = root / "link.py"
    try:
        link.symlink_to(real)
    except OSError as exc:
        pytest.skip(f"cannot create symlinks on this platform: {exc}")
    outside = tmp_path / "outside.py"
    outside.write_text("secret = 1\n", encoding="utf-8")
    escape_link = root / "escape.py"
    try:
        escape_link.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"cannot create symlinks on this platform: {exc}")

    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for symlinked sources")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="symlink"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": link},
            source_root=root,
        )
    with pytest.raises(SandboxError, match="symlink|escapes"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": escape_link},
            source_root=root,
        )


def test_staged_symlinked_directory_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (outside_dir / "impl.py").write_text("value = 1\n", encoding="utf-8")
    link_dir = root / "linked"
    try:
        link_dir.symlink_to(outside_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"cannot create symlinks on this platform: {exc}")

    def fail_popen(*args: object, **kwargs: object) -> None:
        raise AssertionError("Popen must not be called for symlinked directories")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    with pytest.raises(SandboxError, match="symlink|escapes|outside"):
        run_sandbox(
            ["python", "-V"],
            files={"impl.py": link_dir / "impl.py"},
            source_root=root,
        )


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


@pytest.mark.parametrize(
    "bad_size",
    ["64m,exec", "64m\n", "\n64m", "64m,ro", "16m,suid", "bad size", "64m;exec"],
)
def test_invalid_tmpfs_size_is_rejected(bad_size: str) -> None:
    with pytest.raises(SandboxError, match="tmpfs_size"):
        SandboxLimits(tmpfs_size=bad_size)


def test_normal_tmpfs_size_has_no_extra_mount_options(tmp_path: Path) -> None:
    argv = build_docker_command(
        image="python:3.12-slim",
        command=("python", "-V"),
        stage_dir=tmp_path.resolve(),
        container_name="specoracle-test",
        limits=SandboxLimits(tmpfs_size="64m"),
    )
    tmpfs_args = [
        argv[index + 1] for index, value in enumerate(argv) if value == "--tmpfs"
    ]
    assert tmpfs_args == [
        "/tmp:rw,noexec,nosuid,nodev,size=64m",
        "/var/tmp:rw,noexec,nosuid,nodev,size=64m",
    ]


def test_timeout_force_removes_container_and_cleans_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    events: list[str] = []
    process = FakeProcess(times_out=True, events=events)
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
        events.append("rm")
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
    assert events == ["kill", "wait", "rm"]
    assert len(remove_calls) == 1
    remove_argv, remove_kwargs = remove_calls[0]
    assert remove_argv == ("docker", "rm", "-f", "specoracle-timeout")
    assert remove_kwargs["timeout"] == 10
    assert popen_calls[0][0][popen_calls[0][0].index("--name") + 1] == (
        "specoracle-timeout"
    )
    assert not stage_dir.exists()


@pytest.mark.parametrize("absent_exit_code", [0, 1])
def test_timeout_retries_removal_for_delayed_container_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, absent_exit_code: int
) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    events: list[str] = []
    process = FakeProcess(times_out=True, events=events)
    remove_calls: list[tuple[str, ...]] = []
    responses = iter(
        [
            subprocess.CompletedProcess(
                ["docker", "rm", "-f", "specoracle-race"],
                absent_exit_code,
                "",
                "Error response from daemon: No such container: specoracle-race",
            ),
            subprocess.CompletedProcess(
                ["docker", "rm", "-f", "specoracle-race"], 0, "", ""
            ),
        ]
    )

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> FakeProcess:
        return process

    def fake_run(
        argv: tuple[str, ...], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        events.append("rm")
        remove_calls.append(tuple(argv))
        return next(responses)

    def fake_sleep(seconds: float) -> None:
        events.append("sleep")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sandbox_module, "_new_container_name", lambda: "specoracle-race"
    )
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module.subprocess, "run", fake_run)
    monkeypatch.setattr(sandbox_module.time, "sleep", fake_sleep)

    result = run_sandbox(
        ["python", "-B", "-c", "while True: pass"],
        limits=SandboxLimits(timeout_seconds=0.01),
    )

    assert result.timed_out is True
    assert result.cleanup_error is None
    expected_remove = [("docker", "rm", "-f", "specoracle-race")]
    expected_events = ["kill", "wait", "rm"]
    if absent_exit_code != 0:
        expected_remove.append(("docker", "rm", "-f", "specoracle-race"))
        expected_events.extend(["sleep", "rm"])
    assert remove_calls == expected_remove
    assert events == expected_events
    assert not stage_dir.exists()


def test_large_output_is_bounded_to_head_and_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "impl.py"
    source.write_text("value = 1\n", encoding="utf-8")
    stage_dir = (tmp_path / "stage").resolve()
    head = b"HEAD-MARKER\n"
    tail = b"\nTAIL-MARKER"
    middle = b"x" * (2 * 1024 * 1024)
    process = FakeProcess(
        times_out=False,
        stdout=head + middle + tail,
        stderr=b"ERR-HEAD\n" + middle + b"\nERR-TAIL",
    )

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> FakeProcess:
        return process

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)

    result = run_sandbox(
        ["python", "-B", "-c", "print('noisy')"],
        files={"impl.py": source},
        source_root=tmp_path,
    )

    assert result.exit_code == 0
    assert result.timed_out is False
    assert len(result.stdout) < sandbox_module.MAX_OUTPUT_BYTES + 200
    assert len(result.stderr) < sandbox_module.MAX_OUTPUT_BYTES + 200
    assert result.stdout.startswith("HEAD-MARKER\n")
    assert result.stdout.endswith("\nTAIL-MARKER")
    assert "bytes omitted" in result.stdout
    assert len(result.stdout) < len(middle)
    assert result.stderr.startswith("ERR-HEAD\n")
    assert result.stderr.endswith("\nERR-TAIL")
    assert "bytes omitted" in result.stderr
    assert "x" * 100000 not in result.stdout
    assert "x" * 100000 not in result.stderr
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
        source_root=tmp_path,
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
        source_root: object,
        image: object,
        limits: object,
        docker_executable: object,
    ) -> SandboxResult:
        captured.update(
            command=command,
            files=files,
            source_root=source_root,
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
    assert captured["source_root"] == fixture_module.BOUNDARY_CASE_DIR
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
