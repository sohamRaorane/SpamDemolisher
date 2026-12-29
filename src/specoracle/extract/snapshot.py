"""Read bounded, validated file snapshots from committed Git trees."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

MAX_SNAPSHOT_FILES = 9_999
MAX_SNAPSHOT_TOTAL_BYTES = 64 * 1024 * 1024
MAX_LS_TREE_BYTES = 16 * 1024 * 1024
_GIT_TIMEOUT_SECONDS = 60

_WINDOWS_INVALID_COMPONENT_RE = re.compile(r'[<>:"/\\|?*]')
_WINDOWS_SHORT_NAME_RE = re.compile(r"~\d+(?:\.|$)")
_WINDOWS_DEVICE_SUFFIX_RE = re.compile(r"^(?:COM|LPT)\d+$")
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }
)


class SnapshotError(ValueError):
    """A Git snapshot is missing, malformed, or outside its limits."""


@dataclass(frozen=True)
class Snapshot:
    files: dict[str, bytes]
    executable: frozenset[str]
    unsupported: tuple[tuple[str, str, str], ...] = ()


def git_env() -> dict[str, str]:
    """Return a clean Git environment insulated from caller or global Git config."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    env.update(
        {
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_LAZY_FETCH": "1",
        }
    )
    return env


def validate_snapshot_paths(paths: Sequence[str]) -> None:
    """Validate snapshot paths for traversal, reserved names, and case conflicts."""
    destinations: dict[tuple[str, ...], tuple[str, ...]] = {}
    directory_spellings: dict[tuple[str, ...], tuple[str, ...]] = {}
    for raw_path in paths:
        if not raw_path or raw_path in (".", ".."):
            raise SnapshotError(f"invalid staged path: {raw_path!r}")
        if any(ord(char) < 32 or ord(char) == 127 for char in raw_path):
            raise SnapshotError(
                f"staged path contains control characters: {raw_path!r}"
            )
        if raw_path.startswith("/") or "\\" in raw_path or ":" in raw_path:
            raise SnapshotError(
                f"staged path must be a relative POSIX path: {raw_path!r}"
            )
        parts = tuple(raw_path.split("/"))
        if any(part in ("", ".", "..") for part in parts):
            raise SnapshotError(f"invalid staged path: {raw_path!r}")
        if "__specoracle__" in parts:
            raise SnapshotError(f"reserved path component in snapshot: {raw_path!r}")
        for part in parts:
            if part.endswith((".", " ")) or _WINDOWS_INVALID_COMPONENT_RE.search(part):
                raise SnapshotError(f"invalid staged path component: {part!r}")
            device_name = part.split(".", 1)[0].rstrip(" .").upper()
            if (
                device_name in _WINDOWS_RESERVED_NAMES
                or _WINDOWS_DEVICE_SUFFIX_RE.fullmatch(device_name)
            ):
                raise SnapshotError(
                    f"reserved Windows device name in staged path: {part!r}"
                )
            if _WINDOWS_SHORT_NAME_RE.search(part):
                raise SnapshotError(
                    f"staged path aliases an existing destination: {part!r}"
                )
        folded = tuple(part.casefold() for part in parts)
        if folded in destinations:
            raise SnapshotError(f"snapshot paths alias on Windows: {raw_path}")
        destinations[folded] = parts
        for count in range(1, len(parts)):
            folded_directory = folded[:count]
            spelling = parts[:count]
            previous = directory_spellings.get(folded_directory)
            if previous is not None and previous != spelling:
                raise SnapshotError(
                    f"snapshot directories have inconsistent case: {raw_path}"
                )
            directory_spellings[folded_directory] = spelling
    folded_paths = tuple(destinations)
    for path in folded_paths:
        if any(
            len(other) > len(path) and other[: len(path)] == path
            for other in folded_paths
        ):
            raise SnapshotError("snapshot file conflicts with a directory on Windows")


def _default_git_read_bounded(
    repo: Path,
    *args: str,
    max_bytes: int,
    limit_message: str | None = None,
    on_chunk: Callable[[bytes], None] | None = None,
) -> bytes:
    if max_bytes < 0:
        raise SnapshotError(
            limit_message or f"git output exceeds byte limit ({max_bytes})"
        )
    proc = subprocess.Popen(
        ["git", "-C", str(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        env=git_env(),
    )
    assert proc.stdout is not None and proc.stderr is not None
    stdout_stream = proc.stdout
    stderr_stream = proc.stderr
    messages: queue.Queue[tuple[str, bytes | OSError]] = queue.Queue(maxsize=2)
    stderr_prefix = bytearray()
    stop_reader = threading.Event()

    def send_message(kind: str, value: bytes | OSError) -> bool:
        while not stop_reader.is_set():
            try:
                messages.put((kind, value), timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def read_stdout() -> None:
        try:
            while chunk := stdout_stream.read(65536):
                if not send_message("chunk", chunk):
                    return
            send_message("done", b"")
        except OSError as exc:
            send_message("error", exc)

    def drain_stderr() -> None:
        while chunk := stderr_stream.read(65536):
            remaining = 4096 - len(stderr_prefix)
            if remaining > 0:
                stderr_prefix.extend(chunk[:remaining])

    stdout_thread = threading.Thread(target=read_stdout, daemon=True)
    stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
    stdout_thread.start()
    stderr_thread.start()
    chunks: list[bytes] = []
    total = 0
    deadline = time.monotonic() + _GIT_TIMEOUT_SECONDS
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SnapshotError(
                    f"git {args[0]} exceeded the {_GIT_TIMEOUT_SECONDS} second deadline"
                )
            try:
                kind, value = messages.get(timeout=remaining)
            except queue.Empty as exc:
                raise SnapshotError(
                    f"git {args[0]} exceeded the {_GIT_TIMEOUT_SECONDS} second deadline"
                ) from exc
            if kind == "done":
                break
            if kind == "error":
                assert isinstance(value, OSError)
                raise SnapshotError(f"could not read git {args[0]} output") from value
            assert isinstance(value, bytes)
            chunk = value
            total += len(chunk)
            if total > max_bytes:
                raise SnapshotError(
                    limit_message or f"git output exceeds byte limit ({max_bytes})"
                )
            if on_chunk is not None:
                on_chunk(chunk)
            chunks.append(chunk)
        returncode = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
    except subprocess.TimeoutExpired as exc:
        raise SnapshotError(
            f"git {args[0]} exceeded the {_GIT_TIMEOUT_SECONDS} second deadline"
        ) from exc
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    finally:
        stop_reader.set()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        stdout_thread.join(timeout=1)
        stderr_thread.join(timeout=1)
        stdout_stream.close()
        stderr_stream.close()
    if returncode != 0:
        detail = bytes(stderr_prefix).decode(errors="replace").strip()
        raise SnapshotError(f"git {args[0]} failed: {detail}")
    return b"".join(chunks)


def read_snapshot(
    repo: Path,
    revision: str,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
    git_reader: Callable[..., bytes] | None = None,
) -> Snapshot:
    """Read a bounded, validated committed Git tree snapshot."""
    reader = git_reader or _default_git_read_bounded
    try:
        if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", revision):
            raise SnapshotError("revision must be a full Git object ID")
        resolved = (
            reader(
                repo,
                "rev-parse",
                "--verify",
                f"{revision}^{{commit}}",
                max_bytes=256,
            )
            .decode("ascii")
            .strip()
        )
        if resolved.lower() != revision.lower():
            raise SnapshotError("revision is not an exact commit object ID")

        entries: list[tuple[str, str, int, str]] = []
        unsupported: list[tuple[str, str, str]] = []
        total_declared = 0
        buffered = bytearray()
        consumed_stream = False

        def handle_record(record: bytes) -> None:
            nonlocal total_declared
            if not record:
                return
            metadata, raw_path = record.split(b"\t", 1)
            mode, kind, oid, raw_size = metadata.decode("ascii").split()
            path = raw_path.decode("utf-8", "strict")
            if kind == "commit" or mode == "120000":
                unsupported.append(
                    (path, mode, "submodule" if kind == "commit" else "symlink")
                )
                return
            if (
                kind != "blob"
                or mode not in {"100644", "100755"}
                or not raw_size.isdecimal()
            ):
                raise SnapshotError(f"unsupported Git entry: {path}")
            if len(oid) != len(resolved) or not re.fullmatch(r"[0-9a-f]+", oid):
                raise SnapshotError("invalid Git blob object ID")
            size = int(raw_size)
            entries.append((path, oid, size, mode))
            total_declared += size
            if len(entries) > max_files:
                raise SnapshotError(
                    f"project snapshot exceeds file limit ({max_files})"
                )
            if total_declared > max_total_bytes:
                raise SnapshotError(
                    f"project snapshot exceeds byte limit ({max_total_bytes})"
                )

        def consume(chunk: bytes) -> None:
            buffered.extend(chunk)
            while (separator := buffered.find(b"\0")) >= 0:
                record = bytes(buffered[:separator])
                del buffered[: separator + 1]
                handle_record(record)

        def consume_chunk(chunk: bytes) -> None:
            nonlocal consumed_stream
            consumed_stream = True
            consume(chunk)

        raw = reader(
            repo,
            "ls-tree",
            "-rzl",
            "--full-tree",
            resolved,
            max_bytes=max_listing_bytes,
            limit_message=(
                f"project snapshot listing exceeds byte limit ({max_listing_bytes})"
            ),
            on_chunk=consume_chunk,
        )
        if raw and not consumed_stream:
            consume(raw)
        if buffered:
            raise SnapshotError("git ls-tree returned an unterminated entry")

        validate_snapshot_paths([entry[0] for entry in entries])
        if unsupported:
            return Snapshot({}, frozenset(), tuple(unsupported))
        if not entries:
            return Snapshot({}, frozenset())

        proc = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=git_env(),
        )
        assert proc.stdin is not None and proc.stdout is not None
        files: dict[str, bytes] = {}
        executable: set[str] = set()
        actual_bytes = 0
        try:
            request = b"".join(oid.encode("ascii") + b"\n" for _, oid, _, _ in entries)
            try:
                output, stderr = proc.communicate(request, timeout=_GIT_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                proc.communicate()
                raise SnapshotError(
                    f"git cat-file exceeded the {_GIT_TIMEOUT_SECONDS} second deadline"
                ) from exc
            maximum_output = max_total_bytes + len(entries) * 128
            if len(output) > maximum_output:
                raise SnapshotError("git cat-file output exceeds snapshot limits")
            offset = 0
            for path, oid, size, mode in entries:
                line_end = output.find(b"\n", offset, min(len(output), offset + 256))
                if line_end < 0:
                    raise SnapshotError("git cat-file batch header is truncated")
                header = output[offset:line_end].split()
                if (
                    len(header) != 3
                    or header[0].decode("ascii") != oid
                    or header[1] != b"blob"
                    or int(header[2]) != size
                ):
                    raise SnapshotError("git cat-file batch header mismatch")
                offset = line_end + 1
                content = output[offset : offset + size]
                if (
                    len(content) != size
                    or output[offset + size : offset + size + 1] != b"\n"
                ):
                    raise SnapshotError("git cat-file batch frame is truncated")
                offset += size + 1
                actual_bytes += len(content)
                if actual_bytes > max_total_bytes:
                    raise SnapshotError(
                        f"project snapshot exceeds byte limit ({max_total_bytes})"
                    )
                files[path] = content
                if mode == "100755":
                    executable.add(path)
            if offset != len(output) or proc.returncode != 0:
                detail = stderr.decode(errors="replace").strip()
                raise SnapshotError(f"git cat-file batch failed: {detail}")
            if stderr:
                # Successful cat-file commands must not emit diagnostics either.
                raise SnapshotError(
                    "git cat-file batch returned unexpected diagnostics"
                )
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            raise
        finally:
            proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()
        return Snapshot(files, frozenset(executable))
    except SnapshotError:
        raise
    except ValueError as exc:
        raise SnapshotError(str(exc)) from exc
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        raise SnapshotError("could not read committed Git snapshot") from exc
