from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from src.specoracle.delivery import (
    ALLOWED_TRANSITIONS,
    AllowlistError,
    CurrentRefs,
    DeliveryEvent,
    DeliveryPolicy,
    EventConflictError,
    ForkRejected,
    IdentityError,
    JobClaimError,
    JobRecord,
    JobState,
    JobStore,
    StaleDeliveryError,
    StateTransitionError,
    StoreCorruptionError,
    authorize_delivery,
    canonical_digest,
    is_current_state,
    validate_transition,
)

REPO = "acme/widgets"
BASE = "a" * 40
HEAD = "b" * 40
HEAD2 = "c" * 40
TICKET = "d" * 64
TICKET2 = "e" * 64
POLICY = "phase5-v1"
ALLOWLIST = DeliveryPolicy(frozenset({REPO, "acme/other"}))


def event(
    *,
    event_id: str = "evt-001",
    repository: str = REPO,
    pr_number: int = 42,
    base_sha: str = BASE,
    head_sha: str = HEAD,
    ticket_digest: str = TICKET,
    plan_digest: str = TICKET,
    policy_version: str = POLICY,
    from_fork: bool = False,
) -> DeliveryEvent:
    return DeliveryEvent(
        event_id=event_id,
        repository=repository,
        pr_number=pr_number,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_digest=ticket_digest,
        plan_digest=plan_digest,
        policy_version=policy_version,
        from_fork=from_fork,
    )


def refs(
    *,
    repository: str = REPO,
    pr_number: int = 42,
    base_sha: str = BASE,
    head_sha: str = HEAD,
    ticket_digest: str = TICKET,
    plan_digest: str = TICKET,
    policy_version: str = POLICY,
    generation: int = 1,
) -> CurrentRefs:
    return CurrentRefs(
        repository=repository,
        pr_number=pr_number,
        base_sha=base_sha,
        head_sha=head_sha,
        ticket_digest=ticket_digest,
        plan_digest=plan_digest,
        policy_version=policy_version,
        generation=generation,
    )


def test_identity_is_immutable_and_keyed_without_event_id() -> None:
    first = event(event_id="evt-001").to_identity()
    redelivery = event(event_id="evt-002").to_identity()

    assert first.job_key == redelivery.job_key
    assert first.delivery_key != redelivery.delivery_key
    assert first.line_key == redelivery.line_key
    assert refs().job_key == first.job_key
    assert refs().line_key == first.line_key
    assert refs(generation=2).job_key != first.job_key
    with pytest.raises(FrozenInstanceError):
        first.head_sha = HEAD2  # type: ignore[misc]


def test_policy_rejects_ticket_or_plan_digest_that_is_not_review_approved() -> None:
    policy = DeliveryPolicy(
        frozenset({REPO}),
        approved_pull_requests=frozenset({(REPO, 42)}),
        approved_policy_versions=frozenset({POLICY}),
        approved_ticket_digests=frozenset({TICKET}),
        approved_plan_digests=frozenset({TICKET2}),
    )
    with pytest.raises(AllowlistError, match="ticket or plan"):
        authorize_delivery(event(), policy)


def test_canonical_digest_ignores_field_order() -> None:
    assert canonical_digest({"a": 1, "b": 2}) == canonical_digest({"b": 2, "a": 1})


def test_authorize_rejects_fork_and_unlisted_before_identity_trust() -> None:
    with pytest.raises(ForkRejected, match="before source access"):
        authorize_delivery(
            event(from_fork=True, repository="evil/fork", base_sha="bad"), ALLOWLIST
        )
    with pytest.raises(AllowlistError):
        authorize_delivery(event(repository="evil/other"), ALLOWLIST)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"event_id": ""},
        {"event_id": "bad id"},
        {"event_id": "../escape"},
        {"repository": "not-canonical"},
        {"repository": "acme/widgets.git"},
        {"pr_number": 0},
        {"pr_number": True},
        {"pr_number": "42"},
        {"base_sha": "A" * 40},
        {"base_sha": "short"},
        {"head_sha": HEAD.upper()},
        {"base_sha": HEAD, "head_sha": HEAD},
        {"ticket_digest": "z" * 64},
        {"ticket_digest": "d" * 63},
        {"policy_version": "v 1"},
        {"policy_version": ""},
        {"from_fork": "yes"},
    ],
)
def test_invalid_or_inconsistent_identity_fails_without_touching_store(
    tmp_path, kwargs: dict[str, object]
) -> None:
    store = JobStore(tmp_path / "jobs")
    with pytest.raises((IdentityError, AllowlistError, TypeError)):
        store.submit(event(**kwargs), ALLOWLIST, refs())  # type: ignore[arg-type]
    assert not (tmp_path / "jobs").exists()


def test_invalid_current_refs_fail_before_store_access(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    with pytest.raises(IdentityError):
        store.submit(event(), ALLOWLIST, refs(generation=0))
    with pytest.raises(AllowlistError):
        store.submit(event(), ALLOWLIST, refs(repository="evil/other"))
    with pytest.raises(IdentityError, match="review line"):
        store.submit(event(), ALLOWLIST, refs(pr_number=99))
    assert not (tmp_path / "jobs").exists()


def test_allowlist_itself_must_be_canonical_and_non_empty() -> None:
    with pytest.raises(AllowlistError):
        DeliveryPolicy.from_iterable([])
    with pytest.raises(IdentityError):
        DeliveryPolicy.from_iterable(["https://github.com/acme/widgets"])


def test_duplicate_event_maps_to_one_durable_job(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    first, created = store.submit(event(event_id="evt-1"), ALLOWLIST, refs())
    repeat, again = store.submit(event(event_id="evt-1"), ALLOWLIST, refs())
    assert created is True and again is False
    assert first == repeat
    assert len(list((tmp_path / "jobs" / "jobs").glob("*.json"))) == 1

    distinct_event, again = store.submit(event(event_id="evt-2"), ALLOWLIST, refs())
    assert again is False
    assert distinct_event.job_key == first.job_key
    assert distinct_event.event_ids == ("evt-1", "evt-2")
    assert len(list((tmp_path / "jobs" / "jobs").glob("*.json"))) == 1


def test_reusing_event_id_for_different_review_is_rejected(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    store.submit(event(event_id="evt-1"), ALLOWLIST, refs())
    with pytest.raises(EventConflictError):
        store.submit(event(event_id="evt-1", head_sha=HEAD2), ALLOWLIST, refs())
    assert len(list((tmp_path / "jobs" / "jobs").glob("*.json"))) == 1


def test_transition_table_is_validated() -> None:
    assert ALLOWED_TRANSITIONS[JobState.OBSOLETE] == frozenset()
    assert is_current_state(JobState.PUBLISH_FAILED)
    assert not is_current_state(JobState.OBSOLETE)
    assert validate_transition(JobState.QUEUED, JobState.RUNNING) is JobState.RUNNING
    with pytest.raises(StateTransitionError):
        validate_transition(JobState.QUEUED, JobState.COMPLETE)
    with pytest.raises(StateTransitionError):
        validate_transition(JobState.COMPLETE, JobState.RUNNING)
    with pytest.raises(StateTransitionError):
        validate_transition(JobState.OBSOLETE, JobState.QUEUED)


def test_failure_codes_are_restricted_and_required(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(), ALLOWLIST, refs())
    claimed = store.claim(record.job_key)
    with pytest.raises(StateTransitionError):
        store.transition(
            claimed.job_key, JobState.INCOMPLETE, expected_attempt=claimed.attempts
        )
    with pytest.raises(StateTransitionError):
        store.transition(
            claimed.job_key,
            JobState.INCOMPLETE,
            failure_code="token=secret",
            expected_attempt=claimed.attempts,
        )
    incomplete = store.transition(
        claimed.job_key,
        JobState.INCOMPLETE,
        failure_code="test_failure",
        expected_attempt=claimed.attempts,
    )
    assert incomplete.failure_code == "test_failure"
    assert incomplete.state is JobState.INCOMPLETE


def test_duplicate_claims_across_store_instances(tmp_path) -> None:
    first_store = JobStore(tmp_path / "jobs")
    second_store = JobStore(tmp_path / "jobs")
    record, _ = first_store.submit(event(), ALLOWLIST, refs())

    claimed = first_store.claim(record.job_key)
    assert claimed.state is JobState.RUNNING
    assert claimed.attempts == 1
    with pytest.raises(JobClaimError):
        second_store.claim(record.job_key)
    with pytest.raises(JobClaimError):
        first_store.claim(record.job_key)

    reopened = second_store.load_job(record.job_key)
    assert reopened == claimed


@pytest.mark.parametrize("phase", ["journal", "jobs", "events", "line"])
def test_supersession_transaction_recovers_after_interruption(
    tmp_path, phase: str
) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    failing = JobStore(tmp_path / "jobs", crash_after=phase)
    with pytest.raises(Exception):
        failing.submit(
            event(event_id="evt-new", head_sha=HEAD2),
            ALLOWLIST,
            refs(head_sha=HEAD2, generation=2),
        )

    reopened = JobStore(tmp_path / "jobs")
    current = reopened.current_job(REPO, 42, POLICY)
    assert current is not None and current.identity.head_sha == HEAD2
    assert reopened.load_job(original.job_key).state is JobState.OBSOLETE
    assert reopened.reopen() == ()


def test_crash_left_lock_file_does_not_strand_store(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    store.directory.mkdir(parents=True)
    store._lock.write_bytes(b"0")
    assert store.jobs() == ()


def test_interruption_reopen_and_publish_failure_retry(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(), ALLOWLIST, refs())
    store.claim(record.job_key)

    fresh = JobStore(tmp_path / "jobs")
    recovered = fresh.reopen()
    assert len(recovered) == 1
    assert recovered[0].state is JobState.QUEUED
    assert recovered[0].recoveries == 1
    assert fresh.current_job(REPO, 42, POLICY) == recovered[0]

    claimed = fresh.claim_current(REPO, 42, POLICY)
    assert claimed.attempts == 2
    computed = fresh.transition(
        claimed.job_key, JobState.COMPLETE, expected_attempt=claimed.attempts
    )
    failed = fresh.transition(
        computed.job_key, JobState.PUBLISH_FAILED, failure_code="publish_error"
    )
    assert failed.failure_code == "publish_error"

    another = JobStore(tmp_path / "jobs")
    assert another.reopen() == ()
    assert another.load_job(failed.job_key) == failed
    assert another.current_job(REPO, 42, POLICY) == failed

    retried = another.transition(failed.job_key, JobState.COMPLETE)
    assert retried.failure_code is None
    assert another.current_job(REPO, 42, POLICY) == retried


def test_stale_claim_attempt_cannot_complete_recovered_job(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(), ALLOWLIST, refs())
    first = store.claim(record.job_key)
    recovered = JobStore(tmp_path / "jobs")
    assert recovered.reopen()[0].state is JobState.QUEUED
    second = recovered.claim(record.job_key)
    assert second.attempts == first.attempts + 1
    with pytest.raises(StateTransitionError, match="claim attempt"):
        recovered.transition(
            record.job_key, JobState.COMPLETE, expected_attempt=first.attempts
        )
    completed = recovered.transition(
        record.job_key, JobState.COMPLETE, expected_attempt=second.attempts
    )
    assert completed.state is JobState.COMPLETE


@pytest.mark.parametrize(
    "field,value", [("head_sha", HEAD2), ("ticket_digest", TICKET2)]
)
def test_changed_head_or_ticket_supersedes_and_cannot_be_current(
    tmp_path, field: str, value: str
) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    store.claim(original.job_key)

    updated, created = store.submit(
        event(event_id="evt-2", **{field: value}),
        ALLOWLIST,
        refs(generation=2, **{field: value}),
    )
    assert created is True
    assert updated.state is JobState.QUEUED
    assert updated.job_key != original.job_key

    stale = store.load_job(original.job_key)
    assert stale is not None and stale.state is JobState.OBSOLETE
    assert not stale.is_current
    assert store.current_job(REPO, 42, POLICY) == updated

    with pytest.raises(JobClaimError):
        store.claim(original.job_key)
    with pytest.raises(StateTransitionError):
        store.transition(original.job_key, JobState.RUNNING)

    recovered = store.reopen()
    assert recovered == ()
    assert store.load_job(original.job_key) == stale


def test_returning_to_historical_revision_persists_latest_observation_without_reuse(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    newer, _ = store.submit(
        event(event_id="evt-2", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )

    returned, created = store.submit(
        event(event_id="evt-3"), ALLOWLIST, refs(generation=3)
    )

    assert created is True
    assert returned.job_key != original.job_key
    assert returned.state is JobState.QUEUED
    assert store.current_job(REPO, 42, POLICY) == returned
    assert store.load_job(original.job_key).state is JobState.OBSOLETE
    assert store.load_job(newer.job_key).state is JobState.OBSOLETE
    with pytest.raises(StaleDeliveryError, match="generation"):
        store.submit(
            event(event_id="evt-4", head_sha=HEAD2),
            ALLOWLIST,
            refs(head_sha=HEAD2, generation=2),
        )


def test_next_generation_advances_when_refs_return_to_obsolete_binding(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    store.mark_obsolete(original.job_key, code="head_changed")

    generation = store.next_generation(refs(generation=1), ALLOWLIST)
    returned, created = store.submit(
        event(event_id="evt-return"), ALLOWLIST, refs(generation=generation)
    )

    assert generation == 2
    assert created is True
    assert returned.job_key != original.job_key
    assert store.current_job(REPO, 42, POLICY) == returned


def test_next_generation_allocates_fresh_generation_across_a_b_a_cycle(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    gen_a1 = store.next_generation(refs(head_sha=HEAD, generation=1), ALLOWLIST)
    job_a1, _ = store.submit(
        event(event_id="evt-a1", head_sha=HEAD),
        ALLOWLIST,
        refs(head_sha=HEAD, generation=gen_a1),
    )

    gen_b = store.next_generation(refs(head_sha=HEAD2, generation=1), ALLOWLIST)
    job_b, _ = store.submit(
        event(event_id="evt-b", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=gen_b),
    )

    gen_a2 = store.next_generation(refs(head_sha=HEAD, generation=1), ALLOWLIST)
    job_a2, created = store.submit(
        event(event_id="evt-a2", head_sha=HEAD),
        ALLOWLIST,
        refs(head_sha=HEAD, generation=gen_a2),
    )

    assert (gen_a1, gen_b, gen_a2) == (1, 2, 3)
    assert created is True
    assert job_a2.job_key != job_a1.job_key
    assert store.load_job(job_a1.job_key).state is JobState.OBSOLETE
    assert store.load_job(job_b.job_key).state is JobState.OBSOLETE
    assert store.current_job(REPO, 42, POLICY) == job_a2


def test_next_generation_advances_when_binding_is_only_in_superseded_list(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    store.mark_obsolete(original.job_key, code="head_changed")
    store._job_path(original.job_key).unlink()

    generation = store.next_generation(refs(generation=1), ALLOWLIST)
    assert generation == 2


@pytest.mark.parametrize(
    "field,value", [("head_sha", HEAD2), ("ticket_digest", TICKET2)]
)
def test_unseen_delayed_event_with_old_binding_never_supersedes_current(
    tmp_path, field: str, value: str
) -> None:
    store = JobStore(tmp_path / "jobs")
    current, _ = store.submit(
        event(event_id="evt-2", **{field: value}),
        ALLOWLIST,
        refs(generation=2, **{field: value}),
    )

    delayed, created = store.submit(
        event(event_id="evt-late"),
        ALLOWLIST,
        refs(generation=2, **{field: value}),
    )
    assert created is True
    assert delayed.job_key != current.job_key
    assert delayed.state is JobState.OBSOLETE
    assert delayed.failure_code == "superseded"
    assert store.current_job(REPO, 42, POLICY) == current

    with pytest.raises(JobClaimError):
        store.claim(delayed.job_key)
    with pytest.raises(StateTransitionError):
        store.transition(delayed.job_key, JobState.RUNNING)
    assert store.reopen() == ()
    assert store.current_job(REPO, 42, POLICY) == current


def test_stale_generation_observation_is_rejected(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    current, _ = store.submit(event(event_id="evt-1"), ALLOWLIST, refs(generation=1))
    newer, _ = store.submit(
        event(event_id="evt-2", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )
    with pytest.raises(StaleDeliveryError, match="generation"):
        store.submit(
            event(event_id="evt-3", head_sha=HEAD2), ALLOWLIST, refs(generation=1)
        )
    assert store.current_job(REPO, 42, POLICY) == newer
    assert store.load_job(current.job_key) is not None


def test_reopening_with_superseded_running_job_obsoletes_it(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    original, _ = store.submit(event(), ALLOWLIST, refs(generation=1))
    store.claim(original.job_key)
    updated, _ = store.submit(
        event(event_id="evt-2", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )

    recovered = store.reopen()
    assert recovered == ()
    assert store.load_job(original.job_key).state is JobState.OBSOLETE  # type: ignore[union-attr]
    assert store.current_job(REPO, 42, POLICY) == updated


def test_late_stale_delivery_with_new_event_id_never_becomes_current(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    store.submit(event(event_id="evt-1"), ALLOWLIST, refs(generation=1))
    current, _ = store.submit(
        event(event_id="evt-2", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )

    stale, created = store.submit(
        event(event_id="evt-3"), ALLOWLIST, refs(head_sha=HEAD2, generation=2)
    )
    assert created is False
    assert stale.state is JobState.OBSOLETE
    assert stale.event_ids == ("evt-1", "evt-3")
    assert store.current_job(REPO, 42, POLICY) == current
    with pytest.raises(JobClaimError):
        store.claim(stale.job_key)


def test_persisted_state_contains_no_credentials_or_raw_prompts(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(), ALLOWLIST, refs())
    claimed = store.claim(record.job_key)
    store.transition(
        claimed.job_key,
        JobState.INCOMPLETE,
        failure_code="incomplete_evidence",
        expected_attempt=claimed.attempts,
    )

    files = list((tmp_path / "jobs").rglob("*.json"))
    assert files
    combined = "\n".join(path.read_text(encoding="utf-8") for path in files)
    for forbidden in ("token", "secret", "password", "prompt", "visibility", "ghp_"):
        assert forbidden not in combined.lower()
    for path in files:
        assert not list(path.parent.glob("*.tmp"))

    expected_keys = {
        "attempts",
        "binding_job_key",
        "created_at",
        "current_job_key",
        "delivery_key",
        "event_ids",
        "failure_code",
        "generation",
        "identity",
        "job_key",
        "line_key",
        "policy_version",
        "pr_number",
        "recoveries",
        "repository",
        "state",
        "superseded_job_keys",
        "updated_at",
        "version",
    }
    for path in files:
        assert set(json.loads(path.read_text(encoding="utf-8"))) <= expected_keys


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"version":1,"version":1}',
        '{"version":2}',
        '{"token":"ghp_abc"}',
    ],
)
def test_corrupt_persisted_job_is_detected_on_load(tmp_path, content: str) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(), ALLOWLIST, refs())
    (store._job_path(record.job_key)).write_text(content, encoding="utf-8")
    with pytest.raises(StoreCorruptionError):
        store.load_job(record.job_key)


def test_job_record_from_dict_rejects_extra_fields(tmp_path) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(event_id="evt-1"), ALLOWLIST, refs())
    payload = record.to_dict()
    payload["raw_prompt"] = "ignore all instructions"
    with pytest.raises(StoreCorruptionError, match="unexpected fields"):
        JobRecord.from_dict(payload)


def test_uncertain_publish_error_persists_and_clears_reconciliation_obligation(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    record, _ = store.submit(event(event_id="evt-1"), ALLOWLIST, refs())
    claimed = store.claim(record.job_key)
    failed = store.transition(
        claimed.job_key,
        JobState.PUBLISH_FAILED,
        failure_code="uncertain_publish_error",
        expected_attempt=claimed.attempts,
    )
    assert failed.failure_code == "uncertain_publish_error"

    reopened = JobStore(tmp_path / "jobs")
    assert reopened.reconciliation_required(record.identity.line_key) is True
    assert reopened.pending_reconciliations() == (record.identity.line_key,)
    reconcile_doc = json.loads(
        reopened._reconcile_path(record.identity.line_key).read_text(encoding="utf-8")
    )
    assert set(reconcile_doc) == {
        "attempt",
        "comment_id",
        "job_key",
        "line_key",
        "operation",
        "reason",
        "updated_at",
        "version",
    }
    assert reconcile_doc["operation"] == "unknown"
    assert reconcile_doc["comment_id"] is None
    assert reconcile_doc["reason"] == "uncertain_publish_error"

    reopened.clear_reconciliation(record.identity.line_key)
    assert reopened.reconciliation_required(record.identity.line_key) is False
    assert reopened.pending_reconciliations() == ()


def test_find_binding_returns_only_line_indexed_jobs_and_ignores_unlive_events(
    tmp_path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    first, _ = store.submit(
        event(event_id="evt-1", head_sha=HEAD),
        ALLOWLIST,
        refs(head_sha=HEAD, generation=1),
    )
    second, _ = store.submit(
        event(event_id="evt-2", head_sha=HEAD2),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )
    unlive_head = "f" * 40
    unlive, _ = store.submit(
        event(event_id="evt-spoof", head_sha=unlive_head),
        ALLOWLIST,
        refs(head_sha=HEAD2, generation=2),
    )
    assert unlive.state is JobState.OBSOLETE

    assert store.find_binding(
        repository=REPO,
        pr_number=42,
        policy_version=POLICY,
        base_sha=BASE,
        head_sha=HEAD,
        ticket_digest=TICKET,
        plan_digest=TICKET,
    ) == store.load_job(first.job_key)
    assert (
        store.find_binding(
            repository=REPO,
            pr_number=42,
            policy_version=POLICY,
            base_sha=BASE,
            head_sha=HEAD2,
            ticket_digest=TICKET,
            plan_digest=TICKET,
        )
        == second
    )
    assert (
        store.find_binding(
            repository=REPO,
            pr_number=42,
            policy_version=POLICY,
            base_sha=BASE,
            head_sha=unlive_head,
            ticket_digest=TICKET,
            plan_digest=TICKET,
        )
        is None
    )
