from __future__ import annotations

import json

import pytest

from evals import compare
from src.specoracle.generate.plan import PlanValidationError, StructuredTestPlan
from src.specoracle.verify.sandbox import SandboxResult


CASE_DIR = compare.golden._CASES / "adult_eligibility"
GOOD = "good_impl.py"
BUG = "buggy_impl_off_by_one.py"


def _raw_review(verdict: str) -> str:
    return json.dumps({"verdict": verdict, "rationale": "Recorded test rationale."})


def _record(case_dir, baseline: str, variant: str, attempt: int, raw: str) -> dict:
    _prompt, prompt_sha256, input_sha256 = compare._case_input(
        case_dir, variant, baseline
    )
    return {
        "case_id": case_dir.name,
        "variant": variant,
        "attempt": attempt,
        "attempt_id": f"run-{baseline}-{variant}-{attempt}",
        "run_url": f"t3-thread://v2/thread/run-{baseline}-{variant}-{attempt}",
        "provider": "ChatGPT Plus subagent",
        "model": "gpt-6-luna",
        "captured_at": "2026-12-18T00:00:00+00:00",
        "fresh_context": True,
        "prompt_sha256": prompt_sha256,
        "input_sha256": input_sha256,
        "raw_response": raw,
    }


def _document(case_dir, reviews: list[dict], generated: list[dict]) -> dict:
    return {
        "version": 1,
        "model_reviews": reviews,
        "visible_generation": generated,
    }


def test_load_recordings_validates_hashes_and_requires_three_attempts(tmp_path) -> None:
    records = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")

    reviews, generated = compare.load_recordings(path, [CASE_DIR])

    assert len(reviews[f"{CASE_DIR.name}/{BUG}"]) == 3
    assert generated == {}

    records[1]["prompt_sha256"] = "0" * 64
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")
    with pytest.raises(ValueError, match="prompt fingerprint"):
        compare.load_recordings(path, [CASE_DIR])


def test_load_recordings_rejects_reused_run_provenance(tmp_path) -> None:
    records = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    records[2]["run_url"] = records[1]["run_url"]
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")

    with pytest.raises(ValueError, match="independent T3 thread"):
        compare.load_recordings(path, [CASE_DIR])


def test_load_recordings_rejects_percent_encoded_thread_aliases(tmp_path) -> None:
    records = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    records[0]["run_url"] = "t3-thread://v2/thread/same:thread"
    records[1]["run_url"] = "t3-thread://v2/thread/same%3Athread"
    records[2]["run_url"] = "t3-thread://v2/thread/same%3athread"
    canonical_urls = [
        compare._canonical_thread_url(record["run_url"]) for record in records
    ]
    assert canonical_urls[0] == canonical_urls[1] == canonical_urls[2]
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")

    with pytest.raises(ValueError, match="independent T3 thread"):
        compare.load_recordings(path, [CASE_DIR])


@pytest.mark.parametrize("path_value", ["thread/%73ame", "thread/%ZZame", "thread/%FF"])
def test_canonical_thread_url_rejects_noncanonical_percent_encoding(
    path_value: str,
) -> None:
    with pytest.raises(ValueError, match="canonical T3 thread"):
        compare._canonical_thread_url(f"t3-thread://v2/{path_value}")


@pytest.mark.parametrize(
    "path_value",
    ["thread/./same", "thread/../same", "thread/%2e/same", "thread/x/%2E%2E/same"],
)
def test_load_recordings_rejects_dot_segments_in_thread_links(
    tmp_path, path_value
) -> None:
    records = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    records[0]["run_url"] = f"t3-thread://v2/{path_value}"
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")

    with pytest.raises(ValueError, match="canonical T3 thread"):
        compare.load_recordings(path, [CASE_DIR])


def test_load_recordings_requires_timezone_in_capture_time(tmp_path) -> None:
    records = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    records[0]["captured_at"] = "2026-12-18T22:00:00"
    path = tmp_path / "recordings.json"
    path.write_text(json.dumps(_document(CASE_DIR, records, [])), encoding="utf-8")

    with pytest.raises(ValueError, match="include a timezone"):
        compare.load_recordings(path, [CASE_DIR])


def test_load_recordings_rejects_duplicate_json_fields(tmp_path) -> None:
    path = tmp_path / "recordings.json"
    path.write_text(
        '{"version":1,"version":1,"model_reviews":[],"visible_generation":[]}',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate JSON field"):
        compare.load_recordings(path, [CASE_DIR])


@pytest.mark.parametrize(
    ("counts", "exit_code", "expected"),
    [
        (
            {
                "passed": 1,
                "assertion_failures": 0,
                "call_errors": 1,
                "setup_errors": 0,
                "teardown_errors": 0,
                "skipped": 0,
                "collected": 2,
            },
            1,
            (False, None),
        ),
        (
            {
                "passed": 1,
                "assertion_failures": 1,
                "call_errors": 0,
                "setup_errors": 0,
                "teardown_errors": 0,
                "skipped": 0,
                "collected": 2,
            },
            1,
            (True, False),
        ),
    ],
)
def test_pr_baseline_counts_only_assertion_failures_as_detection(
    monkeypatch, counts, exit_code, expected
) -> None:
    marker = "SPECORACLE_RESULT:" + json.dumps(counts)
    monkeypatch.setattr(
        compare,
        "run_sandbox",
        lambda *_args, **_kwargs: SandboxResult(
            exit_code, False, marker, "", 0.1, "pr baseline"
        ),
    )

    completed, passed, _reason = compare._run_pr_tests(CASE_DIR, BUG, "unused-image", 1)

    assert (completed, passed) == expected


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        (
            {
                "passed": 1,
                "assertion_failures": 0,
                "call_errors": 1,
                "setup_errors": 0,
                "teardown_errors": 0,
                "skipped": 0,
                "collected": 2,
            },
            (False, None),
        ),
        (
            {
                "passed": 1,
                "assertion_failures": 1,
                "call_errors": 0,
                "setup_errors": 0,
                "teardown_errors": 0,
                "skipped": 0,
                "collected": 2,
            },
            (True, False),
        ),
    ],
)
def test_visible_generation_counts_only_assertions_as_findings(
    monkeypatch, counts, expected
) -> None:
    marker = "SPECORACLE_RESULT:" + json.dumps(counts)
    exit_code = (
        0 if counts["assertion_failures"] == 0 and not counts["call_errors"] else 1
    )
    monkeypatch.setattr(
        compare,
        "run_sandbox",
        lambda *_args, **_kwargs: SandboxResult(
            exit_code, False, marker, "", 0.1, "visible generation"
        ),
    )

    completed, passed, _reason = compare._run_visible_spec(
        CASE_DIR,
        GOOD,
        "def test_a():\n    pass\ndef test_b():\n    pass\n",
        "is_age_eligible",
        "unused-image",
        1,
    )

    assert (completed, passed) == expected


def test_model_review_summary_uses_all_three_independent_attempts() -> None:
    reviews = {
        f"{CASE_DIR.name}/{GOOD}": [
            compare.RecordedAttempt(
                CASE_DIR.name,
                GOOD,
                attempt,
                f"good-{attempt}",
                f"t3-thread://v2/thread/good-{attempt}",
                "ChatGPT Plus subagent",
                "gpt-6-luna",
                "0" * 64,
                "1" * 64,
                _raw_review("correct"),
            )
            for attempt in (1, 2, 3)
        ],
        f"{CASE_DIR.name}/{BUG}": [
            compare.RecordedAttempt(
                CASE_DIR.name,
                BUG,
                attempt,
                f"bug-{attempt}",
                f"t3-thread://v2/thread/bug-{attempt}",
                "ChatGPT Plus subagent",
                "gpt-6-luna",
                "2" * 64,
                "3" * 64,
                _raw_review("bug"),
            )
            for attempt in (1, 2, 3)
        ],
    }

    summary = compare._recorded_baseline(
        "Model review", reviews, [CASE_DIR], "unused-image", 1
    )

    assert (summary.detected, summary.buggy_completed) == (1, 1)
    assert (summary.false_positives, summary.references_completed) == (0, 1)
    assert (summary.unanimous, summary.consistent_groups) == (2, 2)
    assert summary.completed_cases == 1


def test_model_review_rejects_duplicate_response_fields() -> None:
    with pytest.raises(ValueError, match="duplicate JSON field"):
        compare._review_verdict(
            '{"verdict":"correct","verdict":"bug","rationale":"why"}'
        )


def test_model_review_uses_majority_but_reports_nonunanimous_groups() -> None:
    bug_attempts = [
        compare.RecordedAttempt(
            CASE_DIR.name,
            BUG,
            attempt,
            f"majority-{attempt}",
            f"t3-thread://v2/thread/majority-{attempt}",
            "ChatGPT Plus subagent",
            "gpt-6-luna",
            "6" * 64,
            "7" * 64,
            _raw_review("bug" if attempt < 3 else "correct"),
        )
        for attempt in (1, 2, 3)
    ]
    good_attempts = [
        compare.RecordedAttempt(
            CASE_DIR.name,
            GOOD,
            attempt,
            f"majority-good-{attempt}",
            f"t3-thread://v2/thread/majority-good-{attempt}",
            "ChatGPT Plus subagent",
            "gpt-6-luna",
            "8" * 64,
            "9" * 64,
            _raw_review("correct"),
        )
        for attempt in (1, 2, 3)
    ]

    summary = compare._recorded_baseline(
        "Model review",
        {
            f"{CASE_DIR.name}/{GOOD}": good_attempts,
            f"{CASE_DIR.name}/{BUG}": bug_attempts,
        },
        [CASE_DIR],
        "unused-image",
        1,
    )

    assert (summary.detected, summary.buggy_completed) == (1, 1)
    assert (summary.unanimous, summary.consistent_groups) == (1, 2)


def test_visible_generation_replays_each_plan_on_reference_and_bug(monkeypatch) -> None:
    manifest, _ticket, fixed_plan = compare.golden._read_case(CASE_DIR)
    raw_plan = (CASE_DIR / manifest["plan"]).read_text(encoding="utf-8")
    attempts = [
        compare.RecordedAttempt(
            CASE_DIR.name,
            BUG,
            attempt,
            f"visible-{attempt}",
            f"t3-thread://v2/thread/visible-{attempt}",
            "ChatGPT Plus subagent",
            "gpt-6-luna",
            "4" * 64,
            "5" * 64,
            raw_plan,
        )
        for attempt in (1, 2, 3)
    ]
    sandbox_runs = []

    def fake_run_spec(_case, implementation, _generated, _target, _image, _timeout):
        sandbox_runs.append(implementation)
        if implementation == manifest["good_implementation"]:
            return True, True, None
        return True, False, None

    monkeypatch.setattr(compare, "_run_visible_spec", fake_run_spec)
    summary = compare._recorded_baseline(
        "Visible generation",
        {f"{CASE_DIR.name}/{BUG}": attempts},
        [CASE_DIR],
        "unused-image",
        1,
    )

    assert sandbox_runs == [manifest["good_implementation"], BUG] * 3
    assert (summary.detected, summary.buggy_completed) == (1, 1)
    assert (summary.false_positives, summary.references_completed) == (0, 1)
    assert summary.completed_cases == 1
    assert fixed_plan.target == manifest["target"]


def test_reference_false_positive_is_counted_when_bug_run_times_out(
    monkeypatch,
) -> None:
    manifest, _ticket, _fixed_plan = compare.golden._read_case(CASE_DIR)
    raw_plan = (CASE_DIR / manifest["plan"]).read_text(encoding="utf-8")
    attempts = [
        compare.RecordedAttempt(
            CASE_DIR.name,
            BUG,
            attempt,
            f"timeout-{attempt}",
            f"t3-thread://v2/thread/timeout-{attempt}",
            "ChatGPT Plus subagent",
            "gpt-6-luna",
            "4" * 64,
            "5" * 64,
            raw_plan,
        )
        for attempt in (1, 2, 3)
    ]

    def fake_run_spec(_case, implementation, _generated, _target, _image, _timeout):
        if implementation == manifest["good_implementation"]:
            return True, False, None
        return False, None, "bug sandbox timed out"

    monkeypatch.setattr(compare, "_run_visible_spec", fake_run_spec)
    summary = compare._recorded_baseline(
        "Visible generation",
        {f"{CASE_DIR.name}/{BUG}": attempts},
        [CASE_DIR],
        "unused-image",
        1,
    )

    assert (summary.detected, summary.buggy_completed) == (0, 0)
    assert (summary.false_positives, summary.references_completed) == (1, 1)
    assert summary.incomplete


def test_missing_recordings_render_incomplete_instead_of_zero_scores(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        compare.golden, "_preflight", lambda *_args: "Docker unavailable"
    )
    report, status = compare.run_comparison(
        cases_path=CASE_DIR.parent,
        recordings_path=tmp_path / "missing.json",
        image="unused-image",
    )

    assert status == 1
    assert "recordings unavailable or invalid" in report
    assert "**Overall status:** INCOMPLETE" in report
    assert "N/A" in report


def test_docker_preflight_failure_keeps_offline_model_review_metrics(
    tmp_path, monkeypatch
) -> None:
    good_reviews = [
        _record(CASE_DIR, "model_review", GOOD, attempt, _raw_review("correct"))
        for attempt in (1, 2, 3)
    ]
    bug_reviews = [
        _record(CASE_DIR, "model_review", BUG, attempt, _raw_review("bug"))
        for attempt in (1, 2, 3)
    ]
    recordings = tmp_path / "recordings.json"
    recordings.write_text(
        json.dumps(_document(CASE_DIR, good_reviews + bug_reviews, [])),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        compare.golden, "_preflight", lambda *_args: "Docker unavailable"
    )

    report, status = compare.run_comparison(
        cases_path=CASE_DIR.parent,
        recordings_path=recordings,
        image="unused-image",
    )

    assert status == 1
    assert "**Overall status:** INCOMPLETE" in report
    assert (
        "| Model review | 1/1 (100.0%) | 0/1 (0.0%) | 2/2 (100.0%) | 1/20 |" in report
    )
    assert "### PR tests\n\n- Docker unavailable" in report
    assert "### Visible generation\n\n- Docker unavailable" in report


def test_complete_comparison_still_reports_success(monkeypatch) -> None:
    complete = compare.BaselineSummary("baseline", 1, 1, 0, 1, 1, 1, 20, 20, ())
    monkeypatch.setattr(compare.golden, "_preflight", lambda *_args: None)
    monkeypatch.setattr(compare, "load_recordings", lambda *_args: ({}, {}))
    monkeypatch.setattr(compare, "_pr_baseline", lambda *_args: complete)
    monkeypatch.setattr(compare, "_recorded_baseline", lambda *_args: complete)

    report, status = compare.run_comparison(cases_path=CASE_DIR.parent)

    assert status == 0
    assert "**Overall status:** COMPLETE" in report


def test_export_prompts_includes_exact_hashes_and_three_attempts() -> None:
    packet = compare.export_prompts([CASE_DIR])

    assert packet["version"] == 1
    prompts = packet["prompts"]
    assert len(prompts) == 3
    assert all(item["attempts_required"] == 3 for item in prompts)
    assert all(len(item["prompt_sha256"]) == 64 for item in prompts)
    assert all(len(item["input_sha256"]) == 64 for item in prompts)


def test_visible_generation_prompt_matches_below_boundary_validator_rule() -> None:
    packet = compare.export_prompts([CASE_DIR])
    visible_prompt = next(
        item for item in packet["prompts"] if item["baseline"] == "visible_generation"
    )
    review_prompt = next(
        item
        for item in packet["prompts"]
        if item["baseline"] == "model_review" and item["variant"] == GOOD
    )

    assert "minimum < threshold <= maximum" in visible_prompt["prompt"]
    assert "minimum <= threshold" not in visible_prompt["prompt"]
    assert "threshold=18 requires minimum <= 17" in visible_prompt["prompt"]
    assert review_prompt["prompt"].startswith(compare._REVIEW_SYSTEM + "\n")
    assert (
        review_prompt["prompt_sha256"]
        == compare._case_input(CASE_DIR, GOOD, "model_review")[1]
    )

    manifest, _ticket, fixed_plan = compare.golden._read_case(CASE_DIR)
    base_plan = {
        "version": 1,
        "target": manifest["target"],
        "criterion": fixed_plan.criterion,
        "input": {
            "kind": "integer_range",
            "argument": manifest["argument"],
            "minimum": 18,
            "maximum": 25,
        },
        "assertion": {
            "kind": "true_at_or_above",
            "argument": manifest["argument"],
            "threshold": 18,
        },
    }
    with pytest.raises(PlanValidationError, match="below the threshold"):
        StructuredTestPlan.from_json(json.dumps(base_plan))

    valid_at_upper_bound = {
        **base_plan,
        "input": {**base_plan["input"], "minimum": 17, "maximum": 18},
    }
    parsed = StructuredTestPlan.from_json(json.dumps(valid_at_upper_bound))
    assert (
        parsed.input_strategy.minimum
        < parsed.assertion.threshold
        <= parsed.input_strategy.maximum
    )
