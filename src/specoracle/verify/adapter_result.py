"""Fail-closed outcome classification for adapter sandbox executions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .sandbox import SandboxResult


class AdapterStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCOMPLETE = "INCOMPLETE"


@dataclass(frozen=True)
class AdapterOutcome:
    status: AdapterStatus
    evidence: SandboxResult
    reason: str | None = None


def classify_adapter_result(
    result: SandboxResult, *, marker: str, mismatch_marker: str | None = None
) -> AdapterOutcome:
    """Return PASS only after a clean sandbox exit and its success marker."""
    if result.timed_out:
        return AdapterOutcome(AdapterStatus.INCOMPLETE, result, "sandbox timed out")
    if result.cleanup_error:
        return AdapterOutcome(
            AdapterStatus.INCOMPLETE, result, "sandbox cleanup failed"
        )
    if result.exit_code == 0 and marker in result.stdout:
        return AdapterOutcome(AdapterStatus.PASS, result)
    if (
        result.exit_code not in (None, 0)
        and mismatch_marker is not None
        and mismatch_marker in result.stdout
    ):
        return AdapterOutcome(
            AdapterStatus.FAIL, result, "expected behavior did not match"
        )
    return AdapterOutcome(
        AdapterStatus.INCOMPLETE,
        result,
        "adapter execution did not produce complete evidence",
    )


def render_adapter_outcome(outcome: AdapterOutcome) -> str:
    """Render bounded, explicit evidence for local adapter reports."""
    if (
        type(outcome) is not AdapterOutcome
        or type(outcome.evidence) is not SandboxResult
    ):
        raise ValueError("validated adapter outcome required")
    result = outcome.evidence
    status = outcome.status.value
    reason = outcome.reason or "none"
    return "\n".join(
        (
            f"Adapter status: {status}",
            f"Reason: {reason}",
            f"Exit code: {result.exit_code}",
            f"Timed out: {str(result.timed_out).lower()}",
            f"Cleanup error: {result.cleanup_error or 'none'}",
            f"Duration seconds: {result.duration_seconds:.3f}",
        )
    )
