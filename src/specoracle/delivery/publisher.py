"""Minimal GitHub issue-comment publisher for sanitized review summaries."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .github import (
    API_BASE,
    GitHubFetcher,
    HttpResponse,
    HttpTransport,
    UrllibTransport,
    _parse_json,
    _require_status,
)
from .identity import DeliveryPolicy, JobIdentity, validate_ticket_digest

_MARKER_RE = re.compile(r"<!-- specoracle:([0-9a-f]{64}):([0-9a-f]{64}) -->")
_ALLOWED_FIELDS = frozenset(
    {
        "status",
        "checked_revision",
        "scope",
        "summary",
        "unresolved_requirements",
        "strongest_example",
        "mutation_counts",
        "replay",
        "tests",
        "limitations",
    }
)
_MAX_SUMMARY_BYTES = 8192
_MAX_LINES = 100
_MAX_COMMENT_PAGES = 10
_REPLAY_RE = re.compile(
    r"python -m evals\.phase5_github_delivery --replay "
    r"[0-9a-f]{40} [0-9a-f]{40} --state-dir STATE_DIR"
)
_REQUIRED_FIELDS = frozenset(
    {
        "status",
        "checked_revision",
        "scope",
        "summary",
        "unresolved_requirements",
        "strongest_example",
        "mutation_counts",
        "replay",
        "tests",
        "limitations",
    }
)


class PublishError(ValueError):
    """A comment could not safely be published; review evidence is unchanged."""


class StalePublishError(PublishError):
    """Trusted current review inputs changed before a write."""

    def __init__(self, code: str) -> None:
        if code not in {"head_changed", "ticket_changed"}:
            raise ValueError("invalid stale publication code")
        self.code = code
        super().__init__("review inputs changed before publication")


class UncertainPublishError(PublishError):
    """A write succeeded or may have succeeded, but remote state is unverified."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "uncertain_publish_error",
        operation: str = "unknown",
        comment_id: int | None = None,
    ) -> None:
        if code != "uncertain_publish_error":
            raise ValueError("invalid uncertain publication code")
        if operation not in {"unknown", "post", "patch", "delete"}:
            raise ValueError("invalid uncertain publication operation")
        if comment_id is not None and (type(comment_id) is not int or comment_id < 1):
            raise ValueError("invalid uncertain publication comment id")
        self.code = code
        self.operation = operation
        self.comment_id = comment_id
        super().__init__(message)


def format_replay_command(identity: JobIdentity) -> str:
    """Return the bounded local replay placeholder bound to an exact job."""
    return (
        "python -m evals.phase5_github_delivery --replay "
        f"{identity.base_sha} {identity.head_sha} --state-dir STATE_DIR"
    )


@dataclass(frozen=True)
class PublishResult:
    comment_id: int
    updated: bool


def _clean(value: object, limit: int = 2000) -> str:
    if type(value) is not str:
        raise PublishError("invalid summary field")
    value = value.replace("\r", " ").replace("\n", " ").replace("\x00", "")
    value = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", value)
    value = value.replace("<", "&lt;").replace(">", "&gt;")
    value = re.sub(r"(?i)(https?://|www\.)", "[link removed] ", value)
    value = re.sub(r"[\\`*_{}\[\]()#+.!|~>-]", " ", value)
    value = re.sub(r"(?<!\w)@(?=\w)", "＠", value)
    return value.encode("utf-8")[:limit].decode("utf-8", "ignore")


def render_summary(identity: JobIdentity, fields: Mapping[str, object]) -> str:
    """Render an allowlisted, bounded Markdown summary with a stable marker."""
    if not isinstance(fields, Mapping) or set(fields) - _ALLOWED_FIELDS:
        raise PublishError("summary contains unsupported fields")
    if "checked_revision" in fields and fields["checked_revision"] != identity.head_sha:
        raise PublishError("checked revision does not match the bound job head")
    if "status" in fields and fields["status"] not in {
        "PASS",
        "WARN",
        "FAIL",
        "INCOMPLETE",
        "DRY RUN",
    }:
        raise PublishError("unsupported review status")
    marker = f"<!-- specoracle:{identity.line_key}:{identity.job_key} -->"
    lines = [
        marker,
        "## SpecOracle review",
        "- **Reviewed binding:** "
        f"base `{identity.base_sha}`; head `{identity.head_sha}`; "
        f"ticket `{identity.ticket_digest}`; plan `{identity.plan_digest}`; "
        f"policy `{identity.policy_version}`; generation `{identity.generation}`",
        "- **Applicability:** Applies only to exact reviewed revision "
        f"`{identity.head_sha}` (base `{identity.base_sha}`, "
        f"generation `{identity.generation}`); do not treat as current if PR "
        "refs or approved inputs have changed.",
    ]
    for key in (
        "status",
        "checked_revision",
        "scope",
        "summary",
        "unresolved_requirements",
        "strongest_example",
        "mutation_counts",
        "replay",
        "tests",
        "limitations",
    ):
        if key not in fields:
            continue
        if key == "replay":
            replay = fields[key]
            expected_replay = format_replay_command(identity)
            if (
                type(replay) is not str
                or _REPLAY_RE.fullmatch(replay) is None
                or replay != expected_replay
            ):
                raise PublishError("replay command is not a bound local replay")
            lines.append(f"- **Replay:** `{replay}`")
            continue
        value = _clean(fields[key], limit=512)
        label = key.replace("_", " ").title()
        lines.append(f"- **{label}:** {value}")
    rendered = "\n".join(lines)
    if len(rendered.encode("utf-8")) > _MAX_SUMMARY_BYTES or len(lines) > _MAX_LINES:
        raise PublishError("summary exceeded the safe output bound")
    return rendered


class GitHubPublisher:
    """Publisher that accepts a token only at the publishing call boundary."""

    def __init__(
        self,
        policy: DeliveryPolicy,
        publisher_login: str,
        transport: HttpTransport | None = None,
    ) -> None:
        if type(policy) is not DeliveryPolicy:
            raise TypeError("policy must be a DeliveryPolicy")
        if type(publisher_login) is not str or not re.fullmatch(
            r"[A-Za-z0-9-]{1,39}", publisher_login
        ):
            raise ValueError("publisher_login must be a canonical GitHub login")
        self.policy = policy
        self.publisher_login = publisher_login
        self.transport = transport if transport is not None else UrllibTransport()
        self._publish_lock = threading.Lock()

    def publish(
        self,
        identity: JobIdentity,
        fields: Mapping[str, object],
        token: str,
        *,
        current_ticket_digest: Callable[[], str],
        current_plan_digest: Callable[[], str],
        before_write: Callable[[str, int | None], None] | None = None,
        after_write: Callable[[str, int | None], None] | None = None,
        on_rejected: Callable[[str, int | None], None] | None = None,
        on_created: Callable[[int], None] | None = None,
        allow_create: bool = True,
        retire_matching: bool = False,
        retire_comment_id: int | None = None,
        target_comment_id: int | None = None,
    ) -> PublishResult:
        """Publish a summary with an optional journal hook before each write.

        The hook receives the lowercase HTTP method and the target comment ID,
        which is None for POST. A hook failure aborts the write.
        Recovery must keep creation disabled for an unresolved POST. Replacing
        a retired comment requires an exact target and explicit create permission.
        """
        with self._publish_lock:
            return self._publish(
                identity,
                fields,
                token,
                current_ticket_digest=current_ticket_digest,
                current_plan_digest=current_plan_digest,
                before_write=before_write,
                after_write=after_write,
                on_rejected=on_rejected,
                on_created=on_created,
                allow_create=allow_create,
                retire_matching=retire_matching,
                retire_comment_id=retire_comment_id,
                target_comment_id=target_comment_id,
            )

    def _publish(
        self,
        identity: JobIdentity,
        fields: Mapping[str, object],
        token: str,
        *,
        current_ticket_digest: Callable[[], str],
        current_plan_digest: Callable[[], str],
        before_write: Callable[[str, int | None], None] | None = None,
        after_write: Callable[[str, int | None], None] | None = None,
        on_rejected: Callable[[str, int | None], None] | None = None,
        on_created: Callable[[int], None] | None = None,
        allow_create: bool = True,
        retire_matching: bool = False,
        retire_comment_id: int | None = None,
        target_comment_id: int | None = None,
    ) -> PublishResult:
        if not self.policy.authorizes_inputs(
            identity.repository,
            identity.pr_number,
            identity.policy_version,
            identity.ticket_digest,
            identity.plan_digest,
        ):
            raise PublishError("pull request or policy version is not approved")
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
            raise PublishError("comment creation policy is invalid")
        self._verify_current_inputs(
            identity, current_ticket_digest, current_plan_digest
        )
        if type(token) is not str or not token or "\n" in token or "\r" in token:
            raise PublishError("publish credential unavailable")
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "specoracle-delivery/1",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            user_response = self.transport.request("GET", f"{API_BASE}/user", headers)
            _require_status(user_response, frozenset({200}))
            user = _parse_json(user_response.body)
        except Exception:
            raise PublishError("could not verify publisher account") from None
        if type(user) is not dict or user.get("login") != self.publisher_login:
            raise PublishError("publisher credential identity mismatch")
        if not _REQUIRED_FIELDS <= set(fields):
            raise PublishError("summary is missing required evidence fields")
        body = render_summary(identity, fields)
        issue_url = (
            f"{API_BASE}/repos/{identity.repository}/issues/{identity.pr_number}"
        )
        url = f"{issue_url}/comments"
        matches = self._matching_comment_ids(identity, url, headers)
        if len(matches) > 1 and not retire_matching:
            raise PublishError("duplicate summary comments detected")
        if target_comment_id is not None and target_comment_id not in matches:
            if self._verify_comment_target(
                identity, issue_url, headers, target_comment_id
            ):
                matches.add(target_comment_id)

        self._verify_current_inputs(
            identity, current_ticket_digest, current_plan_digest
        )
        retire_ids = (
            sorted(matches.difference({retire_comment_id})) if retire_matching else []
        )
        # Record the known in-flight target first so another cleanup write
        # cannot displace it in the caller's journal before it is retired.
        if retire_comment_id is not None:
            retire_ids.insert(0, retire_comment_id)
        for comment_id in retire_ids:
            self._retire_comment(
                identity,
                issue_url,
                headers,
                comment_id,
                before_write,
                after_write,
                listed=comment_id in matches,
            )
        if retire_ids:
            self._verify_current_inputs(
                identity, current_ticket_digest, current_plan_digest
            )

        remaining = matches.difference(retire_ids)
        payload = json.dumps({"body": body}).encode()
        if remaining:
            comment_id = (
                target_comment_id if target_comment_id in remaining else remaining.pop()
            )
            self._write_comment(
                "patch",
                self._comment_url(identity, comment_id),
                headers,
                payload,
                before_write,
                comment_id,
                on_rejected,
                expected_status=200,
            )
            updated = True
        else:
            if not allow_create or (retire_matching and retire_comment_id is None):
                raise UncertainPublishError(
                    "comment creation is disabled while an earlier write is unresolved",
                    operation="post",
                )
            response = self._write_comment(
                "post",
                url,
                headers,
                payload,
                before_write,
                None,
                on_rejected,
                expected_status=201,
            )
            try:
                created = _parse_json(response.body)
                if type(created) is not dict:
                    raise ValueError("invalid comment response")
                created_id = created.get("id")
                if type(created_id) is not int or created_id < 1:
                    raise ValueError("invalid comment id")
            except Exception:
                raise UncertainPublishError(
                    "comment creation response could not be verified after publication",
                    operation="post",
                ) from None
            comment_id = created_id
            updated = False
            if on_created is not None:
                on_created(comment_id)
        self._verify_after_write(
            identity,
            headers,
            comment_id,
            current_ticket_digest,
            current_plan_digest,
            before_write,
        )
        return PublishResult(comment_id, updated)

    def _verify_current_inputs(
        self,
        identity: JobIdentity,
        current_ticket_digest: Callable[[], str],
        current_plan_digest: Callable[[], str],
    ) -> None:
        try:
            ticket = validate_ticket_digest(current_ticket_digest())
            plan = validate_ticket_digest(current_plan_digest())
            current = GitHubFetcher(self.policy, self.transport).fetch_pr(
                identity.repository, identity.pr_number
            )
        except Exception:
            raise PublishError("could not verify current review inputs") from None
        if ticket != identity.ticket_digest or plan != identity.plan_digest:
            raise StalePublishError("ticket_changed")
        if (
            current.base_sha != identity.base_sha
            or current.head_sha != identity.head_sha
        ):
            raise StalePublishError("head_changed")

    def _matches_line(self, item: object, identity: JobIdentity) -> bool:
        if type(item) is not dict or type(item.get("body")) is not str:
            return False
        user = item.get("user")
        marker = _MARKER_RE.search(item["body"])
        return (
            type(user) is dict
            and user.get("login") == self.publisher_login
            and marker is not None
            and marker.group(1) == identity.line_key
        )

    def _matching_comment_ids(
        self, identity: JobIdentity, url: str, headers: Mapping[str, str]
    ) -> set[int]:
        matches: set[int] = set()
        for page in range(1, _MAX_COMMENT_PAGES + 1):
            comments = self._read_comment_page(url, headers, page)
            for item in comments:
                if type(item) is dict and self._matches_line(item, identity):
                    comment_id = item.get("id")
                    if type(comment_id) is not int or comment_id < 1:
                        raise PublishError("malformed comment response")
                    matches.add(comment_id)
            if len(comments) < 100:
                return matches
        raise PublishError("comment pagination exceeded the safe bound")

    def _read_comment_page(
        self, url: str, headers: Mapping[str, str], page: int
    ) -> list[object]:
        try:
            response = self.transport.request(
                "GET", f"{url}?per_page=100&page={page}", headers
            )
            _require_status(response, frozenset({200}))
            comments = _parse_json(response.body)
        except Exception:
            raise PublishError("could not read GitHub comments") from None
        if type(comments) is not list:
            raise PublishError("malformed comment response")
        return comments

    @staticmethod
    def _comment_url(identity: JobIdentity, comment_id: int) -> str:
        return f"{API_BASE}/repos/{identity.repository}/issues/comments/{comment_id}"

    def _verify_comment_target(
        self,
        identity: JobIdentity,
        issue_url: str,
        headers: Mapping[str, str],
        comment_id: int,
    ) -> bool:
        url = self._comment_url(identity, comment_id)
        try:
            response = self.transport.request("GET", url, headers)
        except Exception:
            raise UncertainPublishError(
                "pending review comment could not be verified",
                operation="patch",
                comment_id=comment_id,
            ) from None
        if response.status == 404:
            raise UncertainPublishError(
                "known pending review comment was not found; publication is blocked",
                operation="patch",
                comment_id=comment_id,
            )
        try:
            _require_status(response, frozenset({200}))
            item = _parse_json(response.body)
        except Exception:
            raise UncertainPublishError(
                "pending review comment could not be verified",
                operation="patch",
                comment_id=comment_id,
            ) from None
        if (
            type(item) is not dict
            or item.get("id") != comment_id
            or type(item.get("issue_url")) is not str
            or item["issue_url"].lower() != issue_url.lower()
            or not self._matches_line(item, identity)
        ):
            raise PublishError("pending review comment is outside the approved review")
        return True

    def _retire_comment(
        self,
        identity: JobIdentity,
        issue_url: str,
        headers: Mapping[str, str],
        comment_id: int,
        before_write: Callable[[str, int | None], None] | None,
        after_write: Callable[[str, int | None], None] | None,
        *,
        listed: bool,
    ) -> None:
        url = self._comment_url(identity, comment_id)
        if not listed:
            try:
                response = self.transport.request("GET", url, headers)
                _require_status(response, frozenset({200, 404}))
                if response.status == 404:
                    raise UncertainPublishError(
                        "known retirement target was not found; publication is blocked",
                        operation="delete",
                        comment_id=comment_id,
                    )
                item = _parse_json(response.body)
            except Exception:
                raise UncertainPublishError(
                    "comment retirement target could not be verified",
                    operation="delete",
                    comment_id=comment_id,
                ) from None
            if (
                type(item) is not dict
                or type(item.get("id")) is not int
                or item["id"] != comment_id
                or type(item.get("issue_url")) is not str
                or item["issue_url"].lower() != issue_url.lower()
                or not self._matches_line(item, identity)
            ):
                raise PublishError(
                    "comment retirement target is outside the approved review"
                )

        if before_write is not None:
            before_write("delete", comment_id)
        try:
            response = self.transport.request("DELETE", url, headers)
            _require_status(response, frozenset({204, 404}))
            absent = self.transport.request("GET", url, headers)
            _require_status(absent, frozenset({404}))
            self._verify_comment_absence(issue_url, headers, comment_id)
        except Exception:
            raise UncertainPublishError(
                "comment retirement outcome could not be verified",
                operation="delete",
                comment_id=comment_id,
            ) from None
        if after_write is not None:
            after_write("delete", comment_id)

    def _verify_comment_absence(
        self, issue_url: str, headers: Mapping[str, str], comment_id: int
    ) -> None:
        # GitHub also uses 404 to conceal resources the credential cannot read.
        comments = self._read_comment_page(f"{issue_url}/comments", headers, 1)
        if any(
            type(item) is dict and item.get("id") == comment_id for item in comments
        ):
            raise PublishError("comment retirement target is still listed")

    def _write_comment(
        self,
        operation: str,
        url: str,
        headers: Mapping[str, str],
        payload: bytes,
        before_write: Callable[[str, int | None], None] | None,
        comment_id: int | None,
        on_rejected: Callable[[str, int | None], None] | None,
        *,
        expected_status: int,
    ) -> HttpResponse:
        if before_write is not None:
            before_write(operation, comment_id)
        try:
            response = self.transport.request(operation.upper(), url, headers, payload)
            status = response.status
        except Exception:
            raise UncertainPublishError(
                "comment write outcome could not be verified after publication attempt",
                operation=operation,
                comment_id=comment_id,
            ) from None
        if (
            type(status) is not int
            or status == 408
            or (status != expected_status and not 400 <= status <= 499)
        ):
            raise UncertainPublishError(
                "comment write outcome could not be verified after publication attempt",
                operation=operation,
                comment_id=comment_id,
            )
        if status != expected_status:
            if on_rejected is not None:
                on_rejected(operation.lower(), comment_id)
            raise PublishError("GitHub publication failed")
        return response

    def _verify_after_write(
        self,
        identity: JobIdentity,
        headers: Mapping[str, str],
        comment_id: int,
        current_ticket_digest: Callable[[], str],
        current_plan_digest: Callable[[], str],
        before_write: Callable[[str, int | None], None] | None,
    ) -> None:
        try:
            self._verify_current_inputs(
                identity, current_ticket_digest, current_plan_digest
            )
        except StalePublishError as exc:
            stale_error = exc
            scope = "Review inputs changed during publication."
            summary = (
                "This review result is obsolete and must not be treated as current."
            )
        except PublishError:
            stale_error = None
            scope = "Current PR refs could not be verified after publication."
            summary = "Do not treat this result as current; the publisher could not confirm its binding."
        else:
            return

        url = self._comment_url(identity, comment_id)
        payload = json.dumps(
            {"body": self._invalidated_summary(identity, scope, summary)}
        ).encode()
        if before_write is not None:
            before_write("patch", comment_id)
        try:
            response = self.transport.request("PATCH", url, headers, payload)
            _require_status(response, frozenset({200}))
        except Exception:
            if stale_error is not None:
                raise UncertainPublishError(
                    "could not invalidate obsolete review comment after publication",
                    operation="patch",
                    comment_id=comment_id,
                ) from None
        if stale_error is not None:
            raise stale_error
        raise UncertainPublishError(
            "could not verify review inputs after publication",
            operation="patch",
            comment_id=comment_id,
        )

    @staticmethod
    def _invalidated_summary(identity: JobIdentity, scope: str, summary: str) -> str:
        return render_summary(
            identity,
            {
                "status": "INCOMPLETE",
                "checked_revision": identity.head_sha,
                "scope": scope,
                "summary": summary,
                "unresolved_requirements": "Current requirement evidence is unavailable.",
                "strongest_example": "No current example is confirmed.",
                "mutation_counts": "Evidence is obsolete.",
                "replay": format_replay_command(identity),
                "tests": "Re-run the review for the current inputs.",
                "limitations": "Current inputs could not be verified after publication.",
            },
        )
