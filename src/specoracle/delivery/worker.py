"""Trusted orchestration for one allowlisted review delivery."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from threading import Event
from typing import Protocol

from .github import (
    GitHubFetchError,
    GitHubFetcher,
    GitHubRateLimitError,
    enqueue_current,
)
from .identity import CurrentRefs, DeliveryEvent, DeliveryPolicy, JobIdentity
from .publisher import (
    PublishResult,
    StalePublishError,
    UncertainPublishError,
    format_replay_command,
    render_summary,
)
from .publisher_process import GitHubPublisherProcess
from .state import JobState
from .store import (
    JobRecord,
    JobStore,
    StoreLockError,
    publish_lease,
    verify_publish_fence,
)


@dataclass(frozen=True)
class WorkerResult:
    """Bounded outcome of a worker attempt; contains no evidence or secrets."""

    record: JobRecord
    publication: PublishResult | None
    outcome: str


@dataclass(frozen=True)
class WorkerPollResult:
    """One outbound poll outcome, including unavailable and incomplete states."""

    outcome: str
    result: WorkerResult | None = None
    failure_code: str | None = None
    retry_after_seconds: float | None = None


class PublisherClient(Protocol):
    """Credential-owning publisher boundary, isolated from evaluation inputs."""

    policy: DeliveryPolicy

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
        allow_create: bool = True,
        retire_matching: bool = False,
        retire_comment_id: int | None = None,
        target_comment_id: int | None = None,
    ) -> PublishResult: ...


class DeliveryWorker:
    """Poll and evaluate without passing credentials into the evaluator.

    ``evaluate`` receives only the immutable job identity and runs with a
    credential-scrubbed subprocess environment. Publication is delegated to a
    separate publisher process after live refs are checked. A poll after
    restart reconstructs the same durable binding and resumes queued work.
    """

    def __init__(
        self,
        *,
        policy: DeliveryPolicy,
        store: JobStore,
        fetcher: GitHubFetcher,
        publisher: PublisherClient | None,
        evaluate: Callable[[JobIdentity], Mapping[str, object]],
        ticket_digest: Callable[[], str],
        plan_digest: Callable[[], str],
        dry_run: bool = False,
    ) -> None:
        if fetcher.policy != policy or (
            publisher is not None and publisher.policy != policy
        ):
            raise ValueError("worker components must share one delivery policy")
        if type(dry_run) is not bool or (not dry_run and publisher is None):
            raise ValueError("publishing requires an isolated publisher")
        self.policy = policy
        self.store = store
        self.recovered_jobs = store.reopen()
        self.pending_reconciliations = store.pending_reconciliations()
        self.fetcher = fetcher
        self.publisher = publisher
        self.evaluate = evaluate
        self.ticket_digest = ticket_digest
        self.plan_digest = plan_digest
        self.dry_run = dry_run

    def run(self, event: DeliveryEvent, *, generation: int) -> WorkerResult:
        with self.store.worker_lease():
            return self._run(event, generation=generation)

    def poll_once(self) -> WorkerPollResult:
        """Poll the policy-approved PR and resume or enqueue its current job."""
        repository, pr_number, policy_version = self._poll_target()
        try:
            metadata = self.fetcher.fetch_pr(repository, pr_number)
            ticket_digest = self.ticket_digest()
            plan_digest = self.plan_digest()
            refs = CurrentRefs(
                metadata.repository,
                metadata.pr_number,
                metadata.base_sha,
                metadata.head_sha,
                ticket_digest,
                plan_digest,
                policy_version,
                1,
            )
            generation = self.store.next_generation(refs, self.policy)
            current = replace(refs, generation=generation)
            existing = self.store.current_job(repository, pr_number, policy_version)
            needs_reconcile = self.store.reconciliation_required(current.line_key)
            if (
                existing is not None
                and existing.job_key == current.job_key
                and existing.state is JobState.RUNNING
            ):
                # A worker can die after startup recovery. Reacquire the worker
                # lease and reopen persisted RUNNING jobs on every poll before
                # deciding that another worker is still active.
                try:
                    self.store.reopen()
                except StoreLockError:
                    return WorkerPollResult("already_running")
                existing = self.store.current_job(repository, pr_number, policy_version)
                needs_reconcile = self.store.reconciliation_required(current.line_key)
            if existing is not None and existing.job_key == current.job_key:
                if existing.state is JobState.COMPLETE and not needs_reconcile:
                    return WorkerPollResult("already_complete")
                if (
                    existing.state is JobState.DRY_RUN_COMPLETE
                    and self.dry_run
                    and not needs_reconcile
                ):
                    return WorkerPollResult("dry_run_complete")
                if existing.state is JobState.RUNNING:
                    return WorkerPollResult("already_running")
            event = DeliveryEvent(
                f"poll-{current.job_key}",
                current.repository,
                current.pr_number,
                current.base_sha,
                current.head_sha,
                current.ticket_digest,
                current.plan_digest,
                current.policy_version,
            )
            result = self.run(event, generation=generation)
            failure_code = None
            if result.outcome == "offline":
                failure_code = "github_unavailable"
            elif result.outcome == "publish_uncertain":
                failure_code = result.record.failure_code or "uncertain_publish_error"
            return WorkerPollResult(result.outcome, result, failure_code)
        except GitHubRateLimitError as exc:
            return WorkerPollResult(
                "rate_limited",
                failure_code="github_rate_limited",
                retry_after_seconds=exc.retry_after_seconds,
            )
        except GitHubFetchError:
            return WorkerPollResult("offline", failure_code="github_unavailable")
        except (OSError, ValueError):
            return WorkerPollResult("incomplete", failure_code="poll_input_error")

    def run_forever(
        self,
        *,
        stop_event: Event,
        poll_interval_seconds: float = 30.0,
        on_poll: Callable[[WorkerPollResult], None] | None = None,
    ) -> None:
        """Keep polling while online; failures remain visible and are retried."""
        if (
            type(poll_interval_seconds) not in (int, float)
            or poll_interval_seconds <= 0
        ):
            raise ValueError("poll interval must be positive")
        while not stop_event.is_set():
            result = self.poll_once()
            if on_poll is not None:
                on_poll(result)
            wait_for = float(poll_interval_seconds)
            if result.retry_after_seconds is not None:
                wait_for = max(wait_for, result.retry_after_seconds)
            stop_event.wait(wait_for)

    def _poll_target(self) -> tuple[str, int, str]:
        if (
            self.policy.approved_pull_requests is None
            or len(self.policy.approved_pull_requests) != 1
        ):
            raise ValueError(
                "outbound polling requires one exact approved pull request"
            )
        repository, pr_number = next(iter(self.policy.approved_pull_requests))
        if (
            self.policy.approved_policy_versions is None
            or len(self.policy.approved_policy_versions) != 1
        ):
            raise ValueError("outbound polling requires one exact policy version")
        return repository, pr_number, next(iter(self.policy.approved_policy_versions))

    def _run(self, event: DeliveryEvent, *, generation: int) -> WorkerResult:
        digest = self.ticket_digest()
        record = enqueue_current(
            self.store,
            self.fetcher,
            event,
            ticket_digest=digest,
            plan_digest=self.plan_digest(),
            generation=generation,
        )
        current_comment_id = self.store.current_comment_id(record.identity.line_key)
        reconciliation = self.store.reconciliation(record.identity.line_key)
        needs_reconcile = reconciliation is not None
        if record.state is JobState.COMPLETE:
            if not needs_reconcile:
                return WorkerResult(record, None, "already_complete")
            if self.dry_run:
                return WorkerResult(record, None, "publish_uncertain")
            record = self.store.transition(
                record.job_key,
                JobState.PUBLISH_FAILED,
                failure_code="uncertain_publish_error",
            )
        if record.state is JobState.DRY_RUN_COMPLETE:
            if self.dry_run:
                return WorkerResult(
                    record,
                    None,
                    "publish_uncertain" if needs_reconcile else "dry_run_complete",
                )
            claimed = self.store.transition(record.job_key, JobState.RUNNING)
        elif record.state is JobState.RUNNING:
            return WorkerResult(record, None, "already_running")
        elif self.dry_run and needs_reconcile:
            return WorkerResult(record, None, "publish_uncertain")
        elif record.state in (JobState.INCOMPLETE, JobState.PUBLISH_FAILED):
            claimed = self.store.transition(record.job_key, JobState.RUNNING)
        else:
            claimed = self.store.claim(record.job_key)

        # Invalidate the previous verdict before collecting new evidence.
        pending_publication: PublishResult | None = None
        if not self.dry_run:
            allow_create = True
            retire_comment_id = None
            if reconciliation is not None:
                operation = reconciliation.get("operation", "unknown")
                # Legacy unknown records predate durable dispatch tracking.
                allow_create = operation != "post" and not reconciliation.get(
                    "create_uncertain", operation == "unknown"
                )
                comment_id = reconciliation.get("comment_id")
                if operation in ("patch", "delete") and type(comment_id) is int:
                    retire_comment_id = comment_id
            retire_matching = not allow_create or retire_comment_id is not None
            try:
                pending_publication = self._publish_with_lease(
                    claimed,
                    self._pending_fields(claimed.identity),
                    allow_create=allow_create,
                    retire_matching=retire_matching,
                    retire_comment_id=retire_comment_id,
                    target_comment_id=(None if retire_matching else current_comment_id),
                )
                self.store.save_current_comment_id(
                    claimed.identity.line_key,
                    job_key=claimed.job_key,
                    attempt=claimed.attempts,
                    comment_id=pending_publication.comment_id,
                )
                if not allow_create:
                    raise UncertainPublishError(
                        "an earlier comment creation remains unresolved"
                    )
                self.store.clear_reconciliation(claimed.identity.line_key)
            except StalePublishError as exc:
                if not retire_matching:
                    self.store.clear_reconciliation(claimed.identity.line_key)
                obsolete = self.store.mark_obsolete(claimed.job_key, code=exc.code)
                return WorkerResult(obsolete, None, "obsolete")
            except Exception as exc:
                return self._publish_failure(
                    claimed,
                    exc,
                    code="pending_publish_error",
                )

        try:
            fields = self.evaluate(claimed.identity)
            # Validate before any write credential is requested.
            rendered_evidence = render_summary(claimed.identity, fields)
            self.store.save_evidence(
                claimed.job_key, claimed.attempts, rendered_evidence
            )
        except Exception:
            fallback = render_summary(
                claimed.identity,
                self._execution_error_fields(claimed.identity),
            )
            try:
                self.store.save_evidence(
                    claimed.identity.job_key, claimed.attempts, fallback
                )
            except Exception:
                pass
            incomplete = self.store.transition(
                claimed.job_key,
                JobState.INCOMPLETE,
                failure_code="execution_error",
                expected_attempt=claimed.attempts,
            )
            return WorkerResult(incomplete, None, "incomplete")

        try:
            latest_digest = self.ticket_digest()
            latest = self.fetcher.current_refs(
                repository=claimed.identity.repository,
                pr_number=claimed.identity.pr_number,
                policy_version=claimed.identity.policy_version,
                ticket_digest=latest_digest,
                plan_digest=self.plan_digest(),
                generation=generation,
            )
        except Exception:
            incomplete = self.store.transition(
                claimed.job_key,
                JobState.INCOMPLETE,
                failure_code="execution_error",
                expected_attempt=claimed.attempts,
            )
            return WorkerResult(incomplete, None, "incomplete")
        if not latest.matches(claimed.identity):
            next_generation = self.store.next_generation(latest, self.policy)
            if latest.generation != next_generation:
                latest = replace(latest, generation=next_generation)
            self.store.observe_current(latest, self.policy)
            code = (
                "ticket_changed"
                if latest.ticket_digest != claimed.identity.ticket_digest
                else "head_changed"
            )
            obsolete = self.store.mark_obsolete(claimed.job_key, code=code)
            return WorkerResult(obsolete, None, "obsolete")

        if fields.get("status") == "INCOMPLETE":
            updated = self.store.transition(
                claimed.job_key,
                JobState.INCOMPLETE,
                failure_code="incomplete_evidence",
                expected_attempt=claimed.attempts,
            )
            return WorkerResult(updated, None, "incomplete")

        if self.dry_run:
            completed = self.store.transition(
                claimed.job_key,
                JobState.DRY_RUN_COMPLETE,
                expected_attempt=claimed.attempts,
            )
            return WorkerResult(completed, None, "dry_run_complete")

        try:
            assert pending_publication is not None
            publication = self._publish_with_lease(
                claimed,
                fields,
                target_comment_id=pending_publication.comment_id,
            )
        except StalePublishError as exc:
            self.store.clear_reconciliation(claimed.identity.line_key)
            obsolete = self.store.mark_obsolete(claimed.job_key, code=exc.code)
            return WorkerResult(obsolete, None, "obsolete")
        except Exception as exc:
            return self._publish_failure(claimed, exc, code="publish_error")

        self.store.save_current_comment_id(
            claimed.identity.line_key,
            job_key=claimed.job_key,
            attempt=claimed.attempts,
            comment_id=publication.comment_id,
        )
        completed = self.store.transition(
            claimed.job_key,
            JobState.COMPLETE,
            expected_attempt=claimed.attempts,
        )
        return WorkerResult(completed, publication, "complete")

    def _publish_failure(
        self,
        claimed: JobRecord,
        exc: Exception,
        *,
        code: str,
    ) -> WorkerResult:
        line_key = claimed.identity.line_key
        reported = exc if isinstance(exc, UncertainPublishError) else None
        intent = self.store.reconciliation(line_key)
        dispatched = intent is not None and (
            intent.get("operation", "unknown") != "unknown"
            or intent.get("create_uncertain", False)
        )
        uncertain = dispatched or (
            reported is not None and reported.operation != "unknown"
        )
        if not uncertain and intent is not None:
            self.store.clear_reconciliation(line_key)
        failed = self.store.transition(
            claimed.job_key,
            JobState.PUBLISH_FAILED,
            failure_code="uncertain_publish_error" if uncertain else code,
            expected_attempt=claimed.attempts,
            uncertain_operation=reported.operation
            if reported is not None
            else "unknown",
            uncertain_comment_id=reported.comment_id if reported is not None else None,
        )
        return WorkerResult(
            failed, None, "publish_uncertain" if uncertain else "publish_failed"
        )

    def _publish_with_lease(
        self,
        claimed: JobRecord,
        fields: Mapping[str, object],
        *,
        allow_create: bool = True,
        retire_matching: bool = False,
        retire_comment_id: int | None = None,
        target_comment_id: int | None = None,
    ) -> PublishResult:
        assert self.publisher is not None
        lease = self.store.issue_publish_lease(
            claimed.identity.line_key,
            job_key=claimed.job_key,
            attempt=claimed.attempts,
        )
        self.store.record_publish_intent(
            claimed.identity.line_key,
            job_key=claimed.job_key,
            attempt=claimed.attempts,
        )
        if isinstance(self.publisher, GitHubPublisherProcess):
            if self.publisher.state_dir.resolve() != self.store.directory.resolve():
                raise UncertainPublishError(
                    "publisher state directory does not match job store"
                )
            return self.publisher.publish(
                claimed.identity,
                fields,
                fence=lease.fence,
                attempt=claimed.attempts,
                current_ticket_digest=self.ticket_digest,
                current_plan_digest=self.plan_digest,
                allow_create=allow_create,
                retire_matching=retire_matching,
                retire_comment_id=retire_comment_id,
                target_comment_id=target_comment_id,
            )

        def before_write(operation: str, comment_id: int | None) -> None:
            verify_publish_fence(
                lease.state_dir,
                lease.line_key,
                expected_fence=lease.fence,
                expected_job_key=claimed.job_key,
            )
            self.store.record_publish_target(
                claimed.identity.line_key,
                job_key=claimed.job_key,
                attempt=claimed.attempts,
                operation=operation,
                comment_id=comment_id,
            )

        def after_write(operation: str, comment_id: int | None) -> None:
            self.store.record_publish_verified(
                claimed.identity.line_key,
                job_key=claimed.job_key,
                attempt=claimed.attempts,
                operation=operation,
                comment_id=comment_id,
            )

        def on_rejected(operation: str, comment_id: int | None) -> None:
            self.store.record_publish_rejected(
                claimed.identity.line_key,
                job_key=claimed.job_key,
                attempt=claimed.attempts,
                operation=operation,
                comment_id=comment_id,
            )

        def on_created(comment_id: int) -> None:
            self.store.save_current_comment_id(
                claimed.identity.line_key,
                job_key=claimed.job_key,
                attempt=claimed.attempts,
                comment_id=comment_id,
            )

        with publish_lease(lease.state_dir, lease.line_key):
            return self.publisher.publish(
                claimed.identity,
                fields,
                current_ticket_digest=self.ticket_digest,
                current_plan_digest=self.plan_digest,
                before_write=before_write,
                after_write=after_write,
                on_rejected=on_rejected,
                on_created=on_created,
                allow_create=allow_create,
                retire_matching=retire_matching,
                retire_comment_id=retire_comment_id,
                target_comment_id=target_comment_id,
            )

    @staticmethod
    def _execution_error_fields(identity: JobIdentity) -> dict[str, object]:
        return {
            "status": "INCOMPLETE",
            "checked_revision": identity.head_sha,
            "scope": "Boundary eligibility review.",
            "summary": "Evidence collection failed with an execution error.",
            "unresolved_requirements": "Evidence is incomplete; requirement status is unknown.",
            "strongest_example": "No example can be confirmed from incomplete evidence.",
            "mutation_counts": "unavailable",
            "replay": format_replay_command(identity),
            "tests": "Execution did not complete safely.",
            "limitations": "No successful check is claimed.",
        }

    @staticmethod
    def _pending_fields(identity: JobIdentity) -> dict[str, object]:
        return {
            "status": "INCOMPLETE",
            "checked_revision": identity.head_sha,
            "scope": "Boundary eligibility review.",
            "summary": "A new approved review is in progress; the prior verdict is superseded.",
            "unresolved_requirements": "The current review has not finished.",
            "strongest_example": "No example has been confirmed yet.",
            "mutation_counts": "unavailable",
            "replay": format_replay_command(identity),
            "tests": "Review is in progress.",
            "limitations": "No successful check is claimed.",
        }
