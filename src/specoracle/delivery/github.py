"""Trusted GitHub REST fetch and monotonic current-ref observation."""

from __future__ import annotations

import json
from http.client import HTTPMessage
import urllib.error
import urllib.request
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from .identity import (
    AllowlistError,
    CurrentRefs,
    DeliveryError,
    DeliveryEvent,
    DeliveryPolicy,
    ForkRejected,
    IdentityError,
    StaleDeliveryError,
    authorize_current_refs,
    authorize_delivery,
    validate_policy_version,
    validate_pr_number,
    validate_repository,
    validate_sha,
    validate_ticket_digest,
)
from .store import JobRecord, JobStore

API_BASE = "https://api.github.com"
_API_VERSION = "2022-11-28"
_USER_AGENT = "specoracle-delivery/1"
_TIMEOUT_SECONDS = 10.0
_MAX_RESPONSE_BYTES = 262_144
_FETCH_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": _USER_AGENT,
    "X-GitHub-Api-Version": _API_VERSION,
}


class GitHubFetchError(DeliveryError):
    """Trusted GitHub REST interaction failed."""


class GitHubResponseError(GitHubFetchError):
    """GitHub returned a malformed or unexpected HTTP response."""


class GitHubPermissionError(GitHubFetchError):
    """GitHub denied the request with an authentication/permission status."""


class GitHubRateLimitError(GitHubPermissionError):
    """GitHub's API rate limit is exhausted until a bounded reset time."""

    def __init__(self, retry_after_seconds: float) -> None:
        self.retry_after_seconds = max(1.0, retry_after_seconds)
        super().__init__("github API rate limit reached")


class GitHubTransportError(GitHubFetchError):
    """The HTTP transport could not safely complete the request."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> HttpResponse: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise GitHubTransportError("github redirect rejected")


class UrllibTransport:
    """Stdlib HTTP transport restricted to the trusted GitHub API origin."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None = None,
    ) -> HttpResponse:
        if method not in {"GET", "POST", "PATCH", "DELETE"}:
            raise GitHubTransportError("unapproved HTTP method")
        if type(url) is not str or not url.startswith(API_BASE + "/"):
            raise GitHubTransportError("unapproved github URL")
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(request, timeout=_TIMEOUT_SECONDS) as response:
                return HttpResponse(
                    response.status,
                    dict(response.headers),
                    response.read(_MAX_RESPONSE_BYTES + 1),
                )
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read(_MAX_RESPONSE_BYTES + 1)
                response_headers = dict(exc.headers)
            finally:
                exc.close()
            return HttpResponse(exc.code, response_headers, payload)
        except (urllib.error.URLError, OSError, TimeoutError):
            raise GitHubTransportError("github transport failure") from None


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _parse_json(body: bytes) -> object:
    if type(body) is not bytes or len(body) > _MAX_RESPONSE_BYTES:
        raise GitHubResponseError("malformed github response")
    try:
        return json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError, RecursionError):
        raise GitHubResponseError("malformed github response") from None


def _parse_json_object(body: bytes) -> dict[str, object]:
    document = _parse_json(body)
    if type(document) is not dict:
        raise GitHubResponseError("malformed github response")
    return document


def _require_status(response: HttpResponse, allowed: frozenset[int]) -> None:
    if type(response.status) is not int:
        raise GitHubResponseError("malformed github response")
    if response.status == 403:
        headers = {
            str(key).lower(): str(value) for key, value in response.headers.items()
        }
        if headers.get("x-ratelimit-remaining") == "0":
            try:
                reset = float(headers["x-ratelimit-reset"])
            except (KeyError, ValueError):
                reset = time.time() + 300.0
            raise GitHubRateLimitError(reset - time.time())
    if response.status in {401, 403}:
        raise GitHubPermissionError("github permission denied")
    if response.status not in allowed:
        raise GitHubResponseError("github request rejected")


@dataclass(frozen=True)
class PrMetadata:
    """Allowlisted pull-request refs observed from trusted GitHub REST."""

    repository: str
    pr_number: int
    base_sha: str
    head_sha: str


class GitHubFetcher:
    """Credential-free reader of allowlisted PR metadata."""

    def __init__(
        self, policy: DeliveryPolicy, transport: HttpTransport | None = None
    ) -> None:
        if type(policy) is not DeliveryPolicy:
            raise TypeError("policy must be a DeliveryPolicy")
        self.policy = policy
        self.transport = transport if transport is not None else UrllibTransport()

    def fetch_pr(self, repository: str, pr_number: int) -> PrMetadata:
        validate_repository(repository)
        if repository not in self.policy.allowlist:
            raise AllowlistError("repository is not allowlisted")
        validate_pr_number(pr_number)
        url = f"{API_BASE}/repos/{repository}/pulls/{pr_number}"
        response = self.transport.request("GET", url, _FETCH_HEADERS)
        _require_status(response, frozenset({200}))
        document = _parse_json_object(response.body)
        if type(document.get("number")) is not int or document["number"] != pr_number:
            raise GitHubResponseError("malformed github response")
        head = document.get("head")
        base = document.get("base")
        if type(head) is not dict or type(base) is not dict:
            raise GitHubResponseError("malformed github response")
        head_repo = head.get("repo")
        if type(head_repo) is not dict:
            raise ForkRejected("fork or deleted head is rejected before source access")
        head_full_name = head_repo.get("full_name")
        if (
            type(head_full_name) is not str
            or head_full_name.lower() != repository.lower()
        ):
            raise ForkRejected("fork head is rejected before source access")
        base_repo = base.get("repo")
        if type(base_repo) is not dict:
            raise GitHubResponseError("malformed github response")
        base_full_name = base_repo.get("full_name")
        if (
            type(base_full_name) is not str
            or base_full_name.lower() != repository.lower()
        ):
            raise GitHubResponseError("malformed github response")
        try:
            base_sha = validate_sha("base_sha", base.get("sha"))
            head_sha = validate_sha("head_sha", head.get("sha"))
        except IdentityError:
            raise GitHubResponseError("malformed github response") from None
        if base_sha == head_sha:
            raise GitHubResponseError("malformed github response")
        return PrMetadata(
            repository=repository,
            pr_number=pr_number,
            base_sha=base_sha,
            head_sha=head_sha,
        )

    def current_refs(
        self,
        *,
        repository: str,
        pr_number: int,
        policy_version: str,
        ticket_digest: str,
        plan_digest: str,
        generation: int,
    ) -> CurrentRefs:
        validate_policy_version(policy_version)
        validate_ticket_digest(ticket_digest)
        metadata = self.fetch_pr(repository, pr_number)
        refs = CurrentRefs(
            repository=metadata.repository,
            pr_number=metadata.pr_number,
            base_sha=metadata.base_sha,
            head_sha=metadata.head_sha,
            ticket_digest=ticket_digest,
            plan_digest=plan_digest,
            policy_version=policy_version,
            generation=generation,
        )
        return authorize_current_refs(refs, self.policy)


def enqueue_current(
    store: JobStore,
    fetcher: GitHubFetcher,
    event: DeliveryEvent,
    *,
    ticket_digest: str,
    plan_digest: str,
    generation: int,
) -> JobRecord:
    """Queue an event only when its exact identity matches live trusted refs."""
    identity = authorize_delivery(event, fetcher.policy)
    current = fetcher.current_refs(
        repository=identity.repository,
        pr_number=identity.pr_number,
        policy_version=identity.policy_version,
        ticket_digest=ticket_digest,
        plan_digest=plan_digest,
        generation=generation,
    )
    if not current.matches(identity):
        store.observe_current(current, fetcher.policy)
        raise StaleDeliveryError("delivery does not match live head, base or ticket")
    record, _ = store.submit(event, fetcher.policy, current)
    return record
