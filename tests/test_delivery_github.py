import json

import pytest

from specoracle.delivery.github import GitHubFetcher, HttpResponse, enqueue_current
from specoracle.delivery.identity import (
    DeliveryEvent,
    DeliveryPolicy,
    StaleDeliveryError,
)
from specoracle.delivery.publisher import GitHubPublisher, PublishError, render_summary
from specoracle.delivery.store import JobStore

REPO = "acme/widgets"
BASE = "a" * 40
HEAD = "b" * 40
DIGEST = "c" * 64


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, body=None):
        self.calls.append((method, url, dict(headers), body))
        return self.responses.pop(0)


def response(status, body):
    return HttpResponse(status, {}, json.dumps(body).encode())


def summary_fields(identity, status="PASS"):
    return {
        "status": status,
        "checked_revision": identity.head_sha,
        "scope": "approved test scope",
        "summary": "review complete",
        "unresolved_requirements": "none",
        "strongest_example": "No failing example reproduced.",
        "mutation_counts": "killed=1; survived=0; errors=0; timeouts=0; unrun=0",
        "replay": f"python -m evals.phase5_github_delivery --replay {identity.base_sha} {identity.head_sha} --state-dir STATE_DIR",
        "tests": "tests passed",
        "limitations": "none",
    }


def pr(head=HEAD):
    return {
        "number": 7,
        "head": {"sha": head, "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "repo": {"full_name": REPO}},
    }


def publish_pr():
    return {
        "number": 7,
        "head": {"sha": HEAD, "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "repo": {"full_name": REPO}},
    }


def event(head=HEAD, digest=DIGEST):
    return DeliveryEvent("evt-1", REPO, 7, BASE, head, digest, DIGEST, "v1")


def test_enqueue_requires_live_exact_refs(tmp_path):
    transport = FakeTransport([response(200, pr())])
    store = JobStore(tmp_path / "jobs")
    record = enqueue_current(
        store,
        GitHubFetcher(DeliveryPolicy.from_iterable([REPO]), transport),
        event(),
        ticket_digest=DIGEST,
        plan_digest=DIGEST,
        generation=1,
    )
    assert record.identity.head_sha == HEAD
    with pytest.raises(StaleDeliveryError):
        enqueue_current(
            store,
            GitHubFetcher(
                DeliveryPolicy.from_iterable([REPO]),
                FakeTransport([response(200, pr("d" * 40))]),
            ),
            event(),
            ticket_digest=DIGEST,
            plan_digest=DIGEST,
            generation=2,
        )


def test_mismatched_event_still_obsoletes_old_current_job(tmp_path):
    store = JobStore(tmp_path / "jobs")
    policy = DeliveryPolicy.from_iterable([REPO])
    original = enqueue_current(
        store,
        GitHubFetcher(policy, FakeTransport([response(200, pr())])),
        event(),
        ticket_digest=DIGEST,
        plan_digest=DIGEST,
        generation=1,
    )
    with pytest.raises(StaleDeliveryError):
        enqueue_current(
            store,
            GitHubFetcher(policy, FakeTransport([response(200, pr("d" * 40))])),
            event(),
            ticket_digest=DIGEST,
            plan_digest=DIGEST,
            generation=2,
        )
    assert store.current_job(REPO, 7, "v1") is None
    assert store.load_job(original.job_key).state.value == "obsolete"


def test_fetch_rejects_unallowlisted_before_http():
    transport = FakeTransport([])
    with pytest.raises(ValueError):
        GitHubFetcher(DeliveryPolicy.from_iterable([REPO]), transport).fetch_pr(
            "evil/repo", 7
        )
    assert not transport.calls


def test_malformed_response_and_permission_are_safe_errors():
    from specoracle.delivery.github import GitHubPermissionError, GitHubResponseError

    fetcher = GitHubFetcher(
        DeliveryPolicy.from_iterable([REPO]),
        FakeTransport([HttpResponse(200, {}, b"bad json")]),
    )
    with pytest.raises(GitHubResponseError):
        fetcher.fetch_pr(REPO, 7)
    fetcher = GitHubFetcher(
        DeliveryPolicy.from_iterable([REPO]), FakeTransport([response(403, {})])
    )
    with pytest.raises(GitHubPermissionError):
        fetcher.fetch_pr(REPO, 7)


def test_publisher_updates_one_comment_and_never_exposes_token_in_errors():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    existing = {
        "id": 12,
        "body": f"old {render_summary(ident, {'status': 'PASS'}).splitlines()[0]}",
        "user": {"login": "specoracle-bot"},
    }
    token = "synthetic-secret-token"
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, [existing]),
            response(200, publish_pr()),
            response(200, {"id": 12}),
            response(200, publish_pr()),
        ]
    )
    result = GitHubPublisher(
        DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
    ).publish(
        ident,
        summary_fields(ident),
        token,
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    )
    assert result.comment_id == 12 and result.updated
    assert transport.calls[4][1] == (
        "https://api.github.com/repos/acme/widgets/issues/comments/12"
    )
    assert transport.calls[0][2].get("Authorization") is None
    assert transport.calls[1][2]["Authorization"] == f"Bearer {token}"
    assert token not in repr(result)
    bad = GitHubPublisher(
        DeliveryPolicy.from_iterable([REPO]),
        "specoracle-bot",
        FakeTransport(
            [
                response(200, publish_pr()),
                response(200, {"login": "specoracle-bot"}),
                response(403, {}),
            ]
        ),
    )
    with pytest.raises(PublishError) as error:
        bad.publish(
            ident,
            summary_fields(ident),
            token,
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert token not in str(error.value)


def test_publisher_creates_idempotent_marker_and_filters_private_fields():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    text = (
        render_summary(
            ident,
            {
                "status": "PASS",
                "summary": "<script> https://secret.invalid",
                "raw_prompt": "private",
            },
        )
        if False
        else render_summary(
            ident, {"status": "PASS", "summary": "<script> https://secret.invalid"}
        )
    )
    assert (
        "raw_prompt" not in text
        and "<script>" not in text
        and "https://secret.invalid" not in text
    )
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, publish_pr()),
            response(201, {"id": 99}),
            response(200, publish_pr()),
        ]
    )
    assert (
        GitHubPublisher(
            DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
        )
        .publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
        .comment_id
        == 99
    )
    assert transport.calls[4][0] == "POST"
    with pytest.raises(PublishError):
        render_summary(ident, {"private": "no"})


def test_publisher_does_not_patch_matching_marker_from_another_author():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    marker = render_summary(ident, {"status": "PASS"}).splitlines()[0]
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, [{"id": 44, "body": marker, "user": {"login": "other"}}]),
            response(200, publish_pr()),
            response(201, {"id": 45}),
            response(200, publish_pr()),
        ]
    )
    result = GitHubPublisher(
        DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
    ).publish(
        ident,
        summary_fields(ident),
        "fake-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    )
    assert result.comment_id == 45 and not result.updated
    assert [call[0] for call in transport.calls] == [
        "GET",
        "GET",
        "GET",
        "GET",
        "POST",
        "GET",
    ]


def test_publisher_follows_bounded_comment_pages_for_own_marker():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    marker = render_summary(ident, {"status": "PASS"}).splitlines()[0]
    first_page = [
        {"id": item, "body": "unrelated", "user": {"login": "specoracle-bot"}}
        for item in range(100)
    ]
    second_page = [{"id": 99, "body": marker, "user": {"login": "specoracle-bot"}}]
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, first_page),
            response(200, second_page),
            response(200, publish_pr()),
            response(200, {"id": 99}),
            response(200, publish_pr()),
        ]
    )
    result = GitHubPublisher(
        DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
    ).publish(
        ident,
        summary_fields(ident),
        "fake-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    )
    assert result.comment_id == 99 and result.updated
    assert "page=1" in transport.calls[2][1]
    assert "page=2" in transport.calls[3][1]


def test_publisher_rejects_a_token_for_the_wrong_account_before_comment_reads():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    transport = FakeTransport(
        [response(200, publish_pr()), response(200, {"login": "someone-else"})]
    )
    with pytest.raises(PublishError, match="identity mismatch"):
        GitHubPublisher(
            DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert len(transport.calls) == 2


def test_publisher_invalidates_comment_if_refs_change_immediately_after_write():
    from specoracle.delivery.identity import JobIdentity
    from specoracle.delivery.publisher import StalePublishError

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, publish_pr()),
            response(201, {"id": 100}),
            response(200, pr("d" * 40)),
            response(200, {"id": 100}),
        ]
    )
    with pytest.raises(StalePublishError, match="changed before publication"):
        GitHubPublisher(
            DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert transport.calls[-1][0] == "PATCH"
    assert b"INCOMPLETE" in transport.calls[-1][3]


def test_publisher_downgrades_comment_when_post_write_verification_is_offline():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, publish_pr()),
            response(201, {"id": 101}),
            response(503, {}),
            response(200, {"id": 101}),
        ]
    )
    with pytest.raises(PublishError, match="after publication"):
        GitHubPublisher(
            DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert transport.calls[-1][0] == "PATCH"
    assert b"INCOMPLETE" in transport.calls[-1][3]
    assert b"could not be verified" in transport.calls[-1][3]


def test_publisher_still_fails_when_post_write_503_downgrade_patch_also_fails():
    from specoracle.delivery.identity import JobIdentity
    from specoracle.delivery.publisher import UncertainPublishError

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    transport = FakeTransport(
        [
            response(200, publish_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, publish_pr()),
            response(201, {"id": 102}),
            response(503, {}),
            response(503, {}),
        ]
    )
    with pytest.raises(UncertainPublishError, match="after publication") as exc:
        GitHubPublisher(
            DeliveryPolicy.from_iterable([REPO]), "specoracle-bot", transport
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert exc.value.code == "uncertain_publish_error"
    assert transport.calls[-1][0] == "PATCH"


def test_publisher_marks_write_5xx_transport_error_and_stale_patch_failure_uncertain():
    from specoracle.delivery.github import GitHubTransportError
    from specoracle.delivery.identity import JobIdentity
    from specoracle.delivery.publisher import UncertainPublishError

    ident = JobIdentity(REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1")
    policy = DeliveryPolicy.from_iterable([REPO])

    with pytest.raises(UncertainPublishError):
        GitHubPublisher(
            policy,
            "specoracle-bot",
            FakeTransport(
                [
                    response(200, publish_pr()),
                    response(200, {"login": "specoracle-bot"}),
                    response(200, []),
                    response(200, publish_pr()),
                    response(503, {}),
                ]
            ),
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )

    class FailingPostTransport(FakeTransport):
        def request(self, method, url, headers, body=None):
            if method == "POST":
                raise GitHubTransportError("connection reset after send")
            return super().request(method, url, headers, body)

    with pytest.raises(UncertainPublishError):
        GitHubPublisher(
            policy,
            "specoracle-bot",
            FailingPostTransport(
                [
                    response(200, publish_pr()),
                    response(200, {"login": "specoracle-bot"}),
                    response(200, []),
                    response(200, publish_pr()),
                ]
            ),
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )

    with pytest.raises(UncertainPublishError, match="invalidate"):
        GitHubPublisher(
            policy,
            "specoracle-bot",
            FakeTransport(
                [
                    response(200, publish_pr()),
                    response(200, {"login": "specoracle-bot"}),
                    response(200, []),
                    response(200, publish_pr()),
                    response(201, {"id": 103}),
                    response(200, pr("d" * 40)),
                    response(503, {}),
                ]
            ),
        ).publish(
            ident,
            summary_fields(ident),
            "fake-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )


def test_rendered_summary_limits_verdict_applicability_to_exact_revision():
    from specoracle.delivery.identity import JobIdentity

    ident = JobIdentity(
        REPO, 7, BASE, HEAD, DIGEST, DIGEST, "v1", "evt-1", generation=3
    )
    body = render_summary(ident, summary_fields(ident))
    assert "Applies only to exact reviewed revision" in body
    assert HEAD in body
    assert BASE in body
    assert "generation `3`" in body
    assert "do not treat as current if PR refs or approved inputs have changed" in body
