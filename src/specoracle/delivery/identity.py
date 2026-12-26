"""Immutable delivery identity and pre-source authorization."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_POLICY_VERSION_RE = re.compile(r"^[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*$")
_MAX_REPO_CHARS = 200
_MAX_POLICY_VERSION_CHARS = 64
_MAX_PR_NUMBER = 10_000_000


class DeliveryError(ValueError):
    """Base error for invalid or inconsistent delivery state."""


class IdentityError(DeliveryError):
    """Delivery identity fields are invalid or inconsistent."""


class AllowlistError(DeliveryError):
    """Repository is not in the approved allowlist."""


class ForkRejected(DeliveryError):
    """Delivery originates from a fork and is rejected before source access."""


class EventConflictError(DeliveryError):
    """One event identity was reused with a different review identity."""


class StaleDeliveryError(DeliveryError):
    """A delivery or current-ref observation is older than stored currentness."""


def canonical_digest(payload: Mapping[str, object]) -> str:
    """Return a SHA-256 digest of canonical JSON for an identity mapping."""
    canonical = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _check_str(name: str, value: object, pattern: re.Pattern[str], limit: int) -> str:
    if type(value) is not str or not value:
        raise IdentityError(f"{name} must be a non-empty string")
    if len(value) > limit or pattern.fullmatch(value) is None:
        raise IdentityError(f"{name} is not canonical")
    return value


def validate_repository(value: object) -> str:
    """Validate a canonical ``owner/name`` repository identifier."""
    if type(value) is not str or not value:
        raise IdentityError("repository must be a non-empty string")
    if len(value) > _MAX_REPO_CHARS or _REPO_RE.fullmatch(value) is None:
        raise IdentityError("repository must be a canonical owner/name identifier")
    owner, name = value.split("/", 1)
    if (
        owner in (".", "..")
        or name in (".", "..")
        or owner.endswith(".")
        or name.endswith(".")
        or name.endswith(".git")
    ):
        raise IdentityError("repository must be a canonical owner/name identifier")
    return value


def validate_sha(name: str, value: object) -> str:
    return _check_str(name, value, _SHA_RE, 40)


def validate_ticket_digest(value: object) -> str:
    return _check_str("ticket_digest", value, _DIGEST_RE, 64)


def validate_event_id(value: object) -> str:
    return _check_str("event_id", value, _EVENT_ID_RE, 128)


def validate_policy_version(value: object) -> str:
    return _check_str(
        "policy_version", value, _POLICY_VERSION_RE, _MAX_POLICY_VERSION_CHARS
    )


def validate_pr_number(value: object) -> int:
    if type(value) is not int or value < 1 or value > _MAX_PR_NUMBER:
        raise IdentityError("pr_number must be a positive integer within the limit")
    return value


@dataclass(frozen=True)
class DeliveryPolicy:
    """Approved repositories from trusted configuration, never from the PR."""

    allowlist: frozenset[str]
    approved_pull_requests: frozenset[tuple[str, int]] | None = None
    approved_policy_versions: frozenset[str] | None = None
    approved_ticket_digests: frozenset[str] | None = None
    approved_plan_digests: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if type(self.allowlist) is not frozenset:
            raise TypeError("allowlist must be a frozenset of canonical repositories")
        if not self.allowlist:
            raise AllowlistError("allowlist must not be empty")
        for entry in self.allowlist:
            validate_repository(entry)
        if self.approved_pull_requests is not None:
            if type(self.approved_pull_requests) is not frozenset:
                raise TypeError("approved_pull_requests must be a frozenset")
            for repository, pr_number in self.approved_pull_requests:
                validate_repository(repository)
                validate_pr_number(pr_number)
                if repository not in self.allowlist:
                    raise AllowlistError(
                        "approved pull request repository is not allowlisted"
                    )
        if self.approved_policy_versions is not None:
            if (
                type(self.approved_policy_versions) is not frozenset
                or not self.approved_policy_versions
            ):
                raise TypeError(
                    "approved_policy_versions must be a non-empty frozenset"
                )
            for version in self.approved_policy_versions:
                validate_policy_version(version)
        for name, digests in (
            ("approved_ticket_digests", self.approved_ticket_digests),
            ("approved_plan_digests", self.approved_plan_digests),
        ):
            if digests is not None:
                if type(digests) is not frozenset or not digests:
                    raise TypeError(f"{name} must be a non-empty frozenset")
                for digest in digests:
                    validate_ticket_digest(digest)

    def authorizes(self, repository: str, pr_number: int, policy_version: str) -> bool:
        """Check optional exact PR and policy restrictions from trusted config."""
        return (
            repository in self.allowlist
            and (
                self.approved_pull_requests is None
                or (repository, pr_number) in self.approved_pull_requests
            )
            and (
                self.approved_policy_versions is None
                or policy_version in self.approved_policy_versions
            )
        )

    def authorizes_inputs(
        self,
        repository: str,
        pr_number: int,
        policy_version: str,
        ticket_digest: str,
        plan_digest: str,
    ) -> bool:
        """Check the reviewer-approved ticket and plan content digests."""
        return (
            self.authorizes(repository, pr_number, policy_version)
            and (
                self.approved_ticket_digests is None
                or ticket_digest in self.approved_ticket_digests
            )
            and (
                self.approved_plan_digests is None
                or plan_digest in self.approved_plan_digests
            )
        )

    @classmethod
    def from_iterable(cls, repositories: Iterable[str]) -> DeliveryPolicy:
        entries = tuple(repositories)
        if not entries:
            raise AllowlistError("allowlist must not be empty")
        return cls(frozenset(validate_repository(entry) for entry in entries))


@dataclass(frozen=True)
class JobIdentity:
    """Immutable binding of one review job to its event and source inputs."""

    repository: str
    pr_number: int
    base_sha: str
    head_sha: str
    ticket_digest: str
    plan_digest: str
    policy_version: str
    event_id: str
    generation: int = 1

    def __post_init__(self) -> None:
        validate_repository(self.repository)
        validate_pr_number(self.pr_number)
        validate_sha("base_sha", self.base_sha)
        validate_sha("head_sha", self.head_sha)
        if self.base_sha == self.head_sha:
            raise IdentityError("base_sha and head_sha must differ")
        validate_ticket_digest(self.ticket_digest)
        validate_ticket_digest(self.plan_digest)
        validate_policy_version(self.policy_version)
        validate_event_id(self.event_id)
        if type(self.generation) is not int or self.generation < 1:
            raise IdentityError("generation must be a positive integer")

    @property
    def job_key(self) -> str:
        """Stable key for one review binding, independent of event redelivery."""
        return canonical_digest(
            {
                "base_sha": self.base_sha,
                "head_sha": self.head_sha,
                "generation": self.generation,
                "plan_digest": self.plan_digest,
                "policy_version": self.policy_version,
                "pr_number": self.pr_number,
                "repository": self.repository,
                "ticket_digest": self.ticket_digest,
                "version": 1,
            }
        )

    @property
    def delivery_key(self) -> str:
        """Digest identifying a single event delivery by its event identity."""
        return canonical_digest({"event_id": self.event_id, "version": 1})

    @property
    def line_key(self) -> str:
        """Digest identifying the repository/PR/policy review line."""
        return canonical_digest(
            {
                "policy_version": self.policy_version,
                "pr_number": self.pr_number,
                "repository": self.repository,
                "version": 1,
            }
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "base_sha": self.base_sha,
            "event_id": self.event_id,
            "head_sha": self.head_sha,
            "generation": self.generation,
            "plan_digest": self.plan_digest,
            "policy_version": self.policy_version,
            "pr_number": self.pr_number,
            "repository": self.repository,
            "ticket_digest": self.ticket_digest,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> JobIdentity:
        expected = {
            "base_sha",
            "event_id",
            "head_sha",
            "policy_version",
            "plan_digest",
            "pr_number",
            "repository",
            "ticket_digest",
            "generation",
        }
        if set(payload) != expected:
            raise IdentityError("identity has missing or unexpected fields")
        return cls(
            repository=payload["repository"],  # type: ignore[arg-type]
            pr_number=payload["pr_number"],  # type: ignore[arg-type]
            base_sha=payload["base_sha"],  # type: ignore[arg-type]
            head_sha=payload["head_sha"],  # type: ignore[arg-type]
            ticket_digest=payload["ticket_digest"],  # type: ignore[arg-type]
            plan_digest=payload["plan_digest"],  # type: ignore[arg-type]
            policy_version=payload["policy_version"],  # type: ignore[arg-type]
            event_id=payload["event_id"],  # type: ignore[arg-type]
            generation=payload["generation"],  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class DeliveryEvent:
    """Untrusted delivery input, authorized before any source access."""

    event_id: str
    repository: str
    pr_number: int
    base_sha: str
    head_sha: str
    ticket_digest: str
    plan_digest: str
    policy_version: str
    from_fork: bool = False

    def to_identity(self) -> JobIdentity:
        return JobIdentity(
            repository=self.repository,
            pr_number=self.pr_number,
            base_sha=self.base_sha,
            head_sha=self.head_sha,
            ticket_digest=self.ticket_digest,
            plan_digest=self.plan_digest,
            policy_version=self.policy_version,
            event_id=self.event_id,
        )


def authorize_delivery(event: DeliveryEvent, policy: DeliveryPolicy) -> JobIdentity:
    """Validate trust boundary and identity before reading any repository source.

    Forks and non-allowlisted repositories are rejected before identity fields
    are trusted or any source access is attempted.
    """
    if type(event) is not DeliveryEvent:
        raise TypeError("event must be a DeliveryEvent")
    if type(policy) is not DeliveryPolicy:
        raise TypeError("policy must be a DeliveryPolicy")
    if type(event.from_fork) is not bool:
        raise IdentityError("from_fork must be a boolean")
    if event.from_fork:
        raise ForkRejected("fork deliveries are rejected before source access")
    if event.repository not in policy.allowlist:
        raise AllowlistError("repository is not allowlisted")
    if not policy.authorizes(event.repository, event.pr_number, event.policy_version):
        raise AllowlistError("pull request or policy version is not approved")
    if not policy.authorizes_inputs(
        event.repository,
        event.pr_number,
        event.policy_version,
        event.ticket_digest,
        event.plan_digest,
    ):
        raise AllowlistError("ticket or plan digest is not approved")
    return event.to_identity()


@dataclass(frozen=True)
class CurrentRefs:
    """Trusted, monotonic observation of the live review line from the caller.

    This is not derived from the delivery event. The caller must obtain these
    refs from its trusted source before calling :meth:`JobStore.submit`; only
    an event matching this observation can be current.
    """

    repository: str
    pr_number: int
    base_sha: str
    head_sha: str
    ticket_digest: str
    plan_digest: str
    policy_version: str
    generation: int

    def __post_init__(self) -> None:
        validate_repository(self.repository)
        validate_pr_number(self.pr_number)
        validate_sha("base_sha", self.base_sha)
        validate_sha("head_sha", self.head_sha)
        if self.base_sha == self.head_sha:
            raise IdentityError("base_sha and head_sha must differ")
        validate_ticket_digest(self.ticket_digest)
        validate_ticket_digest(self.plan_digest)
        validate_policy_version(self.policy_version)
        if type(self.generation) is not int or self.generation < 1:
            raise IdentityError("generation must be a positive integer")

    @property
    def line_key(self) -> str:
        return canonical_digest(
            {
                "policy_version": self.policy_version,
                "pr_number": self.pr_number,
                "repository": self.repository,
                "version": 1,
            }
        )

    @property
    def job_key(self) -> str:
        return canonical_digest(
            {
                "base_sha": self.base_sha,
                "head_sha": self.head_sha,
                "generation": self.generation,
                "plan_digest": self.plan_digest,
                "policy_version": self.policy_version,
                "pr_number": self.pr_number,
                "repository": self.repository,
                "ticket_digest": self.ticket_digest,
                "version": 1,
            }
        )

    def matches(self, identity: JobIdentity) -> bool:
        return (
            self.line_key == identity.line_key
            and self.repository == identity.repository
            and self.pr_number == identity.pr_number
            and self.base_sha == identity.base_sha
            and self.head_sha == identity.head_sha
            and self.ticket_digest == identity.ticket_digest
            and self.plan_digest == identity.plan_digest
            and self.policy_version == identity.policy_version
        )


def authorize_current_refs(refs: CurrentRefs, policy: DeliveryPolicy) -> CurrentRefs:
    """Validate a trusted current-ref observation against the allowlist."""
    if type(refs) is not CurrentRefs:
        raise TypeError("current must be a CurrentRefs")
    if type(policy) is not DeliveryPolicy:
        raise TypeError("policy must be a DeliveryPolicy")
    if refs.repository not in policy.allowlist:
        raise AllowlistError("repository is not allowlisted")
    if not policy.authorizes(refs.repository, refs.pr_number, refs.policy_version):
        raise AllowlistError("pull request or policy version is not approved")
    if not policy.authorizes_inputs(
        refs.repository,
        refs.pr_number,
        refs.policy_version,
        refs.ticket_digest,
        refs.plan_digest,
    ):
        raise AllowlistError("ticket or plan digest is not approved")
    return refs
