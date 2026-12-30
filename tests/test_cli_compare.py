from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from test_cli_report import probe_windows_report_handles

from specoracle import cli
from specoracle.verify.compare import CompareResult


def _git_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)


def _result(status: str) -> CompareResult:
    return CompareResult(
        status,
        "a" * 40,
        "b" * 40,
        "sha256:" + "c" * 64,
        "sha256:" + "d" * 64,
        5,
        (),
        (),
        (),
        (),
    )


def test_compare_cli_writes_limited_no_difference_report(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("print('trusted')\n", encoding="utf-8")
    report = tmp_path / "report.md"
    calls: list[tuple[object, ...]] = []

    def compare(*args, **kwargs):
        calls.append((*args, kwargs))
        return _result("NO DIFFERENCE OBSERVED")

    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
            "--seed",
            "5",
        ]
    )

    assert code == 0
    assert "No difference observed for these inputs only." in report.read_text(
        encoding="utf-8"
    )
    assert "does not establish behavioral equivalence" in report.read_text(
        encoding="utf-8"
    )
    assert calls and calls[0][-2] == ("httpx",)


def test_compare_cli_writes_incomplete_report_when_revision_is_invalid(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "missing-base",
            "--head",
            "missing-head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert "**Status:** INCOMPLETE" in report.read_text(encoding="utf-8")
    assert "No comparison evidence was produced." in report.read_text(encoding="utf-8")


def test_compare_cli_writes_report_when_harness_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "missing-base",
            "--head",
            "missing-head",
            "--harness",
            str(tmp_path / "missing-harness.py"),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    markdown = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in markdown
    assert "missing-harness.py" in markdown


def test_git_root_ignores_inherited_repository_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    redirected = tmp_path / "redirected"
    _git_repo(repo)
    _git_repo(redirected)
    monkeypatch.setenv("GIT_DIR", str(redirected / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(redirected))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(redirected))

    assert cli._resolve_git_root(repo) == repo.resolve()


def test_git_environment_removes_all_config_injection_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG", "hostile")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "hostile-global")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "hostile-system")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "core.hooksPath=hostile")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "hostile")

    environment = cli._git_environment()

    assert not any(key.startswith("GIT_CONFIG") for key in environment)


def test_compare_cli_rejects_report_inside_checkout(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = repo / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not report.exists()


def test_compare_cli_rejects_report_inside_common_git_directory(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = repo / ".git" / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not report.exists()


def test_report_write_stays_anchored_after_parent_path_is_replaced(
    tmp_path: Path, monkeypatch
) -> None:
    if os.name == "nt":
        pytest.skip("POSIX directory handles are platform-specific")
    repo = tmp_path / "repo"
    _git_repo(repo)
    report = tmp_path / "out" / "report.md"
    report.parent.mkdir()
    moved = tmp_path / "moved-report-parent"
    original_open = cli._open_posix_directory_chain

    def replace_after_open(parent: Path) -> int:
        parent_fd = original_open(parent)
        parent.rename(moved)
        parent.mkdir()
        return parent_fd

    monkeypatch.setattr(cli, "_open_posix_directory_chain", replace_after_open)

    cli._write_local_report_atomic(
        repo=repo,
        raw_report=str(report),
        content="report",
        base_dir=repo,
        protected_paths=(),
        forbid_inside_repo=True,
    )

    assert not report.exists()
    assert (moved / report.name).read_text(encoding="utf-8") == "report"
    assert not tuple(moved.glob(".specoracle-report-*.tmp"))


def test_windows_report_parent_creation_and_publication_use_relative_handles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    report = tmp_path / "new-parent" / "ðŸ˜€ report.md"

    parent = report.parent
    created: list[tuple[int, str, int]] = []

    def open_directory(handle, name, access, **_kwargs):
        created.append((handle, name, access))
        return len(created) + 1

    monkeypatch.setattr(cli, "_open_windows_directory_relative", open_directory)
    monkeypatch.setattr(cli, "_open_windows_directory_handle", lambda *_args: 1)
    monkeypatch.setattr(cli, "_validate_windows_directory_handle", lambda _handle: None)
    monkeypatch.setattr(cli, "_close_windows_directory_chain", lambda _handles: None)
    handles = cli._lock_windows_directory_chain(parent)
    assert handles
    assert all(name for _, name, _ in created)
    assert created[-1][2] & 0x40 == 0
    assert created[-1][2] & 0x02


def test_windows_report_root_handle_does_not_request_delete_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested: list[int] = []
    monkeypatch.setattr(
        cli,
        "_open_windows_directory_handle",
        lambda _path, access: requested.append(access) or 123,
    )
    monkeypatch.setattr(cli, "_validate_windows_directory_handle", lambda _handle: None)
    monkeypatch.setattr(cli, "_close_windows_directory_chain", lambda _handles: None)

    handles = cli._lock_windows_directory_chain(Path("C:/"))

    assert handles == [123]
    assert requested == [0x80 | 0x01 | 0x02]


def test_windows_report_success_publishes_without_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[int] = []
    renamed: list[tuple[int, int, str]] = []
    monkeypatch.setattr(cli, "_create_windows_file_relative", lambda *_args: 123)
    monkeypatch.setattr(cli, "_open_windows_os_handle", lambda _handle: 3)
    monkeypatch.setattr(cli, "_windows_os_handle", lambda _fd: 123)
    monkeypatch.setattr(cli, "_write_windows_report_chunk", lambda _fd, data: len(data))
    monkeypatch.setattr(cli.os, "fsync", lambda _fd: None)
    monkeypatch.setattr(cli.os, "close", lambda _fd: None)
    monkeypatch.setattr(cli, "_delete_windows_file_handle", deleted.append)
    monkeypatch.setattr(
        cli,
        "_rename_windows_file_relative",
        lambda handle, root, name: renamed.append((handle, root, name)),
    )

    cli._write_report_windows_locked(tmp_path, "report.md", "report", [1])

    assert renamed == [(123, 1, "report.md")]
    assert deleted == []


@pytest.mark.parametrize("fail_close", [False, True])
def test_windows_report_cleanup_failure_preserves_primary_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_close: bool
) -> None:
    def close(_fd: int) -> None:
        if fail_close:
            raise OSError("close failed")

    parent = tmp_path / "report-parent"
    primary = OSError("write failed")
    deleted: list[int] = []
    monkeypatch.setattr(cli, "_create_windows_file_relative", lambda *_args: 123)
    monkeypatch.setattr(cli, "_open_windows_os_handle", lambda _handle: 3)
    monkeypatch.setattr(cli, "_windows_os_handle", lambda _fd: 123)
    monkeypatch.setattr(
        cli,
        "_delete_windows_file_handle",
        lambda handle: (
            deleted.append(handle),
            (_ for _ in ()).throw(OSError("cleanup failed")),
        ),
    )
    monkeypatch.setattr(
        cli,
        "_write_windows_report_chunk",
        lambda _fd, _data: (_ for _ in ()).throw(primary),
    )
    monkeypatch.setattr(cli.os, "fsync", lambda _fd: None)
    monkeypatch.setattr(cli.os, "close", close)
    with pytest.raises(OSError, match="write failed") as raised:
        cli._write_report_windows_locked(parent, "report.md", "data", [1])
    assert raised.value is primary
    assert ("close failed" in " ".join(raised.value.__notes__)) == fail_close
    assert deleted == [123]
    assert "temporary report cleanup failed" in " ".join(raised.value.__notes__)


def test_windows_report_create_failure_does_not_delete_colliding_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "report-parent"
    attempted: list[str] = []
    deleted: list[int] = []

    def collision(_root: int, name: str) -> int:
        attempted.append(name)
        raise FileExistsError("temporary name collision")

    monkeypatch.setattr(cli, "_create_windows_file_relative", collision)
    monkeypatch.setattr(cli, "_delete_windows_file_handle", deleted.append)

    with pytest.raises(FileExistsError, match="temporary name collision"):
        cli._write_report_windows_locked(parent, "report.md", "data", [1])

    assert len(attempted) == 1
    assert deleted == []


@pytest.mark.skipif(os.name != "nt", reason="NT relative creates are Windows-only")
def test_windows_directory_creation_requests_directory_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, int] = {}

    class FakeFunction:
        argtypes = None
        restype = None

        def __call__(self, handle, _access, _attributes, *_args):
            captured["options"] = _args[5]
            handle._obj.value = 123
            return 0

    class FakeNtdll:
        NtCreateFile = FakeFunction()

    monkeypatch.setattr(cli.ctypes, "WinDLL", lambda *_args, **_kwargs: FakeNtdll())
    monkeypatch.setattr(cli, "_close_windows_directory_chain", lambda _handles: None)

    cli._create_windows_directory_relative(1, "nested")

    assert captured["options"] & 0x00000001  # FILE_DIRECTORY_FILE


@pytest.mark.skipif(os.name != "nt", reason="NT relative creates are Windows-only")
def test_windows_temporary_file_denies_write_and_delete_sharing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, int] = {}

    class FakeFunction:
        argtypes = None
        restype = None

        def __call__(self, handle, _access, _attributes, *_args):
            captured["share"] = _args[3]
            handle._obj.value = 123
            return 0

    class FakeNtdll:
        NtCreateFile = FakeFunction()

    monkeypatch.setattr(cli.ctypes, "WinDLL", lambda *_args, **_kwargs: FakeNtdll())

    assert cli._create_windows_file_relative(1, "temporary.tmp") == 123
    assert captured["share"] == 0x01


@pytest.mark.skipif(os.name != "nt", reason="Windows directory sharing semantics")
def test_compare_cli_blocks_report_directory_move_while_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        cli,
        "compare_revisions",
        lambda *_args, **_kwargs: _result("NO DIFFERENCE OBSERVED"),
    )
    real_write = cli._write_report_windows_locked
    move_was_blocked = False

    def check_move_is_blocked(
        parent: Path, filename: str, content: str, handles: list[int]
    ) -> None:
        nonlocal move_was_blocked
        with pytest.raises(OSError):
            parent.rename(moved)
        move_was_blocked = True
        real_write(parent, filename, content, handles)

    monkeypatch.setattr(cli, "_write_report_windows_locked", check_move_is_blocked)

    temporary = Path(tempfile.mkdtemp(dir=tmp_path))
    try:
        report_parent = Path(temporary) / "report-parent"
        report_parent.mkdir()
        report = report_parent / "report.md"
        moved = Path(temporary) / "moved-report-parent"
        probe_windows_report_handles(cli, report_parent)
        code = cli.main(
            [
                "compare",
                "--base",
                "base",
                "--head",
                "head",
                "--harness",
                str(harness),
                "--image",
                "trusted:image",
                "--expected-import",
                "pkg",
                "--report",
                str(report),
            ]
        )

        assert code == 0
        assert move_was_blocked
        assert report.is_file()
        assert not moved.exists()
    finally:
        shutil.rmtree(temporary)


@pytest.mark.skipif(os.name != "nt", reason="Windows directory creation and handles")
def test_compare_cli_creates_real_nested_missing_report_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        cli,
        "compare_revisions",
        lambda *_args, **_kwargs: _result("NO DIFFERENCE OBSERVED"),
    )

    preflight_parent = tmp_path / "preflight-parent"
    preflight_parent.mkdir()
    probe_windows_report_handles(cli, preflight_parent)

    report_parent = tmp_path / "missing-one" / "missing-two" / "missing-three"
    report = report_parent / "report.md"
    assert not report_parent.exists()

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "pkg",
            "--report",
            str(report),
        ]
    )

    assert code == 0
    assert report.is_file()
    assert report.read_text(encoding="utf-8").startswith("# SpecOracle")


@pytest.mark.skipif(os.name != "nt", reason="NT relative opens are Windows-only")
def test_windows_relative_directory_open_uses_utf16_byte_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, int] = {}

    class FakeFunction:
        argtypes = None
        restype = None

        def __call__(self, handle, _access, attributes, _status, share, _options):
            captured["length"] = attributes._obj.ObjectName.contents.Length
            captured["share"] = share
            handle._obj.value = 123
            return 0

    class FakeNtdll:
        NtOpenFile = FakeFunction()

    monkeypatch.setattr(cli.ctypes, "WinDLL", lambda *_args, **_kwargs: FakeNtdll())
    component = "report-😀"

    handle = cli._open_windows_directory_relative(1, component, 0x80)

    assert handle == 123
    assert captured["length"] == len(component.encode("utf-16-le"))
    assert captured["share"] == 0x01 | 0x02 | 0x04

    cli._open_windows_directory_relative(1, component, 0x80, share_delete=False)

    assert captured["share"] == 0x01 | 0x02


@pytest.mark.skipif(os.name != "nt", reason="Windows rename information layout")
@pytest.mark.parametrize("filename", ["x.md", "report-😀.md"])
def test_windows_relative_rename_buffer_has_struct_minimum_and_utf16_name(
    monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    captured: dict[str, int] = {}

    class FakeFunction:
        argtypes = None
        restype = None

        def __call__(self, _handle, _status, info, size, _kind):
            captured["size"] = size
            return 0

    class FakeNtdll:
        NtSetInformationFile = FakeFunction()

    monkeypatch.setattr(cli.ctypes, "WinDLL", lambda *_args, **_kwargs: FakeNtdll())
    cli._rename_windows_file_relative(1, 2, filename)

    assert captured["size"] >= 24
    assert captured["size"] >= 20 + len(filename.encode("utf-16-le"))


def test_compare_cli_does_not_overwrite_oversized_harness_with_error_report(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    original = b"x" * (64 * 1024 + 1)
    harness.write_bytes(original)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(harness),
        ]
    )

    assert code == 2
    assert harness.read_bytes() == original


def test_compare_cli_rejects_harness_inside_checkout_before_reading(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = repo / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    report = tmp_path / "report.md"
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert harness.read_text(encoding="utf-8") == "pass\n"
    assert "INCOMPLETE" in report.read_text(encoding="utf-8")


def test_compare_cli_passes_unresolved_harness_path_to_compare_revisions(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    target = tmp_path / "real_harness.py"
    target.write_text("pass\n", encoding="utf-8")
    link = tmp_path / "link_harness.py"
    try:
        link.symlink_to(target)
    except OSError:
        # Windows without Developer Mode or symlink privilege cannot create symlinks.
        return
    report = tmp_path / "report.md"
    seen_harness: list[object] = []

    def compare(*args, **kwargs):
        seen_harness.append(args[3])
        return _result("INCOMPLETE")

    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(link),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert seen_harness == [link.absolute()]


def test_compare_cli_blocks_report_redirected_into_checkout_during_compare(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    parent_link = tmp_path / "parent_link"
    report = parent_link / "report.md"
    use_symlink = False
    try:
        parent_link.symlink_to(outside, target_is_directory=True)
        use_symlink = True
    except OSError:
        parent_link.mkdir()

    redirected = {"active": False}
    original_resolve = Path.resolve

    def patched_resolve(self: Path, strict: bool = False) -> Path:
        if not use_symlink and redirected["active"] and self == parent_link:
            return repo.resolve(strict=False)
        return original_resolve(self, strict=strict)

    def compare(*_args, **_kwargs):
        if use_symlink:
            parent_link.unlink()
            parent_link.symlink_to(repo, target_is_directory=True)
        else:
            redirected["active"] = True
        return _result("NO DIFFERENCE OBSERVED")

    monkeypatch.setattr(Path, "resolve", patched_resolve)
    monkeypatch.setattr(cli, "compare_revisions", compare)
    monkeypatch.chdir(repo)

    code = cli.main(
        [
            "compare",
            "--base",
            "a" * 40,
            "--head",
            "b" * 40,
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "httpx",
            "--report",
            str(report),
        ]
    )

    assert code == 2
    assert not (repo / "report.md").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows handle-relative publication")
def test_windows_compare_write_failure_preserves_existing_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "repo"
    _git_repo(repo)
    harness = tmp_path / "harness.py"
    harness.write_text("pass", encoding="utf-8")
    report = tmp_path / "report.md"
    report.write_bytes(b"original")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(
        cli, "compare_revisions", lambda *a, **kw: _result("NO DIFFERENCE OBSERVED")
    )
    probe_windows_report_handles(cli, tmp_path)

    def fail_write(fd: int, data: bytes) -> int:
        os.write(fd, data[:1])
        raise OSError("write failed with NTSTATUS 0xC0000022")

    monkeypatch.setattr(cli, "_write_windows_report_chunk", fail_write)
    code = cli.main(
        [
            "compare",
            "--base",
            "base",
            "--head",
            "head",
            "--harness",
            str(harness),
            "--image",
            "trusted:image",
            "--expected-import",
            "pkg",
            "--report",
            str(report),
        ]
    )
    assert code == 2
    error = capsys.readouterr().err
    assert "write failed with NTSTATUS 0xC0000022" in error
    assert "WSL2" in error
    assert report.read_bytes() == b"original"
    assert not list(tmp_path.glob(".specoracle-report-*.tmp"))
