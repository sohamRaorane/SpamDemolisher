"""Tests for the Docker sandbox: exact isolation flags and timeout cleanup."""

from __future__ import annotations

import os
import json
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
        never_exits: bool = False,
    ) -> None:
        self.returncode: int | None = None
        self.times_out = times_out
        self.stdout = FakeStream(stdout.encode() if isinstance(stdout, str) else stdout)
        self.stderr = FakeStream(stderr.encode() if isinstance(stderr, str) else stderr)
        self.events = events if events is not None else []
        self.never_exits = never_exits
        self.wait_calls = 0
        self.killed = False

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if (self.times_out and not self.killed) or self.never_exits:
            raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout)
        self.events.append("wait")
        self.returncode = -9 if self.killed else 0
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.events.append("kill")

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        raise AssertionError("communicate must not buffer unbounded output")


def test_build_docker_command_uses_only_restricted_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://synthetic-user:secret@proxy.invalid")
    monkeypatch.setenv("https_proxy", "http://synthetic-user:secret@proxy.invalid")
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
        "--log-driver",
        "none",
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
        "--tmpfs",
        "/snapshot:rw,exec,nosuid,nodev,size=16m",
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
        "--env",
        "HTTP_PROXY=",
        "--env",
        "HTTPS_PROXY=",
        "--env",
        "FTP_PROXY=",
        "--env",
        "NO_PROXY=",
        "--env",
        "ALL_PROXY=",
        "--env",
        "http_proxy=",
        "--env",
        "https_proxy=",
        "--env",
        "ftp_proxy=",
        "--env",
        "no_proxy=",
        "--env",
        "all_proxy=",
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
        "HTTP_PROXY=",
        "HTTPS_PROXY=",
        "FTP_PROXY=",
        "NO_PROXY=",
        "ALL_PROXY=",
        "http_proxy=",
        "https_proxy=",
        "ftp_proxy=",
        "no_proxy=",
        "all_proxy=",
    }
    assert "synthetic-user" not in joined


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

    def fail_mkdtemp(*args: object, **kwargs: object) -> str:
        raise AssertionError("invalid paths must be rejected before host writes")

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fail_popen)
    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fail_mkdtemp)
    with pytest.raises(SandboxError, match="staged path|invalid staged path"):
        run_sandbox(
            ["python", "-V"],
            files={bad_path: source},
            source_root=tmp_path,
        )


@pytest.mark.parametrize("timeout", [float("nan"), float("inf"), -float("inf")])
def test_timeout_must_be_finite(timeout: float) -> None:
    with pytest.raises(SandboxError, match="finite and positive"):
        SandboxLimits(timeout_seconds=timeout)


@pytest.mark.parametrize("timeout", ["nan", "inf", "-inf"])
def test_fixture_cli_rejects_non_finite_timeout(
    timeout: str, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--impl", "good", f"--timeout={timeout}"]
    assert fixture_module.main(args) == 1
    assert "finite and positive" in capsys.readouterr().err


@pytest.mark.parametrize("bad_path", ["impl.py\n", "impl.py\x00", "impl.py\x7f"])
def test_staged_path_rejects_control_characters(bad_path: str) -> None:
    with pytest.raises(SandboxError, match="control characters"):
        sandbox_module._validate_staged_path(bad_path)


@pytest.mark.parametrize(
    "bad_path",
    [
        "impl.py.",
        "impl.py ",
        "CON",
        "nul.txt",
        "COM1.py",
        "LPT²",
        "CONIN$",
        "dir/aux.txt",
        "bad?.py",
    ],
)
def test_staged_path_rejects_windows_aliases_and_device_names(
    bad_path: str,
) -> None:
    with pytest.raises(SandboxError, match="invalid staged path|reserved Windows"):
        sandbox_module._validate_staged_path(bad_path)


@pytest.mark.parametrize(
    "files",
    [
        {"impl.py": Path("impl.py"), "impl.py/test.py": Path("test.py")},
        {"dir/test.py": Path("test.py"), "dir": Path("dir")},
        {"Impl.py": Path("upper.py"), "impl.py": Path("lower.py")},
        {"Pkg/a.py": Path("first.py"), "pkg/b.py": Path("second.py")},
    ],
)
def test_staged_path_prefix_conflicts_are_rejected_before_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, Path]
) -> None:
    source = tmp_path / "impl.py"
    source.write_text("value = 1\n", encoding="utf-8")
    files = {name: source for name in files}

    def fail_copy(*args: object, **kwargs: object) -> None:
        raise AssertionError("invalid targets must be rejected before copying")

    monkeypatch.setattr(sandbox_module.shutil, "copyfile", fail_copy)
    with pytest.raises(
        SandboxError,
        match="duplicate staged path|file/directory conflict|inconsistent directory spelling",
    ):
        run_sandbox(["python", "-V"], files=files, source_root=tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX execute bits are unavailable")
def test_executable_files_keep_their_mode_in_staging(tmp_path: Path) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "tool.py"
    source.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    stage_root = tmp_path / "stage"
    stage_root.mkdir()

    sandbox_module._stage_files(
        stage_root,
        {"bin/tool.py": source},
        source_root,
        executable_files=("bin/tool.py",),
    )

    assert (stage_root / "bin/tool.py").stat().st_mode & 0o111 == 0o111


@pytest.mark.skipif(os.name != "nt", reason="NTFS short-name aliases are Windows-only")
def test_staged_path_rejects_ntfs_short_name_aliases_before_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source_one = source_root / "one.py"
    source_two = source_root / "two.py"
    source_one.write_text("one = 1\n", encoding="utf-8")
    source_two.write_text("two = 2\n", encoding="utf-8")
    alias_probe = tmp_path / "alias-probe"
    alias_probe.mkdir()
    long_name = alias_probe / "test_sandbox.py"
    short_name = alias_probe / "TEST_S~1.PY"
    long_name.touch()
    if not short_name.exists() or not os.path.samefile(long_name, short_name):
        pytest.skip("NTFS 8.3 short names are disabled for this volume")

    stage_root = tmp_path / "stage"
    stage_root.mkdir()

    def fail_copy(*args: object, **kwargs: object) -> None:
        raise AssertionError("short-name aliases must be rejected before copying")

    monkeypatch.setattr(sandbox_module.shutil, "copyfile", fail_copy)
    with pytest.raises(SandboxError, match="aliases an existing destination"):
        sandbox_module._stage_files(
            stage_root,
            {
                "test_sandbox.py": source_one,
                "TEST_S~1.PY": source_two,
            },
            source_root,
        )


def test_symlinked_trusted_root_is_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_root = tmp_path / "real"
    real_root.mkdir()
    source = real_root / "impl.py"
    source.write_text("value = 1\n", encoding="utf-8")
    linked_root = tmp_path / "linked"
    try:
        linked_root.symlink_to(real_root, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"cannot create symlinks on this platform: {exc}")
    stage_dir = (tmp_path / "stage").resolve()
    seen: dict[str, str] = {}

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> FakeProcess:
        mount = argv[argv.index("--mount") + 1]
        staged_source = Path(mount.split("source=", 1)[1].split(",", 1)[0])
        seen["value"] = (staged_source / "impl.py").read_text(encoding="utf-8")
        return FakeProcess(times_out=False)

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    result = run_sandbox(
        ["python", "-V"],
        files={"impl.py": linked_root / "impl.py"},
        source_root=linked_root,
    )
    assert result.exit_code == 0
    assert seen["value"] == "value = 1\n"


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


@pytest.mark.parametrize(
    ("sizes", "expected"),
    [
        ([], (0, 64 * 1024 * 1024)),
        ([1], (4096, 64 * 1024 * 1024)),
        ([4096, 4097], (12288, 64 * 1024 * 1024)),
    ],
)
def test_snapshot_resource_rounding(
    sizes: list[int], expected: tuple[int, int]
) -> None:
    assert sandbox_module._snapshot_resource_sizes(sizes) == expected


def test_snapshot_resource_cap_is_one_gib() -> None:
    rounded, tmpfs = sandbox_module._snapshot_resource_sizes([820 * 1024 * 1024])
    assert rounded == 820 * 1024 * 1024
    assert tmpfs > 1024 * 1024 * 1024


def test_project_memory_rejects_insufficient_memory_before_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "input.py"
    source.write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        sandbox_module, "_resolve_docker_executable", lambda value: value
    )
    with pytest.raises(SandboxError, match="256 MiB runtime allowance"):
        sandbox_module.project_limits(
            SandboxLimits(memory="256m"), [source.stat().st_size]
        )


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
        "/snapshot:rw,exec,nosuid,nodev,size=64m",
    ]


def test_snapshot_execution_mount_is_separate_from_noexec_scratch(
    tmp_path: Path,
) -> None:
    argv = sandbox_module.build_docker_command(
        image=DEFAULT_IMAGE,
        command=("python", "-m", "pytest"),
        stage_dir=tmp_path,
        container_name="specoracle-test",
        limits=SandboxLimits(timeout_seconds=5),
        allow_executable_tmpfs=True,
    )

    tmpfs_args = [
        argv[index + 1] for index, value in enumerate(argv) if value == "--tmpfs"
    ]
    assert tmpfs_args == [
        "/tmp:rw,noexec,nosuid,nodev,size=64m",
        "/var/tmp:rw,noexec,nosuid,nodev,size=64m",
        "/snapshot:rw,exec,nosuid,nodev,size=64m",
    ]


def test_staged_executable_file_keeps_executable_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "test-script"
    source.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stage_root = tmp_path / "stage"
    stage_root.mkdir()
    modes: list[int] = []
    monkeypatch.setattr(
        sandbox_module.os, "chmod", lambda _path, mode: modes.append(mode)
    )

    sandbox_module._stage_files(
        stage_root,
        {"scripts/test": source},
        source_root,
        {"scripts/test"},
    )

    assert modes[-1] == 0o755


def test_staged_modes_are_restored_inside_the_execution_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    regular = source_root / "regular.py"
    executable = source_root / "run"
    regular.write_text("value = 1\n", encoding="utf-8")
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    captured: dict[str, object] = {}
    original_builder = sandbox_module.build_docker_command

    def build(**kwargs):
        captured["command"] = kwargs["command"]
        captured["stage_root"] = kwargs["stage_dir"]
        captured["allow_executable_tmpfs"] = kwargs["allow_executable_tmpfs"]
        return original_builder(**kwargs)

    def execute(argv, *_args):
        captured["argv"] = argv
        stage_root = captured["stage_root"]
        captured["manifest"] = (
            stage_root / "__specoracle__" / "mode-manifest.json"
        ).read_text()
        captured["launcher"] = captured["command"][4]
        return SandboxResult(
            exit_code=0,
            timed_out=False,
            stdout="ok",
            stderr="",
            duration_seconds=0.1,
            container_name="test",
        )

    monkeypatch.setattr(
        sandbox_module,
        "build_docker_command",
        build,
    )
    monkeypatch.setattr(
        sandbox_module,
        "_resolve_docker_executable",
        lambda _value: "docker",
    )
    monkeypatch.setattr(sandbox_module, "_execute", execute)

    result = sandbox_module._run_sandbox_with_readonly_snapshot(
        ("python", "-m", "pytest", "-q"),
        files={"regular.py": regular, "run": executable},
        executable_files={"run"},
        source_root=source_root,
        image=DEFAULT_IMAGE,
        limits=SandboxLimits(timeout_seconds=5),
        docker_executable="docker",
    )

    assert result.exit_code == 0
    assert json.loads(captured["manifest"]) == {
        "regular.py": False,
        "run": True,
    }
    assert "os.chmod" in captured["launcher"]
    assert "os.execvpe" in captured["launcher"]
    assert captured["allow_executable_tmpfs"] is True
    assert captured["argv"][captured["argv"].index("--user") + 1] == "0"
    assert "SETUID" in captured["argv"]
    assert "SETGID" in captured["argv"]
    assert "os.setuid(65534)" in captured["launcher"]
    assert "os.chown(path, 0, 0)" in captured["launcher"]


def test_readonly_project_launcher_receives_source_roots_as_manifest_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    package = source_root / "src" / "pkg"
    package.mkdir(parents=True)
    module = package / "__init__.py"
    module.write_text("value = 1\n", encoding="utf-8")
    captured: dict[str, object] = {}
    original_builder = sandbox_module.build_docker_command

    def build(**kwargs):
        captured["command"] = kwargs["command"]
        captured["stage_root"] = kwargs["stage_dir"]
        return original_builder(**kwargs)

    def execute(_argv, *_args):
        stage_root = captured["stage_root"]
        captured["manifest"] = json.loads(
            (stage_root / "__specoracle__" / "mode-manifest.json").read_text()
        )
        captured["launcher"] = captured["command"][4]
        return SandboxResult(0, False, "", "", 0.1, "test")

    monkeypatch.setattr(sandbox_module, "build_docker_command", build)
    monkeypatch.setattr(
        sandbox_module, "_resolve_docker_executable", lambda _: "docker"
    )
    monkeypatch.setattr(sandbox_module, "_execute", execute)

    result = sandbox_module._run_sandbox_with_readonly_snapshot(
        ("python", "-m", "pytest", "-q"),
        files={"src/pkg/__init__.py": module, "extra/lib/mod.py": module},
        executable_files=set(),
        source_root=source_root,
        image=DEFAULT_IMAGE,
        limits=SandboxLimits(timeout_seconds=5, memory="512m"),
        docker_executable="docker",
        source_roots=("src", "extra/lib"),
    )

    assert result.exit_code == 0
    assert captured["manifest"] == {
        "files": {"src/pkg/__init__.py": False, "extra/lib/mod.py": False},
        "source_roots": ["src", "extra/lib"],
    }
    launcher = captured["launcher"]
    assert "extra/lib" not in launcher
    assert "src" not in launcher
    assert "import_paths = [str(target / root) for root in source_roots]" in launcher
    assert "os.pathsep.join(import_paths + [str(target)])" in launcher


def test_docker_mode_probe_preserves_or_fails_closed(
    tmp_path: Path,
) -> None:
    try:
        image = subprocess.run(
            ["docker", "image", "inspect", DEFAULT_IMAGE],
            capture_output=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker or the local test image is unavailable")
    if image.returncode:
        pytest.skip("the local default Docker image is unavailable")

    source_root = tmp_path / "sources"
    source_root.mkdir()
    regular = source_root / "regular.py"
    executable = source_root / "run"
    regular.write_text("value = 1\n", encoding="utf-8")
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    result = run_sandbox(
        (
            "python",
            "-c",
            "import os,pathlib; root=pathlib.Path.cwd(); "
            "assert os.stat(root/'regular.py').st_mode & 0o111 == 0; "
            "assert os.stat(root/'run').st_mode & 0o111 != 0; "
            "assert not any(name in os.environ for name in "
            "('HTTP_PROXY','HTTPS_PROXY','FTP_PROXY','NO_PROXY','ALL_PROXY',"
            "'http_proxy','https_proxy','ftp_proxy','no_proxy','all_proxy'))",
        ),
        files={"regular.py": regular, "run": executable},
        executable_files={"run"},
        source_root=source_root,
        image=DEFAULT_IMAGE,
        limits=SandboxLimits(timeout_seconds=20),
    )
    assert result.exit_code == 0, result.stderr

    for roots in ((), ("z", "a/lib")):
        result = sandbox_module._run_sandbox_with_readonly_snapshot(
            (
                "python",
                "-c",
                "import os, pathlib, sys; root = pathlib.Path.cwd(); "
                "paths = os.environ['PYTHONPATH'].split(os.pathsep); "
                "assert paths == [str(root / p) for p in sys.argv[1:]] + [str(root)], paths",
                *roots,
            ),
            files={
                "files": regular,
                "source_roots": executable,
                "z/mod.py": regular,
                "a/lib/mod.py": regular,
            }
            if roots
            else {"files": regular, "source_roots": executable},
            executable_files={"source_roots"},
            source_root=source_root,
            image=DEFAULT_IMAGE,
            limits=SandboxLimits(timeout_seconds=20),
            docker_executable="docker",
            source_roots=roots,
        )
        assert result.exit_code == 0, result.stderr


def test_shared_sandbox_rejects_root_mode_before_starting_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "input.py"
    source.write_text("value = 1\n", encoding="utf-8")
    started: list[bool] = []
    monkeypatch.setattr(sandbox_module, "_execute", lambda *_args: started.append(True))

    with pytest.raises(TypeError, match="readonly_snapshot"):
        run_sandbox(
            ("python", "-c", "pass"),
            files={"input.py": source},
            source_root=source_root,
            readonly_snapshot=True,
        )

    with pytest.raises(TypeError, match="readonly_snapshot"):
        sandbox_module.build_docker_command(
            image=DEFAULT_IMAGE,
            command=("python", "-c", "pass"),
            stage_dir=source_root,
            container_name="direct-root-request",
            limits=SandboxLimits(timeout_seconds=5),
            readonly_snapshot=True,
        )

    assert started == []


def test_validate_staging_request_rejects_file_count_limit(tmp_path: Path) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    a = source_root / "a.py"
    b = source_root / "b.py"
    a.write_text("a = 1\n", encoding="utf-8")
    b.write_text("b = 2\n", encoding="utf-8")

    with pytest.raises(SandboxError, match="file count"):
        sandbox_module._validate_staging_request(
            {"a.py": a, "b.py": b},
            source_root,
            max_files=1,
        )


def test_validate_staging_request_rejects_aggregate_byte_limit(tmp_path: Path) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    a = source_root / "a.py"
    b = source_root / "b.py"
    a.write_bytes(b"123456")
    b.write_bytes(b"123456")

    with pytest.raises(SandboxError, match="aggregate size"):
        sandbox_module._validate_staging_request(
            {"a.py": a, "b.py": b},
            source_root,
            max_total_bytes=10,
        )


def test_run_sandbox_rejects_oversized_mode_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    regular = source_root / "regular.py"
    regular.write_text("value = 1\n", encoding="utf-8")
    monkeypatch.setattr(sandbox_module, "MAX_MANIFEST_BYTES", 8)

    with pytest.raises(SandboxError, match="mode manifest"):
        run_sandbox(
            ("python", "-m", "pytest", "-q"),
            files={"regular.py": regular},
            executable_files=frozenset(),
            source_root=source_root,
            image=DEFAULT_IMAGE,
            limits=SandboxLimits(timeout_seconds=5),
        )


def test_interrupt_removes_container_and_surfaces_cleanup_failure(
    tmp_path, monkeypatch
):
    class Interrupted(FakeProcess):
        def wait(self, timeout=None):
            if not self.killed:
                raise KeyboardInterrupt
            return super().wait(timeout)

    process = Interrupted(times_out=False)
    removed = []
    stage = tmp_path / "stage"
    stage.mkdir()
    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", lambda **kwargs: str(stage))
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", lambda *a, **kw: process)

    def remove(executable, name, *args):
        removed.append(name)
        return "removal denied"

    monkeypatch.setattr(sandbox_module, "_force_remove", remove)
    with pytest.raises(KeyboardInterrupt) as caught:
        run_sandbox(["python", "-V"])
    assert process.killed and len(removed) == 1 and not stage.exists()
    assert "removal denied" in " ".join(caught.value.__notes__)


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

    def fake_force_remove(executable: str, name: str, *_args: object) -> None:
        events.append("rm")
        remove_calls.append(((executable, "rm", "-f", name), {"timeout": 10}))

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sandbox_module, "_new_container_name", lambda: "specoracle-timeout"
    )
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module, "_force_remove", fake_force_remove)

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


def test_timeout_reports_docker_process_reap_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    events: list[str] = []
    process = FakeProcess(times_out=True, never_exits=True, events=events)

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_force_remove(executable: str, name: str, *_args: object) -> None:
        events.append("rm")
        assert (executable, name) == ("docker", "specoracle-sandbox")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sandbox_module, "_new_container_name", lambda: "specoracle-sandbox"
    )
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", lambda *a, **k: process)
    monkeypatch.setattr(sandbox_module, "_force_remove", fake_force_remove)

    result = run_sandbox(["python", "-V"], limits=SandboxLimits(timeout_seconds=0.01))

    assert result.timed_out
    assert result.cleanup_error == "docker process did not exit after kill"
    assert process.wait_calls == 2
    assert events == ["kill", "rm"]
    assert not stage_dir.exists()


def test_output_reader_can_be_cancelled_when_writer_is_inherited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RetainedPipe:
        closed = False

        def fileno(self) -> int:
            return 123

        def close(self) -> None:
            self.closed = True

    stream = RetainedPipe()
    cancel = sandbox_module.threading.Event()
    thread = sandbox_module.threading.Thread(
        target=sandbox_module._drain_stream,
        args=(stream, sandbox_module._BoundedCapture(), cancel),
        daemon=True,
    )
    monkeypatch.setattr(sandbox_module, "_stream_readable", lambda _stream: False)
    monkeypatch.setattr(sandbox_module, "_STREAM_JOIN_SECONDS", 0.01)
    thread.start()
    assert sandbox_module._finish_streams([thread], cancel) is False
    assert not thread.is_alive()
    assert stream.closed


def test_output_reader_surfaces_unexpected_descriptor_errors() -> None:
    class BrokenPipe:
        closed = False

        def fileno(self) -> int:
            raise OSError("bad pipe handle")

        def close(self) -> None:
            self.closed = True

    stream = BrokenPipe()
    capture = sandbox_module._BoundedCapture()
    sandbox_module._drain_stream(stream, capture, sandbox_module.threading.Event())
    assert capture.error == "bad pipe handle"
    assert stream.closed


def test_bounded_capture_can_require_strict_utf8() -> None:
    capture = sandbox_module._BoundedCapture()
    capture.feed(b"valid" + bytes([0xFF]))
    with pytest.raises(UnicodeDecodeError):
        capture.text(errors="strict")


@pytest.mark.parametrize("stream_name", ["stdout", "stderr"])
@pytest.mark.parametrize("extra", [0, 1])
def test_execute_output_exact_cap_and_plus_one(
    monkeypatch: pytest.MonkeyPatch, stream_name: str, extra: int
) -> None:
    payload = b"z" * (64 + extra)
    process = FakeProcess(times_out=False, **{stream_name: payload})
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", lambda *a, **k: process)
    result = sandbox_module._execute(
        ("docker", "run"), 2, "test", "docker", output_bytes=64
    )
    assert getattr(result, f"{stream_name}_truncated") is (extra == 1)
    assert len(getattr(result, stream_name).encode()) <= 64 + 80


def test_strict_utf8_is_checked_after_truncation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = FakeProcess(times_out=False, stdout=b"a" * 32 + b"b" * 32 + b"\xff")
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", lambda *a, **k: process)
    with pytest.raises(UnicodeDecodeError):
        sandbox_module._execute(("docker", "run"), 2, "test", "docker", True, 64)


@pytest.mark.parametrize("limit", [0, -1, sandbox_module.MAX_OUTPUT_LIMIT_BYTES + 1])
def test_output_limit_rejects_nonpositive_and_over_8_mib(limit: int) -> None:
    with pytest.raises(SandboxError, match="output_bytes"):
        SandboxLimits(output_bytes=limit)


@pytest.mark.skipif(os.name == "nt", reason="high descriptor polling is POSIX-only")
def test_pipe_polling_supports_descriptors_above_fd_setsize() -> None:
    read_fd, write_fd = os.pipe()
    high_fd = 2048
    try:
        os.dup2(read_fd, high_fd)
        os.close(read_fd)
        read_fd = high_fd
        os.write(write_fd, b"ready")
        with os.fdopen(read_fd, "rb") as stream:
            assert sandbox_module._stream_readable(stream)
    finally:
        os.close(write_fd)
        try:
            os.close(read_fd)
        except OSError:
            pass


def test_reader_start_failure_cleans_process_container_and_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stage_dir = (tmp_path / "stage").resolve()
    events: list[str] = []
    process = FakeProcess(times_out=False, events=events)

    class FailingThread:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("thread resources exhausted")

    def fake_mkdtemp(prefix: str) -> str:
        stage_dir.mkdir()
        return str(stage_dir)

    def fake_force_remove(executable: str, name: str, *_args: object) -> None:
        events.append("rm")
        assert (executable, name) == ("docker", "specoracle-sandbox")

    monkeypatch.setattr(sandbox_module.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(
        sandbox_module, "_new_container_name", lambda: "specoracle-sandbox"
    )
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", lambda *a, **k: process)
    monkeypatch.setattr(sandbox_module, "_force_remove", fake_force_remove)
    monkeypatch.setattr(sandbox_module.threading, "Thread", FailingThread)

    with pytest.raises(SandboxError, match="output reader") as exc_info:
        run_sandbox(["python", "-V"])

    assert isinstance(exc_info.value.__cause__, RuntimeError)
    assert process.killed
    assert events == ["kill", "wait", "rm"]
    assert process.stdout.closed
    assert process.stderr.closed
    assert not stage_dir.exists()


def test_force_remove_retries_until_delayed_container_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[tuple[str, ...], dict[str, object]]] = []
    responses = iter([(0, "No such container: specoracle-race"), (0, "removed")])
    remove_calls: list[tuple[str, ...]] = []

    class CleanupProcess:
        def __init__(self, return_code: int) -> None:
            self.return_code = return_code

        def wait(self, timeout: float) -> int:
            assert timeout == 10
            return self.return_code

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> CleanupProcess:
        calls.append((tuple(argv), kwargs))
        remove_calls.append(tuple(argv))
        return_code, output = next(responses)
        stdout_file = kwargs["stdout"]
        assert hasattr(stdout_file, "write")
        stdout_file.write(output.encode())
        return CleanupProcess(return_code)

    def fake_sleep(seconds: float) -> None:
        pass

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module.time, "sleep", fake_sleep)

    assert sandbox_module._force_remove("docker", "specoracle-race", 128) is None
    assert remove_calls == [
        ("docker", "rm", "-f", "specoracle-race"),
        ("docker", "rm", "-f", "specoracle-race"),
    ]
    assert len(calls) == 2
    assert all(kwargs["stdout"] != subprocess.DEVNULL for _, kwargs in calls)


def test_force_remove_retries_truncated_output_before_accepting_absence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = iter(
        [
            (0, b"x" * (sandbox_module.MAX_OUTPUT_BYTES + 1) + b"No such container"),
            (0, b"No such container: specoracle-race"),
            (0, b"removed"),
        ]
    )
    attempts: list[tuple[str, ...]] = []

    class CleanupProcess:
        def __init__(self, return_code: int) -> None:
            self.return_code = return_code

        def wait(self, timeout: float) -> int:
            assert timeout == 10
            return self.return_code

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> CleanupProcess:
        attempts.append(tuple(argv))
        return_code, output = next(responses)
        stdout_file = kwargs["stdout"]
        assert hasattr(stdout_file, "write")
        stdout_file.write(output)
        return CleanupProcess(return_code)

    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module.time, "sleep", lambda _seconds: None)
    assert sandbox_module._force_remove("docker", "specoracle-race") is None
    assert len(attempts) == 3


def test_force_remove_falls_back_to_bounded_devnull_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts: list[dict[str, object]] = []

    class CleanupProcess:
        def wait(self, timeout: float) -> int:
            assert timeout == 10
            return 0

    def fail_temporary_file() -> None:
        raise OSError("simulated temp storage failure")

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> CleanupProcess:
        attempts.append(kwargs)
        return CleanupProcess()

    monkeypatch.setattr(sandbox_module.tempfile, "TemporaryFile", fail_temporary_file)
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(sandbox_module.time, "sleep", lambda _seconds: None)
    assert sandbox_module._force_remove("docker", "specoracle-race") is None
    assert len(attempts) == sandbox_module._CLEANUP_ATTEMPTS
    assert all(
        kwargs["stdout"] == subprocess.DEVNULL
        and kwargs["stderr"] == subprocess.DEVNULL
        for kwargs in attempts
    )


def test_force_remove_timeout_uses_no_captured_pipes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    class StuckCleanupProcess:
        wait_calls = 0

        def wait(self, timeout: float) -> int:
            self.wait_calls += 1
            if self.wait_calls == 1:
                raise subprocess.TimeoutExpired(cmd="docker", timeout=timeout)
            return -9

        def kill(self) -> None:
            pass

    def fake_popen(argv: tuple[str, ...], **kwargs: object) -> StuckCleanupProcess:
        calls.append(kwargs)
        return process

    process = StuckCleanupProcess()
    monkeypatch.setattr(sandbox_module.subprocess, "Popen", fake_popen)
    assert sandbox_module._force_remove("docker", "specoracle-test") is not None
    assert len(calls) == sandbox_module._CLEANUP_ATTEMPTS
    assert calls[0]["stdout"] != subprocess.DEVNULL
    assert calls[0]["stderr"] != subprocess.DEVNULL
    assert process.wait_calls == sandbox_module._CLEANUP_ATTEMPTS + 1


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
    assert result.stdout_truncated is True
    assert result.stderr_truncated is True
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


def test_integration_docker_proxy_credentials_are_cleared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require_docker()
    config_dir = tmp_path / "docker-config"
    config_dir.mkdir()
    proxy_secret = "synthetic-user:synthetic-password"
    config = {
        "proxies": {
            "default": {
                "httpProxy": f"http://{proxy_secret}@http-proxy.invalid:3128",
                "httpsProxy": f"http://{proxy_secret}@https-proxy.invalid:3128",
                "ftpProxy": f"http://{proxy_secret}@ftp-proxy.invalid:3128",
                "noProxy": "proxy-secret.invalid",
                "allProxy": f"http://{proxy_secret}@all-proxy.invalid:3128",
            }
        }
    }
    (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("DOCKER_CONFIG", str(config_dir))
    check_env = (
        "import os, sys; names = ('HTTP_PROXY', 'HTTPS_PROXY', 'FTP_PROXY', "
        "'NO_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'ftp_proxy', "
        "'no_proxy', 'all_proxy'); leaked = [name for name in names "
        "if os.environ.get(name)]; print(','.join(leaked)); sys.exit(bool(leaked))"
    )
    result = run_sandbox(
        ["python", "-B", "-c", check_env],
        limits=SandboxLimits(timeout_seconds=10.0),
    )
    assert result.exit_code == 0, result.stderr
    assert proxy_secret not in result.stdout + result.stderr


def test_integration_boundary_fixture_runs_in_sandbox() -> None:
    require_docker()
    for impl in ("good", "buggy"):
        result = run_boundary_fixture(impl)
        assert result.timed_out is False
        assert result.exit_code == 0, result.stderr
        assert "passed 2 tests" in result.stdout


@pytest.mark.parametrize(
    "names",
    [
        ("src",),
        ("Module.py",),
        ("../logs",),
        ("a/b",),
        ("__SpecOracle__",),
        (".git",),
        ("logs", "LOGS"),
        ("CON",),
    ],
)
def test_invalid_writable_dirs(names):
    with pytest.raises(SandboxError):
        sandbox_module._validate_writable_dirs(
            names, {"src/pkg.py": Path(), "module.py": Path()}
        )
