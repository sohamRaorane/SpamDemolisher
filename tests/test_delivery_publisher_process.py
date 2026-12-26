from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from specoracle.delivery.identity import (
    CurrentRefs,
    DeliveryEvent,
    DeliveryPolicy,
    JobIdentity,
)
from specoracle.delivery.publisher import (
    PublishError,
    StalePublishError,
    UncertainPublishError,
    format_replay_command,
)
from specoracle.delivery.publisher_process import (
    GitHubPublisherProcess,
    PublisherProcessError,
)
from specoracle.delivery.state import JobState
from specoracle.delivery.store import JobStore, StoreLockError, verify_publish_fence


def _issue_running_lease(state_dir: Path, identity: JobIdentity) -> int:
    policy = DeliveryPolicy(frozenset({identity.repository}))
    store = JobStore(state_dir)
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
    refs = CurrentRefs(
        identity.repository,
        identity.pr_number,
        identity.base_sha,
        identity.head_sha,
        identity.ticket_digest,
        identity.plan_digest,
        identity.policy_version,
        identity.generation,
    )
    record, _ = store.submit(event, policy, refs)
    claimed = store.claim(record.job_key)
    lease = store.issue_publish_lease(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )
    return lease.fence


def test_publisher_process_passes_only_its_dedicated_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECORACLE_TOKEN_PROVIDER", '["gh","auth","token"]')
    monkeypatch.setenv("SPECORACLE_GITHUB_LOGIN", "specoracle-bot")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "unrelated-secret")
    observed = {}

    def fake_run(command, *, cwd, input, capture_output, timeout, check, env):
        observed.update(command=command, cwd=cwd, input=input, env=env)
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"comment_id": 9, "updated": True}).encode(),
        )

    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run", fake_run
    )
    identity = JobIdentity(
        "acme/widgets", 8, "a" * 40, "b" * 40, "c" * 64, "d" * 64, "p5-demo-v1", "evt-1"
    )
    state_dir = tmp_path / "state"
    fence = _issue_running_lease(state_dir, identity)
    result = GitHubPublisherProcess(
        DeliveryPolicy(frozenset({"acme/widgets"})),
        repository_root=tmp_path,
        state_dir=state_dir,
    ).publish(
        identity,
        {"status": "PASS"},
        fence=fence,
        attempt=1,
        current_ticket_digest=lambda: "c" * 64,
        current_plan_digest=lambda: "d" * 64,
    )
    assert result.comment_id == 9 and result.updated
    assert "SPECORACLE_GITHUB_TOKEN" not in observed["env"]
    assert observed["env"]["SPECORACLE_TOKEN_PROVIDER"] == '["gh","auth","token"]'
    assert "AWS_SECRET_ACCESS_KEY" not in observed["env"]
    assert "SPECORACLE_TOKEN_PROVIDER" not in observed["input"].decode()
    request_payload = json.loads(observed["input"].decode())
    assert request_payload["lease"]["fence"] == fence
    assert request_payload["lease"]["state_dir"] == str(state_dir.resolve())


def test_publisher_process_requires_lease_fence(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run",
        lambda *args, **kwargs: called.append(args),
    )
    identity = JobIdentity(
        "acme/widgets", 8, "a" * 40, "b" * 40, "c" * 64, "d" * 64, "p5-demo-v1", "evt-1"
    )
    publisher = GitHubPublisherProcess(
        DeliveryPolicy(frozenset({"acme/widgets"})),
        repository_root=tmp_path,
        state_dir=tmp_path / "state",
    )
    with pytest.raises(PublisherProcessError, match="lease fence is required"):
        publisher.publish(
            identity,
            {"status": "PASS"},
            current_ticket_digest=lambda: "c" * 64,
            current_plan_digest=lambda: "d" * 64,
        )
    assert called == []


def test_publisher_process_preserves_bounded_stale_result_code(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECORACLE_TOKEN_PROVIDER", '["gh","auth","token"]')
    monkeypatch.setenv("SPECORACLE_GITHUB_LOGIN", "specoracle-bot")
    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"error": "stale", "code": "head_changed"}).encode(),
        ),
    )
    identity = JobIdentity(
        "acme/widgets",
        8,
        "a" * 40,
        "b" * 40,
        "c" * 64,
        "d" * 64,
        "p5-demo-v1",
        "evt-1",
    )
    state_dir = tmp_path / "state"
    fence = _issue_running_lease(state_dir, identity)
    publisher = GitHubPublisherProcess(
        DeliveryPolicy(frozenset({"acme/widgets"})),
        repository_root=tmp_path,
        state_dir=state_dir,
    )
    try:
        publisher.publish(
            identity,
            {"status": "PASS"},
            fence=fence,
            attempt=1,
            current_ticket_digest=lambda: "c" * 64,
            current_plan_digest=lambda: "d" * 64,
        )
    except StalePublishError as exc:
        assert exc.code == "head_changed"
    else:
        raise AssertionError("stale publisher result was collapsed into success")


def test_publisher_process_preserves_uncertain_result_code_and_timeout(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("SPECORACLE_TOKEN_PROVIDER", '["gh","auth","token"]')
    monkeypatch.setenv("SPECORACLE_GITHUB_LOGIN", "specoracle-bot")
    identity = JobIdentity(
        "acme/widgets",
        8,
        "a" * 40,
        "b" * 40,
        "c" * 64,
        "d" * 64,
        "p5-demo-v1",
        "evt-1",
    )
    state_dir = tmp_path / "state"
    fence = _issue_running_lease(state_dir, identity)
    publisher = GitHubPublisherProcess(
        DeliveryPolicy(frozenset({"acme/widgets"})),
        repository_root=tmp_path,
        state_dir=state_dir,
    )

    for error_name in ("uncertain", "stale_lease", "lease_busy"):
        monkeypatch.setattr(
            "specoracle.delivery.publisher_process.subprocess.run",
            lambda *args, _err=error_name, **kwargs: SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {"error": _err, "code": "uncertain_publish_error"}
                ).encode(),
            ),
        )
        try:
            publisher.publish(
                identity,
                {"status": "PASS"},
                fence=fence,
                attempt=1,
                current_ticket_digest=lambda: "c" * 64,
                current_plan_digest=lambda: "d" * 64,
            )
        except UncertainPublishError as exc:
            assert exc.code == "uncertain_publish_error"
        else:
            raise AssertionError(f"{error_name} publisher result was lost")

    def timeout_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 30)

    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run", timeout_run
    )
    try:
        publisher.publish(
            identity,
            {"status": "PASS"},
            fence=fence,
            attempt=1,
            current_ticket_digest=lambda: "c" * 64,
            current_plan_digest=lambda: "d" * 64,
        )
    except UncertainPublishError as exc:
        assert exc.code == "uncertain_publish_error"
    else:
        raise AssertionError("publisher timeout did not signal uncertain outcome")


def test_publisher_process_distinguishes_definite_publish_error_from_uncertain_failures(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("SPECORACLE_TOKEN_PROVIDER", '["gh","auth","token"]')
    monkeypatch.setenv("SPECORACLE_GITHUB_LOGIN", "specoracle-bot")
    identity = JobIdentity(
        "acme/widgets",
        8,
        "a" * 40,
        "b" * 40,
        "c" * 64,
        "d" * 64,
        "p5-demo-v1",
        "evt-1",
    )
    state_dir = tmp_path / "state"
    fence = _issue_running_lease(state_dir, identity)
    publisher = GitHubPublisherProcess(
        DeliveryPolicy(frozenset({"acme/widgets"})),
        repository_root=tmp_path,
        state_dir=state_dir,
    )

    # Clean exit with {"error": "publish_failed"} is a definite PublishError.
    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"error": "publish_failed"}).encode(),
        ),
    )
    try:
        publisher.publish(
            identity,
            {"status": "PASS"},
            fence=fence,
            attempt=1,
            current_ticket_digest=lambda: "c" * 64,
            current_plan_digest=lambda: "d" * 64,
        )
    except PublishError:
        pass
    else:
        raise AssertionError(
            "definite publish_failed response did not raise PublishError"
        )

    # Nonzero exit, malformed JSON, oversized stdout, and bad shapes raise
    # PublisherProcessError so callers holding write intent keep uncertainty.
    for fake_result in (
        SimpleNamespace(
            returncode=1,
            stdout=json.dumps({"comment_id": 9, "updated": True}).encode(),
        ),
        SimpleNamespace(returncode=0, stdout=b"{truncated"),
        SimpleNamespace(returncode=0, stdout=b"x" * 1025),
        SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"error": "publish_failed", "extra": 1}).encode(),
        ),
        SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"comment_id": "9", "updated": True}).encode(),
        ),
    ):
        monkeypatch.setattr(
            "specoracle.delivery.publisher_process.subprocess.run",
            lambda *args, _res=fake_result, **kwargs: _res,
        )
        try:
            publisher.publish(
                identity,
                {"status": "PASS"},
                fence=fence,
                attempt=1,
                current_ticket_digest=lambda: "c" * 64,
                current_plan_digest=lambda: "d" * 64,
            )
        except PublisherProcessError:
            pass
        else:
            raise AssertionError(
                f"uncertain child result was not rejected: {fake_result}"
            )


def _approved_demo_identity(
    head_sha: str = "b" * 40, generation: int = 1
) -> JobIdentity:
    from evals.phase5_github_delivery import (
        APPROVED_PLAN_DIGEST,
        APPROVED_TICKET_DIGEST,
        DEFAULT_PR,
        DEFAULT_REPOSITORY,
        POLICY_VERSION,
    )

    return JobIdentity(
        DEFAULT_REPOSITORY,
        DEFAULT_PR,
        "a" * 40,
        head_sha,
        APPROVED_TICKET_DIGEST,
        APPROVED_PLAN_DIGEST,
        POLICY_VERSION,
        f"evt-crash-{generation}",
        generation=generation,
    )


def _summary_fields(identity: JobIdentity, status: str) -> dict[str, object]:
    return {
        "status": status,
        "checked_revision": identity.head_sha,
        "scope": "approved test scope",
        "summary": f"Synthetic {status}.",
        "unresolved_requirements": "none",
        "strongest_example": "none",
        "mutation_counts": "unavailable",
        "replay": format_replay_command(identity),
        "tests": "synthetic",
        "limitations": "none",
    }


_FAKE_CHILD_RUNNER = r"""
import json, os, sys, time
from pathlib import Path
from types import SimpleNamespace
import specoracle.delivery.publisher_process as pp
from specoracle.delivery.github import HttpResponse
from specoracle.delivery.identity import JobIdentity
from specoracle.delivery.publisher import GitHubPublisher
from specoracle.delivery.store import JobStore

cfg = json.loads(os.environ["SPECORACLE_TEST_CFG"])
events_path = Path(cfg["events_path"])
comment_path = Path(cfg["comment_path"])
ready_path = Path(cfg["ready_path"])
release_path = Path(cfg["release_path"])
pre_lock_wait = bool(cfg["pre_lock_wait"])
repo = cfg["repo"]
base = cfg["base"]
head = cfg["head"]
label = cfg["label"]
case = cfg.get("case")

def record_event(name):
    with events_path.open("a", encoding="utf-8") as stream:
        stream.write(name + "\n")
        stream.flush()

def wait_for_release():
    ready_path.write_text("ready", encoding="utf-8")
    deadline = time.monotonic() + 15.0
    while not release_path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("release signal timed out")
        time.sleep(0.02)

if pre_lock_wait:
    wait_for_release()

def read_comment():
    if comment_path.exists():
        return json.loads(comment_path.read_text(encoding="utf-8"))
    return None

def write_comment(comment_id, text):
    comment = {
        "id": comment_id,
        "body": text,
        "issue_url": f"https://api.github.com/repos/{repo}/issues/8",
        "user": {"login": "specoracle-bot"},
    }
    comment_path.write_text(json.dumps(comment), encoding="utf-8")

def apply_patch(comment_id, text):
    comment = read_comment()
    if comment is None or comment["id"] != comment_id:
        return 404
    write_comment(comment_id, text)
    return 200

class SharedTransport:
    def request(self, method, url, headers, body=None):
        if "/pulls/" in url:
            payload = {
                "number": 8,
                "head": {"sha": head, "repo": {"full_name": repo}},
                "base": {"sha": base, "repo": {"full_name": repo}},
            }
            return HttpResponse(200, {}, json.dumps(payload).encode())
        if url.endswith("/user"):
            return HttpResponse(200, {}, json.dumps({"login": "specoracle-bot"}).encode())
        if method == "GET" and "/comments?" in url:
            comment = read_comment()
            if case == "recover_patch" and comment is not None:
                # Omit the live target from the list while preserving DELETE by ID.
                if comment["id"] == 42:
                    record_event("list:omitted:42")
                    comment = None
            comments = [] if comment is None else [comment]
            return HttpResponse(200, {}, json.dumps(comments).encode())
        if method == "GET" and "/issues/comments/" in url:
            comment_id = int(url.rsplit("/", 1)[1])
            comment = read_comment()
            if comment is None or comment["id"] != comment_id:
                return HttpResponse(404, {}, b"")
            return HttpResponse(200, {}, json.dumps(comment).encode())
        if method == "DELETE" and "/issues/comments/" in url:
            comment_id = int(url.rsplit("/", 1)[1])
            comment = read_comment()
            if comment is None or comment["id"] != comment_id:
                return HttpResponse(404, {}, b"")
            comment_path.unlink()
            record_event(f"DELETE:{comment_id}")
            return HttpResponse(204, {}, b"")
        if method in {"POST", "PATCH"}:
            if not pre_lock_wait:
                record_event(f"{label}:before_write")
                wait_for_release()
            data = json.loads((body or b"{}").decode("utf-8"))
            text = data["body"]
            status = "PASS" if "- **Status:** PASS" in text else "INCOMPLETE"
            if case is not None:
                record_event(f"{method}:{status}")
            if method == "POST" and case in {"ambiguous_post", "crash_on_post"}:
                record_event("POST:unconfirmed")
                if case == "crash_on_post":
                    intent = JobStore(state_dir).reconciliation(identity.line_key)
                    if intent is not None and intent["operation"] == "post":
                        record_event("intent:post")
                    os._exit(77)
                return HttpResponse(503, {}, b"")
            if method == "PATCH":
                comment_id = int(url.rsplit("/", 1)[1])
                if case == "delay_patch" and status == "PASS":
                    delayed_patch.write_text(json.dumps([comment_id, text]), encoding="utf-8")
                    return HttpResponse(503, {}, b"")
                code = apply_patch(comment_id, text)
                if code == 404:
                    return HttpResponse(code, {}, b"")
            else:
                comment_id = 43 if case == "recover_patch" else 42
                write_comment(comment_id, text)
                code = 201
                if case == "recover_patch":
                    old_id, delayed_text = json.loads(delayed_patch.read_text(encoding="utf-8"))
                    late_status = apply_patch(old_id, delayed_text)
                    record_event(f"late PATCH:{old_id}:{late_status}")
            record_event(f"{label}:wrote:{status}")
            return HttpResponse(code, {}, json.dumps({"id": comment_id}).encode())
        raise AssertionError(f"unexpected request {method} {url}")

def read_token():
    record_event(f"{label}:read_token")
    return "synthetic-token"

pp._read_token = read_token
pp._live_approved_input_digests = lambda _identity, _root: (cfg["ticket"], cfg["plan"])
pp.GitHubPublisher = lambda policy, login: GitHubPublisher(policy, login, SharedTransport())

if case is not None:
    from io import BytesIO

    request = sys.stdin.buffer.read()
    payload = json.loads(request)
    identity = JobIdentity.from_dict(payload["identity"])
    state_dir = Path(payload["lease"]["state_dir"])
    delayed_patch = comment_path.with_name("delayed_patch.json")
    sys.stdin = SimpleNamespace(buffer=BytesIO(request))

raise SystemExit(pp._run_child())
"""

_FAKE_PARENT_DRIVER = r"""
import json, os, subprocess, sys
from pathlib import Path
from specoracle.delivery.identity import CurrentRefs, DeliveryEvent
from specoracle.delivery.store import JobStore

cfg = json.loads(sys.stdin.read())
state_dir = Path(cfg["state_dir"])
store = JobStore(state_dir)
from evals.phase5_github_delivery import _demo_policy
policy = _demo_policy()
event = DeliveryEvent(
    cfg["event_id"], cfg["repo"], 8, cfg["base"], cfg["head"],
    cfg["ticket"], cfg["plan"], cfg["policy_version"],
)
refs = CurrentRefs(
    cfg["repo"], 8, cfg["base"], cfg["head"],
    cfg["ticket"], cfg["plan"], cfg["policy_version"], 1,
)
with store.worker_lease():
    record, _ = store.submit(event, policy, refs)
    claimed = store.claim(record.job_key)
    store.record_publish_intent(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )
    lease = store.issue_publish_lease(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )
    payload = {
        "fields": cfg["fields"],
        "identity": claimed.identity.to_dict(),
        "lease": {
            "allow_create": True,
            "attempt": claimed.attempts,
            "fence": lease.fence,
            "retire_matching": False,
            "retire_comment_id": None,
            "target_comment_id": None,
            "state_dir": str(state_dir.resolve()),
            "timeout_seconds": 5.0,
        },
    }
    env = dict(os.environ)
    env["SPECORACLE_GITHUB_LOGIN"] = "specoracle-bot"
    env["SPECORACLE_TEST_CFG"] = json.dumps(cfg["child_cfg"])
    child = subprocess.Popen(
        [sys.executable, "-c", cfg["child_script"]],
        cwd=cfg["repo_root"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert child.stdin is not None
    child.stdin.write(json.dumps(payload).encode("utf-8"))
    child.stdin.close()
    Path(cfg["child_pid_path"]).write_text(str(child.pid), encoding="utf-8")
    # Wait until child signals ready, then forcibly kill the parent without cleanup.
    ready = Path(cfg["child_cfg"]["ready_path"])
    import time
    deadline = time.monotonic() + 10.0
    while not ready.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("child never signaled ready")
        time.sleep(0.02)
    os._exit(99)
"""


def _wait_for_file(path: Path, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {path}")
        time.sleep(0.02)


def _run_child_publisher(
    *,
    repo_root: Path,
    state_dir: Path,
    identity: JobIdentity,
    fields: dict[str, object],
    fence: int,
    attempt: int,
    events_path: Path,
    comment_path: Path,
    label: str,
) -> dict[str, object]:
    ready_path = state_dir.parent / f"{label}.ready"
    release_path = state_dir.parent / f"{label}.release"
    release_path.write_text("go", encoding="utf-8")
    child_cfg = {
        "events_path": str(events_path),
        "comment_path": str(comment_path),
        "ready_path": str(ready_path),
        "release_path": str(release_path),
        "pre_lock_wait": False,
        "repo": identity.repository,
        "base": identity.base_sha,
        "head": identity.head_sha,
        "ticket": identity.ticket_digest,
        "plan": identity.plan_digest,
        "label": label,
    }
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root / "src")
    env["SPECORACLE_GITHUB_LOGIN"] = "specoracle-bot"
    env["SPECORACLE_TEST_CFG"] = json.dumps(child_cfg)
    payload = {
        "fields": fields,
        "identity": identity.to_dict(),
        "lease": {
            "allow_create": True,
            "attempt": attempt,
            "fence": fence,
            "retire_matching": False,
            "retire_comment_id": None,
            "target_comment_id": None,
            "state_dir": str(state_dir.resolve()),
            "timeout_seconds": 5.0,
        },
    }
    result = subprocess.run(
        [sys.executable, "-c", _FAKE_CHILD_RUNNER],
        cwd=repo_root,
        input=json.dumps(payload).encode("utf-8"),
        capture_output=True,
        timeout=15,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return json.loads(result.stdout.decode("utf-8"))


def test_killed_parent_child_holding_lease_blocks_replacement_reopen_until_exit(
    tmp_path,
):
    repo_root = Path(__file__).resolve().parents[1]
    state_dir = tmp_path / "state"
    events_path = tmp_path / "events.log"
    comment_path = tmp_path / "comment.json"
    ready_path = tmp_path / "child_a.ready"
    release_path = tmp_path / "child_a.release"
    child_pid_path = tmp_path / "child_a.pid"
    identity = _approved_demo_identity()

    parent_cfg = {
        "state_dir": str(state_dir),
        "repo_root": str(repo_root),
        "event_id": identity.event_id,
        "repo": identity.repository,
        "base": identity.base_sha,
        "head": identity.head_sha,
        "ticket": identity.ticket_digest,
        "plan": identity.plan_digest,
        "policy_version": identity.policy_version,
        "fields": _summary_fields(identity, "PASS"),
        "child_script": _FAKE_CHILD_RUNNER,
        "child_pid_path": str(child_pid_path),
        "child_cfg": {
            "events_path": str(events_path),
            "comment_path": str(comment_path),
            "ready_path": str(ready_path),
            "release_path": str(release_path),
            "pre_lock_wait": False,
            "repo": identity.repository,
            "base": identity.base_sha,
            "head": identity.head_sha,
            "ticket": identity.ticket_digest,
            "plan": identity.plan_digest,
            "label": "child_a",
        },
    }
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root / "src")
    parent = subprocess.run(
        [sys.executable, "-c", _FAKE_PARENT_DRIVER],
        cwd=repo_root,
        input=json.dumps(parent_cfg).encode("utf-8"),
        capture_output=True,
        timeout=15,
        check=False,
        env=env,
    )
    assert parent.returncode == 99, parent.stderr.decode(errors="replace")
    assert ready_path.exists()

    # Replacement worker can acquire worker_lease (parent is dead), but reopen()
    # MUST block while orphaned child_a still holds the per-line publish lease.
    replacement = JobStore(state_dir, lock_timeout_seconds=10.0)
    with replacement.worker_lease():
        pass

    reopen_done = threading.Event()
    reopen_result: list[object] = []

    def do_reopen():
        reopen_result.append(replacement.reopen())
        reopen_done.set()

    thread = threading.Thread(target=do_reopen)
    thread.start()
    time.sleep(0.25)
    assert not reopen_done.is_set(), (
        "reopen() did not wait for orphaned publisher child holding lease"
    )

    # Release child_a: it writes PASS and exits, freeing the lease lock.
    release_path.write_text("go", encoding="utf-8")
    thread.join(timeout=10.0)
    assert reopen_done.is_set()
    recovered = reopen_result[0]
    assert len(recovered) == 1 and recovered[0].state is JobState.QUEUED
    assert replacement.reconciliation_required(identity.line_key) is False
    assert replacement.current_comment_id(identity.line_key) == 42

    # Prior fence (1) is now revoked by reopen().
    with pytest.raises(Exception, match="stale or revoked"):
        verify_publish_fence(
            state_dir,
            identity.line_key,
            expected_fence=1,
            expected_job_key=identity.job_key,
        )

    # Replacement publishes pending INCOMPLETE with a new fence, then clears intent.
    claimed = replacement.claim(recovered[0].job_key)
    lease_b = replacement.issue_publish_lease(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )
    assert lease_b.fence > 1
    out_b = _run_child_publisher(
        repo_root=repo_root,
        state_dir=state_dir,
        identity=claimed.identity,
        fields=_summary_fields(claimed.identity, "INCOMPLETE"),
        fence=lease_b.fence,
        attempt=claimed.attempts,
        events_path=events_path,
        comment_path=comment_path,
        label="child_b",
    )
    assert out_b == {"comment_id": 42, "updated": True}
    replacement.clear_reconciliation(identity.line_key)

    events = events_path.read_text(encoding="utf-8").splitlines()
    assert events.index("child_a:wrote:PASS") < events.index("child_b:wrote:INCOMPLETE")
    final_comment = json.loads(comment_path.read_text(encoding="utf-8"))
    assert "- **Status:** INCOMPLETE" in final_comment["body"]
    assert "- **Status:** PASS" not in final_comment["body"]
    assert replacement.reconciliation_required(identity.line_key) is False


def test_killed_parent_delayed_child_before_lock_is_fenced_out_with_zero_writes(
    tmp_path,
):
    repo_root = Path(__file__).resolve().parents[1]
    state_dir = tmp_path / "state"
    events_path = tmp_path / "events.log"
    comment_path = tmp_path / "comment.json"
    ready_path = tmp_path / "child_a.ready"
    release_path = tmp_path / "child_a.release"
    child_pid_path = tmp_path / "child_a.pid"
    identity = _approved_demo_identity()

    parent_cfg = {
        "state_dir": str(state_dir),
        "repo_root": str(repo_root),
        "event_id": identity.event_id,
        "repo": identity.repository,
        "base": identity.base_sha,
        "head": identity.head_sha,
        "ticket": identity.ticket_digest,
        "plan": identity.plan_digest,
        "policy_version": identity.policy_version,
        "fields": _summary_fields(identity, "PASS"),
        "child_script": _FAKE_CHILD_RUNNER,
        "child_pid_path": str(child_pid_path),
        "child_cfg": {
            "events_path": str(events_path),
            "comment_path": str(comment_path),
            "ready_path": str(ready_path),
            "release_path": str(release_path),
            "pre_lock_wait": True,
            "repo": identity.repository,
            "base": identity.base_sha,
            "head": identity.head_sha,
            "ticket": identity.ticket_digest,
            "plan": identity.plan_digest,
            "label": "child_a",
        },
    }
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root / "src")
    # Spawn parent driver; it spawns child_a paused before acquiring lease lock,
    # waits for child_a ready, and dies with os._exit(99).
    parent = subprocess.run(
        [sys.executable, "-c", _FAKE_PARENT_DRIVER],
        cwd=repo_root,
        input=json.dumps(parent_cfg).encode("utf-8"),
        capture_output=True,
        timeout=15,
        check=False,
        env=env,
    )
    assert parent.returncode == 99, parent.stderr.decode(errors="replace")

    # Replacement recovers immediately, publishes INCOMPLETE, and clears intent.
    replacement = JobStore(state_dir, lock_timeout_seconds=5.0)
    recovered = replacement.reopen()
    assert len(recovered) == 1
    claimed = replacement.claim(recovered[0].job_key)
    lease_b = replacement.issue_publish_lease(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )
    out_b = _run_child_publisher(
        repo_root=repo_root,
        state_dir=state_dir,
        identity=claimed.identity,
        fields=_summary_fields(claimed.identity, "INCOMPLETE"),
        fence=lease_b.fence,
        attempt=claimed.attempts,
        events_path=events_path,
        comment_path=comment_path,
        label="child_b",
    )
    assert out_b == {"comment_id": 42, "updated": False}
    replacement.clear_reconciliation(identity.line_key)

    # Now release delayed child_a: it must fail fence verification without reading
    # a token or writing anything to the shared comment store.
    events_before = events_path.read_text(encoding="utf-8").splitlines()
    release_path.write_text("go", encoding="utf-8")
    # Wait for child_a to exit (poll PID on Windows/POSIX is flaky; check lock/sleep
    # briefly until child_a writes nothing or releases - actually we can verify via
    # reopen() acquiring the lease cleanly after a short wait).
    deadline = time.monotonic() + 10.0
    child_pid = int(child_pid_path.read_text(encoding="utf-8"))
    while time.monotonic() < deadline:
        try:
            if os.name == "nt":
                import ctypes

                handle = ctypes.windll.kernel32.OpenProcess(0x0400, False, child_pid)
                if not handle:
                    break
                exit_code = ctypes.c_ulong()
                ctypes.windll.kernel32.GetExitCodeProcess(
                    handle, ctypes.byref(exit_code)
                )
                ctypes.windll.kernel32.CloseHandle(handle)
                if exit_code.value != 259:
                    break
            else:
                os.kill(child_pid, 0)
        except OSError:
            break
        time.sleep(0.05)

    events_after = events_path.read_text(encoding="utf-8").splitlines()
    assert events_after == events_before
    final_comment = json.loads(comment_path.read_text(encoding="utf-8"))
    assert "- **Status:** INCOMPLETE" in final_comment["body"]
    assert "- **Status:** PASS" not in final_comment["body"]
    assert replacement.reconciliation_required(identity.line_key) is False


def test_reopen_fails_closed_when_lease_lock_times_out(tmp_path):
    from specoracle.delivery.store import publish_lease

    identity = _approved_demo_identity()
    state_dir = tmp_path / "state"
    store = JobStore(state_dir, lock_timeout_seconds=0.25)
    policy = DeliveryPolicy(frozenset({identity.repository}))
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
    refs = CurrentRefs(
        identity.repository,
        identity.pr_number,
        identity.base_sha,
        identity.head_sha,
        identity.ticket_digest,
        identity.plan_digest,
        identity.policy_version,
        1,
    )
    record, _ = store.submit(event, policy, refs)
    claimed = store.claim(record.job_key)
    store.record_publish_intent(
        claimed.identity.line_key, job_key=claimed.job_key, attempt=claimed.attempts
    )

    with publish_lease(state_dir, claimed.identity.line_key, timeout_seconds=1.0):
        with pytest.raises(StoreLockError):
            store.reopen()
    assert store.reconciliation_required(claimed.identity.line_key) is True


@pytest.fixture
def run_publisher_worker(tmp_path, monkeypatch):
    from evals.phase5_github_delivery import _demo_policy
    from specoracle.delivery.github import GitHubFetcher, HttpResponse
    from specoracle.delivery.worker import DeliveryWorker

    identity = _approved_demo_identity()
    policy = _demo_policy()
    repo_root = Path(__file__).resolve().parents[1]
    state_dir = tmp_path / "state"
    run_subprocess = subprocess.run
    metadata = {
        "number": identity.pr_number,
        "head": {"sha": identity.head_sha, "repo": {"full_name": identity.repository}},
        "base": {"sha": identity.base_sha, "repo": {"full_name": identity.repository}},
    }

    class StaticTransport:
        def request(self, method, url, headers, body=None):
            assert method == "GET" and url.endswith(f"/pulls/{identity.pr_number}")
            return HttpResponse(200, {}, json.dumps(metadata).encode())

    def run_worker(case, *, evaluation_status):
        release_path = tmp_path / "release"
        release_path.touch()
        cfg = {
            "case": case,
            "events_path": str(tmp_path / "events.log"),
            "comment_path": str(tmp_path / "comment.json"),
            "ready_path": str(tmp_path / "ready"),
            "release_path": str(release_path),
            "pre_lock_wait": False,
            "repo": identity.repository,
            "base": identity.base_sha,
            "head": identity.head_sha,
            "ticket": identity.ticket_digest,
            "plan": identity.plan_digest,
            "label": case,
        }

        def run_fake_child(command, **kwargs):
            if command != [
                sys.executable,
                "-m",
                "specoracle.delivery.publisher_process",
            ]:
                return run_subprocess(command, **kwargs)
            kwargs["env"]["SPECORACLE_TEST_CFG"] = json.dumps(cfg)
            kwargs["env"]["SPECORACLE_GITHUB_LOGIN"] = "specoracle-bot"
            return run_subprocess([sys.executable, "-c", _FAKE_CHILD_RUNNER], **kwargs)

        def evaluate(claimed):
            assert evaluation_status is not None, "evaluation ran during uncertain POST"
            return _summary_fields(claimed, evaluation_status)

        store = JobStore(state_dir)
        worker = DeliveryWorker(
            policy=policy,
            store=store,
            fetcher=GitHubFetcher(policy, StaticTransport()),
            publisher=GitHubPublisherProcess(
                policy, repository_root=repo_root, state_dir=state_dir
            ),
            evaluate=evaluate,
            ticket_digest=lambda: identity.ticket_digest,
            plan_digest=lambda: identity.plan_digest,
        )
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
        with monkeypatch.context() as patch:
            patch.setattr(
                "specoracle.delivery.publisher_process.subprocess.run", run_fake_child
            )
            result = worker.run(event, generation=identity.generation)
        return result, store.reconciliation(identity.line_key)

    return run_worker


def test_restart_retires_unlisted_target_before_late_pass_patch(
    tmp_path, run_publisher_worker
):
    failed, intent = run_publisher_worker("delay_patch", evaluation_status="PASS")
    assert failed.outcome == "publish_uncertain"
    assert intent is not None
    assert (intent["operation"], intent["comment_id"]) == ("patch", 42)

    recovered, intent = run_publisher_worker(
        "recover_patch", evaluation_status="INCOMPLETE"
    )
    assert recovered.outcome == "incomplete"
    assert intent is None
    events = (tmp_path / "events.log").read_text(encoding="utf-8").splitlines()
    assert events.index("list:omitted:42") < events.index("DELETE:42")
    assert events.index("DELETE:42") < events.index("late PATCH:42:404")
    comment = json.loads((tmp_path / "comment.json").read_text(encoding="utf-8"))
    assert comment["id"] == 43
    assert "- **Status:** INCOMPLETE" in comment["body"]
    assert "- **Status:** PASS" not in comment["body"]


@pytest.mark.parametrize("case", ["ambiguous_post", "crash_on_post"])
def test_restart_never_retries_unconfirmed_post(tmp_path, run_publisher_worker, case):
    failed, intent = run_publisher_worker(case, evaluation_status=None)
    assert failed.outcome == "publish_uncertain"
    assert intent is not None
    assert (intent["operation"], intent["comment_id"]) == ("post", None)
    assert intent["create_uncertain"] is True

    for _ in range(2):
        restarted, intent = run_publisher_worker("recover_post", evaluation_status=None)
        assert restarted.outcome == "publish_uncertain"
        assert intent is not None and intent["create_uncertain"] is True

    events = (tmp_path / "events.log").read_text(encoding="utf-8").splitlines()
    assert events.count("POST:INCOMPLETE") == 1
    assert events.count("recover_post:read_token") == 2
    if case == "crash_on_post":
        assert "intent:post" in events
    assert not (tmp_path / "comment.json").exists()


def test_worker_rejects_mismatched_publisher_state_dir(tmp_path, monkeypatch):
    from specoracle.delivery.github import GitHubFetcher, HttpResponse
    from specoracle.delivery.worker import DeliveryWorker

    called = []
    monkeypatch.setattr(
        "specoracle.delivery.publisher_process.subprocess.run",
        lambda *args, **kwargs: called.append(args),
    )
    identity = _approved_demo_identity()
    policy = DeliveryPolicy(
        frozenset({identity.repository}),
        approved_pull_requests=frozenset({(identity.repository, identity.pr_number)}),
        approved_policy_versions=frozenset({identity.policy_version}),
    )

    class StaticTransport:
        def request(self, method, url, headers, body=None):
            payload = {
                "number": 8,
                "head": {
                    "sha": identity.head_sha,
                    "repo": {"full_name": identity.repository},
                },
                "base": {
                    "sha": identity.base_sha,
                    "repo": {"full_name": identity.repository},
                },
            }
            return HttpResponse(200, {}, json.dumps(payload).encode())

    store = JobStore(tmp_path / "state-a")
    publisher = GitHubPublisherProcess(
        policy,
        repository_root=Path(__file__).resolve().parents[1],
        state_dir=tmp_path / "state-b",
    )
    worker = DeliveryWorker(
        policy=policy,
        store=store,
        fetcher=GitHubFetcher(policy, StaticTransport()),
        publisher=publisher,
        evaluate=lambda ident: _summary_fields(ident, "PASS"),
        ticket_digest=lambda: identity.ticket_digest,
        plan_digest=lambda: identity.plan_digest,
    )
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
    result = worker.run(event, generation=1)
    assert result.outcome == "publish_failed"
    assert result.record.failure_code == "pending_publish_error"
    assert store.reconciliation(identity.line_key) is None
    assert called == []
