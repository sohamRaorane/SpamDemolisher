"""Validated lifecycle states and transitions for delivery jobs."""

from __future__ import annotations

from enum import Enum

from .identity import DeliveryError

QUEUED = "queued"
RUNNING = "running"
COMPLETE = "complete"
INCOMPLETE = "incomplete"
OBSOLETE = "obsolete"
PUBLISH_FAILED = "publish_failed"
DRY_RUN_COMPLETE = "dry_run_complete"


class JobState(str, Enum):
    QUEUED = QUEUED
    RUNNING = RUNNING
    COMPLETE = COMPLETE
    INCOMPLETE = INCOMPLETE
    OBSOLETE = OBSOLETE
    PUBLISH_FAILED = PUBLISH_FAILED
    DRY_RUN_COMPLETE = DRY_RUN_COMPLETE


class StateTransitionError(DeliveryError):
    """Requested job state transition is not permitted."""


ALLOWED_TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    JobState.QUEUED: frozenset({JobState.RUNNING, JobState.OBSOLETE}),
    JobState.RUNNING: frozenset(
        {
            JobState.QUEUED,
            JobState.COMPLETE,
            JobState.INCOMPLETE,
            JobState.OBSOLETE,
            JobState.PUBLISH_FAILED,
            JobState.DRY_RUN_COMPLETE,
        }
    ),
    JobState.COMPLETE: frozenset({JobState.PUBLISH_FAILED, JobState.OBSOLETE}),
    JobState.DRY_RUN_COMPLETE: frozenset({JobState.RUNNING, JobState.OBSOLETE}),
    JobState.INCOMPLETE: frozenset({JobState.RUNNING, JobState.OBSOLETE}),
    JobState.PUBLISH_FAILED: frozenset(
        {JobState.RUNNING, JobState.COMPLETE, JobState.OBSOLETE}
    ),
    JobState.OBSOLETE: frozenset(),
}

INCOMPLETE_CODES = frozenset(
    {"incomplete_evidence", "test_failure", "execution_error", "timeout"}
)
PUBLISH_FAILED_CODES = frozenset(
    {
        "publish_error",
        "pending_publish_error",
        "uncertain_publish_error",
        "sanitization_error",
        "stale_head",
    }
)
OBSOLETE_CODES = frozenset({"superseded", "head_changed", "ticket_changed"})


def is_current_state(state: JobState) -> bool:
    """Only non-obsolete states can represent current evidence."""
    return state is not JobState.OBSOLETE


def validate_transition(current: JobState, target: JobState) -> JobState:
    """Validate a state transition and return the target state."""
    if type(current) is not JobState or type(target) is not JobState:
        raise TypeError("states must be JobState members")
    if target not in ALLOWED_TRANSITIONS[current]:
        raise StateTransitionError(
            f"transition from {current.value} to {target.value} is not allowed"
        )
    return target


def validate_failure_code(state: JobState, code: str | None) -> str | None:
    """Restrict persisted failure reasons to short, non-sensitive codes."""
    if code is None:
        if state in (JobState.INCOMPLETE, JobState.PUBLISH_FAILED):
            raise StateTransitionError(f"{state.value} requires a failure code")
        return None
    if type(code) is not str:
        raise TypeError("failure_code must be a string or None")
    allowed: frozenset[str]
    if state is JobState.INCOMPLETE:
        allowed = INCOMPLETE_CODES
    elif state is JobState.PUBLISH_FAILED:
        allowed = PUBLISH_FAILED_CODES
    elif state is JobState.OBSOLETE:
        allowed = OBSOLETE_CODES
    else:
        raise StateTransitionError(f"{state.value} does not accept a failure code")
    if code not in allowed:
        raise StateTransitionError(
            "failure_code is not an approved code for this state"
        )
    return code
