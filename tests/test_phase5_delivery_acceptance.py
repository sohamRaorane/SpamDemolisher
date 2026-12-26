"""Synthetic acceptance tests for the Phase 5 delivery boundary."""

import json

import pytest

from evals.phase5_github_delivery import format_dry_run
from specoracle.delivery.github import HttpResponse
from specoracle.delivery.identity import DeliveryPolicy, JobIdentity
from specoracle.delivery.publisher import GitHubPublisher, PublishError, render_summary

REPO, BASE, HEAD, DIGEST = "acme/widgets", "a" * 40, "b" * 40, "c" * 64


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, headers, body=None):
        self.calls.append((method, url, dict(headers), body))
        return self.responses.pop(0)


def response(status, payload):
    return HttpResponse(status, {}, json.dumps(payload).encode())


def identity(head=HEAD):
    return JobIdentity(REPO, 8, BASE, head, DIGEST, DIGEST, "p5-demo-v1", "event-1")


def current_pr(head=HEAD):
    return {
        "number": 8,
        "head": {"sha": head, "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "repo": {"full_name": REPO}},
    }


def evidence(ident, status="PASS"):
    return {
        "status": status,
        "checked_revision": ident.head_sha,
        "scope": "approved test scope",
        "summary": "Synthetic evidence.",
        "unresolved_requirements": "none",
        "strongest_example": "No failing example reproduced.",
        "mutation_counts": "killed=1; survived=0; errors=0; timeouts=0; unrun=0",
        "replay": f"python -m evals.phase5_github_delivery --replay {ident.base_sha} {ident.head_sha} --state-dir STATE_DIR",
        "tests": "sandbox evidence collected",
        "limitations": "none",
    }


def test_duplicate_delivery_updates_one_current_summary():
    ident = identity()
    marker = render_summary(ident, {"status": "PASS"}).splitlines()[0]
    transport = FakeTransport(
        [
            response(200, current_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, current_pr()),
            response(201, {"id": 4}),
            response(200, current_pr()),
            response(200, current_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(
                200,
                [{"id": 4, "body": marker, "user": {"login": "specoracle-bot"}}],
            ),
            response(200, current_pr()),
            response(200, {"id": 4}),
            response(200, current_pr()),
        ]
    )
    pub = GitHubPublisher(
        DeliveryPolicy(
            frozenset({REPO}),
            approved_pull_requests=frozenset({(REPO, 8)}),
            approved_policy_versions=frozenset({"p5-demo-v1"}),
        ),
        "specoracle-bot",
        transport,
    )
    assert not pub.publish(
        ident,
        evidence(ident),
        "synthetic-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    ).updated
    assert pub.publish(
        ident,
        evidence(ident),
        "synthetic-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    ).updated
    assert [call[0] for call in transport.calls] == [
        "GET",
        "GET",
        "GET",
        "GET",
        "POST",
        "GET",
        "GET",
        "GET",
        "GET",
        "GET",
        "PATCH",
        "GET",
    ]
    assert transport.calls[-2][1] == (
        "https://api.github.com/repos/acme/widgets/issues/comments/4"
    )


def test_new_binding_updates_the_publisher_owned_review_line_comment():
    old_identity = identity()
    new_identity = JobIdentity(
        REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", "event-2", generation=2
    )
    old_marker = render_summary(old_identity, {"status": "PASS"}).splitlines()[0]
    transport = FakeTransport(
        [
            response(200, current_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(
                200,
                [{"id": 77, "body": old_marker, "user": {"login": "specoracle-bot"}}],
            ),
            response(200, current_pr()),
            response(200, {"id": 77}),
            response(200, current_pr()),
        ]
    )
    result = GitHubPublisher(
        DeliveryPolicy(
            frozenset({REPO}),
            approved_pull_requests=frozenset({(REPO, 8)}),
            approved_policy_versions=frozenset({"p5-demo-v1"}),
        ),
        "specoracle-bot",
        transport,
    ).publish(
        new_identity,
        evidence(new_identity),
        "synthetic-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    )
    assert result.updated and result.comment_id == 77
    assert [call[0] for call in transport.calls] == [
        "GET",
        "GET",
        "GET",
        "GET",
        "PATCH",
        "GET",
    ]


def test_stale_head_is_not_publishable_and_recovery_keeps_identity(tmp_path):
    from specoracle.delivery.store import JobStore

    store = JobStore(tmp_path / "jobs")
    from specoracle.delivery.identity import CurrentRefs, DeliveryEvent, DeliveryPolicy

    event = DeliveryEvent("event-1", REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1")
    refs = CurrentRefs(REPO, 8, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", 1)
    policy = DeliveryPolicy(frozenset({REPO}))
    assert store.submit(event, policy, refs)[0].identity.head_sha == HEAD
    assert (
        JobStore(tmp_path / "jobs").load_job(identity().job_key).identity.head_sha
        == HEAD
    )
    assert identity("d" * 40).job_key != identity().job_key


def test_credentials_are_only_attached_to_publisher_request():
    transport = FakeTransport(
        [
            response(200, current_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, current_pr()),
            response(201, {"id": 1}),
            response(200, current_pr()),
        ]
    )
    GitHubPublisher(
        DeliveryPolicy(
            frozenset({REPO}),
            approved_pull_requests=frozenset({(REPO, 8)}),
            approved_policy_versions=frozenset({"p5-demo-v1"}),
        ),
        "specoracle-bot",
        transport,
    ).publish(
        identity(),
        evidence(identity()),
        "synthetic-token",
        current_ticket_digest=lambda: DIGEST,
        current_plan_digest=lambda: DIGEST,
    )
    authorized = [call for call in transport.calls if "Authorization" in call[2]]
    assert [call[0] for call in authorized] == ["GET", "GET", "POST"]
    assert all(
        call[2]["Authorization"] == "Bearer synthetic-token" for call in authorized
    )
    assert all(
        "Authorization" not in call[2]
        for call in transport.calls
        if "/pulls/" in call[1]
    )
    assert all("synthetic-token" not in repr(call[3]) for call in transport.calls)


@pytest.mark.parametrize(
    ("live_head", "ticket_digest"),
    [("d" * 40, DIGEST), (HEAD, "e" * 64)],
)
def test_publisher_rechecks_live_head_and_ticket_before_comment_write(
    live_head, ticket_digest
):
    transport = FakeTransport([response(200, current_pr(live_head))])
    publisher = GitHubPublisher(
        DeliveryPolicy(frozenset({REPO})), "specoracle-bot", transport
    )
    with pytest.raises(PublishError, match="changed"):
        publisher.publish(
            identity(),
            evidence(identity()),
            "synthetic-token",
            current_ticket_digest=lambda: ticket_digest,
            current_plan_digest=lambda: DIGEST,
        )
    assert len(transport.calls) == 1
    assert "Authorization" not in transport.calls[0][2]


def test_publisher_rejects_unapproved_pr_before_http():
    transport = FakeTransport([])
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    with pytest.raises(PublishError, match="not approved"):
        GitHubPublisher(policy, "specoracle-bot", transport).publish(
            JobIdentity(REPO, 9, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", "event-1"),
            evidence(
                JobIdentity(
                    REPO, 9, BASE, HEAD, DIGEST, DIGEST, "p5-demo-v1", "event-1"
                )
            ),
            "synthetic-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert transport.calls == []


def test_publisher_rechecks_inputs_after_comment_lookup():
    transport = FakeTransport(
        [
            response(200, current_pr()),
            response(200, {"login": "specoracle-bot"}),
            response(200, []),
            response(200, current_pr("d" * 40)),
        ]
    )
    publisher = GitHubPublisher(
        DeliveryPolicy(
            frozenset({REPO}),
            approved_pull_requests=frozenset({(REPO, 8)}),
            approved_policy_versions=frozenset({"p5-demo-v1"}),
        ),
        "specoracle-bot",
        transport,
    )
    with pytest.raises(PublishError, match="changed before publication"):
        publisher.publish(
            identity(),
            evidence(identity()),
            "synthetic-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    assert [call[0] for call in transport.calls] == ["GET", "GET", "GET", "GET"]
    assert "Authorization" not in transport.calls[0][2]
    assert "Authorization" in transport.calls[1][2]
    assert "Authorization" not in transport.calls[3][2]


def test_review_failure_and_publish_failure_remain_distinct():
    with pytest.raises(PublishError):
        GitHubPublisher(
            DeliveryPolicy(
                frozenset({REPO}),
                approved_pull_requests=frozenset({(REPO, 8)}),
                approved_policy_versions=frozenset({"p5-demo-v1"}),
            ),
            "specoracle-bot",
            FakeTransport([response(200, current_pr()), response(403, {})]),
        ).publish(
            identity(),
            evidence(identity(), "INCOMPLETE"),
            "synthetic-token",
            current_ticket_digest=lambda: DIGEST,
            current_plan_digest=lambda: DIGEST,
        )
    summary = render_summary(
        identity(), {"status": "INCOMPLETE", "summary": "review failed"}
    )
    assert "INCOMPLETE" in summary


def test_summary_rejects_revision_that_does_not_match_job_head():
    with pytest.raises(PublishError, match="bound job head"):
        render_summary(identity(), {"status": "PASS", "checked_revision": "d" * 40})


def test_summary_preserves_only_valid_bound_replay_command():
    ident = identity()
    command = (
        f"python -m evals.phase5_github_delivery --replay {BASE} {HEAD} "
        "--state-dir STATE_DIR"
    )
    rendered = render_summary(ident, {"status": "WARN", "replay": command})
    assert f"`{command}`" in rendered
    with pytest.raises(PublishError, match="bound local replay"):
        render_summary(ident, {"status": "WARN", "replay": "--dry-run"})
    with pytest.raises(PublishError, match="bound local replay"):
        render_summary(
            ident,
            {
                "status": "WARN",
                "replay": f"python -m evals.phase5_github_delivery --replay {BASE} {HEAD}",
            },
        )


def test_dry_run_is_sanitized_and_bound_to_exact_refs():
    ident = identity()
    payload = format_dry_run(
        ident,
        {
            "status": "WARN",
            "checked_revision": HEAD,
            "summary": "Synthetic evidence.",
            "tests": "local suite",
            "limitations": "no publish",
        },
    )
    assert payload["base_sha"] == BASE and payload["head_sha"] == HEAD
    assert payload["pr_number"] == 8 and payload["repository"] == REPO
    assert "synthetic-token" not in json.dumps(payload)
    assert payload["published"] is False
    assert payload["evidence"]["checked_revision"] == HEAD


def _seed_demo_store(
    state_dir,
    *,
    repository=None,
    pr_number=None,
    base_sha=BASE,
    head_sha=HEAD,
    generation=1,
):
    from evals import phase5_github_delivery as mod
    from specoracle.delivery.identity import CurrentRefs, DeliveryEvent
    from specoracle.delivery.store import JobStore

    repo = mod.DEFAULT_REPOSITORY if repository is None else repository
    pr = mod.DEFAULT_PR if pr_number is None else pr_number
    policy = DeliveryPolicy(
        frozenset({repo}),
        approved_pull_requests=frozenset({(repo, pr)}),
        approved_policy_versions=frozenset({mod.POLICY_VERSION}),
        approved_ticket_digests=frozenset({mod.APPROVED_TICKET_DIGEST}),
        approved_plan_digests=frozenset({mod.APPROVED_PLAN_DIGEST}),
    )
    store = JobStore(state_dir)
    record, _ = store.submit(
        DeliveryEvent(
            f"evt-{generation}-{head_sha[:8]}",
            repo,
            pr,
            base_sha,
            head_sha,
            mod.APPROVED_TICKET_DIGEST,
            mod.APPROVED_PLAN_DIGEST,
            mod.POLICY_VERSION,
        ),
        policy,
        CurrentRefs(
            repo,
            pr,
            base_sha,
            head_sha,
            mod.APPROVED_TICKET_DIGEST,
            mod.APPROVED_PLAN_DIGEST,
            mod.POLICY_VERSION,
            generation,
        ),
    )
    return record


def test_replay_does_not_report_stale_artifact_path_when_not_promoted(
    tmp_path, monkeypatch
):
    from evals import phase5_github_delivery as mod

    state_dir = tmp_path / "state"
    record = _seed_demo_store(state_dir, base_sha=BASE, head_sha=HEAD, generation=2)

    class NoPromoteEvaluator:
        def __init__(self, **_kwargs):
            self.last_report_promoted = False

        def __call__(self, ident):
            return {
                "status": "INCOMPLETE",
                "checked_revision": ident.head_sha,
            }

    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )
    monkeypatch.setattr(mod, "CliReviewEvaluator", NoPromoteEvaluator)

    result = mod.replay(base_sha=BASE, head_sha=HEAD, state_dir=state_dir)
    assert result["report_path"] is None
    assert result["evidence"]["status"] == "INCOMPLETE"
    assert result["job_key"] == record.job_key
    assert result["generation"] == 2


def test_replay_rejects_arbitrary_head_and_missing_or_untrusted_bindings(
    tmp_path, monkeypatch
):
    from evals import phase5_github_delivery as mod
    from specoracle.delivery.identity import DeliveryEvent
    from specoracle.delivery.store import JobStore

    called = []

    class ForbiddenEvaluator:
        def __init__(self, **_kwargs):
            called.append("init")

        def __call__(self, ident):
            called.append(ident)
            raise AssertionError("evaluator must not be called for unbound replay")

    monkeypatch.setattr(mod, "CliReviewEvaluator", ForbiddenEvaluator)
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    with pytest.raises(ValueError, match="trusted state_dir"):
        mod.replay(base_sha=BASE, head_sha=HEAD)

    missing_dir = tmp_path / "does-not-exist"
    with pytest.raises(ValueError, match="missing or does not contain"):
        mod.replay(base_sha=BASE, head_sha=HEAD, state_dir=missing_dir)
    assert not missing_dir.exists()

    state_dir = tmp_path / "state"
    _seed_demo_store(state_dir, base_sha=BASE, head_sha=HEAD, generation=1)
    arbitrary_head = "e" * 40
    with pytest.raises(ValueError, match="not recorded for approved PR #8"):
        mod.replay(base_sha=BASE, head_sha=arbitrary_head, state_dir=state_dir)

    # Non-live stale obsolete event submitted against current HEAD must not authorize replay.
    unlive_head = "f" * 40
    store = JobStore(state_dir)
    from specoracle.delivery.identity import CurrentRefs

    store.submit(
        DeliveryEvent(
            "evt-unlive",
            mod.DEFAULT_REPOSITORY,
            mod.DEFAULT_PR,
            BASE,
            unlive_head,
            mod.APPROVED_TICKET_DIGEST,
            mod.APPROVED_PLAN_DIGEST,
            mod.POLICY_VERSION,
        ),
        mod._demo_policy(),
        CurrentRefs(
            mod.DEFAULT_REPOSITORY,
            mod.DEFAULT_PR,
            BASE,
            HEAD,
            mod.APPROVED_TICKET_DIGEST,
            mod.APPROVED_PLAN_DIGEST,
            mod.POLICY_VERSION,
            1,
        ),
    )
    with pytest.raises(ValueError, match="not recorded for approved PR #8"):
        mod.replay(base_sha=BASE, head_sha=unlive_head, state_dir=state_dir)

    # Wrong PR number in another store must not authorize replay as PR #8.
    wrong_pr_dir = tmp_path / "wrong-pr"
    _seed_demo_store(wrong_pr_dir, pr_number=9, base_sha=BASE, head_sha=arbitrary_head)
    with pytest.raises(ValueError, match="not recorded for approved PR #8"):
        mod.replay(base_sha=BASE, head_sha=arbitrary_head, state_dir=wrong_pr_dir)

    # Digest disagreement with trusted record fails before evaluator runs.
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: ("0" * 64, mod.APPROVED_PLAN_DIGEST),
    )
    with pytest.raises(ValueError, match="reviewer-approved"):
        mod.replay(base_sha=BASE, head_sha=HEAD, state_dir=state_dir)

    assert called == []


def test_replay_cli_requires_state_dir_and_exits_nonzero_on_incomplete(
    tmp_path, monkeypatch
):
    import sys

    from evals import phase5_github_delivery as mod

    monkeypatch.setattr(sys, "argv", ["phase5_github_delivery", "--replay", BASE, HEAD])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 2

    state_dir = tmp_path / "state"
    _seed_demo_store(state_dir, base_sha=BASE, head_sha=HEAD, generation=1)
    monkeypatch.setattr(
        mod,
        "replay",
        lambda **_kwargs: {
            "evidence": {
                "status": "INCOMPLETE",
                "mutation_counts": "unavailable",
                "tests": "Specification tests passed.",
            }
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "phase5_github_delivery",
            "--replay",
            BASE,
            HEAD,
            "--state-dir",
            str(state_dir),
        ],
    )
    assert mod.main() == 1


def test_dry_run_emits_and_persists_validated_incomplete_evidence_with_nonzero_exit(
    tmp_path, monkeypatch, capsys
):
    import sys

    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import PrMetadata

    fake_script = tmp_path / "evals" / "phase5_github_delivery.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    (tmp_path / mod.CASE_PATH).mkdir(parents=True)
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    class FakeFetcher:
        def __init__(self, policy):
            self.policy = policy

        def fetch_pr(self, repository, pr_number):
            return PrMetadata(repository, pr_number, BASE, HEAD)

        def current_refs(
            self,
            *,
            repository,
            pr_number,
            policy_version,
            ticket_digest,
            plan_digest,
            generation,
        ):
            from specoracle.delivery.identity import CurrentRefs

            return CurrentRefs(
                repository,
                pr_number,
                BASE,
                HEAD,
                ticket_digest,
                plan_digest,
                policy_version,
                generation,
            )

    detailed_report = (
        "# SpecOracle check report\n\n"
        "**Status:** INCOMPLETE\n"
        f"**Checked revision:** `{HEAD}`\n\n"
        "Specification tests: **passed**\n"
        "Mutation results are unavailable.\n"
    )

    class PartialIncompleteEvaluator:
        def __init__(self, *, report_path=None, **_kwargs):
            self.report_path = report_path
            self.last_report_promoted = False

        def __call__(self, ident):
            assert self.report_path is not None
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text(detailed_report, encoding="utf-8")
            self.last_report_promoted = True
            return {
                "status": "INCOMPLETE",
                "checked_revision": ident.head_sha,
                "scope": "Boundary eligibility: is_eligible(age: int) -> bool.",
                "summary": "INCOMPLETE review: mutation evidence unavailable; validated partial evidence preserved.",
                "unresolved_requirements": "Clause states: satisfied 1, unknown 1; unmatched changed callables: none.",
                "strongest_example": "No confirmed boundary mismatch was recorded in the incomplete report.",
                "mutation_counts": "unavailable",
                "replay": f"python -m evals.phase5_github_delivery --replay {BASE} {HEAD} --state-dir STATE_DIR",
                "tests": "Specification tests passed.",
                "limitations": "Evidence is incomplete; no successful check is claimed.",
            }

    monkeypatch.setattr(mod, "GitHubFetcher", FakeFetcher)
    monkeypatch.setattr(mod, "CliReviewEvaluator", PartialIncompleteEvaluator)
    monkeypatch.setattr(sys, "argv", ["phase5_github_delivery", "--dry-run"])

    exit_code = mod.main()
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    persisted = tmp_path / "artifacts" / "phase-5-github-delivery-dry-run.md"

    assert exit_code == 1
    assert payload["published"] is False
    assert payload["base_sha"] == BASE and payload["head_sha"] == HEAD
    assert payload["evidence"]["status"] == "INCOMPLETE"
    assert payload["evidence"]["tests"] == "Specification tests passed."
    assert payload["evidence"]["mutation_counts"] == "unavailable"
    assert payload["report_path"] == "artifacts/phase-5-github-delivery-dry-run.md"
    assert persisted.is_file()
    assert persisted.read_text(encoding="utf-8") == detailed_report
    assert list(persisted.parent.glob(".specoracle-dry-run-*")) == []


def test_dry_run_does_not_persist_report_if_pr_refs_change_on_final_recheck(
    tmp_path, monkeypatch
):
    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import PrMetadata
    from specoracle.delivery.identity import CurrentRefs

    fake_script = tmp_path / "evals" / "phase5_github_delivery.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    (tmp_path / mod.CASE_PATH).mkdir(parents=True)
    persisted = tmp_path / "artifacts" / "phase-5-github-delivery-dry-run.md"
    persisted.parent.mkdir(parents=True)
    persisted.write_text("prior report", encoding="utf-8")
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    class MovingFetcher:
        def __init__(self, policy):
            self.policy = policy
            self.fetch_calls = 0

        def fetch_pr(self, repository, pr_number):
            self.fetch_calls += 1
            head = HEAD if self.fetch_calls == 1 else "e" * 40
            return PrMetadata(repository, pr_number, BASE, head)

        def current_refs(
            self,
            *,
            repository,
            pr_number,
            policy_version,
            ticket_digest,
            plan_digest,
            generation,
        ):
            return CurrentRefs(
                repository,
                pr_number,
                BASE,
                HEAD,
                ticket_digest,
                plan_digest,
                policy_version,
                generation,
            )

    class WritingEvaluator:
        def __init__(self, *, report_path=None, **_kwargs):
            self.report_path = report_path
            self.last_report_promoted = False

        def __call__(self, ident):
            self.report_path.write_text("stale report", encoding="utf-8")
            self.last_report_promoted = True
            return {
                "status": "INCOMPLETE",
                "checked_revision": ident.head_sha,
                "tests": "Specification tests passed.",
                "mutation_counts": "unavailable",
            }

    monkeypatch.setattr(mod, "GitHubFetcher", MovingFetcher)
    monkeypatch.setattr(mod, "CliReviewEvaluator", WritingEvaluator)

    with pytest.raises(RuntimeError, match="PR refs changed"):
        mod.dry_run()
    assert persisted.read_text(encoding="utf-8") == "prior report"
    assert list(persisted.parent.glob(".specoracle-dry-run-*")) == []


def test_dry_run_rejects_evidence_save_error_after_pass_with_incomplete_nonzero_exit(
    tmp_path, monkeypatch, capsys
):
    import sys

    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import PrMetadata
    from specoracle.delivery.identity import CurrentRefs
    from specoracle.delivery.store import JobStore

    fake_script = tmp_path / "evals" / "phase5_github_delivery.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    (tmp_path / mod.CASE_PATH).mkdir(parents=True)
    persisted = tmp_path / "artifacts" / "phase-5-github-delivery-dry-run.md"
    persisted.parent.mkdir(parents=True)
    persisted.write_text("prior report", encoding="utf-8")
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    class FakeFetcher:
        def __init__(self, policy):
            self.policy = policy

        def fetch_pr(self, repository, pr_number):
            return PrMetadata(repository, pr_number, BASE, HEAD)

        def current_refs(
            self,
            *,
            repository,
            pr_number,
            policy_version,
            ticket_digest,
            plan_digest,
            generation,
        ):
            return CurrentRefs(
                repository,
                pr_number,
                BASE,
                HEAD,
                ticket_digest,
                plan_digest,
                policy_version,
                generation,
            )

    class PassingEvaluator:
        def __init__(self, *, report_path=None, **_kwargs):
            self.report_path = report_path
            self.last_report_promoted = False

        def __call__(self, ident):
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text("# PASS report\n", encoding="utf-8")
            self.last_report_promoted = True
            return evidence(ident, "PASS")

    def fail_save_evidence(self, job_key, attempt, rendered_summary):
        raise OSError("disk full while saving evidence")

    monkeypatch.setattr(mod, "GitHubFetcher", FakeFetcher)
    monkeypatch.setattr(mod, "CliReviewEvaluator", PassingEvaluator)
    monkeypatch.setattr(JobStore, "save_evidence", fail_save_evidence)
    monkeypatch.setattr(sys, "argv", ["phase5_github_delivery", "--dry-run"])

    exit_code = mod.main()
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 2
    assert payload == {"mode": "live-ref-dry-run", "status": "INCOMPLETE"}
    assert "PASS" not in captured.out
    assert persisted.read_text(encoding="utf-8") == "prior report"
    assert list(persisted.parent.glob(".specoracle-dry-run-*")) == []


@pytest.mark.parametrize("evaluator_status", ["PASS", "INCOMPLETE"])
def test_dry_run_rejects_ref_check_failure_after_saving_evidence(
    tmp_path, monkeypatch, capsys, evaluator_status
):
    import sys

    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import GitHubTransportError, PrMetadata
    from specoracle.delivery.identity import CurrentRefs
    from specoracle.delivery.store import JobStore

    fake_script = tmp_path / "evals" / "phase5_github_delivery.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    (tmp_path / mod.CASE_PATH).mkdir(parents=True)
    persisted = tmp_path / "artifacts" / "phase-5-github-delivery-dry-run.md"
    persisted.parent.mkdir(parents=True)
    persisted.write_text("prior report", encoding="utf-8")
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    saved_evidence = []
    evidence_at_ref_check = []
    save_evidence = JobStore.save_evidence

    def track_saved_evidence(self, job_key, attempt, rendered_summary):
        path = save_evidence(self, job_key, attempt, rendered_summary)
        saved_evidence.append(path)
        return path

    class FlakyRefFetcher:
        def __init__(self, policy):
            self.policy = policy
            self.current_refs_calls = 0

        def fetch_pr(self, repository, pr_number):
            return PrMetadata(repository, pr_number, BASE, HEAD)

        def current_refs(
            self,
            *,
            repository,
            pr_number,
            policy_version,
            ticket_digest,
            plan_digest,
            generation,
        ):
            self.current_refs_calls += 1
            if self.current_refs_calls == 2:
                evidence_at_ref_check.extend(
                    path.read_text(encoding="utf-8") for path in saved_evidence
                )
                raise GitHubTransportError("transient github timeout")
            return CurrentRefs(
                repository,
                pr_number,
                BASE,
                HEAD,
                ticket_digest,
                plan_digest,
                policy_version,
                generation,
            )

    class WritingEvaluator:
        def __init__(self, *, report_path=None, **_kwargs):
            self.report_path = report_path
            self.last_report_promoted = False

        def __call__(self, ident):
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text(
                f"# {evaluator_status} report\n", encoding="utf-8"
            )
            self.last_report_promoted = True
            return evidence(ident, evaluator_status)

    monkeypatch.setattr(mod, "GitHubFetcher", FlakyRefFetcher)
    monkeypatch.setattr(mod, "CliReviewEvaluator", WritingEvaluator)
    monkeypatch.setattr(JobStore, "save_evidence", track_saved_evidence)
    monkeypatch.setattr(sys, "argv", ["phase5_github_delivery", "--dry-run"])

    exit_code = mod.main()
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 2
    assert payload == {"mode": "live-ref-dry-run", "status": "INCOMPLETE"}
    assert len(evidence_at_ref_check) == 1
    assert f"**Status:** {evaluator_status}" in evidence_at_ref_check[0]
    assert "PASS" not in captured.out
    assert persisted.read_text(encoding="utf-8") == "prior report"
    assert list(persisted.parent.glob(".specoracle-dry-run-*")) == []


@pytest.mark.parametrize(
    ("worker_outcome", "failure_code", "evaluator_status"),
    [
        ("incomplete", "incomplete_evidence", "PASS"),
        ("dry_run_complete", None, "INCOMPLETE"),
        ("incomplete", "execution_error", "INCOMPLETE"),
    ],
)
def test_dry_run_rejects_mismatched_worker_outcome_and_evidence_status(
    tmp_path, monkeypatch, worker_outcome, failure_code, evaluator_status
):
    from types import SimpleNamespace

    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import PrMetadata

    fake_script = tmp_path / "evals" / "phase5_github_delivery.py"
    fake_script.parent.mkdir(parents=True)
    fake_script.write_text("", encoding="utf-8")
    (tmp_path / mod.CASE_PATH).mkdir(parents=True)
    monkeypatch.setattr(mod, "__file__", str(fake_script))
    monkeypatch.setattr(
        mod,
        "_approved_inputs_at_base",
        lambda _root, _base: (mod.APPROVED_TICKET_DIGEST, mod.APPROVED_PLAN_DIGEST),
    )

    class FakeFetcher:
        def __init__(self, policy):
            self.policy = policy

        def fetch_pr(self, repository, pr_number):
            return PrMetadata(repository, pr_number, BASE, HEAD)

    class StubEvaluator:
        def __init__(self, *, report_path=None, **_kwargs):
            self.report_path = report_path
            self.last_report_promoted = False

        def __call__(self, ident):
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            self.report_path.write_text("# report\n", encoding="utf-8")
            self.last_report_promoted = True
            return evidence(ident, evaluator_status)

    class StubWorker:
        def __init__(self, *, evaluate, **_kwargs):
            self._evaluate = evaluate

        def run(self, event, *, generation):
            self._evaluate(event.to_identity())
            return SimpleNamespace(
                outcome=worker_outcome,
                record=SimpleNamespace(failure_code=failure_code),
            )

    monkeypatch.setattr(mod, "GitHubFetcher", FakeFetcher)
    monkeypatch.setattr(mod, "CliReviewEvaluator", StubEvaluator)
    monkeypatch.setattr(mod, "DeliveryWorker", StubWorker)

    with pytest.raises(RuntimeError, match="trusted worker"):
        mod.dry_run()
    assert not (tmp_path / "artifacts" / "phase-5-github-delivery-dry-run.md").exists()


def test_worker_cli_keeps_ambiguous_post_incomplete_after_retirement_retry(
    tmp_path, monkeypatch, capsys
):
    import sys

    from evals import phase5_github_delivery as mod
    from specoracle.delivery.github import GitHubFetcher
    from specoracle.delivery.store import JobStore
    from specoracle.delivery.worker import DeliveryWorker

    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 8)}),
        approved_policy_versions=frozenset({"p5-demo-v1"}),
    )
    state_dir = tmp_path / "state"
    transport = FakeTransport([])
    publisher = GitHubPublisher(policy, "specoracle-bot", transport)
    evaluations = []

    class PublisherAdapter:
        def __init__(self):
            self.policy = publisher.policy

        def publish(self, ident, fields, **kwargs):
            return publisher.publish(ident, fields, "synthetic-token", **kwargs)

    def evaluate(ident):
        evaluations.append(ident)
        return evidence(ident)

    def demo_worker(state_dir, *, publish):
        assert publish is True
        return DeliveryWorker(
            policy=policy,
            store=JobStore(state_dir),
            fetcher=GitHubFetcher(policy, transport),
            publisher=PublisherAdapter(),
            evaluate=evaluate,
            ticket_digest=lambda: DIGEST,
            plan_digest=lambda: DIGEST,
        )

    def poll(comments, *remaining_responses):
        transport.responses.extend(
            [
                *([response(200, current_pr())] * 3),
                response(200, {"login": "specoracle-bot"}),
                response(200, comments),
                response(200, current_pr()),
                *remaining_responses,
            ]
        )
        exit_code = mod.main()
        return exit_code, json.loads(capsys.readouterr().out)

    monkeypatch.setattr(mod, "_demo_worker", demo_worker)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "phase5_github_delivery",
            "--worker-once",
            "--state-dir",
            str(state_dir),
            "--publish",
        ],
    )

    expected = {
        "outcome": "publish_uncertain",
        "failure_code": "uncertain_publish_error",
        "job_key": identity().job_key,
        "reconciliation_required": True,
        "state": "publish_failed",
    }
    assert poll([], response(503, {})) == (2, expected)

    post = transport.calls[-1]
    assert post[0] == "POST"
    body = json.loads(post[3])["body"]
    assert "**Status:** INCOMPLETE" in body
    late_comment = {"id": 41, "body": body, "user": {"login": "specoracle-bot"}}
    assert poll([late_comment], response(503, {})) == (2, expected)

    # The fake server would accept another POST and a PASS update if attempted.
    assert poll(
        [late_comment],
        response(204, {}),
        response(201, {"id": 42}),
        *([response(200, current_pr())] * 3),
        response(200, {"login": "specoracle-bot"}),
        response(200, [{**late_comment, "id": 42}]),
        response(200, current_pr()),
        response(200, {"id": 42}),
        response(200, current_pr()),
    ) == (2, expected)
    writes = [call for call in transport.calls if call[0] != "GET"]
    assert [call[0] for call in writes] == ["POST", "DELETE", "DELETE"]
    late_comment_url = f"https://api.github.com/repos/{REPO}/issues/comments/41"
    assert [call[1] for call in writes[1:]] == [late_comment_url, late_comment_url]
    assert evaluations == []
