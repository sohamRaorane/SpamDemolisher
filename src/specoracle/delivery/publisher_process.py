"""Isolated process boundary for GitHub write credentials."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from .identity import DeliveryPolicy, JobIdentity
from .publisher import (
    GitHubPublisher,
    PublishError,
    PublishResult,
    StalePublishError,
    UncertainPublishError,
)
from .store import (
    JobStore,
    PublishLeaseError,
    StoreLockError,
    publish_lease,
    verify_publish_fence,
)


class PublisherProcessError(RuntimeError):
    """The isolated publisher process did not complete safely."""


class GitHubPublisherProcess:
    """Send bounded evidence to a child that alone reads write credentials."""

    def __init__(
        self,
        policy: DeliveryPolicy,
        *,
        repository_root: Path,
        state_dir: Path,
        lock_timeout_seconds: float = 5.0,
    ) -> None:
        if (
            type(lock_timeout_seconds) not in (int, float)
            or not 0 < lock_timeout_seconds <= 30.0
        ):
            raise ValueError("lock_timeout_seconds must be in (0, 30]")
        self.policy = policy
        self.repository_root = Path(repository_root).resolve(strict=True)
        self.state_dir = Path(state_dir).resolve()
        self.lock_timeout_seconds = float(lock_timeout_seconds)

    def publish(
        self,
        identity: JobIdentity,
        fields: Mapping[str, object],
        *,
        current_ticket_digest: Callable[[], str],
        current_plan_digest: Callable[[], str],
        before_write: Callable[[str, int | None], None] | None = None,
        after_write: Callable[[str, int | None], None] | None = None,
        on_rejected: Callable[[str, int | None], None] | None = None,
        on_created: Callable[[int], None] | None = None,
        fence: int | None = None,
        attempt: int | None = None,
        allow_create: bool = True,
        retire_matching: bool = False,
        retire_comment_id: int | None = None,
        target_comment_id: int | None = None,
    ) -> PublishResult:
        del (
            current_ticket_digest,
            current_plan_digest,
            before_write,
            after_write,
            on_rejected,
            on_created,
        )
        if type(fence) is not int or fence < 1:
            raise PublisherProcessError("publication lease fence is required")
        if (
            type(allow_create) is not bool
            or type(retire_matching) is not bool
            or (
                retire_comment_id is not None
                and (type(retire_comment_id) is not int or retire_comment_id < 1)
            )
            or (
                target_comment_id is not None
                and (type(target_comment_id) is not int or target_comment_id < 1)
            )
        ):
            raise PublisherProcessError("publisher retirement options are invalid")
        if attempt is None:
            # Existing callers pass only the fence. The child still verifies the
            # fence and the store checks this attempt when recording the target.
            store = JobStore(
                self.state_dir, lock_timeout_seconds=self.lock_timeout_seconds
            )
            try:
                record = store.load_job(identity.job_key)
            except StoreLockError:
                raise UncertainPublishError("publication lease is busy") from None
            if record is None:
                raise UncertainPublishError("publication lease is stale or revoked")
            attempt = record.attempts
        if type(attempt) is not int or not 1 <= attempt <= 1_000_000:
            raise PublisherProcessError("publication lease attempt is invalid")
        request = json.dumps(
            {
                "fields": dict(fields),
                "identity": identity.to_dict(),
                "lease": {
                    "allow_create": allow_create,
                    "attempt": attempt,
                    "fence": fence,
                    "retire_matching": retire_matching,
                    "retire_comment_id": retire_comment_id,
                    "target_comment_id": target_comment_id,
                    "state_dir": str(self.state_dir),
                    "timeout_seconds": self.lock_timeout_seconds,
                },
            },
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(request) > 16_384:
            raise PublisherProcessError("publisher request exceeds the size limit")
        try:
            env = {"PATH": os.environ.get("PATH", "")}
            for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
                if name in os.environ:
                    env[name] = os.environ[name]
            env["PYTHONPATH"] = str(self.repository_root / "src")
            env["PYTHONNOUSERSITE"] = "1"
            for name in ("SPECORACLE_TOKEN_PROVIDER", "SPECORACLE_GITHUB_LOGIN"):
                if name in os.environ:
                    env[name] = os.environ[name]
            result = subprocess.run(
                [sys.executable, "-m", "specoracle.delivery.publisher_process"],
                cwd=self.repository_root,
                input=request,
                capture_output=True,
                timeout=max(30.0, self.lock_timeout_seconds + 15.0),
                check=False,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise UncertainPublishError(
                "publisher process timed out; remote comment may need reconciliation"
            ) from None
        except (OSError, subprocess.SubprocessError):
            raise PublisherProcessError("publisher process could not run") from None
        if result.returncode != 0 or len(result.stdout) > 1024:
            raise PublisherProcessError("publisher process failed")
        try:
            payload = json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise PublisherProcessError("publisher response was malformed") from None
        if type(payload) is not dict:
            raise PublisherProcessError("publisher response was malformed")
        error = payload.get("error")
        if error is not None and type(error) is not str:
            raise PublisherProcessError("publisher response was malformed")
        if error == "stale":
            code = payload.get("code")
            if type(code) is not str or code not in {"head_changed", "ticket_changed"}:
                raise PublisherProcessError("publisher response was malformed")
            raise StalePublishError(code)
        if error in {"uncertain", "stale_lease", "lease_busy"}:
            code = payload.get("code")
            if code != "uncertain_publish_error":
                raise PublisherProcessError("publisher response was malformed")
            if error == "stale_lease":
                message = "publication lease is stale or revoked"
            elif error == "lease_busy":
                message = "publication lease is busy"
            else:
                message = "publisher write outcome could not be verified"
            operation = payload.get("operation", "unknown")
            comment_id = payload.get("comment_id")
            if (
                type(operation) is not str
                or operation
                not in {
                    "unknown",
                    "post",
                    "patch",
                    "delete",
                }
                or (
                    comment_id is not None
                    and (type(comment_id) is not int or comment_id < 1)
                )
            ):
                raise PublisherProcessError("publisher response was malformed")
            raise UncertainPublishError(
                message,
                code=code,
                operation=operation,
                comment_id=comment_id,
            )
        if error == "publish_failed" and set(payload) == {"error"}:
            raise PublishError("publisher process failed")
        if error is not None:
            raise PublisherProcessError("publisher process failed")
        if (
            set(payload) != {"comment_id", "updated"}
            or type(payload["comment_id"]) is not int
            or type(payload["updated"]) is not bool
        ):
            raise PublisherProcessError("publisher response was malformed")
        return PublishResult(payload["comment_id"], payload["updated"])


def _approved_policy() -> DeliveryPolicy:
    from evals.phase5_github_delivery import (
        APPROVED_PLAN_DIGEST,
        APPROVED_TICKET_DIGEST,
        DEFAULT_PR,
        DEFAULT_REPOSITORY,
        POLICY_VERSION,
    )

    return DeliveryPolicy(
        frozenset({DEFAULT_REPOSITORY}),
        approved_pull_requests=frozenset({(DEFAULT_REPOSITORY, DEFAULT_PR)}),
        approved_policy_versions=frozenset({POLICY_VERSION}),
        approved_ticket_digests=frozenset({APPROVED_TICKET_DIGEST}),
        approved_plan_digests=frozenset({APPROVED_PLAN_DIGEST}),
    )


def _read_token() -> str:
    """Ask the isolated publisher process's trusted secret helper for a token."""
    raw = os.environ.get("SPECORACLE_TOKEN_PROVIDER", "")
    if len(raw) > 4096:
        raise ValueError("token provider configuration is oversized")
    try:
        argv = json.loads(raw)
    except ValueError:
        raise ValueError("token provider configuration is invalid") from None
    if (
        type(argv) is not list
        or not argv
        or len(argv) > 16
        or any(type(arg) is not str or not arg or "\x00" in arg for arg in argv)
    ):
        raise ValueError("token provider configuration is invalid")
    env = {"PATH": os.environ.get("PATH", "")}
    for name in (
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
    ):
        if name in os.environ:
            env[name] = os.environ[name]
    try:
        result = subprocess.run(
            argv,
            capture_output=True,
            timeout=15,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("token provider did not run") from None
    if result.returncode != 0 or len(result.stdout) > 4096:
        raise ValueError("token provider did not return a credential")
    try:
        token = result.stdout.decode("ascii").strip()
    except UnicodeError:
        raise ValueError("token provider returned invalid data") from None
    if not token or re.search(r"[\r\n\x00]", token):
        raise ValueError("token provider returned invalid data")
    return token


def _live_approved_input_digests(
    identity: JobIdentity, repository_root: Path
) -> tuple[str, str]:
    from evals.phase5_github_delivery import _approved_inputs_at_base
    from .github import GitHubFetcher

    metadata = GitHubFetcher(_approved_policy()).fetch_pr(
        identity.repository, identity.pr_number
    )
    return _approved_inputs_at_base(repository_root, metadata.base_sha)


def _check_fence_or_raise(
    state_dir: Path, line_key: str, expected_fence: int, expected_job_key: str
) -> None:
    try:
        verify_publish_fence(
            state_dir,
            line_key,
            expected_fence=expected_fence,
            expected_job_key=expected_job_key,
        )
    except PublishLeaseError:
        raise UncertainPublishError(
            "publication lease is stale or revoked", code="uncertain_publish_error"
        ) from None


def _run_child() -> int:
    request = sys.stdin.buffer.read(16_385)
    if len(request) > 16_384:
        return 2
    try:
        payload = json.loads(request.decode("utf-8"))
        if type(payload) is not dict or set(payload) != {"fields", "identity", "lease"}:
            return 2
        identity = JobIdentity.from_dict(payload["identity"])
        fields = payload["fields"]
        lease = payload["lease"]
        if type(fields) is not dict or type(lease) is not dict:
            return 2
        if set(lease) != {
            "allow_create",
            "attempt",
            "fence",
            "retire_matching",
            "retire_comment_id",
            "target_comment_id",
            "state_dir",
            "timeout_seconds",
        }:
            return 2
        allow_create = lease["allow_create"]
        attempt = lease["attempt"]
        retire_matching = lease["retire_matching"]
        retire_comment_id = lease["retire_comment_id"]
        target_comment_id = lease["target_comment_id"]
        fence = lease["fence"]
        state_dir_raw = lease["state_dir"]
        timeout_seconds = lease["timeout_seconds"]
        if (
            type(fence) is not int
            or fence < 1
            or type(attempt) is not int
            or not 1 <= attempt <= 1_000_000
            or type(allow_create) is not bool
            or type(retire_matching) is not bool
            or (
                retire_comment_id is not None
                and (type(retire_comment_id) is not int or retire_comment_id < 1)
            )
            or (
                target_comment_id is not None
                and (type(target_comment_id) is not int or target_comment_id < 1)
            )
            or type(state_dir_raw) is not str
            or not state_dir_raw
            or "\x00" in state_dir_raw
            or type(timeout_seconds) not in (int, float)
            or not 0 < timeout_seconds <= 30.0
        ):
            return 2
        state_dir = Path(state_dir_raw)
        if not state_dir.is_dir():
            return 2
        with publish_lease(
            state_dir, identity.line_key, timeout_seconds=float(timeout_seconds)
        ):
            verify_publish_fence(
                state_dir,
                identity.line_key,
                expected_fence=fence,
                expected_job_key=identity.job_key,
            )
            token = _read_token()
            login = os.environ.get("SPECORACLE_GITHUB_LOGIN", "")
            root = Path.cwd()
            publisher = GitHubPublisher(_approved_policy(), login)
            store = JobStore(state_dir, lock_timeout_seconds=float(timeout_seconds))

            def before_write(operation: str, comment_id: int | None) -> None:
                _check_fence_or_raise(
                    state_dir, identity.line_key, fence, identity.job_key
                )
                store.record_publish_target(
                    identity.line_key,
                    job_key=identity.job_key,
                    attempt=attempt,
                    operation=operation,
                    comment_id=comment_id,
                )

            def after_write(operation: str, comment_id: int | None) -> None:
                store.record_publish_verified(
                    identity.line_key,
                    job_key=identity.job_key,
                    attempt=attempt,
                    operation=operation,
                    comment_id=comment_id,
                )

            def on_rejected(operation: str, comment_id: int | None) -> None:
                store.record_publish_rejected(
                    identity.line_key,
                    job_key=identity.job_key,
                    attempt=attempt,
                    operation=operation,
                    comment_id=comment_id,
                )

            def on_created(comment_id: int) -> None:
                store.save_current_comment_id(
                    identity.line_key,
                    job_key=identity.job_key,
                    attempt=attempt,
                    comment_id=comment_id,
                )

            result = publisher.publish(
                identity,
                fields,
                token,
                current_ticket_digest=lambda: _live_approved_input_digests(
                    identity, root
                )[0],
                current_plan_digest=lambda: _live_approved_input_digests(
                    identity, root
                )[1],
                before_write=before_write,
                after_write=after_write,
                on_rejected=on_rejected,
                on_created=on_created,
                allow_create=allow_create,
                retire_matching=retire_matching,
                retire_comment_id=retire_comment_id,
                target_comment_id=target_comment_id,
            )
    except StoreLockError:
        sys.stdout.write(
            json.dumps({"error": "lease_busy", "code": "uncertain_publish_error"})
        )
        return 0
    except PublishLeaseError:
        sys.stdout.write(
            json.dumps({"error": "stale_lease", "code": "uncertain_publish_error"})
        )
        return 0
    except StalePublishError as exc:
        sys.stdout.write(json.dumps({"error": "stale", "code": exc.code}))
        return 0
    except UncertainPublishError as exc:
        sys.stdout.write(
            json.dumps(
                {
                    "code": exc.code,
                    "comment_id": exc.comment_id,
                    "error": "uncertain",
                    "operation": exc.operation,
                }
            )
        )
        return 0
    except PublishError:
        sys.stdout.write(json.dumps({"error": "publish_failed"}))
        return 0
    except Exception:
        return 1
    sys.stdout.write(
        json.dumps({"comment_id": result.comment_id, "updated": result.updated})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_child())
