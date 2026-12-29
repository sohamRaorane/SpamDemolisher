"""Standard-library durable storage for delivery jobs and recovery."""

from __future__ import annotations

import json
import importlib
import os
import re
import tempfile
import time
import sys
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import msvcrt
else:
    _fcntl: Any = importlib.import_module("fcntl")

from .identity import (
    CurrentRefs,
    DeliveryError,
    DeliveryEvent,
    DeliveryPolicy,
    EventConflictError,
    IdentityError,
    JobIdentity,
    StaleDeliveryError,
    authorize_current_refs,
    authorize_delivery,
    canonical_digest,
    validate_event_id,
    validate_policy_version,
    validate_pr_number,
    validate_repository,
)
from .state import (
    JobState,
    StateTransitionError,
    is_current_state,
    validate_failure_code,
    validate_transition,
)

_KEY_RE = re.compile(r"^[0-9a-f]{64}$")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
_MAX_EVENT_IDS = 64
_MAX_SUPERSEDED = 256
_CRASH_PHASES = frozenset({"journal", "jobs", "events", "line"})
_JOURNAL_NAME = "journal.json"


@contextmanager
def _locked_file(path: Path, timeout_seconds: float) -> Iterator[None]:
    """Acquire a crash-released exclusive file lock on Windows or POSIX."""
    stream = path.open("a+b")
    try:
        deadline = time.monotonic() + timeout_seconds
        acquired = False
        while not acquired:
            try:
                if os.fstat(stream.fileno()).st_size == 0:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                if sys.platform == "win32":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    _fcntl.flock(stream.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                acquired = True
            except OSError:
                if time.monotonic() >= deadline:
                    raise StoreLockError("could not acquire job store lock") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            stream.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                _fcntl.flock(stream.fileno(), _fcntl.LOCK_UN)
    finally:
        stream.close()


class PublishLeaseError(DeliveryError):
    """A publication lease is missing, stale, revoked or malformed."""


@dataclass(frozen=True)
class PublishLease:
    """Monotonic fencing token bound to one review line and running attempt."""

    state_dir: Path
    line_key: str
    job_key: str
    attempt: int
    fence: int


def _publish_dir(state_dir: Path) -> Path:
    return Path(state_dir) / "publish"


def _publish_lock_path(state_dir: Path, line_key: str) -> Path:
    return _publish_dir(state_dir) / f"{_check_key(line_key, 'line_key')}.lock"


def _publish_fence_path(state_dir: Path, line_key: str) -> Path:
    return _publish_dir(state_dir) / f"{_check_key(line_key, 'line_key')}.json"


def _validate_publish_fence(
    document: Mapping[str, object], line_key: str
) -> dict[str, object]:
    expected = {"attempt", "fence", "job_key", "line_key", "version"}
    if set(document) != expected:
        raise PublishLeaseError("publication lease record has unexpected fields")
    if type(document["version"]) is not int or document["version"] != 1:
        raise PublishLeaseError("unsupported publication lease version")
    if document["line_key"] != line_key:
        raise PublishLeaseError("publication lease line key mismatch")
    try:
        _check_key(document["job_key"], "job_key")
    except StoreCorruptionError as exc:
        raise PublishLeaseError("publication lease job key is invalid") from exc
    attempt = document["attempt"]
    if type(attempt) is not int or attempt < 0 or attempt > 1_000_000:
        raise PublishLeaseError("publication lease attempt is invalid")
    fence = document["fence"]
    if type(fence) is not int or fence < 1:
        raise PublishLeaseError("publication lease fence is invalid")
    return dict(document)


@contextmanager
def publish_lease(
    state_dir: Path,
    line_key: str,
    *,
    timeout_seconds: float = 5.0,
) -> Iterator[None]:
    """Acquire the per-line interprocess publication lock (OS-released on crash)."""
    if type(timeout_seconds) not in (int, float) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    key = _check_key(line_key, "line_key")
    publish_dir = _publish_dir(state_dir)
    publish_dir.mkdir(parents=True, exist_ok=True)
    with _locked_file(_publish_lock_path(state_dir, key), float(timeout_seconds)):
        yield


def verify_publish_fence(
    state_dir: Path,
    line_key: str,
    *,
    expected_fence: int,
    expected_job_key: str,
) -> None:
    """Confirm the caller's fence token is still the active lease for a line.

    Callers must hold ``publish_lease(state_dir, line_key)`` while verifying
    and performing the remote write so no replacement worker can revoke or
    advance the fence between check and write.
    """
    key = _check_key(line_key, "line_key")
    job_key = _check_key(expected_job_key, "job_key")
    if type(expected_fence) is not int or expected_fence < 1:
        raise PublishLeaseError("publication lease fence must be a positive integer")
    try:
        document = _read_json(_publish_fence_path(state_dir, key))
    except StoreCorruptionError as exc:
        raise PublishLeaseError("publication lease record is unreadable") from exc
    if document is None:
        raise PublishLeaseError("publication lease record is missing")
    validated = _validate_publish_fence(document, key)
    if (
        validated["fence"] != expected_fence
        or validated["job_key"] != job_key
        or type(validated["attempt"]) is not int
        or validated["attempt"] < 1
    ):
        raise PublishLeaseError("publication lease is stale or revoked")


class JobClaimError(DeliveryError):
    """A job cannot be claimed because it is not queued or not current."""


class StoreCorruptionError(DeliveryError):
    """Persisted delivery state is invalid, truncated or inconsistent."""


class StoreLockError(DeliveryError):
    """The job store lock could not be acquired."""


class StoreInterruptedError(RuntimeError):
    """Injected interruption at a transaction phase for recovery testing."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_key(value: object, name: str) -> str:
    if type(value) is not str or _KEY_RE.fullmatch(value) is None:
        raise StoreCorruptionError(f"{name} must be a SHA-256 hex digest")
    return value


@dataclass(frozen=True)
class JobRecord:
    """Persisted, credential-free state of one immutable review identity."""

    identity: JobIdentity
    state: JobState
    attempts: int
    recoveries: int
    event_ids: tuple[str, ...]
    failure_code: str | None
    created_at: str
    updated_at: str

    @property
    def job_key(self) -> str:
        return self.identity.job_key

    @property
    def is_current(self) -> bool:
        return is_current_state(self.state)

    def to_dict(self) -> dict[str, object]:
        return {
            "attempts": self.attempts,
            "created_at": self.created_at,
            "event_ids": list(self.event_ids),
            "failure_code": self.failure_code,
            "identity": self.identity.to_dict(),
            "recoveries": self.recoveries,
            "state": self.state.value,
            "updated_at": self.updated_at,
            "version": 1,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> JobRecord:
        expected = {
            "attempts",
            "created_at",
            "event_ids",
            "failure_code",
            "identity",
            "recoveries",
            "state",
            "updated_at",
            "version",
        }
        if not isinstance(payload, Mapping) or set(payload) != expected:
            raise StoreCorruptionError("job record has missing or unexpected fields")
        if type(payload["version"]) is not int or payload["version"] != 1:
            raise StoreCorruptionError("unsupported job record version")
        identity_mapping = payload["identity"]
        if not isinstance(identity_mapping, Mapping):
            raise StoreCorruptionError("identity must be an object")
        identity = JobIdentity.from_dict(identity_mapping)
        try:
            state = JobState(payload["state"])
        except ValueError as exc:
            raise StoreCorruptionError("unknown job state") from exc
        attempts = payload["attempts"]
        recoveries = payload["recoveries"]
        if (
            type(attempts) is not int
            or attempts < 0
            or type(recoveries) is not int
            or recoveries < 0
        ):
            raise StoreCorruptionError(
                "attempts and recoveries must be non-negative integers"
            )
        raw_event_ids = payload["event_ids"]
        if type(raw_event_ids) is not list or len(raw_event_ids) > _MAX_EVENT_IDS:
            raise StoreCorruptionError("event_ids must be a bounded list")
        event_ids: list[str] = []
        for value in raw_event_ids:
            try:
                event_ids.append(validate_event_id(value))
            except IdentityError as exc:
                raise StoreCorruptionError("invalid persisted event identity") from exc
        if len(set(event_ids)) != len(event_ids):
            raise StoreCorruptionError("duplicate persisted event identity")
        created_at = payload["created_at"]
        updated_at = payload["updated_at"]
        if (
            type(created_at) is not str
            or _TIMESTAMP_RE.fullmatch(created_at) is None
            or type(updated_at) is not str
            or _TIMESTAMP_RE.fullmatch(updated_at) is None
        ):
            raise StoreCorruptionError("invalid persisted timestamp")
        failure_code = payload["failure_code"]
        if failure_code is not None and type(failure_code) is not str:
            raise StoreCorruptionError("invalid persisted failure code")
        if failure_code is not None:
            try:
                validate_failure_code(state, failure_code)
            except StateTransitionError as exc:
                raise StoreCorruptionError("invalid persisted failure code") from exc
        return cls(
            identity=identity,
            state=state,
            attempts=attempts,
            recoveries=recoveries,
            event_ids=tuple(event_ids),
            failure_code=failure_code,
            created_at=created_at,
            updated_at=updated_at,
        )


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _read_json(path: Path) -> dict[str, object] | None:
    try:
        document = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise StoreCorruptionError(f"unreadable persisted file: {path.name}") from exc
    if type(document) is not dict:
        raise StoreCorruptionError(f"persisted file is not an object: {path.name}")
    return document


def _validate_line_document(document: object, line_key: str) -> dict[str, object]:
    expected = {
        "binding_job_key",
        "current_job_key",
        "generation",
        "line_key",
        "policy_version",
        "pr_number",
        "repository",
        "superseded_job_keys",
        "version",
    }
    if not isinstance(document, Mapping) or set(document) != expected:
        raise StoreCorruptionError("review line index has unexpected fields")
    if type(document["version"]) is not int or document["version"] != 1:
        raise StoreCorruptionError("unsupported review line version")
    if document["line_key"] != line_key:
        raise StoreCorruptionError("review line key mismatch")
    validate_repository(document["repository"])
    validate_pr_number(document["pr_number"])
    validate_policy_version(document["policy_version"])
    generation = document["generation"]
    if type(generation) is not int or generation < 1:
        raise StoreCorruptionError("generation must be a positive integer")
    binding = _check_key(document["binding_job_key"], "binding_job_key")
    current_key = document["current_job_key"]
    if current_key is not None:
        current_key = _check_key(current_key, "current_job_key")
    superseded = document["superseded_job_keys"]
    if type(superseded) is not list or len(superseded) > _MAX_SUPERSEDED:
        raise StoreCorruptionError("superseded_job_keys must be a bounded list")
    for key in superseded:
        _check_key(key, "superseded_job_key")
    if current_key is not None:
        if current_key != binding or current_key in superseded:
            raise StoreCorruptionError("current job conflicts with the trusted binding")
    return dict(document)


class JobStore:
    """Durable, single-directory store with atomic writes and exclusive claims."""

    def __init__(
        self,
        directory: Path,
        *,
        lock_timeout_seconds: float = 5.0,
        crash_after: str | None = None,
    ) -> None:
        self.directory = Path(directory)
        self._jobs = self.directory / "jobs"
        self._evidence = self.directory / "evidence"
        self._events = self.directory / "events"
        self._lines = self.directory / "lines"
        self._reconcile = self.directory / "reconcile"
        self._comments = self.directory / "comments"
        self._lock = self.directory / ".store.lock"
        self._worker_lock = self.directory / ".worker.lock"
        self._journal = self.directory / _JOURNAL_NAME
        if type(lock_timeout_seconds) not in (int, float) or lock_timeout_seconds <= 0:
            raise ValueError("lock_timeout_seconds must be positive")
        self._lock_timeout_seconds = float(lock_timeout_seconds)
        if crash_after is not None and crash_after not in _CRASH_PHASES:
            raise ValueError("unknown crash phase")
        self._crash_after = crash_after

    @contextmanager
    def _exclusive(self) -> Iterator[None]:
        self.directory.mkdir(parents=True, exist_ok=True)
        with _locked_file(self._lock, self._lock_timeout_seconds):
            self._recover_journal()
            yield

    @contextmanager
    def worker_lease(self) -> Iterator[None]:
        """Serialize active worker processes; OS releases the lease on crash."""
        self.directory.mkdir(parents=True, exist_ok=True)
        with _locked_file(self._worker_lock, self._lock_timeout_seconds):
            yield

    def _job_path(self, job_key: str) -> Path:
        return self._jobs / f"{_check_key(job_key, 'job_key')}.json"

    def evidence_path(self, job_key: str, attempt: int) -> Path:
        key = _check_key(job_key, "job_key")
        if type(attempt) is not int or attempt < 1 or attempt > 1_000_000:
            raise ValueError("attempt must be a bounded positive integer")
        return self._evidence / f"{key}-{attempt}.json"

    def save_evidence(self, job_key: str, attempt: int, rendered_summary: str) -> Path:
        """Persist one bounded, sanitized attempt summary for operator inspection."""
        path = self.evidence_path(job_key, attempt)
        if (
            type(rendered_summary) is not str
            or len(rendered_summary.encode("utf-8")) > 8192
            or len(rendered_summary.splitlines()) > 100
        ):
            raise ValueError("rendered evidence exceeds its storage bound")
        with self._exclusive():
            record = self._load_job_unlocked(job_key)
            if (
                record is None
                or record.state is not JobState.RUNNING
                or record.attempts != attempt
            ):
                raise StateTransitionError(
                    "evidence does not match the running attempt"
                )
            _write_json(
                path,
                {
                    "attempt": attempt,
                    "job_key": job_key,
                    "rendered_summary": rendered_summary,
                    "version": 1,
                },
            )
        return path

    def _event_path(self, delivery_key: str) -> Path:
        return self._events / f"{_check_key(delivery_key, 'delivery_key')}.json"

    def _line_path(self, line_key: str) -> Path:
        return self._lines / f"{_check_key(line_key, 'line_key')}.json"

    def _reconcile_path(self, line_key: str) -> Path:
        return self._reconcile / f"{_check_key(line_key, 'line_key')}.json"

    def _comment_path(self, line_key: str) -> Path:
        return self._comments / f"{_check_key(line_key, 'line_key')}.json"

    def current_comment_id(self, line_key: str) -> int | None:
        """Return the last verified summary comment ID for a review line."""
        key = _check_key(line_key, "line_key")
        with self._exclusive():
            document = _read_json(self._comment_path(key))
            reconciliation = self._load_reconciliation_unlocked(key)
            if (
                reconciliation is not None
                and reconciliation["operation"] == "delete"
                and type(reconciliation["attempt"]) is int
                and type(reconciliation["comment_id"]) is int
                and (
                    reconciliation.get("dispatch_verified") is True
                    or (
                        document is not None
                        and document.get("state") == "deleted"
                        and document.get("comment_id") == reconciliation["comment_id"]
                    )
                )
            ):
                if (
                    document is not None
                    and document.get("comment_id") == reconciliation["comment_id"]
                ):
                    document["state"] = "deleted"
                    _write_json(self._comment_path(key), document)
                self._resolve_publish_target_unlocked(
                    key,
                    job_key=str(reconciliation["job_key"]),
                    attempt=reconciliation["attempt"],
                    operation="delete",
                    comment_id=reconciliation["comment_id"],
                    rejected=False,
                    validate_attempt=False,
                )
            if document is None:
                return None
            expected = {
                "attempt",
                "comment_id",
                "job_key",
                "line_key",
                "version",
            }
            if set(document) not in (expected, expected | {"state"}):
                raise StoreCorruptionError(
                    "published comment record has unexpected fields"
                )
            if document["version"] != 1 or type(document["version"]) is not int:
                raise StoreCorruptionError(
                    "unsupported published comment record version"
                )
            if document["line_key"] != key:
                raise StoreCorruptionError("published comment line key mismatch")
            job_key = _check_key(document["job_key"], "job_key")
            record = self._load_job_unlocked(job_key)
            attempt = document["attempt"]
            comment_id = document["comment_id"]
            if (
                record is None
                or record.identity.line_key != key
                or type(attempt) is not int
                or attempt < 1
                or attempt > record.attempts
                or type(comment_id) is not int
                or comment_id < 1
            ):
                raise StoreCorruptionError("published comment record is invalid")
            state = document.get("state", "active")
            if type(state) is not str or state not in {"active", "deleted"}:
                raise StoreCorruptionError("published comment state is invalid")
            if state == "deleted":
                return None
            reconciliation = self._load_reconciliation_unlocked(key)
            if (
                reconciliation is not None
                and reconciliation["operation"] == "post"
                and reconciliation["comment_id"] is None
                and reconciliation["job_key"] == job_key
                and reconciliation["attempt"] == attempt
            ):
                self._reconcile_path(key).unlink(missing_ok=True)
            return comment_id

    def save_current_comment_id(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        comment_id: int,
    ) -> None:
        """Persist a publisher-verified summary target for restart recovery."""
        key = _check_key(line_key, "line_key")
        if type(comment_id) is not int or comment_id < 1:
            raise ValueError("comment_id must be a positive integer")
        with self._exclusive():
            self._validate_publish_attempt_unlocked(
                key, job_key=job_key, attempt=attempt
            )
            _write_json(
                self._comment_path(key),
                {
                    "attempt": attempt,
                    "comment_id": comment_id,
                    "job_key": job_key,
                    "line_key": key,
                    "state": "active",
                    "version": 1,
                },
            )
            reconciliation = self._load_reconciliation_unlocked(key)
            if (
                reconciliation is not None
                and reconciliation["operation"] == "post"
                and reconciliation["comment_id"] is None
                and reconciliation["job_key"] == job_key
                and reconciliation["attempt"] == attempt
            ):
                self._reconcile_path(key).unlink(missing_ok=True)

    def _read_publish_fence_unlocked(self, line_key: str) -> dict[str, object] | None:
        try:
            document = _read_json(_publish_fence_path(self.directory, line_key))
        except StoreCorruptionError as exc:
            raise PublishLeaseError("publication lease record is unreadable") from exc
        if document is None:
            return None
        return _validate_publish_fence(document, line_key)

    def _advance_publish_fence_unlocked(
        self, line_key: str, *, job_key: str, attempt: int
    ) -> int:
        existing = self._read_publish_fence_unlocked(line_key)
        if existing is None:
            next_fence = 1
        else:
            current_fence = existing["fence"]
            if type(current_fence) is not int:
                raise PublishLeaseError("publication lease fence is invalid")
            next_fence = current_fence + 1
        _write_json(
            _publish_fence_path(self.directory, line_key),
            {
                "attempt": attempt,
                "fence": next_fence,
                "job_key": _check_key(job_key, "job_key"),
                "line_key": _check_key(line_key, "line_key"),
                "version": 1,
            },
        )
        return next_fence

    def issue_publish_lease(
        self, line_key: str, *, job_key: str, attempt: int
    ) -> PublishLease:
        """Issue a monotonic fencing token for one running job attempt."""
        key = _check_key(line_key, "line_key")
        checked_job_key = _check_key(job_key, "job_key")
        if type(attempt) is not int or attempt < 1 or attempt > 1_000_000:
            raise ValueError("attempt must be a bounded positive integer")
        with (
            publish_lease(
                self.directory, key, timeout_seconds=self._lock_timeout_seconds
            ),
            self._exclusive(),
        ):
            record = self._load_job_unlocked(checked_job_key)
            if (
                record is None
                or record.identity.line_key != key
                or record.state is not JobState.RUNNING
                or record.attempts != attempt
            ):
                raise StateTransitionError(
                    "publish lease does not match the running attempt"
                )
            fence = self._advance_publish_fence_unlocked(
                key, job_key=checked_job_key, attempt=attempt
            )
            return PublishLease(
                state_dir=self.directory.resolve(),
                line_key=key,
                job_key=checked_job_key,
                attempt=attempt,
                fence=fence,
            )

    def _revoke_publish_lease_unlocked(self, line_key: str) -> None:
        self._advance_publish_fence_unlocked(line_key, job_key="0" * 64, attempt=0)

    def _validate_reconciliation(
        self, document: Mapping[str, object], line_key: str
    ) -> dict[str, object]:
        expected = {
            "attempt",
            "job_key",
            "line_key",
            "reason",
            "updated_at",
            "version",
        }
        if set(document) not in (
            expected,
            expected | {"operation", "comment_id"},
            expected | {"operation", "comment_id", "create_uncertain"},
            expected
            | {
                "operation",
                "comment_id",
                "create_uncertain",
                "dispatch_prior_operation",
                "dispatch_prior_comment_id",
                "dispatch_prior_create_uncertain",
            },
            expected
            | {
                "operation",
                "comment_id",
                "create_uncertain",
                "dispatch_prior_operation",
                "dispatch_prior_comment_id",
                "dispatch_prior_create_uncertain",
                "dispatch_verified",
            },
        ):
            raise StoreCorruptionError("reconciliation record has unexpected fields")
        if type(document["version"]) is not int or document["version"] != 1:
            raise StoreCorruptionError("unsupported reconciliation record version")
        if document["line_key"] != line_key:
            raise StoreCorruptionError("reconciliation line key mismatch")
        _check_key(document["job_key"], "job_key")
        attempt = document["attempt"]
        if type(attempt) is not int or attempt < 1 or attempt > 1_000_000:
            raise StoreCorruptionError("reconciliation attempt is invalid")
        if document["reason"] != "uncertain_publish_error":
            raise StoreCorruptionError("reconciliation reason is invalid")
        operation = document.get("operation", "unknown")
        comment_id = document.get("comment_id")
        # An unknown legacy operation may already have dispatched a POST.
        create_uncertain = document.get(
            "create_uncertain", operation in ("unknown", "post")
        )
        if type(operation) is not str or operation not in {
            "unknown",
            "post",
            "patch",
            "delete",
        }:
            raise StoreCorruptionError("reconciliation operation is invalid")
        if comment_id is not None and (type(comment_id) is not int or comment_id < 1):
            raise StoreCorruptionError("reconciliation comment id is invalid")
        if operation in {"patch", "delete"} and comment_id is None:
            raise StoreCorruptionError("reconciliation is missing its comment id")
        if type(create_uncertain) is not bool:
            raise StoreCorruptionError("reconciliation create state is invalid")
        if "dispatch_prior_operation" in document:
            prior_operation = document["dispatch_prior_operation"]
            prior_comment_id = document["dispatch_prior_comment_id"]
            prior_create_uncertain = document["dispatch_prior_create_uncertain"]
            if type(prior_operation) is not str or prior_operation not in {
                "unknown",
                "post",
                "patch",
                "delete",
            }:
                raise StoreCorruptionError("reconciliation prior operation is invalid")
            if prior_comment_id is not None and (
                type(prior_comment_id) is not int or prior_comment_id < 1
            ):
                raise StoreCorruptionError("reconciliation prior comment id is invalid")
            if prior_operation in {"patch", "delete"} and prior_comment_id is None:
                raise StoreCorruptionError("reconciliation prior comment id is missing")
            if type(prior_create_uncertain) is not bool:
                raise StoreCorruptionError(
                    "reconciliation prior create state is invalid"
                )
        if "dispatch_verified" in document and (
            type(document["dispatch_verified"]) is not bool
            or document["dispatch_verified"] is not True
            or operation != "delete"
        ):
            raise StoreCorruptionError("reconciliation verified outcome is invalid")
        updated_at = document["updated_at"]
        if type(updated_at) is not str or _TIMESTAMP_RE.fullmatch(updated_at) is None:
            raise StoreCorruptionError("reconciliation timestamp is invalid")
        return {
            **document,
            "operation": operation,
            "comment_id": comment_id,
            "create_uncertain": create_uncertain or operation == "post",
        }

    def _load_reconciliation_unlocked(self, line_key: str) -> dict[str, object] | None:
        document = _read_json(self._reconcile_path(line_key))
        if document is None:
            return None
        return self._validate_reconciliation(document, line_key)

    def _write_reconciliation_unlocked(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        reason: str,
        operation: str = "unknown",
        comment_id: int | None = None,
        undispatched: bool = False,
    ) -> None:
        if reason != "uncertain_publish_error":
            raise StateTransitionError("invalid reconciliation reason")
        if type(attempt) is not int or attempt < 1 or attempt > 1_000_000:
            raise ValueError("attempt must be a bounded positive integer")
        if type(operation) is not str or operation not in {
            "unknown",
            "post",
            "patch",
            "delete",
        }:
            raise ValueError("operation must be unknown, post, patch or delete")
        if comment_id is not None and (type(comment_id) is not int or comment_id < 1):
            raise ValueError("comment_id must be a positive integer or None")
        if operation in {"patch", "delete"} and comment_id is None:
            raise ValueError("patch and delete reconciliation require a comment id")
        prior = self._load_reconciliation_unlocked(line_key)
        document: dict[str, object] = {
            "attempt": attempt,
            "job_key": _check_key(job_key, "job_key"),
            "line_key": _check_key(line_key, "line_key"),
            "operation": operation,
            "comment_id": comment_id,
            "reason": reason,
            "updated_at": _utc_now(),
            "version": 1,
        }
        if prior is not None and operation == "unknown" and comment_id is None:
            for field in (
                "operation",
                "comment_id",
                "create_uncertain",
                "dispatch_prior_operation",
                "dispatch_prior_comment_id",
                "dispatch_prior_create_uncertain",
                "dispatch_verified",
            ):
                if field in prior:
                    document[field] = prior[field]
        if operation == "post" or (
            prior is not None and prior["create_uncertain"] is True
        ):
            document["create_uncertain"] = True
        elif undispatched or prior is not None:
            document["create_uncertain"] = False
        if operation != "unknown":
            document["dispatch_prior_operation"] = (
                prior["operation"] if prior is not None else "unknown"
            )
            document["dispatch_prior_comment_id"] = (
                prior["comment_id"] if prior is not None else None
            )
            document["dispatch_prior_create_uncertain"] = (
                prior["create_uncertain"] if prior is not None else False
            )
        _write_json(self._reconcile_path(line_key), document)

    def _resolve_publish_target_unlocked(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        operation: str,
        comment_id: int | None,
        rejected: bool,
        validate_attempt: bool = True,
    ) -> None:
        if validate_attempt:
            self._validate_publish_attempt_unlocked(
                line_key, job_key=job_key, attempt=attempt
            )
        current = self._load_reconciliation_unlocked(line_key)
        if (
            current is None
            or current["job_key"] != job_key
            or current["attempt"] != attempt
            or current["operation"] != operation
            or not (
                current["comment_id"] == comment_id
                or (
                    operation == "post"
                    and current["comment_id"] is None
                    and type(comment_id) is int
                    and comment_id > 0
                )
            )
        ):
            raise StateTransitionError("publish outcome does not match its intent")
        prior_operation = current.get("dispatch_prior_operation", "unknown")
        prior_comment_id = current.get("dispatch_prior_comment_id")
        prior_create_uncertain = current.get("dispatch_prior_create_uncertain", False)
        if prior_create_uncertain or (rejected and prior_operation != "unknown"):
            restored = {
                key: value
                for key, value in current.items()
                if not key.startswith("dispatch_prior_") and key != "dispatch_verified"
            }
            restored["operation"] = prior_operation
            restored["comment_id"] = prior_comment_id
            restored["create_uncertain"] = prior_create_uncertain
            restored["updated_at"] = _utc_now()
            _write_json(self._reconcile_path(line_key), restored)
        else:
            self._reconcile_path(line_key).unlink(missing_ok=True)

    def record_publish_verified(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        operation: str,
        comment_id: int | None,
    ) -> None:
        """Resolve a verified remote write while retaining older POST uncertainty."""
        with self._exclusive():
            if operation == "delete":
                current_comment = _read_json(self._comment_path(line_key))
                if (
                    current_comment is not None
                    and current_comment.get("comment_id") == comment_id
                    and current_comment.get("state", "active") == "active"
                ):
                    current_comment["state"] = "deleted"
                    _write_json(self._comment_path(line_key), current_comment)
                current_reconciliation = self._load_reconciliation_unlocked(line_key)
                if (
                    current_reconciliation is not None
                    and current_reconciliation["job_key"] == job_key
                    and current_reconciliation["attempt"] == attempt
                    and current_reconciliation["operation"] == operation
                    and current_reconciliation["comment_id"] == comment_id
                ):
                    current_reconciliation["dispatch_verified"] = True
                    current_reconciliation["updated_at"] = _utc_now()
                    _write_json(self._reconcile_path(line_key), current_reconciliation)
            self._resolve_publish_target_unlocked(
                line_key,
                job_key=job_key,
                attempt=attempt,
                operation=operation,
                comment_id=comment_id,
                rejected=False,
            )

    def record_publish_rejected(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        operation: str,
        comment_id: int | None,
    ) -> None:
        """Restore prior uncertainty after GitHub definitely rejects one write."""
        with self._exclusive():
            self._resolve_publish_target_unlocked(
                line_key,
                job_key=job_key,
                attempt=attempt,
                operation=operation,
                comment_id=comment_id,
                rejected=True,
            )

    def reconciliation_required(self, line_key: str) -> bool:
        """Return whether a review line has an unverified write needing reconciliation."""
        with self._exclusive():
            return self._load_reconciliation_unlocked(line_key) is not None

    def reconciliation(self, line_key: str) -> dict[str, object] | None:
        """Return bounded metadata for an unresolved remote publication."""
        with self._exclusive():
            return self._load_reconciliation_unlocked(line_key)

    def _validate_publish_attempt_unlocked(
        self, line_key: str, *, job_key: str, attempt: int
    ) -> None:
        if type(attempt) is not int or attempt < 1 or attempt > 1_000_000:
            raise ValueError("attempt must be a bounded positive integer")
        record = self._load_job_unlocked(job_key)
        if (
            record is None
            or record.identity.line_key != line_key
            or record.state is not JobState.RUNNING
            or record.attempts != attempt
            or self._current_key(line_key) != job_key
        ):
            raise StateTransitionError(
                "publish intent does not match the running attempt"
            )

    def record_publish_intent(
        self, line_key: str, *, job_key: str, attempt: int
    ) -> Path:
        """Persist reconciliation intent before invoking the final publisher."""
        with self._exclusive():
            self._validate_publish_attempt_unlocked(
                line_key, job_key=job_key, attempt=attempt
            )
            self._write_reconciliation_unlocked(
                line_key,
                job_key=job_key,
                attempt=attempt,
                reason="uncertain_publish_error",
                undispatched=True,
            )
            return self._reconcile_path(line_key)

    def record_publish_target(
        self,
        line_key: str,
        *,
        job_key: str,
        attempt: int,
        operation: str,
        comment_id: int | None,
    ) -> None:
        """Persist the exact remote operation under the caller's publish lease."""
        if type(operation) is not str or operation not in {"post", "patch", "delete"}:
            raise ValueError("publish target operation must be post, patch or delete")
        if operation == "post" and comment_id is not None:
            raise ValueError("post publish intent cannot have a target comment id")
        with self._exclusive():
            self._validate_publish_attempt_unlocked(
                line_key, job_key=job_key, attempt=attempt
            )
            self._write_reconciliation_unlocked(
                line_key,
                job_key=job_key,
                attempt=attempt,
                reason="uncertain_publish_error",
                operation=operation,
                comment_id=comment_id,
            )

    def clear_reconciliation(self, line_key: str) -> None:
        """Clear a review line's reconciliation obligation after a verified write."""
        key = _check_key(line_key, "line_key")
        with (
            publish_lease(
                self.directory, key, timeout_seconds=self._lock_timeout_seconds
            ),
            self._exclusive(),
        ):
            try:
                self._reconcile_path(key).unlink()
            except FileNotFoundError:
                pass

    def pending_reconciliations(self) -> tuple[str, ...]:
        """List review line keys with persisted uncertain-write obligations."""
        with self._exclusive():
            try:
                paths = sorted(self._reconcile.glob("*.json"))
            except FileNotFoundError:
                return ()
            pending: list[str] = []
            for path in paths:
                document = _read_json(path)
                if document is None:
                    continue
                self._validate_reconciliation(document, path.stem)
                pending.append(path.stem)
            return tuple(pending)

    def load_job(self, job_key: str) -> JobRecord | None:
        with self._exclusive():
            return self._load_job_unlocked(job_key)

    def _load_job_unlocked(self, job_key: str) -> JobRecord | None:
        document = _read_json(self._job_path(job_key))
        if document is None:
            return None
        record = JobRecord.from_dict(document)
        if record.job_key != job_key:
            raise StoreCorruptionError("job file key does not match its identity")
        return record

    def jobs(self) -> tuple[JobRecord, ...]:
        with self._exclusive():
            return self._jobs_unlocked()

    def _jobs_unlocked(self) -> tuple[JobRecord, ...]:
        try:
            paths = sorted(self._jobs.glob("*.json"))
        except FileNotFoundError:
            return ()
        result: list[JobRecord] = []
        for path in paths:
            document = _read_json(path)
            if document is None:
                continue
            record = JobRecord.from_dict(document)
            if record.job_key != path.stem:
                raise StoreCorruptionError("job file key does not match its identity")
            result.append(record)
        return tuple(result)

    def _load_line(self, line_key: str) -> dict[str, object] | None:
        document = _read_json(self._line_path(line_key))
        if document is None:
            return None
        return _validate_line_document(document, line_key)

    def _current_key(self, line_key: str) -> str | None:
        line = self._load_line(line_key)
        if line is None:
            return None
        value = line["current_job_key"]
        return None if value is None else str(value)

    def _validate_journal(
        self, journal: dict[str, object]
    ) -> tuple[
        list[JobRecord],
        list[dict[str, object]],
        dict[str, object] | None,
        tuple[str, ...],
    ]:
        expected = {"version", "jobs", "events", "line"}
        if set(journal) not in (expected, expected | {"clear_reconciliations"}):
            raise StoreCorruptionError("journal has unexpected fields")
        if type(journal["version"]) is not int or journal["version"] != 1:
            raise StoreCorruptionError("unsupported journal version")
        raw_jobs = journal["jobs"]
        raw_events = journal["events"]
        raw_line = journal["line"]
        if type(raw_jobs) is not list or type(raw_events) is not list:
            raise StoreCorruptionError("journal jobs and events must be lists")
        jobs: list[JobRecord] = []
        for item in raw_jobs:
            record = JobRecord.from_dict(item)  # type: ignore[arg-type]
            jobs.append(record)
        events: list[dict[str, object]] = []
        for item in raw_events:
            if not isinstance(item, Mapping) or set(item) != {
                "delivery_key",
                "job_key",
                "version",
            }:
                raise StoreCorruptionError("journal event entry is invalid")
            if type(item["version"]) is not int or item["version"] != 1:
                raise StoreCorruptionError("unsupported journal event version")
            _check_key(item["delivery_key"], "delivery_key")
            _check_key(item["job_key"], "job_key")
            events.append(dict(item))
        line: dict[str, object] | None = None
        if raw_line is not None:
            if not isinstance(raw_line, Mapping):
                raise StoreCorruptionError("journal line must be an object")
            key = _check_key(raw_line.get("line_key"), "line_key")
            line = _validate_line_document(raw_line, key)
        raw_clear = journal.get("clear_reconciliations", [])
        if type(raw_clear) is not list:
            raise StoreCorruptionError("journal reconciliation clears must be a list")
        clear_reconciliations: list[str] = []
        for value in raw_clear:
            try:
                clear_reconciliations.append(_check_key(value, "line_key"))
            except StoreCorruptionError as exc:
                raise StoreCorruptionError(
                    "journal reconciliation line key is invalid"
                ) from exc
        if len(set(clear_reconciliations)) != len(clear_reconciliations):
            raise StoreCorruptionError("journal has duplicate reconciliation clears")
        return jobs, events, line, tuple(clear_reconciliations)

    def _apply_journal(
        self,
        journal: dict[str, object],
        *,
        crash_after: str | None,
    ) -> None:
        jobs, events, line, clear_reconciliations = self._validate_journal(journal)
        for record in jobs:
            _write_json(self._job_path(record.job_key), record.to_dict())
        if crash_after == "jobs":
            raise StoreInterruptedError("interrupted after job writes")
        for event_doc in events:
            key = str(event_doc["delivery_key"])
            _write_json(self._event_path(key), event_doc)
        if crash_after == "events":
            raise StoreInterruptedError("interrupted after event writes")
        if line is not None:
            key = str(line["line_key"])
            _write_json(self._line_path(key), line)
        for line_key in clear_reconciliations:
            try:
                self._reconcile_path(line_key).unlink()
            except FileNotFoundError:
                pass
        if crash_after == "line":
            raise StoreInterruptedError("interrupted after current pointer write")

    def _write_transaction(
        self,
        *,
        jobs: list[JobRecord],
        events: list[dict[str, object]],
        line: dict[str, object] | None,
        clear_reconciliations: tuple[str, ...] = (),
    ) -> None:
        journal: dict[str, object] = {
            "events": events,
            "jobs": [record.to_dict() for record in jobs],
            "line": line,
            "clear_reconciliations": list(clear_reconciliations),
            "version": 1,
        }
        _write_json(self._journal, journal)
        if self._crash_after == "journal":
            raise StoreInterruptedError("interrupted after journal write")
        self._apply_journal(journal, crash_after=self._crash_after)
        try:
            self._journal.unlink()
        except FileNotFoundError:
            pass

    def _recover_journal(self) -> None:
        journal = _read_json(self._journal)
        if journal is None:
            return
        self._apply_journal(journal, crash_after=None)
        try:
            self._journal.unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def _add_event_id(record: JobRecord, event_id: str) -> JobRecord:
        if event_id in record.event_ids:
            return record
        if len(record.event_ids) >= _MAX_EVENT_IDS:
            return record
        return replace(record, event_ids=record.event_ids + (event_id,))

    @staticmethod
    def _apply_transition(
        record: JobRecord,
        target: JobState,
        *,
        failure_code: str | None = None,
    ) -> JobRecord:
        validate_transition(record.state, target)
        code = validate_failure_code(target, failure_code)
        return replace(
            record,
            state=target,
            failure_code=code,
            updated_at=_utc_now(),
        )

    def submit(
        self, event: DeliveryEvent, policy: DeliveryPolicy, current: CurrentRefs
    ) -> tuple[JobRecord, bool]:
        """Authorize and deduplicate an event against trusted current refs.

        The latest trusted generation and binding are persisted independently of
        event deduplication. Older generations and conflicting bindings at the
        same generation are rejected even for duplicate events. Only an event
        matching ``current`` can become or stay current.
        """
        identity = authorize_delivery(event, policy)
        authorize_current_refs(current, policy)
        if current.line_key != identity.line_key:
            raise IdentityError("current refs do not match the event review line")
        is_live = current.matches(identity)
        if is_live:
            identity = replace(identity, generation=current.generation)
        job_key = identity.job_key
        delivery_key = identity.delivery_key
        line_key = identity.line_key

        with self._exclusive():
            line = self._load_line(line_key)
            stored_generation = line["generation"] if line is not None else 0
            assert type(stored_generation) is int
            stored_binding = str(line["binding_job_key"]) if line is not None else None
            if current.generation < stored_generation:
                raise StaleDeliveryError(
                    "current refs generation is older than the stored observation"
                )
            if (
                current.generation == stored_generation
                and stored_binding is not None
                and current.job_key != stored_binding
            ):
                raise StaleDeliveryError(
                    "conflicting binding at the same trusted generation"
                )

            event_doc = _read_json(self._event_path(delivery_key))
            if event_doc is not None and (
                event_doc.get("version") != 1 or event_doc.get("job_key") != job_key
            ):
                raise EventConflictError(
                    "event identity was already used for a different review"
                )
            duplicate = event_doc is not None

            current_key: str | None = (
                None
                if line is None or line["current_job_key"] is None
                else str(line["current_job_key"])
            )
            raw_superseded = [] if line is None else line["superseded_job_keys"]
            assert isinstance(raw_superseded, list)
            superseded_keys = [str(key) for key in raw_superseded]

            jobs_to_write: list[JobRecord] = []
            if current_key is not None and current_key != current.job_key:
                old_job = self._load_job_unlocked(current_key)
                if old_job is not None and old_job.state is not JobState.OBSOLETE:
                    jobs_to_write.append(
                        self._apply_transition(
                            old_job, JobState.OBSOLETE, failure_code="superseded"
                        )
                    )
                if current_key not in superseded_keys:
                    superseded_keys.append(current_key)
                    superseded_keys = superseded_keys[-_MAX_SUPERSEDED:]
                current_key = None

            existing_job = self._load_job_unlocked(job_key)
            created = existing_job is None
            conflicted_history = job_key in superseded_keys or (
                existing_job is not None and existing_job.state is JobState.OBSOLETE
            )
            must_be_obsolete = not is_live or conflicted_history
            if existing_job is None:
                now = _utc_now()
                state = JobState.OBSOLETE if must_be_obsolete else JobState.QUEUED
                failure_code = "superseded" if state is JobState.OBSOLETE else None
                record = JobRecord(
                    identity=identity,
                    state=state,
                    attempts=0,
                    recoveries=0,
                    event_ids=(identity.event_id,),
                    failure_code=failure_code,
                    created_at=now,
                    updated_at=now,
                )
            else:
                record = self._add_event_id(existing_job, identity.event_id)
                if must_be_obsolete and record.state is not JobState.OBSOLETE:
                    record = self._apply_transition(
                        record, JobState.OBSOLETE, failure_code="superseded"
                    )
            jobs_to_write.append(record)

            if is_live and not conflicted_history:
                current_key = job_key

            line_doc: dict[str, object] = {
                "binding_job_key": current.job_key,
                "current_job_key": current_key,
                "generation": current.generation,
                "line_key": line_key,
                "policy_version": identity.policy_version,
                "pr_number": identity.pr_number,
                "repository": identity.repository,
                "superseded_job_keys": superseded_keys,
                "version": 1,
            }
            events_to_write: list[dict[str, object]] = (
                []
                if duplicate
                else [{"delivery_key": delivery_key, "job_key": job_key, "version": 1}]
            )
            self._write_transaction(
                jobs=jobs_to_write, events=events_to_write, line=line_doc
            )
            return record, created

    def observe_current(self, current: CurrentRefs, policy: DeliveryPolicy) -> None:
        """Persist trusted latest refs even when no event matches them."""
        authorize_current_refs(current, policy)
        line_key = current.line_key
        with self._exclusive():
            line = self._load_line(line_key)
            generation = 0 if line is None else line["generation"]
            assert type(generation) is int
            binding = None if line is None else str(line["binding_job_key"])
            if current.generation < generation:
                raise StaleDeliveryError(
                    "current refs generation is older than stored observation"
                )
            if current.generation == generation and binding not in (
                None,
                current.job_key,
            ):
                raise StaleDeliveryError(
                    "conflicting binding at the same trusted generation"
                )

            old_key = None if line is None else line["current_job_key"]
            jobs: list[JobRecord] = []
            raw_superseded = [] if line is None else line["superseded_job_keys"]
            if type(raw_superseded) is not list:
                raise StoreCorruptionError("superseded_job_keys must be a list")
            superseded = [] if line is None else [str(key) for key in raw_superseded]
            if old_key is not None and old_key != current.job_key:
                old_record = self._load_job_unlocked(str(old_key))
                if old_record is not None and old_record.state is not JobState.OBSOLETE:
                    jobs.append(
                        self._apply_transition(
                            old_record, JobState.OBSOLETE, failure_code="superseded"
                        )
                    )
                if str(old_key) not in superseded:
                    superseded.append(str(old_key))
                    superseded = superseded[-_MAX_SUPERSEDED:]

            known = self._load_job_unlocked(current.job_key)
            current_key = (
                current.job_key
                if known is not None
                and known.state is not JobState.OBSOLETE
                and current.job_key not in superseded
                else None
            )
            line_doc: dict[str, object] = {
                "binding_job_key": current.job_key,
                "current_job_key": current_key,
                "generation": current.generation,
                "line_key": line_key,
                "policy_version": current.policy_version,
                "pr_number": current.pr_number,
                "repository": current.repository,
                "superseded_job_keys": superseded,
                "version": 1,
            }
            self._write_transaction(jobs=jobs, events=[], line=line_doc)

    @staticmethod
    def _line_key_for(repository: str, pr_number: int, policy_version: str) -> str:
        return canonical_digest(
            {
                "policy_version": validate_policy_version(policy_version),
                "pr_number": validate_pr_number(pr_number),
                "repository": validate_repository(repository),
                "version": 1,
            }
        )

    def current_job(
        self, repository: str, pr_number: int, policy_version: str
    ) -> JobRecord | None:
        line_key = self._line_key_for(repository, pr_number, policy_version)
        with self._exclusive():
            line = self._load_line(line_key)
            if line is None or line["current_job_key"] is None:
                return None
            key = str(line["current_job_key"])
            record = self._load_job_unlocked(key)
            if (
                record is None
                or record.identity.line_key != line_key
                or record.job_key != line["binding_job_key"]
            ):
                raise StoreCorruptionError(
                    "current job does not match its trusted binding"
                )
            if record.state is JobState.OBSOLETE:
                raise StoreCorruptionError("current job is obsolete")
            return record

    def find_binding(
        self,
        *,
        repository: str,
        pr_number: int,
        policy_version: str,
        base_sha: str,
        head_sha: str,
        ticket_digest: str,
        plan_digest: str,
    ) -> JobRecord | None:
        """Return the latest trusted line-indexed job matching an exact binding.

        Only jobs indexed as the line's current binding or in its superseded
        history are considered, so unverified or delayed events that never
        matched live PR refs cannot authorize replay.
        """
        line_key = self._line_key_for(repository, pr_number, policy_version)
        with self._exclusive():
            line = self._load_line(line_key)
            if line is None:
                return None
            raw_superseded = line["superseded_job_keys"]
            assert isinstance(raw_superseded, list)
            candidate_keys = {str(line["binding_job_key"])} | {
                str(key) for key in raw_superseded
            }
            best: JobRecord | None = None
            for key in candidate_keys:
                record = self._load_job_unlocked(key)
                if record is None:
                    continue
                ident = record.identity
                if (
                    ident.line_key == line_key
                    and ident.repository == repository
                    and ident.pr_number == pr_number
                    and ident.policy_version == policy_version
                    and ident.base_sha == base_sha
                    and ident.head_sha == head_sha
                    and ident.ticket_digest == ticket_digest
                    and ident.plan_digest == plan_digest
                ):
                    if best is None or ident.generation > best.identity.generation:
                        best = record
            return best

    def next_generation(self, refs: CurrentRefs, policy: DeliveryPolicy) -> int:
        """Reuse a line generation for unchanged refs, otherwise advance it."""
        authorize_current_refs(refs, policy)
        with self._exclusive():
            line = self._load_line(refs.line_key)
            if line is None:
                return 1
            generation = line["generation"]
            binding = line["binding_job_key"]
            if type(generation) is not int or type(binding) is not str:
                raise StoreCorruptionError("review line binding is malformed")
            observed = replace(refs, generation=generation)
            if observed.job_key == binding:
                known = self._load_job_unlocked(binding)
                superseded = line["superseded_job_keys"]
                assert isinstance(superseded, list)
                if binding in superseded or (
                    known is not None and known.state is JobState.OBSOLETE
                ):
                    return generation + 1
            return generation if observed.job_key == binding else generation + 1

    def _claim_record(self, record: JobRecord) -> JobRecord:
        if record.state is not JobState.QUEUED:
            raise JobClaimError(f"job is {record.state.value}, not queued")
        if self._current_key(record.identity.line_key) != record.job_key:
            raise JobClaimError("job is obsolete and cannot be claimed")
        updated = replace(
            self._apply_transition(record, JobState.RUNNING),
            attempts=record.attempts + 1,
        )
        self._write_transaction(jobs=[updated], events=[], line=None)
        return updated

    def claim(self, job_key: str) -> JobRecord:
        """Atomically claim one queued job; concurrent duplicate claims fail."""
        with self._exclusive():
            record = self._load_job_unlocked(job_key)
            if record is None:
                raise JobClaimError("job does not exist")
            return self._claim_record(record)

    def claim_current(
        self, repository: str, pr_number: int, policy_version: str
    ) -> JobRecord:
        """Atomically resolve and claim the current queued job for a review line."""
        line_key = self._line_key_for(repository, pr_number, policy_version)
        with self._exclusive():
            current_key = self._current_key(line_key)
            if current_key is None:
                raise JobClaimError("no current job for this review line")
            record = self._load_job_unlocked(current_key)
            if record is None:
                raise StoreCorruptionError("current job is missing")
            return self._claim_record(record)

    def transition(
        self,
        job_key: str,
        target: JobState,
        *,
        failure_code: str | None = None,
        expected_attempt: int | None = None,
        uncertain_operation: str = "unknown",
        uncertain_comment_id: int | None = None,
    ) -> JobRecord:
        """Validate and persist a lifecycle transition."""
        if target is JobState.OBSOLETE:
            return self.mark_obsolete(job_key, code=failure_code or "superseded")
        with self._exclusive():
            record = self._load_job_unlocked(job_key)
            if record is None:
                raise JobClaimError("job does not exist")
            if self._current_key(record.identity.line_key) != job_key:
                raise StateTransitionError("obsolete job cannot become current")
            if record.state is JobState.RUNNING and (
                type(expected_attempt) is not int or expected_attempt != record.attempts
            ):
                raise StateTransitionError("claim attempt is stale or unspecified")
            updated = self._apply_transition(record, target, failure_code=failure_code)
            if target is JobState.RUNNING:
                updated = replace(updated, attempts=record.attempts + 1)
            # Persist the reconciliation obligation before updating the job
            # record so a crash mid-transition never drops an uncertain write.
            if failure_code == "uncertain_publish_error":
                self._write_reconciliation_unlocked(
                    record.identity.line_key,
                    job_key=record.job_key,
                    attempt=updated.attempts,
                    reason=failure_code,
                    operation=uncertain_operation,
                    comment_id=uncertain_comment_id,
                )
            self._write_transaction(
                jobs=[updated],
                events=[],
                line=None,
                clear_reconciliations=(record.identity.line_key,)
                if target is JobState.COMPLETE
                else (),
            )
            return updated

    def mark_obsolete(self, job_key: str, *, code: str = "superseded") -> JobRecord:
        """Obsolete a job, retaining generation with no current pointer if needed."""
        with self._exclusive():
            record = self._load_job_unlocked(job_key)
            if record is None:
                raise JobClaimError("job does not exist")
            if record.state is JobState.OBSOLETE:
                return record
            updated = self._apply_transition(
                record, JobState.OBSOLETE, failure_code=code
            )
            line = self._load_line(record.identity.line_key)
            if line is None:
                self._write_transaction(jobs=[updated], events=[], line=None)
                return updated
            raw_superseded = line["superseded_job_keys"]
            assert isinstance(raw_superseded, list)
            superseded = [str(key) for key in raw_superseded]
            if job_key not in superseded:
                superseded.append(job_key)
                superseded = superseded[-_MAX_SUPERSEDED:]
            new_line = dict(line)
            if line["current_job_key"] == job_key:
                new_line["current_job_key"] = None
            new_line["superseded_job_keys"] = superseded
            self._write_transaction(jobs=[updated], events=[], line=new_line)
            return updated

    def reopen(self) -> tuple[JobRecord, ...]:
        """Reopen persisted state after interruption and requeue running work.

        A running job that is still current is returned to ``queued`` with its
        recovery count incremented. A running job that was superseded while
        executing is marked ``obsolete``. A line with no current pointer is
        valid and stays without a current job. Any surviving publisher child
        for a running job or pending reconciliation is waited on and its prior
        fence is revoked before recovery completes.
        """
        with self.worker_lease():
            with self._exclusive():
                initial_records = self._jobs_unlocked()
                affected_lines = {
                    record.identity.line_key
                    for record in initial_records
                    if record.state is JobState.RUNNING
                }
                if self._reconcile.is_dir():
                    for path in self._reconcile.glob("*.json"):
                        document = _read_json(path)
                        if document is None:
                            continue
                        self._validate_reconciliation(document, path.stem)
                        affected_lines.add(path.stem)
            with ExitStack() as stack:
                for line_key in sorted(affected_lines):
                    stack.enter_context(
                        publish_lease(
                            self.directory,
                            line_key,
                            timeout_seconds=self._lock_timeout_seconds,
                        )
                    )
                with self._exclusive():
                    records = self._jobs_unlocked()
                    for path in sorted(self._lines.glob("*.json")):
                        line_key = path.stem
                        line = _validate_line_document(_read_json(path), line_key)
                        current_key = line["current_job_key"]
                        if current_key is None:
                            continue
                        current = self._load_job_unlocked(str(current_key))
                        if (
                            current is None
                            or current.state is JobState.OBSOLETE
                            or current.identity.line_key != line_key
                            or current.job_key != line["binding_job_key"]
                        ):
                            raise StoreCorruptionError(
                                "review line points to a missing, obsolete or mismatched job"
                            )
                    for line_key in sorted(affected_lines):
                        self._revoke_publish_lease_unlocked(line_key)
                    recovered: list[JobRecord] = []
                    for record in records:
                        if record.state is not JobState.RUNNING:
                            continue
                        is_current = (
                            self._current_key(record.identity.line_key)
                            == record.job_key
                        )
                        if is_current:
                            updated = replace(
                                self._apply_transition(record, JobState.QUEUED),
                                recoveries=record.recoveries + 1,
                            )
                            recovered.append(updated)
                        else:
                            updated = self._apply_transition(
                                record, JobState.OBSOLETE, failure_code="superseded"
                            )
                        self._write_transaction(jobs=[updated], events=[], line=None)
                    return tuple(recovered)
