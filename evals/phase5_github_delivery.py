"""Run an allowlisted, read-only Phase 5 demo against live GitHub refs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from threading import Event
from pathlib import Path

from specoracle.delivery.cli_runner import CliReviewEvaluator, ensure_commit
from specoracle.delivery.github import GitHubFetcher
from specoracle.delivery.identity import (
    DeliveryEvent,
    DeliveryPolicy,
    JobIdentity,
    validate_sha,
)
from specoracle.delivery.store import JobStore
from specoracle.delivery.publisher_process import GitHubPublisherProcess
from specoracle.delivery.worker import DeliveryWorker

DEFAULT_REPOSITORY = "sohamRaorane/SpamDemolisher"
DEFAULT_PR = 8
POLICY_VERSION = "p5-demo-v1"
DEFAULT_POLL_INTERVAL_SECONDS = 300.0
APPROVED_TICKET_DIGEST = (
    "5ec3047c453f5a069e61b1a7fe204ce28d11cb22f63d5741543b6990f1b82069"
)
APPROVED_PLAN_DIGEST = (
    "a889782217779b2a52d341f5d682ab895e89601486a0823aff598814f2ffe442"
)
CASE_PATH = Path("evals/cases/boundary_eligibility")
TICKET_PATH = CASE_PATH / "ticket.md"
DRY_RUN_REPORT_PATH = Path("artifacts") / "phase-5-github-delivery-dry-run.md"
DEFAULT_IMAGE = "specoracle-boundary-eligibility:latest"


def _approved_inputs_at_base(repository_root: Path, base_sha: str) -> tuple[str, str]:
    if not ensure_commit(repository_root, DEFAULT_REPOSITORY, base_sha):
        raise ValueError("approved base commit is unavailable")
    env = {"PATH": os.environ.get("PATH", "")}
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    digests = []
    for relative_path in (TICKET_PATH, CASE_PATH / "spec_plan.json"):
        result = subprocess.run(
            ["git", "show", f"{base_sha}:{relative_path.as_posix()}"],
            cwd=repository_root,
            capture_output=True,
            timeout=10,
            check=True,
            env=env,
        )
        if len(result.stdout) > 65_536:
            raise ValueError("approved review input exceeds the size limit")
        result.stdout.decode("utf-8", errors="strict")
        digests.append(hashlib.sha256(result.stdout).hexdigest())
    return digests[0], digests[1]


def _atomic_copy_report(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    temporary = Path(temporary_name)
    try:
        with (
            os.fdopen(descriptor, "wb") as target_stream,
            source.open("rb") as source_stream,
        ):
            while chunk := source_stream.read(65_536):
                target_stream.write(chunk)
            target_stream.flush()
            os.fsync(target_stream.fileno())
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def format_dry_run(
    identity: JobIdentity,
    evidence: dict[str, object],
    *,
    report_path: str | None = None,
) -> dict[str, object]:
    """Create a bounded display payload for already-verified local evidence."""
    if evidence.get("checked_revision") != identity.head_sha:
        raise ValueError("evidence revision does not match the job identity")
    return {
        "mode": "live-ref-dry-run; no GitHub writes",
        **identity.to_dict(),
        "job_key": identity.job_key,
        "evidence": evidence,
        "published": False,
        "report_path": report_path,
    }


def dry_run(
    *,
    repository: str = DEFAULT_REPOSITORY,
    pr_number: int = DEFAULT_PR,
    image: str = DEFAULT_IMAGE,
) -> dict[str, object]:
    """Fetch current PR identity and run the trusted local evaluator only."""
    if repository != DEFAULT_REPOSITORY or pr_number != DEFAULT_PR:
        raise ValueError("dry-run target is fixed to the approved demo PR")
    root = Path(__file__).resolve().parents[1]
    policy = _demo_policy()
    fetcher = GitHubFetcher(policy)
    metadata = fetcher.fetch_pr(repository, pr_number)
    ticket_digest, plan_digest = _approved_inputs_at_base(root, metadata.base_sha)
    identity = JobIdentity(
        repository,
        pr_number,
        metadata.base_sha,
        metadata.head_sha,
        ticket_digest,
        plan_digest,
        POLICY_VERSION,
        f"manual-dry-run-{metadata.head_sha[:32]}",
    )
    report_target = root / DRY_RUN_REPORT_PATH
    report_target.parent.mkdir(parents=True, exist_ok=True)
    observed_evidence: list[dict[str, object]] = []
    event = DeliveryEvent(
        identity.event_id,
        identity.repository,
        identity.pr_number,
        identity.base_sha,
        identity.head_sha,
        identity.ticket_digest,
        identity.plan_digest,
        identity.policy_version,
    )
    with (
        tempfile.TemporaryDirectory(prefix="specoracle-phase5-state-") as state,
        tempfile.TemporaryDirectory(
            prefix=".specoracle-dry-run-", dir=report_target.parent
        ) as report_stage,
    ):
        staged_report = Path(report_stage) / "report.md"
        evaluator = CliReviewEvaluator(
            repository_root=root,
            case_directory=root / CASE_PATH,
            image=image,
            repository=repository,
            report_path=staged_report,
        )

        def run_evaluation(job_identity: JobIdentity) -> dict[str, object]:
            evidence = evaluator(job_identity)
            observed_evidence.append(evidence)
            return evidence

        worker = DeliveryWorker(
            policy=policy,
            store=JobStore(Path(state) / "jobs"),
            fetcher=fetcher,
            publisher=None,
            evaluate=run_evaluation,
            ticket_digest=lambda: ticket_digest,
            plan_digest=lambda: plan_digest,
            dry_run=True,
        )
        outcome = worker.run(event, generation=1)
        if not observed_evidence:
            raise RuntimeError("trusted worker did not complete the dry-run evaluation")
        evidence = observed_evidence[-1]
        if outcome.outcome == "dry_run_complete":
            if evidence.get("status") == "INCOMPLETE":
                raise RuntimeError(
                    "trusted worker reported complete dry run for incomplete evidence"
                )
        elif outcome.outcome == "incomplete":
            if (
                outcome.record.failure_code != "incomplete_evidence"
                or evidence.get("status") != "INCOMPLETE"
            ):
                raise RuntimeError(
                    "trusted worker did not complete the dry-run evaluation"
                )
        else:
            raise RuntimeError("trusted worker did not complete the dry-run evaluation")
        latest = fetcher.fetch_pr(repository, pr_number)
        if latest.base_sha != identity.base_sha or latest.head_sha != identity.head_sha:
            raise RuntimeError(
                "PR refs changed during the dry run; evidence is obsolete"
            )
        persisted_report_path: str | None = None
        if evaluator.last_report_promoted and staged_report.is_file():
            _atomic_copy_report(staged_report, report_target)
            persisted_report_path = DRY_RUN_REPORT_PATH.as_posix()
        return format_dry_run(identity, evidence, report_path=persisted_report_path)


def replay(
    *,
    base_sha: str,
    head_sha: str,
    state_dir: Path | None = None,
    image: str = DEFAULT_IMAGE,
) -> dict[str, object]:
    """Replay one PR #8 binding verified from a trusted JobStore without GitHub.

    The exact ``(base_sha, head_sha)`` pair must match a line-indexed job
    record in ``state_dir`` for approved PR #8 under the approved policy and
    ticket/plan digests. Unverified or arbitrary head SHAs are rejected before
    calling the evaluator.
    """
    validated_base = validate_sha("base_sha", base_sha)
    validated_head = validate_sha("head_sha", head_sha)
    if validated_base == validated_head:
        raise ValueError("base_sha and head_sha must differ")
    if state_dir is None:
        raise ValueError(
            "replay requires a trusted state_dir proving the approved PR #8 binding"
        )
    store_path = Path(state_dir)
    if (
        not store_path.is_dir()
        or not (store_path / "jobs").is_dir()
        or not (store_path / "lines").is_dir()
    ):
        raise ValueError(
            "trusted state_dir is missing or does not contain a valid job store"
        )
    policy = _demo_policy()
    matched = JobStore(store_path).find_binding(
        repository=DEFAULT_REPOSITORY,
        pr_number=DEFAULT_PR,
        policy_version=POLICY_VERSION,
        base_sha=validated_base,
        head_sha=validated_head,
        ticket_digest=APPROVED_TICKET_DIGEST,
        plan_digest=APPROVED_PLAN_DIGEST,
    )
    if matched is None:
        raise ValueError("replay binding is not recorded for approved PR #8")
    root = Path(__file__).resolve().parents[1]
    ticket_digest, plan_digest = _approved_inputs_at_base(root, validated_base)
    if not policy.authorizes_inputs(
        DEFAULT_REPOSITORY,
        DEFAULT_PR,
        POLICY_VERSION,
        ticket_digest,
        plan_digest,
    ):
        raise ValueError("replay inputs differ from reviewer-approved ticket or plan")
    if (
        ticket_digest != matched.identity.ticket_digest
        or plan_digest != matched.identity.plan_digest
    ):
        raise ValueError("replay inputs disagree with the trusted PR #8 record")
    identity = JobIdentity(
        DEFAULT_REPOSITORY,
        DEFAULT_PR,
        validated_base,
        validated_head,
        ticket_digest,
        plan_digest,
        POLICY_VERSION,
        f"manual-replay-{validated_head[:24]}",
        generation=matched.identity.generation,
    )
    evaluator = CliReviewEvaluator(
        repository_root=root,
        case_directory=root / CASE_PATH,
        image=image,
        repository=DEFAULT_REPOSITORY,
        report_path=root / "artifacts" / "phase-5-github-delivery.md",
    )
    evidence = evaluator(identity)
    return {
        **identity.to_dict(),
        "job_key": identity.job_key,
        "evidence": evidence,
        "report_path": (
            "artifacts/phase-5-github-delivery.md"
            if evaluator.last_report_promoted
            else None
        ),
    }


def _demo_policy() -> DeliveryPolicy:
    return DeliveryPolicy(
        frozenset({DEFAULT_REPOSITORY}),
        approved_pull_requests=frozenset({(DEFAULT_REPOSITORY, DEFAULT_PR)}),
        approved_policy_versions=frozenset({POLICY_VERSION}),
        approved_ticket_digests=frozenset({APPROVED_TICKET_DIGEST}),
        approved_plan_digests=frozenset({APPROVED_PLAN_DIGEST}),
    )


def _demo_worker(state_dir: Path, *, publish: bool) -> DeliveryWorker:
    root = Path(__file__).resolve().parents[1]
    policy = _demo_policy()
    evaluator = CliReviewEvaluator(
        repository_root=root,
        case_directory=root / CASE_PATH,
        image=DEFAULT_IMAGE,
        repository=DEFAULT_REPOSITORY,
    )

    return DeliveryWorker(
        policy=policy,
        store=JobStore(state_dir),
        fetcher=GitHubFetcher(policy),
        publisher=(
            GitHubPublisherProcess(policy, repository_root=root, state_dir=state_dir)
            if publish
            else None
        ),
        evaluate=evaluator,
        ticket_digest=lambda: APPROVED_TICKET_DIGEST,
        plan_digest=lambda: APPROVED_PLAN_DIGEST,
        dry_run=not publish,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--replay", nargs=2, metavar=("BASE_SHA", "HEAD_SHA"))
    mode.add_argument("--worker-once", action="store_true")
    mode.add_argument("--worker-watch", action="store_true")
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument(
        "--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL_SECONDS
    )
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.publish and not (args.worker_once or args.worker_watch):
        parser.error("--publish is valid only with a worker mode")
    if args.replay and args.state_dir is None:
        parser.error(
            "--replay requires --state-dir containing a trusted PR #8 job record"
        )
    if args.worker_once or args.worker_watch:
        if args.state_dir is None:
            parser.error("worker mode requires --state-dir")
        if args.poll_interval <= 0:
            parser.error("--poll-interval must be positive")
        worker = _demo_worker(args.state_dir, publish=args.publish)
        if args.worker_once:
            polled = worker.poll_once()
            worker_result = polled.result
            print(
                json.dumps(
                    {
                        "outcome": polled.outcome,
                        "failure_code": polled.failure_code,
                        "job_key": (
                            None
                            if worker_result is None
                            else worker_result.record.job_key
                        ),
                        "reconciliation_required": bool(
                            worker.store.pending_reconciliations()
                        ),
                        "state": (
                            None
                            if worker_result is None
                            else worker_result.record.state.value
                        ),
                    },
                    sort_keys=True,
                )
            )
            return (
                0
                if polled.outcome
                in {"complete", "dry_run_complete", "already_complete"}
                else 2
            )
        worker.run_forever(
            stop_event=Event(),
            poll_interval_seconds=args.poll_interval,
            on_poll=lambda polled: print(
                json.dumps(
                    {
                        "outcome": polled.outcome,
                        "failure_code": polled.failure_code,
                        "job_key": (
                            None
                            if polled.result is None
                            else polled.result.record.job_key
                        ),
                        "reconciliation_required": bool(
                            worker.store.pending_reconciliations()
                        ),
                        "state": (
                            None
                            if polled.result is None
                            else polled.result.record.state.value
                        ),
                    },
                    sort_keys=True,
                ),
                flush=True,
            ),
        )
        return 0
    try:
        result = (
            dry_run()
            if args.dry_run
            else replay(
                base_sha=args.replay[0],
                head_sha=args.replay[1],
                state_dir=args.state_dir,
            )
        )
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        label = "live-ref-dry-run" if args.dry_run else "offline-bound-replay"
        print(json.dumps({"mode": label, "status": "INCOMPLETE"}))
        print(f"{label} failed: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    evidence = result.get("evidence")
    if type(evidence) is not dict:
        return 2
    return 0 if evidence.get("status") in {"PASS", "WARN"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
