"""Read bounded, validated file snapshots from committed Git trees."""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from specoracle.verify.project_runs import (
    MAX_LS_TREE_BYTES,
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_TOTAL_BYTES,
    _git_read_bounded,
    _validate_snapshot_paths,
)


class SnapshotError(ValueError):
    """A Git snapshot is missing, malformed, or outside its limits."""


@dataclass(frozen=True)
class Snapshot:
    files: dict[str, bytes]
    executable: frozenset[str]
    unsupported: tuple[tuple[str, str, str], ...] = ()


def read_snapshot(
    repo: Path,
    revision: str,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_total_bytes: int = MAX_SNAPSHOT_TOTAL_BYTES,
    max_listing_bytes: int = MAX_LS_TREE_BYTES,
) -> Snapshot:
    try:
        if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", revision):
            raise SnapshotError("revision must be a full Git object ID")
        resolved = _git_read_bounded(
            repo, "rev-parse", "--verify", f"{revision}^{{commit}}", max_bytes=256
        ).decode("ascii").strip()
        if resolved.lower() != revision.lower():
            raise SnapshotError("revision is not an exact commit object ID")
        raw = _git_read_bounded(
            repo, "ls-tree", "-rzl", "--full-tree", resolved,
            max_bytes=max_listing_bytes,
            limit_message=f"project snapshot listing exceeds byte limit ({max_listing_bytes})",
        )
        if raw and not raw.endswith(b"\0"):
            raise SnapshotError("git ls-tree returned an unterminated entry")
        entries: list[tuple[str, str, int, str]] = []
        unsupported: list[tuple[str, str, str]] = []
        total = 0
        for record in raw.split(b"\0"):
            if not record:
                continue
            metadata, raw_path = record.split(b"\t", 1)
            mode, kind, oid, raw_size = metadata.decode("ascii").split()
            path = raw_path.decode("utf-8", "strict")
            if kind == "commit" or mode == "120000":
                unsupported.append((path, mode, "gitlink" if kind == "commit" else "symlink"))
                continue
            if kind != "blob" or mode not in {"100644", "100755"} or not raw_size.isdecimal():
                raise SnapshotError(f"unsupported Git entry: {path}")
            if len(oid) != len(resolved) or not re.fullmatch(r"[0-9a-f]+", oid):
                raise SnapshotError("invalid Git blob object ID")
            size = int(raw_size)
            entries.append((path, oid, size, mode))
            total += size
            if len(entries) > max_files:
                raise SnapshotError(f"project snapshot exceeds file limit ({max_files})")
            if total > max_total_bytes:
                raise SnapshotError(f"project snapshot exceeds byte limit ({max_total_bytes})")
        _validate_snapshot_paths([entry[0] for entry in entries])
        if unsupported:
            return Snapshot({}, frozenset(), tuple(unsupported))

        clean_env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        clean_env.update({"GIT_NO_REPLACE_OBJECTS": "1", "GIT_CONFIG_NOSYSTEM": "1",
                          "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
                          "GIT_NO_LAZY_FETCH": "1"})
        proc = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=clean_env,
        )
        assert proc.stdin is not None and proc.stdout is not None
        files: dict[str, bytes] = {}
        executable: set[str] = set()
        try:
            for path, oid, size, mode in entries:
                proc.stdin.write(oid.encode("ascii") + b"\n")
                proc.stdin.flush()
                header = proc.stdout.readline(256).split()
                if len(header) != 3 or header[0].decode("ascii") != oid or header[1] != b"blob" or int(header[2]) != size:
                    raise SnapshotError("git cat-file batch header mismatch")
                content = proc.stdout.read(size)
                if len(content) != size or proc.stdout.read(1) != b"\n":
                    raise SnapshotError("git cat-file batch frame is truncated")
                files[path] = content
                if mode == "100755":
                    executable.add(path)
            proc.stdin.close()
            if proc.wait(timeout=60) != 0 or proc.stdout.read(1):
                raise SnapshotError("git cat-file batch failed or returned trailing data")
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
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        raise SnapshotError("could not read committed Git snapshot") from exc
