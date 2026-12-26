"""Credential-free adapter for the trusted SpecOracle CLI evaluation."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import hashlib
from pathlib import Path

from .identity import JobIdentity, validate_repository, validate_sha
from .publisher import format_replay_command

_STATUS_RE = re.compile(
    r"^\*\*Status:\*\* (PASS|WARN|FAIL|INCOMPLETE|NOT CHECKED)$", re.MULTILINE
)
_REVISION_RE = re.compile(r"^\*\*Checked revision:\*\* `([0-9a-f]{40})`$", re.MULTILINE)
_MUTATION_RE = re.compile(
    r"^- (Killed|Survived|Errors|Timeouts|Unrun): (\d+)$", re.MULTILINE
)
_SPEC_TEST_RE = re.compile(
    r"^Specification tests: \*\*(passed|failed|unknown)\*\*$", re.MULTILINE
)
_REQUIREMENT_STATES_RE = re.compile(r"^- Clause states: (.+)$", re.MULTILINE)
_UNMATCHED_RE = re.compile(r"^- Unmatched changed callables: (.+)$", re.MULTILINE)
_BOUNDARY_MISMATCH_RE = re.compile(
    r"^- `([^`]+)`: expected `([^`]+)`, observed `([^`]+)`, "
    r"status `([^`]+)`, replay `([^`]+)`.*?mismatch reproduced: yes$",
    re.MULTILINE,
)


def _child_environment(repository_root: Path) -> dict[str, str]:
    """Build a subprocess environment without inherited credentials."""
    env = {"PATH": os.environ.get("PATH", "")}
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    env["PYTHONPATH"] = str(repository_root / "src")
    env["PYTHONNOUSERSITE"] = "1"
    return env


def ensure_commit(repository_root: Path, repository: str, revision: str) -> bool:
    """Fetch a missing approved commit from its canonical GitHub repository."""
    validate_repository(repository)
    validate_sha("revision", revision)
    env = _child_environment(repository_root)

    def exists() -> bool:
        try:
            result = subprocess.run(
                ["git", "cat-file", "-e", f"{revision}^{{commit}}"],
                cwd=repository_root,
                env=env,
                capture_output=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0

    if exists():
        return True
    url = f"https://github.com/{repository}.git"
    try:
        fetched = subprocess.run(
            ["git", "fetch", "--no-tags", url, revision],
            cwd=repository_root,
            env=env,
            capture_output=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return fetched.returncode == 0 and exists()


class CliReviewEvaluator:
    """Run the trusted CLI for one immutable identity with a scrubbed env."""

    def __init__(
        self,
        *,
        repository_root: Path,
        case_directory: Path,
        image: str,
        repository: str,
        report_path: Path | None = None,
        timeout_seconds: float = 600.0,
    ) -> None:
        self.repository_root = Path(repository_root).resolve(strict=True)
        self.case_directory = Path(case_directory).resolve(strict=True)
        try:
            self.case_directory.relative_to(self.repository_root)
        except ValueError as exc:
            raise ValueError(
                "case directory must be inside the trusted repository"
            ) from exc
        if type(image) is not str or not image or "\n" in image or "\r" in image:
            raise ValueError("image must be a non-empty trusted value")
        if type(timeout_seconds) not in (int, float) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.image = image
        self.repository = validate_repository(repository)
        self.report_path = None if report_path is None else Path(report_path).resolve()
        if self.report_path is not None:
            try:
                self.report_path.relative_to(self.repository_root)
            except ValueError as exc:
                raise ValueError(
                    "report path must be inside the trusted repository"
                ) from exc
        self.timeout_seconds = float(timeout_seconds)
        self.last_report_promoted = False

    def __call__(self, identity: JobIdentity) -> dict[str, object]:
        self.last_report_promoted = False
        if identity.repository != self.repository:
            return self._incomplete(identity, "review repository is not approved")
        if not ensure_commit(self.repository_root, self.repository, identity.base_sha):
            return self._incomplete(identity, "approved base commit is unavailable")
        if not ensure_commit(self.repository_root, self.repository, identity.head_sha):
            return self._incomplete(identity, "approved head commit is unavailable")
        case_relative = self.case_directory.relative_to(self.repository_root)
        env = _child_environment(self.repository_root)
        try:
            ticket = subprocess.run(
                [
                    "git",
                    "show",
                    f"{identity.base_sha}:{case_relative.as_posix()}/ticket.md",
                ],
                cwd=self.repository_root,
                capture_output=True,
                timeout=10,
                check=True,
                env=env,
            ).stdout
            plan = subprocess.run(
                [
                    "git",
                    "show",
                    f"{identity.base_sha}:{case_relative.as_posix()}/spec_plan.json",
                ],
                cwd=self.repository_root,
                capture_output=True,
                timeout=10,
                check=True,
                env=env,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return self._incomplete(identity, "trusted replay inputs are unavailable")
        if hashlib.sha256(ticket).hexdigest() != identity.ticket_digest:
            return self._incomplete(
                identity, "ticket digest does not match evaluator input"
            )
        if hashlib.sha256(plan).hexdigest() != identity.plan_digest:
            return self._incomplete(
                identity, "plan digest does not match evaluator input"
            )
        with tempfile.TemporaryDirectory(prefix="specoracle-delivery-") as tmp:
            report_path = Path(tmp) / "review.md"
            ticket_path = Path(tmp) / "approved-ticket.md"
            plan_path = Path(tmp) / "approved-plan.json"
            ticket_path.write_bytes(ticket)
            plan_path.write_bytes(plan)
            command = [
                sys.executable,
                "-m",
                "specoracle.cli",
                "check",
                "--base",
                identity.base_sha,
                "--head",
                identity.head_sha,
                "--case-dir",
                str(case_relative),
                "--local-ticket",
                str(ticket_path),
                "--approved-plan",
                str(plan_path),
                "--replay-approved-plan",
                "--implementation",
                "good_impl.py",
                "--tests",
                "pr_tests.py",
                "--target",
                "is_eligible",
                "--image",
                self.image,
                "--report",
                str(report_path),
            ]
            try:
                result = subprocess.run(
                    command,
                    cwd=self.repository_root,
                    env=env,
                    capture_output=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return self._incomplete(identity, "evaluation timed out")
            if not report_path.is_file():
                return self._incomplete(identity, "evaluation produced no report")
            report = report_path.read_text(encoding="utf-8")
            status = _STATUS_RE.search(report)
            revision = _REVISION_RE.search(report)
            if (
                status is None
                or revision is None
                or revision.group(1) != identity.head_sha
            ):
                return self._incomplete(
                    identity, "evaluation report identity is invalid"
                )
            reported_status = status.group(1)
            expected_exit = {
                "PASS": 0,
                "FAIL": 1,
                "INCOMPLETE": 1,
                "WARN": 2,
                "NOT CHECKED": 2,
            }[reported_status]
            if result.returncode != expected_exit:
                return self._incomplete(
                    identity, "evaluation exit status disagrees with report"
                )
            status_value = (
                "INCOMPLETE" if reported_status == "NOT CHECKED" else reported_status
            )
            mutation_counts = {
                name.lower(): int(count) for name, count in _MUTATION_RE.findall(report)
            }
            required_counts = {"killed", "survived", "errors", "timeouts", "unrun"}
            if required_counts <= set(mutation_counts):
                mutation_counts_text = "; ".join(
                    f"{name}={mutation_counts[name]}"
                    for name in ("killed", "survived", "errors", "timeouts", "unrun")
                )
            elif status_value in {"INCOMPLETE", "NOT CHECKED"} and not mutation_counts:
                mutation_counts_text = "unavailable"
            elif status_value in {"INCOMPLETE", "NOT CHECKED"}:
                return self._incomplete(identity, "mutation evidence is malformed")
            else:
                return self._incomplete(identity, "mutation evidence is missing")
            spec_match = _SPEC_TEST_RE.search(report)
            if spec_match is not None and spec_match.group(1) == "passed":
                spec_test_result = "Specification tests passed."
            elif spec_match is not None and spec_match.group(1) == "failed":
                spec_test_result = "Specification tests failed."
            else:
                spec_test_result = "Specification test result is unknown."
            if status_value == "INCOMPLETE" and mutation_counts_text == "unavailable":
                summary_text = (
                    "INCOMPLETE review: mutation evidence unavailable; "
                    "validated partial evidence preserved."
                )
                limitations_text = (
                    "Evidence is incomplete; no successful check is claimed. "
                    "See local replay report for detailed evidence."
                )
            elif status_value == "INCOMPLETE":
                summary_text = (
                    "INCOMPLETE review for the approved boundary eligibility ticket."
                )
                limitations_text = (
                    "Evidence is incomplete; no successful check is claimed. "
                    "See local replay report for detailed evidence."
                )
            else:
                summary_text = f"{status_value} review for the approved boundary eligibility ticket."
                limitations_text = "See local replay report for detailed evidence."
            self._promote_report(report_path)
            self.last_report_promoted = self.report_path is not None
            return {
                "status": status_value,
                "checked_revision": identity.head_sha,
                "scope": "Boundary eligibility: is_eligible(age: int) -> bool.",
                "summary": summary_text,
                "unresolved_requirements": self._requirement_summary(report),
                "strongest_example": self._strongest_example(
                    report, status_value, spec_test_result
                ),
                "mutation_counts": mutation_counts_text,
                "replay": format_replay_command(identity),
                "tests": spec_test_result,
                "limitations": limitations_text,
            }

    def _promote_report(self, source: Path) -> None:
        """Atomically replace the persistent report only with validated output."""
        if self.report_path is None:
            return
        self.report_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{self.report_path.name}.",
            suffix=".tmp",
            dir=self.report_path.parent,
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
            os.replace(temporary, self.report_path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _incomplete(identity: JobIdentity, reason: str) -> dict[str, object]:
        return {
            "status": "INCOMPLETE",
            "checked_revision": identity.head_sha,
            "scope": "Boundary eligibility review.",
            "summary": "Evidence collection did not complete.",
            "unresolved_requirements": "Evidence is incomplete; requirement status is unknown.",
            "strongest_example": "No example can be confirmed from incomplete evidence.",
            "mutation_counts": "unavailable",
            "replay": format_replay_command(identity),
            "tests": reason,
            "limitations": "No successful check is claimed.",
        }

    @staticmethod
    def _requirement_summary(report: str) -> str:
        states = _REQUIREMENT_STATES_RE.search(report)
        unmatched = _UNMATCHED_RE.search(report)
        if states is None:
            return "Requirement-level coverage was not reported."
        unmatched_value = "none" if unmatched is None else unmatched.group(1)
        return f"Clause states: {states.group(1)}; unmatched changed callables: {unmatched_value}."

    @staticmethod
    def _strongest_example(report: str, status: str, tests: str) -> str:
        mismatch = _BOUNDARY_MISMATCH_RE.search(report)
        if mismatch is not None:
            argument, expected, observed, _, replay = mismatch.groups()
            return (
                f"Reproduced boundary mismatch at {argument}: expected {expected}, "
                f"observed {observed} ({replay})."
            )
        if status == "FAIL":
            return f"Review failed without a confirmed boundary mismatch; {tests}"
        if status == "INCOMPLETE":
            return (
                "No confirmed boundary mismatch was recorded in the incomplete report."
            )
        return "No confirmed boundary mismatch was reproduced."
