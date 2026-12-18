"""Replay independently recorded generation attempts against the validator."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.specoracle.extract import parse_public_functions
from src.specoracle.generate.generator import generate_plan
from src.specoracle.generate.request import build_request

CASE = Path(__file__).resolve().parent.parent / "cases" / "boundary_eligibility"


def load_request() -> tuple[str, str, str, Any]:
    ticket = (CASE / "ticket.md").read_text(encoding="utf-8")
    source = (CASE / "good_impl.py").read_text(encoding="utf-8")
    interface = parse_public_functions(source, "good_impl.py")[0]
    system, user = build_request(ticket, interface)
    fingerprint = hashlib.sha256(
        json.dumps([system, user], ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return ticket, system, user, (interface, fingerprint)


def replay(recording: dict[str, Any]) -> int:
    ticket, system, user, context = load_request()
    interface, fingerprint = context
    if recording.get("request_sha256") != fingerprint:
        raise ValueError("request fingerprint mismatch")
    attempts = recording.get("attempts")
    if type(attempts) is not list or len(attempts) != 10:
        raise ValueError("recording must contain exactly ten attempts")
    ids: set[str] = set()
    run_urls: set[tuple[str, str, str]] = set()
    valid = 0
    for item in attempts:
        if type(item) is not dict or set(item) != {
            "run_id",
            "run_url",
            "provider",
            "model",
            "request_sha256",
            "response",
        }:
            raise ValueError("invalid attempt record")
        run_id = item["run_id"]
        run_url = item["run_url"]
        response = item["response"]
        if (
            type(run_id) is not str
            or not run_id.strip()
            or run_id != run_id.strip()
            or run_id in ids
        ):
            raise ValueError("attempt IDs must be unique and non-empty")
        parsed_run_url = urlsplit(run_url) if type(run_url) is str else None
        canonical_run_url = (
            (
                parsed_run_url.scheme.casefold(),
                parsed_run_url.netloc.casefold(),
                parsed_run_url.path,
            )
            if parsed_run_url is not None
            else None
        )
        if (
            parsed_run_url is None
            or parsed_run_url.scheme != "t3-thread"
            or not parsed_run_url.netloc
            or not parsed_run_url.path.strip("/")
            or any(character.isspace() for character in run_url)
            or canonical_run_url in run_urls
        ):
            raise ValueError("attempt must link to its independent model run")
        if item["provider"] != recording["provider"]:
            raise ValueError("attempt provider does not match recording")
        if item["model"] != recording["model"]:
            raise ValueError("attempt model does not match recording")
        if item["request_sha256"] != fingerprint:
            raise ValueError("attempt request fingerprint mismatch")
        if type(response) is not str or len(response) > 65_536:
            raise ValueError("attempt response must be a string")
        ids.add(run_id)
        run_urls.add(canonical_run_url)
        outcome = generate_plan(
            ticket, interface, lambda _s, _u: response, max_attempts=1
        )
        valid += outcome.disposition == "success"
    print(f"valid attempts: {valid}/10")
    return 0 if valid >= 9 else 1


def main() -> int:
    if len(sys.argv) != 2:
        print(
            "usage: python -m evals.generation.replay <recording.json>", file=sys.stderr
        )
        return 2
    try:
        recording = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        if (
            not isinstance(recording, dict)
            or not isinstance(recording.get("provider"), str)
            or not recording.get("provider")
            or not isinstance(recording.get("model"), str)
            or not recording.get("model")
        ):
            raise ValueError("recording must identify provider and model")
        return replay(recording)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"replay error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
