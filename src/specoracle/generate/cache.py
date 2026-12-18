"""Atomic local cache for validated structured test plans."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path

_CACHE_KEY_RE = re.compile(r"^[0-9a-f]{64}$")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate cache field")
        result[key] = value
    return result


def cache_key(payload: Mapping[str, object]) -> str:
    """Hash a canonical JSON payload without retaining sensitive request data."""
    canonical = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class PlanCache:
    """Store validated plan JSON as one atomically replaced file per key."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def _path(self, key: str) -> Path:
        if type(key) is not str or _CACHE_KEY_RE.fullmatch(key) is None:
            raise ValueError("cache key must be a SHA-256 hex digest")
        return self.directory / f"{key}.json"

    def get(self, key: str) -> str | None:
        path = self._path(key)
        try:
            document = json.loads(
                path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
            )
        except (OSError, UnicodeError, ValueError, RecursionError):
            return None
        if (
            type(document) is not dict
            or type(document.get("version")) is not int
            or document.get("version") != 1
            or document.get("key") != key
            or type(document.get("plan")) is not str
        ):
            return None
        return document["plan"]

    def put(self, key: str, plan_json: str) -> None:
        if type(plan_json) is not str:
            raise TypeError("plan_json must be a string")
        path = self._path(key)
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"version": 1, "key": key, "plan": plan_json},
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{key}.", suffix=".tmp", dir=self.directory
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
