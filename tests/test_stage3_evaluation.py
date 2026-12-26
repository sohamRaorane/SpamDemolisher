from __future__ import annotations

from pathlib import Path

from evals.stage3_realistic import run_evaluation


def test_stage3_evaluation_reports_fixture_counts_and_is_deterministic() -> None:
    first = run_evaluation(timeout=20)
    second = run_evaluation(timeout=20)

    assert first["status"] == "COMPLETE"
    assert first["detection"]["detected"] == first["detection"]["eligible"] == 2
    assert first["false_alarms"]["false_positive"] == 0
    assert first["false_alarms"]["eligible_clean"] >= 3
    assert (
        first["callable_coverage"]["supported"]
        <= first["callable_coverage"]["eligible"]
    )
    assert first["incomplete"]["count"] >= 1
    assert first["incomplete"]["count"] <= first["incomplete"]["attempted"]
    assert first["cases"] == second["cases"]
    for key in ("detection", "false_alarms", "callable_coverage", "incomplete"):
        assert first[key] == second[key]


def test_fixture_load_error_is_incomplete_not_a_detection_or_false_alarm(
    tmp_path: Path,
) -> None:
    result = run_evaluation(cases_root=tmp_path, timeout=20)

    assert result["status"] == "INCOMPLETE"
    assert result["detection"] == {"detected": 0, "eligible": 0}
    assert result["false_alarms"] == {"false_positive": 0, "eligible_clean": 0}
    assert result["incomplete"]["count"] > 0
