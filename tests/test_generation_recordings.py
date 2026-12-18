"""Tests for replaying explicitly synthetic generation records."""

from __future__ import annotations

import json

import pytest

from evals.generation import replay as replay_module


def make_recording(valid_count: int = 10) -> dict[str, object]:
    ticket, _system, _user, context = replay_module.load_request()
    interface, fingerprint = context
    criterion = "The lower boundary is inclusive: age 18 is eligible."
    valid_response = json.dumps(
        {
            "version": 1,
            "target": interface.name,
            "criterion": criterion,
            "input": {
                "kind": "integer_range",
                "argument": "age",
                "minimum": 0,
                "maximum": 100,
            },
            "assertion": {
                "kind": "true_at_or_above",
                "argument": "age",
                "threshold": 18,
            },
        }
    )
    assert criterion in ticket
    invalid_response = '{"unsupported": false}'
    provider = "OpenAI ChatGPT Plus subagent"
    model = "gpt-6-luna"
    attempts = [
        {
            "run_id": f"synthetic-test-run-{index}",
            "run_url": f"t3-thread://v2/thread/synthetic-test-run-{index}",
            "provider": provider,
            "model": model,
            "request_sha256": fingerprint,
            "response": valid_response if index < valid_count else invalid_response,
        }
        for index in range(10)
    ]
    return {
        "provider": provider,
        "model": model,
        "request_sha256": fingerprint,
        "attempts": attempts,
    }


def test_replay_accepts_nine_of_ten_synthetic_attempts(capsys) -> None:
    assert replay_module.replay(make_recording(9)) == 0
    assert "valid attempts: 9/10" in capsys.readouterr().out


def test_replay_fails_below_nine_of_ten_synthetic_attempts(capsys) -> None:
    assert replay_module.replay(make_recording(8)) == 1
    assert "valid attempts: 8/10" in capsys.readouterr().out


def test_replay_rejects_duplicate_run_ids() -> None:
    recording = make_recording()
    attempts = recording["attempts"]
    attempts[1]["run_id"] = attempts[0]["run_id"]
    with pytest.raises(ValueError, match="unique and non-empty"):
        replay_module.replay(recording)


def test_replay_rejects_run_ids_with_surrounding_whitespace() -> None:
    recording = make_recording()
    recording["attempts"][1]["run_id"] += " "
    with pytest.raises(ValueError, match="unique and non-empty"):
        replay_module.replay(recording)


def test_replay_rejects_duplicate_run_urls() -> None:
    recording = make_recording()
    recording["attempts"][1]["run_url"] = recording["attempts"][0]["run_url"]
    with pytest.raises(ValueError, match="independent model run"):
        replay_module.replay(recording)


@pytest.mark.parametrize(
    ("original", "variant"), [("t3-thread", "T3-THREAD"), ("v2", "V2")]
)
def test_replay_rejects_case_variant_run_urls(original: str, variant: str) -> None:
    recording = make_recording()
    run_url = recording["attempts"][0]["run_url"]
    recording["attempts"][1]["run_url"] = run_url.replace(original, variant, 1)
    with pytest.raises(ValueError, match="independent model run"):
        replay_module.replay(recording)


@pytest.mark.parametrize(
    "run_url", ["t3-thread://", "t3-thread://v2/", "t3-thread://v2/a b"]
)
def test_replay_rejects_malformed_run_links(run_url: str) -> None:
    recording = make_recording()
    recording["attempts"][0]["run_url"] = run_url
    with pytest.raises(ValueError, match="independent model run"):
        replay_module.replay(recording)


def test_replay_rejects_attempt_with_another_request_fingerprint() -> None:
    recording = make_recording()
    recording["attempts"][0]["request_sha256"] = "wrong"
    with pytest.raises(ValueError, match="attempt request fingerprint"):
        replay_module.replay(recording)
