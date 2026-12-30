from __future__ import annotations

import json

import pytest

from specoracle.delivery.github import GitHubFetcher, HttpResponse
from specoracle.delivery.identity import CurrentRefs, DeliveryEvent, DeliveryPolicy
from specoracle.delivery.publisher import GitHubPublisher
from specoracle.delivery.state import JobState
from specoracle.delivery.store import JobStore, StoreInterruptedError
from specoracle.delivery.worker import DeliveryWorker, PublisherClient

REPO = "acme/widgets"
BASE = "a" * 40
HEAD = "b" * 40
NEW_HEAD = "d" * 40
DIGEST = "c" * 64


class FakeTransport:
    def __init__(self, responses=None, *, pr_heads=(), fail_writes=()):
        self.responses = None if responses is None else list(responses)
        self.calls = []
        self.pr_heads = iter(pr_heads)
        self.fail_writes = set(fail_writes)
        self.write_count = 0
        self.comments = []

    def request(self, method, url, headers, body=None):
        self.calls.append((method, url, dict(headers), body))
        if self.responses is not None:
            return self.responses.pop(0)
        if "/pulls/" in url:
            head = next(self.pr_heads, HEAD)
            return response(200, pr(head))
        if url.endswith("/user"):
            return response(200, {"login": "specoracle-bot"})
        if method == "GET" and "/comments?" in url:
            return response(200, self.comments)
        if method == "GET" and "/comments/" in url:
            comment_id = int(url.rsplit("/", 1)[1])
            for item in self.comments:
                if item["id"] == comment_id:
                    return response(200, item)
            return response(404, {})
        if method == "DELETE" and "/comments/" in url:
            comment_id = int(url.rsplit("/", 1)[1])
            self.comments = [item for item in self.comments if item["id"] != comment_id]
            return response(204, {})
        if method in {"POST", "PATCH"}:
            self.write_count += 1
            if self.write_count in self.fail_writes:
                return response(403, {})
            payload = json.loads(body or b"{}")
            comment_id = 100 + self.write_count
            if method == "POST":
                self.comments.append(
                    {
                        "id": comment_id,
                        "body": payload["body"],
                        "issue_url": url.rsplit("/", 1)[0],
                        "user": {"login": "specoracle-bot"},
                    }
                )
                return response(201, {"id": comment_id})
            for item in self.comments:
                if item["id"] == int(url.rsplit("/", 1)[1]):
                    item["body"] = payload["body"]
            return response(200, {"id": int(url.rsplit("/", 1)[1])})
        raise AssertionError(f"unexpected request: {method} {url}")


class PublisherAdapter(PublisherClient):
    def __init__(self, policy, transport, token_calls):
        self.policy = policy
        self.publisher = GitHubPublisher(policy, "specoracle-bot", transport)
        self.token_calls = token_calls

    def publish(
        self,
        identity,
        fields,
        *,
        current_ticket_digest,
        current_plan_digest,
        before_write=None,
        after_write=None,
        on_rejected=None,
        on_created=None,
        allow_create=True,
        retire_matching=False,
        retire_comment_id=None,
        target_comment_id=None,
    ):
        token = self.token_calls.append("called") or "write-token"
        return self.publisher.publish(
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


def response(status, payload):
    return HttpResponse(status, {}, json.dumps(payload).encode())


def pr(head=HEAD):
    return {
        "number": 8,
        "head": {"sha": head, "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "repo": {"full_name": REPO}},
    }


def event(head=HEAD, event_id="evt-1"):
    return DeliveryEvent(event_id, REPO, 8, BASE, head, DIGEST, DIGEST, "p5-demo-v1")


def build_worker(tmp_path, transport, evaluate, token_calls):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    return DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=evaluate,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )


def passing_evidence(identity):
    return {
        "status": "PASS",
        "checked_revision": identity.head_sha,
        "scope": "approved test scope",
        "summary": "Synthetic test evidence.",
        "unresolved_requirements": "none",
        "strongest_example": "No failing example reproduced.",
        "mutation_counts": "killed=1; survived=0; errors=0; timeouts=0; unrun=0",
        "replay": f"python -m evals.phase5_github_delivery --replay {identity.base_sha} {identity.head_sha} --state-dir STATE_DIR",
        "tests": "sandbox evidence collected",
        "limitations": "none",
    }


def test_worker_runs_evaluation_without_token_and_deduplicates_completed_event(
    tmp_path,
):
    transport = FakeTransport()
    token_calls = []
    evaluation_calls = []
    worker = build_worker(
        tmp_path,
        transport,
        lambda identity: (
            evaluation_calls.append(identity) or passing_evidence(identity)
        ),
        token_calls,
    )

    first = worker.run(event(), generation=1)
    duplicate = worker.run(event(), generation=1)

    assert first.outcome == "complete"
    assert first.record.state is JobState.COMPLETE
    assert first.publication is not None and first.publication.updated
    assert duplicate.outcome == "already_complete"
    assert len(evaluation_calls) == 1
    assert len(token_calls) == 2
    assert all(
        "Authorization" not in call[2]
        for call in transport.calls
        if call[0] == "GET" and "/pulls/" in call[1]
    )


def test_worker_updates_pending_comment_id_when_listing_omits_it(tmp_path):
    class OmitCommentFromList(FakeTransport):
        def request(self, method, url, headers, body=None):
            result = super().request(method, url, headers, body)
            if method == "GET" and "/comments?" in url:
                payload = json.loads(result.body)
                result = response(200, [item for item in payload if item["id"] != 101])
            return result

    transport = OmitCommentFromList()
    result = build_worker(tmp_path, transport, passing_evidence, []).run(
        event(), generation=1
    )

    assert result.outcome == "complete"
    assert result.publication is not None and result.publication.updated
    assert len(transport.comments) == 1
    assert transport.comments[0]["id"] == result.publication.comment_id == 101
    assert "PASS" in transport.comments[0]["body"]
    assert [call[0] for call in transport.calls].count("POST") == 1


def test_worker_reuses_pending_comment_id_after_restart_when_listing_omits_it(
    tmp_path,
):
    class OmitCommentFromList(FakeTransport):
        def request(self, method, url, headers, body=None):
            result = super().request(method, url, headers, body)
            if method == "GET" and "/comments?" in url:
                payload = json.loads(result.body)
                result = response(200, [item for item in payload if item["id"] != 101])
            return result

    transport = OmitCommentFromList()
    worker = build_worker(
        tmp_path,
        transport,
        lambda identity: (_ for _ in ()).throw(KeyboardInterrupt()),
        [],
    )
    with pytest.raises(KeyboardInterrupt):
        worker.run(event(), generation=1)
    assert worker.store.current_comment_id(event().to_identity().line_key) == 101

    restarted = build_worker(tmp_path, transport, passing_evidence, [])
    result = restarted.run(event(), generation=1)

    assert result.outcome == "complete"
    assert result.publication is not None and result.publication.updated
    assert len(transport.comments) == 1
    assert transport.comments[0]["id"] == result.publication.comment_id == 101
    assert [call[0] for call in transport.calls].count("POST") == 1


def test_worker_reuses_created_comment_after_head_changes_during_post(tmp_path):
    class HeadChangesOnPost(FakeTransport):
        def __init__(self):
            super().__init__()
            self.head = HEAD

        def request(self, method, url, headers, body=None):
            if method == "GET" and "/pulls/" in url:
                self.calls.append((method, url, dict(headers), body))
                return response(200, pr(self.head))
            result = super().request(method, url, headers, body)
            if method == "POST":
                self.head = NEW_HEAD
            if method == "GET" and "/comments?" in url:
                payload = json.loads(result.body)
                result = response(200, [item for item in payload if item["id"] != 101])
            return result

    transport = HeadChangesOnPost()
    worker = build_worker(tmp_path, transport, passing_evidence, [])
    obsolete = worker.run(event(), generation=1)

    assert obsolete.outcome == "obsolete"
    assert worker.store.current_comment_id(event().to_identity().line_key) == 101
    restarted = build_worker(tmp_path, transport, passing_evidence, [])
    recovered = restarted.run(event(NEW_HEAD, "evt-new"), generation=2)

    assert recovered.outcome == "complete"
    assert len(transport.comments) == 1
    assert transport.comments[0]["id"] == 101
    assert "PASS" in transport.comments[0]["body"]
    assert [call[0] for call in transport.calls].count("POST") == 1


def test_worker_stays_uncertain_after_crash_during_comment_retirement(tmp_path):
    class CrashDuringDelete(FakeTransport):
        def __init__(self):
            super().__init__()
            self.patch_count = 0
            self.crash_delete = False

        def request(self, method, url, headers, body=None):
            if method == "PATCH":
                self.patch_count += 1
                if self.patch_count == 1:
                    self.calls.append((method, url, dict(headers), body))
                    return response(503, {})
            if method == "DELETE" and self.crash_delete:
                self.calls.append((method, url, dict(headers), body))
                comment_id = int(url.rsplit("/", 1)[1])
                self.comments = [
                    item for item in self.comments if item["id"] != comment_id
                ]
                raise KeyboardInterrupt
            return super().request(method, url, headers, body)

    transport = CrashDuringDelete()
    worker = build_worker(tmp_path, transport, passing_evidence, [])
    first = worker.run(event(), generation=1)
    assert first.outcome == "publish_uncertain"
    line_key = event().to_identity().line_key
    assert worker.store.current_comment_id(line_key) == 101
    transport.crash_delete = True
    with pytest.raises(KeyboardInterrupt):
        worker.run(event(), generation=1)
    assert transport.comments == []

    restarted = build_worker(tmp_path, transport, passing_evidence, [])
    recovered = restarted.run(event(), generation=1)
    assert recovered.outcome == "publish_uncertain"
    assert restarted.store.current_comment_id(line_key) == 101
    assert transport.comments == []
    assert [call[0] for call in transport.calls].count("POST") == 1


def test_worker_recovers_verified_delete_before_reconciliation_clear(
    tmp_path, monkeypatch
):
    class DeleteOnRetry(FakeTransport):
        def __init__(self):
            super().__init__()
            self.patch_count = 0

        def request(self, method, url, headers, body=None):
            if method == "PATCH":
                self.patch_count += 1
                if self.patch_count == 1:
                    self.calls.append((method, url, dict(headers), body))
                    return response(503, {})
            return super().request(method, url, headers, body)

    transport = DeleteOnRetry()
    worker = build_worker(tmp_path, transport, passing_evidence, [])
    first = worker.run(event(), generation=1)
    assert first.outcome == "publish_uncertain"
    line_key = event().to_identity().line_key
    assert worker.store.current_comment_id(line_key) == 101
    worker.store._comment_path(line_key).unlink()

    original_resolve = JobStore._resolve_publish_target_unlocked

    def interrupt_after_tombstone(self, *args, **kwargs):
        if kwargs.get("operation") == "delete":
            raise RuntimeError("synthetic publisher process exit")
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(
        JobStore, "_resolve_publish_target_unlocked", interrupt_after_tombstone
    )
    failed = worker.run(event(), generation=1)
    assert failed.outcome == "publish_uncertain"
    monkeypatch.setattr(JobStore, "_resolve_publish_target_unlocked", original_resolve)

    assert worker.store.current_comment_id(line_key) is None
    assert worker.store.reconciliation_required(line_key) is False
    recovered = build_worker(tmp_path, transport, passing_evidence, []).run(
        event(), generation=1
    )
    assert recovered.outcome == "complete"
    assert len(transport.comments) == 1
    assert "PASS" in transport.comments[0]["body"]


@pytest.mark.parametrize("lookup_status", (404, 503))
def test_worker_fails_closed_if_pending_comment_cannot_be_verified(
    tmp_path, lookup_status
):
    class UnreadableComment(FakeTransport):
        def request(self, method, url, headers, body=None):
            if method == "GET" and "/comments?" in url:
                result = super().request(method, url, headers, body)
                payload = json.loads(result.body)
                return response(200, [item for item in payload if item["id"] != 101])
            if method == "GET" and url.endswith("/comments/101"):
                self.calls.append((method, url, dict(headers), body))
                return response(lookup_status, {})
            return super().request(method, url, headers, body)

    transport = UnreadableComment()
    worker = build_worker(tmp_path, transport, passing_evidence, [])
    result = worker.run(event(), generation=1)

    assert result.outcome == "publish_uncertain"
    assert worker.store.reconciliation_required(result.record.identity.line_key)
    assert len(transport.comments) == 1
    assert "INCOMPLETE" in transport.comments[0]["body"]
    assert "PASS" not in transport.comments[0]["body"]


def test_worker_retries_after_definitive_replacement_post_rejection(tmp_path):
    class RejectRecoveryPost(FakeTransport):
        def __init__(self):
            super().__init__()
            self.post_count = 0
            self.patch_count = 0

        def request(self, method, url, headers, body=None):
            if method == "POST":
                self.post_count += 1
                if self.post_count == 2:
                    self.calls.append((method, url, dict(headers), body))
                    return response(403, {})
            if method == "PATCH":
                self.patch_count += 1
                if self.patch_count == 1:
                    self.calls.append((method, url, dict(headers), body))
                    return response(503, {})
            return super().request(method, url, headers, body)

    transport = RejectRecoveryPost()
    worker = build_worker(tmp_path, transport, passing_evidence, [])

    first = worker.run(event(), generation=1)
    assert first.outcome == "publish_uncertain"
    rejected = worker.run(event(), generation=1)
    assert rejected.outcome == "publish_failed"
    assert (
        worker.store.reconciliation_required(rejected.record.identity.line_key) is False
    )
    assert len(transport.comments) == 0

    recovered = worker.run(event(), generation=1)
    assert recovered.outcome == "complete"
    assert len(transport.comments) == 1
    assert "PASS" in transport.comments[0]["body"]


def test_worker_obsoletes_if_head_changes_during_evaluation_without_requesting_token(
    tmp_path,
):
    transport = FakeTransport(pr_heads=[HEAD, HEAD, HEAD, HEAD, NEW_HEAD])
    token_calls = []
    worker = build_worker(tmp_path, transport, passing_evidence, token_calls)

    result = worker.run(event(), generation=1)

    assert result.outcome == "obsolete"
    assert result.record.state is JobState.OBSOLETE
    assert token_calls == ["called"]


def test_worker_obsoletes_if_head_changes_during_publisher_comment_lookup(tmp_path):
    transport = FakeTransport(pr_heads=[HEAD, HEAD, NEW_HEAD])
    token_calls = []
    worker = build_worker(tmp_path, transport, passing_evidence, token_calls)

    result = worker.run(event(), generation=1)

    assert result.outcome == "obsolete"
    assert result.record.state is JobState.OBSOLETE
    assert token_calls == ["called"]
    assert [call[0] for call in transport.calls] == ["GET"] * 5


def test_worker_startup_reopens_running_job_before_retry(tmp_path):
    from specoracle.delivery.identity import CurrentRefs

    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")
    queued, _ = store.submit(
        event(),
        policy,
        CurrentRefs(REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", 1),
    )
    store.claim(queued.job_key)
    transport = FakeTransport(
        [response(200, pr()), response(200, pr()), response(200, pr())]
    )
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )

    result = worker.run(event(), generation=1)

    assert worker.recovered_jobs[0].state is JobState.QUEUED
    assert result.outcome == "dry_run_complete"
    assert result.record.attempts == 2
    assert token_calls == []


def test_watcher_recovers_job_abandoned_after_its_startup(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs", lock_timeout_seconds=0.1)
    transport = FakeTransport()
    token_calls = []
    evaluation_calls = []
    watcher = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=lambda identity: (
            evaluation_calls.append(identity) or passing_evidence(identity)
        ),
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    assert watcher.recovered_jobs == ()
    other_store = JobStore(store.directory)
    with other_store.worker_lease():
        queued, _ = other_store.submit(
            event(),
            policy,
            CurrentRefs(REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", 1),
        )
        running = other_store.claim(queued.job_key)

        assert watcher.poll_once().outcome == "already_running"
        assert store.load_job(running.job_key) == running
        assert evaluation_calls == []
        assert token_calls == []

    # The owner is gone, but its RUNNING job is still persisted.
    polled = watcher.poll_once()

    assert polled.outcome == "complete"
    assert polled.result is not None
    assert polled.result.record.attempts == 2
    assert polled.result.record.recoveries == 1
    assert polled.result.record.state is JobState.COMPLETE
    assert store.load_job(running.job_key) == polled.result.record
    assert watcher.poll_once().outcome == "already_complete"
    assert evaluation_calls == [running.identity]
    assert [method for method, *_ in transport.calls if method == "POST"] == ["POST"]


def test_late_timed_out_pass_keeps_reconciliation_sticky_and_is_repaired(tmp_path):
    class LatePassTransport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.late_pass_body = None
            self.late_pass_comment_id = None
            self.pass_timed_out = False

        def request(self, method, url, headers, body=None):
            if method == "PATCH" and body is not None and not self.pass_timed_out:
                payload = json.loads(body)
                if "- **Status:** PASS" in payload.get("body", ""):
                    self.late_pass_body = payload["body"]
                    self.late_pass_comment_id = int(url.rsplit("/", 1)[1])
                    self.pass_timed_out = True
                    self.calls.append((method, url, dict(headers), body))
                    raise OSError("synthetic timeout after remote acceptance")
            result = super().request(method, url, headers, body)
            return result

    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")
    transport = LatePassTransport()
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    first = worker.run(event(), generation=1)
    assert first.outcome == "publish_uncertain"
    assert store.reconciliation_required(first.record.identity.line_key) is True
    assert transport.late_pass_comment_id is not None

    recovered = worker.poll_once()
    assert recovered.outcome == "complete"
    assert store.reconciliation_required(first.record.identity.line_key) is False
    assert all(
        item["id"] != transport.late_pass_comment_id for item in transport.comments
    )
    assert len(transport.comments) == 1
    assert "- **Status:** PASS" in transport.comments[0]["body"]


def test_dry_run_completion_does_not_suppress_later_live_publication(tmp_path):
    store = JobStore(tmp_path / "jobs")
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    dry_transport = FakeTransport([response(200, pr()), response(200, pr())])
    dry_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, dry_transport),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )
    dry_result = dry_worker.run(event(), generation=1)
    assert dry_result.record.state is JobState.DRY_RUN_COMPLETE

    live_transport = FakeTransport()
    token_calls = []
    live_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, live_transport),
        publisher=PublisherAdapter(policy, live_transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    live_result = live_worker.run(event(), generation=1)
    assert live_result.outcome == "complete"
    assert live_result.record.state is JobState.COMPLETE
    assert token_calls == ["called"] * 2


def test_incomplete_review_keeps_only_pending_publisher_summary(tmp_path):
    transport = FakeTransport()
    token_calls = []
    result_fields = passing_evidence(event().to_identity())
    result_fields["status"] = "INCOMPLETE"
    worker = build_worker(
        tmp_path,
        transport,
        lambda _identity: result_fields,
        token_calls,
    )
    result = worker.run(event(), generation=1)
    assert result.outcome == "incomplete"
    assert result.record.state is JobState.INCOMPLETE
    assert token_calls == ["called"]
    assert len(transport.comments) == 1
    evidence_path = worker.store.evidence_path(
        result.record.job_key, result.record.attempts
    )
    saved = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert "killed=1" in saved["rendered_summary"]
    assert "survived=0" in saved["rendered_summary"]
    assert "INCOMPLETE" in saved["rendered_summary"]
    assert "INCOMPLETE" in transport.comments[0]["body"]
    assert "PASS" not in transport.comments[0]["body"]


def test_restart_repeats_pending_invalidation_before_incomplete_evidence(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")
    transport = FakeTransport(pr_heads=[HEAD] * 8 + [NEW_HEAD] * 10)
    token_calls = []

    first_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    assert first_worker.run(event(), generation=1).outcome == "complete"
    assert "PASS" in transport.comments[0]["body"]

    class InterruptBeforePendingPublisher(PublisherAdapter):
        interrupted = False

        def publish(
            self,
            identity,
            fields,
            *,
            current_ticket_digest,
            current_plan_digest,
            before_write=None,
            after_write=None,
            on_rejected=None,
            on_created=None,
            allow_create=True,
            retire_matching=False,
            retire_comment_id=None,
            target_comment_id=None,
        ):
            if not self.interrupted:
                self.interrupted = True
                raise KeyboardInterrupt
            return super().publish(
                identity,
                fields,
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

    interrupted_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=InterruptBeforePendingPublisher(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    try:
        interrupted_worker.run(event(NEW_HEAD, "evt-new"), generation=2)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("synthetic pre-publication interruption was swallowed")

    recovered_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=lambda identity: {
            **passing_evidence(identity),
            "status": "INCOMPLETE",
            "summary": "Evaluation did not finish after restart.",
        },
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    recovered = recovered_worker.run(event(NEW_HEAD, "evt-new"), generation=2)

    assert recovered.outcome == "incomplete"
    assert recovered.record.attempts == 2
    assert len(transport.comments) == 1
    assert "new approved review is in progress" in transport.comments[0]["body"]
    assert "PASS" not in transport.comments[0]["body"]


def test_poll_once_resumes_recovered_job_and_reports_offline(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")
    queued, _ = store.submit(
        event(),
        policy,
        CurrentRefs(REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", 1),
    )
    store.claim(queued.job_key)
    transport = FakeTransport(
        [response(200, pr()), response(200, pr()), response(200, pr())]
    )
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )
    polled = worker.poll_once()
    assert worker.recovered_jobs[0].state is JobState.QUEUED
    assert polled.outcome == "dry_run_complete"
    assert polled.result is not None and polled.result.record.attempts == 2

    offline = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "offline"),
        fetcher=GitHubFetcher(policy, FakeTransport([response(503, {})])),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    ).poll_once()
    assert offline.outcome == "offline"
    assert offline.result is None


def test_poll_once_reuses_completed_binding_without_rerunning_evaluation(tmp_path):
    transport = FakeTransport([response(200, pr()) for _ in range(4)])
    calls = []
    worker = DeliveryWorker(
        policy=DeliveryPolicy(
            frozenset({REPO}),
            approved_pull_requests=frozenset({(REPO, 8)}),
            approved_policy_versions=frozenset({"p5-demo-v1"}),
        ),
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(
            DeliveryPolicy(
                frozenset({REPO}),
                approved_pull_requests=frozenset({(REPO, 8)}),
                approved_policy_versions=frozenset({"p5-demo-v1"}),
            ),
            transport,
        ),
        publisher=None,
        evaluate=lambda identity: calls.append(identity) or passing_evidence(identity),
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )

    assert worker.poll_once().outcome == "dry_run_complete"
    assert worker.poll_once().outcome == "dry_run_complete"
    assert len(calls) == 1
    assert len(transport.calls) == 4


def test_poll_once_reports_rate_limit_retry_delay(tmp_path):
    rate_limited = HttpResponse(
        403,
        {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "200"},
        b"{}",
    )
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    result = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "rate-limited"),
        fetcher=GitHubFetcher(policy, FakeTransport([rate_limited])),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    ).poll_once()
    assert result.outcome == "rate_limited"
    assert result.retry_after_seconds is not None


def test_worker_recovers_incomplete_evaluation_and_reruns_safely(tmp_path):
    transport = FakeTransport()
    token_calls = []
    attempts = []

    def evaluate(identity):
        attempts.append(identity)
        if len(attempts) == 1:
            raise RuntimeError("synthetic evaluator interruption")
        return passing_evidence(identity)

    worker = build_worker(tmp_path, transport, evaluate, token_calls)
    first = worker.run(event(), generation=1)
    second = worker.run(event(), generation=1)

    assert first.record.state is JobState.INCOMPLETE
    assert second.outcome == "complete"
    assert second.record.attempts == 2
    assert len(attempts) == 2
    assert token_calls == ["called"] * 3


def test_worker_keeps_publish_failure_separate_and_retries_idempotently(tmp_path):
    transport = FakeTransport(fail_writes={2})
    token_calls = []
    evaluation_calls = []
    worker = build_worker(
        tmp_path,
        transport,
        lambda identity: (
            evaluation_calls.append(identity) or passing_evidence(identity)
        ),
        token_calls,
    )

    failed = worker.run(event(), generation=1)
    recovered = worker.run(event(), generation=1)

    assert failed.outcome == "publish_failed"
    assert failed.record.state is JobState.PUBLISH_FAILED
    assert recovered.outcome == "complete"
    assert recovered.record.attempts == 2
    assert len(evaluation_calls) == 2
    assert len(token_calls) == 4


def test_worker_downgrades_post_write_503_and_retires_uncertain_comment(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")

    class PostWrite503Transport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.injected = False

        def request(self, method, url, headers, body=None):
            if (
                method == "GET"
                and "/pulls/" in url
                and self.write_count == 2
                and not self.injected
            ):
                self.injected = True
                self.calls.append((method, url, dict(headers), body))
                return response(503, {})
            return super().request(method, url, headers, body)

    transport = PostWrite503Transport()
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    first = worker.run(event(), generation=1)
    assert first.outcome == "publish_uncertain"
    assert first.record.state is JobState.PUBLISH_FAILED
    assert first.record.failure_code == "uncertain_publish_error"
    assert store.reconciliation_required(first.record.identity.line_key) is True
    assert len(transport.comments) == 1
    assert "INCOMPLETE" in transport.comments[0]["body"]
    assert "PASS" not in transport.comments[0]["body"]

    retried = worker.run(event(), generation=1)
    assert retried.outcome == "complete"
    assert retried.record.state is JobState.COMPLETE
    assert retried.record.attempts == 2
    assert store.reconciliation_required(retried.record.identity.line_key) is False
    assert len(transport.comments) == 1
    assert "PASS" in transport.comments[0]["body"]


def test_worker_persists_reconciliation_when_post_write_503_and_corrective_patch_fail(
    tmp_path,
):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")

    class PostThenDouble503Transport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.block_verify_and_patch = True
            self.block_pending_patch = False
            self.head = HEAD
            self.seen_bodies = []

        def request(self, method, url, headers, body=None):
            if self.block_verify_and_patch and self.write_count >= 2:
                if method == "GET" and "/pulls/" in url:
                    self.calls.append((method, url, dict(headers), body))
                    return response(503, {})
                if method == "PATCH":
                    self.write_count += 1
                    self.calls.append((method, url, dict(headers), body))
                    return response(503, {})
            if self.block_pending_patch and method == "DELETE":
                self.write_count += 1
                self.calls.append((method, url, dict(headers), body))
                return response(503, {})
            if method == "GET" and "/pulls/" in url:
                self.calls.append((method, url, dict(headers), body))
                return response(200, pr(self.head))
            res = super().request(method, url, headers, body)
            if method in {"POST", "PATCH"} and self.comments:
                self.seen_bodies.append(self.comments[0]["body"])
            return res

    transport = PostThenDouble503Transport()
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    first = worker.run(event(), generation=1)
    line_key = first.record.identity.line_key
    assert first.outcome == "publish_uncertain"
    assert first.record.state is JobState.PUBLISH_FAILED
    assert first.record.failure_code == "uncertain_publish_error"
    assert store.reconciliation_required(line_key) is True
    # Remote comment stayed PASS because both verify and corrective PATCH returned 503.
    assert "PASS" in transport.comments[0]["body"]
    assert "Applies only to exact reviewed revision" in transport.comments[0]["body"]
    assert HEAD in transport.comments[0]["body"]

    # Restart while GitHub PR reads are still 503: poll is offline, obligation stays.
    restarted_offline = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    assert restarted_offline.pending_reconciliations == (line_key,)
    assert restarted_offline.poll_once().outcome == "offline"
    assert store.reconciliation_required(line_key) is True

    # Restart when PR reads succeed but retirement is rejected (503): the old
    # comment remains the only known target and the obligation must remain.
    transport.block_verify_and_patch = False
    transport.block_pending_patch = True
    still_failed = restarted_offline.poll_once()
    assert still_failed.outcome == "publish_uncertain"
    assert still_failed.failure_code == "uncertain_publish_error"
    assert store.reconciliation_required(line_key) is True

    # Dry-run worker must neither clear nor mask the pending reconciliation.
    dry_worker = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )
    assert dry_worker.poll_once().outcome == "publish_uncertain"
    assert store.reconciliation_required(line_key) is True

    # Once GitHub recovers AND head has moved to NEW_HEAD, restart retires the
    # old uncertain comment before publishing the new binding.
    transport.block_pending_patch = False
    transport.head = NEW_HEAD
    recovered = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    polled = recovered.poll_once()
    assert polled.outcome == "complete"
    assert store.reconciliation_required(line_key) is False
    assert len(transport.comments) == 1
    assert f"head `{NEW_HEAD}`" in transport.comments[0]["body"]
    assert any(
        "new approved review is in progress" in body and "INCOMPLETE" in body
        for body in transport.seen_bodies
    )
    assert store.load_job(first.record.job_key).state is JobState.OBSOLETE


def test_worker_fallback_and_pending_fields_do_not_fabricate_zero_mutation_counts():
    ident = event().to_identity()
    exec_fields = DeliveryWorker._execution_error_fields(ident)
    pending_fields = DeliveryWorker._pending_fields(ident)
    assert exec_fields["mutation_counts"] == "unavailable"
    assert pending_fields["mutation_counts"] == "unavailable"
    assert "killed=0" not in exec_fields["mutation_counts"]
    assert "killed=0" not in pending_fields["mutation_counts"]


def test_worker_poll_once_allocates_fresh_generation_on_a_b_a(tmp_path):
    class SwitchingTransport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.head = HEAD

        def request(self, method, url, headers, body=None):
            if method == "GET" and "/pulls/" in url:
                self.calls.append((method, url, dict(headers), body))
                return response(200, pr(self.head))
            return super().request(method, url, headers, body)

    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    transport = SwitchingTransport()
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    first = worker.poll_once()
    second_head = NEW_HEAD
    transport.head = second_head
    second = worker.poll_once()
    transport.head = HEAD
    third = worker.poll_once()

    assert first.outcome == "complete" and first.result is not None
    assert second.outcome == "complete" and second.result is not None
    assert third.outcome == "complete" and third.result is not None
    assert (
        first.result.record.identity.generation,
        second.result.record.identity.generation,
        third.result.record.identity.generation,
    ) == (1, 2, 3)
    assert third.result.record.job_key != first.result.record.job_key
    assert worker.store.load_job(first.result.record.job_key).state is JobState.OBSOLETE
    assert len(transport.comments) == 1
    assert "generation `3`" in transport.comments[0]["body"]


def test_worker_pending_publish_failure_retries_until_old_pass_is_cleared(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")
    transport = FakeTransport(pr_heads=[HEAD] * 8 + [NEW_HEAD] * 20, fail_writes={3})
    token_calls = []
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    assert worker.run(event(), generation=1).outcome == "complete"
    assert "PASS" in transport.comments[0]["body"]

    failed_pending = worker.run(event(NEW_HEAD, "evt-new"), generation=2)
    assert failed_pending.outcome == "publish_failed"
    assert failed_pending.record.failure_code == "pending_publish_error"

    retried = worker.run(event(NEW_HEAD, "evt-new"), generation=2)
    assert retried.outcome == "complete"
    assert retried.record.attempts == 2
    assert len(transport.comments) == 1
    assert f"head `{NEW_HEAD}`" in transport.comments[0]["body"]
    assert "generation `2`" in transport.comments[0]["body"]


def test_worker_preserves_sanitized_evidence_per_incomplete_attempt(tmp_path):
    transport = FakeTransport()
    token_calls = []
    attempt_num = 0

    def evaluate(identity):
        nonlocal attempt_num
        attempt_num += 1
        return {
            **passing_evidence(identity),
            "status": "INCOMPLETE",
            "summary": f"<script>attempt-{attempt_num}</script> https://evil.example @user",
            "mutation_counts": f"killed={attempt_num}; survived=0; errors=0; timeouts=0; unrun=0",
        }

    worker = build_worker(tmp_path, transport, evaluate, token_calls)
    first = worker.run(event(), generation=1)
    second = worker.run(event(), generation=1)

    assert first.outcome == "incomplete" and second.outcome == "incomplete"
    first_saved = json.loads(
        worker.store.evidence_path(first.record.job_key, 1).read_text(encoding="utf-8")
    )
    second_saved = json.loads(
        worker.store.evidence_path(second.record.job_key, 2).read_text(encoding="utf-8")
    )
    assert "killed=1" in first_saved["rendered_summary"]
    assert "killed=2" in second_saved["rendered_summary"]
    for saved in (first_saved, second_saved):
        body = saved["rendered_summary"]
        assert "<script>" not in body
        assert "https://evil.example" not in body
        assert "link removed" in body
        assert "@user" not in body


def test_worker_saves_sanitized_fallback_without_leaking_error_or_forbidden_fields(
    tmp_path,
):
    transport = FakeTransport()
    token_calls = []
    calls = 0

    def evaluate(identity):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("ghp_super_secret_token")
        return {
            **passing_evidence(identity),
            "raw_prompt": "private-prompt-content",
        }

    worker = build_worker(tmp_path, transport, evaluate, token_calls)
    first = worker.run(event(), generation=1)
    second = worker.run(event(), generation=1)

    assert (
        first.outcome == "incomplete" and first.record.failure_code == "execution_error"
    )
    assert (
        second.outcome == "incomplete"
        and second.record.failure_code == "execution_error"
    )
    ev1 = worker.store.evidence_path(first.record.job_key, 1).read_text(
        encoding="utf-8"
    )
    ev2 = worker.store.evidence_path(second.record.job_key, 2).read_text(
        encoding="utf-8"
    )
    assert "ghp_super_secret_token" not in ev1
    assert "INCOMPLETE" in ev1
    assert "private-prompt-content" not in ev2
    assert "raw_prompt" not in ev2
    assert "INCOMPLETE" in ev2


def test_worker_recovers_crash_after_final_intent_before_dispatch(
    tmp_path, monkeypatch
):
    transport = FakeTransport()
    token_calls = []
    worker = build_worker(tmp_path, transport, passing_evidence, token_calls)
    record_intent = worker.store.record_publish_intent

    def crash_after_final_intent(line_key, *, job_key, attempt):
        path = record_intent(line_key, job_key=job_key, attempt=attempt)
        if transport.comments:
            raise KeyboardInterrupt("synthetic crash before final dispatch")
        return path

    monkeypatch.setattr(worker.store, "record_publish_intent", crash_after_final_intent)
    with pytest.raises(KeyboardInterrupt, match="before final dispatch"):
        worker.run(event(), generation=1)

    identity = event().to_identity()
    assert worker.store.reconciliation_required(identity.line_key)
    assert token_calls == ["called"]
    assert len(transport.comments) == 1
    assert "- **Status:** INCOMPLETE" in transport.comments[0]["body"]

    restarted = build_worker(tmp_path, transport, passing_evidence, token_calls)
    recovered = restarted.poll_once()

    assert recovered.outcome == "complete"
    assert recovered.result is not None
    assert recovered.result.record.state is JobState.COMPLETE
    assert recovered.result.record.attempts == 2
    assert not restarted.store.reconciliation_required(identity.line_key)
    assert len(transport.comments) == 1
    assert "- **Status:** PASS" in transport.comments[0]["body"]


@pytest.mark.parametrize("interruption", [OSError, KeyboardInterrupt])
def test_worker_never_reposts_after_ambiguous_initial_pending_post(
    tmp_path, interruption
):
    class DelayedPostTransport(FakeTransport):
        def request(self, method, url, headers, body=None):
            if method == "POST" and not any(call[0] == "POST" for call in self.calls):
                self.calls.append((method, url, dict(headers), body))
                raise interruption(
                    "synthetic interruption before the comment is visible"
                )
            return super().request(method, url, headers, body)

    transport = DelayedPostTransport()
    token_calls = []
    evaluation_calls = []

    def evaluate(identity):
        evaluation_calls.append(identity)
        return passing_evidence(identity)

    worker = build_worker(tmp_path, transport, evaluate, token_calls)
    if interruption is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt, match="before the comment is visible"):
            worker.run(event(), generation=1)
    else:
        first = worker.run(event(), generation=1)
        assert first.outcome == "publish_uncertain"
        assert first.record.state is JobState.PUBLISH_FAILED
    assert transport.comments == []

    restarted = build_worker(tmp_path, transport, evaluate, token_calls)
    line_key = event().to_identity().line_key
    for watcher in (worker, restarted, restarted):
        polled = watcher.poll_once()
        assert polled.outcome == "publish_uncertain"
        assert polled.failure_code == "uncertain_publish_error"
        assert watcher.store.reconciliation_required(line_key)

    writes = [
        call for call in transport.calls if call[0] in {"POST", "PATCH", "DELETE"}
    ]
    assert [call[0] for call in writes] == ["POST"]
    assert "- **Status:** INCOMPLETE" in json.loads(writes[0][3])["body"]
    assert evaluation_calls == []


def test_worker_crash_after_remote_pass_persists_intent_and_reconciles_on_restart(
    tmp_path,
):
    from specoracle.delivery.publisher_process import PublisherProcessError

    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    store = JobStore(tmp_path / "jobs")

    class RecordingTransport(FakeTransport):
        def __init__(self):
            super().__init__()
            self.seen_bodies: list[str] = []

        def request(self, method, url, headers, body=None):
            res = super().request(method, url, headers, body)
            if method in {"POST", "PATCH"} and self.comments:
                self.seen_bodies.append(self.comments[0]["body"])
            return res

    transport = RecordingTransport()
    token_calls: list[str] = []

    class CrashAfterPassPublisher(PublisherAdapter):
        def publish(
            self,
            identity,
            fields,
            *,
            current_ticket_digest,
            current_plan_digest,
            before_write=None,
            after_write=None,
            on_rejected=None,
            on_created=None,
            allow_create=True,
            retire_matching=False,
            retire_comment_id=None,
            target_comment_id=None,
        ):
            publication = super().publish(
                identity,
                fields,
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
            if fields.get("status") == "PASS":
                raise KeyboardInterrupt
            return publication

    crashed_worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=CrashAfterPassPublisher(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    try:
        crashed_worker.run(event(), generation=1)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("synthetic post-PASS crash was swallowed")

    line_key = event().to_identity().line_key
    assert "PASS" in transport.comments[0]["body"]
    original_comment_id = transport.comments[0]["id"]
    assert store.reconciliation_required(line_key) is True

    # Dry-run restart must not accept complete or dry_run_complete while intent exists.
    dry_restart = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=None,
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
        dry_run=True,
    )
    assert dry_restart.recovered_jobs[0].state is JobState.QUEUED
    assert dry_restart.pending_reconciliations == (line_key,)
    dry_poll = dry_restart.poll_once()
    assert dry_poll.outcome == "publish_uncertain"
    assert dry_poll.failure_code == "uncertain_publish_error"
    assert store.reconciliation_required(line_key) is True

    # Live restart with a child nonzero/malformed response after final write keeps
    # uncertainty persisted and never marks the job COMPLETE.
    class MalformedAfterPassPublisher(PublisherAdapter):
        def publish(
            self,
            identity,
            fields,
            *,
            current_ticket_digest,
            current_plan_digest,
            before_write=None,
            after_write=None,
            on_rejected=None,
            on_created=None,
            allow_create=True,
            retire_matching=False,
            retire_comment_id=None,
            target_comment_id=None,
        ):
            res = super().publish(
                identity,
                fields,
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
            if fields.get("status") == "PASS":
                raise PublisherProcessError("publisher response was malformed")
            return res

    bad_child_worker = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=MalformedAfterPassPublisher(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    bad_poll = bad_child_worker.poll_once()
    assert bad_poll.outcome == "publish_uncertain"
    assert bad_poll.failure_code == "uncertain_publish_error"
    assert bad_poll.result is not None
    assert bad_poll.result.record.state is JobState.PUBLISH_FAILED
    assert bad_poll.result.record.failure_code == "uncertain_publish_error"
    assert store.reconciliation_required(line_key) is True
    assert len(transport.comments) == 1
    uncertain_comment_id = transport.comments[0]["id"]
    assert uncertain_comment_id != original_comment_id

    # The write callback recorded the PATCH target before the response was lost.
    # A restart can retire that target and publish a fresh verdict.
    transport.seen_bodies.clear()
    live_restart = DeliveryWorker(
        policy=policy,
        store=JobStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    live_poll = live_restart.poll_once()
    assert live_poll.outcome == "complete"
    assert store.reconciliation_required(line_key) is False
    assert len(transport.comments) == 1
    assert transport.comments[0]["id"] not in {
        original_comment_id,
        uncertain_comment_id,
    }
    assert "- **Status:** PASS" in transport.comments[0]["body"]


@pytest.mark.parametrize("crash_after", ["journal", "jobs", "line"])
def test_verified_completion_and_intent_clear_recover_from_one_journal(
    tmp_path, crash_after
):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )

    transport = FakeTransport()
    token_calls: list[str] = []

    class InterruptCompletionStore(JobStore):
        def transition(self, job_key, target, **kwargs):
            if target is JobState.COMPLETE:
                self._crash_after = crash_after
            try:
                return super().transition(job_key, target, **kwargs)
            finally:
                self._crash_after = None

    worker = DeliveryWorker(
        policy=policy,
        store=InterruptCompletionStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    with pytest.raises(StoreInterruptedError):
        worker.run(event(), generation=1)

    line_key = event().to_identity().line_key
    assert len(transport.comments) == 1
    assert "- **Status:** PASS" in transport.comments[0]["body"]
    recovered_store = JobStore(tmp_path / "jobs")
    worker = DeliveryWorker(
        policy=policy,
        store=recovered_store,
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )
    completed = recovered_store.current_job(REPO, 8, "p5-demo-v1")
    assert completed is not None
    assert completed.state is JobState.COMPLETE
    assert completed.attempts == 1
    assert completed.recoveries == 0
    assert recovered_store.reconciliation_required(line_key) is False
    assert worker.poll_once().outcome == "already_complete"
    assert worker.run(event(), generation=1).outcome == "already_complete"
    assert token_calls == ["called", "called"]
    assert recovered_store.load_job(completed.job_key) == completed


def test_worker_final_publish_rejects_write_if_intent_persistence_fails(tmp_path):
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )

    class FailingIntentStore(JobStore):
        def record_publish_intent(self, line_key: str, *, job_key: str, attempt: int):
            if transport.comments:
                raise OSError("disk full")
            return super().record_publish_intent(
                line_key, job_key=job_key, attempt=attempt
            )

    transport = FakeTransport()
    token_calls: list[str] = []
    worker = DeliveryWorker(
        policy=policy,
        store=FailingIntentStore(tmp_path / "jobs"),
        fetcher=GitHubFetcher(policy, transport),
        publisher=PublisherAdapter(policy, transport, token_calls),
        evaluate=passing_evidence,
        ticket_digest=lambda: DIGEST,
        plan_digest=lambda: DIGEST,
    )

    result = worker.run(event(), generation=1)
    assert result.outcome == "publish_failed"
    assert result.record.state is JobState.PUBLISH_FAILED
    assert result.record.failure_code == "publish_error"
    # Only the pending INCOMPLETE publish called the publisher; final PASS did not.
    assert token_calls == ["called"]
    assert "PASS" not in transport.comments[0]["body"]
