from __future__ import annotations

import json
from dataclasses import replace

from specoracle.report import render_pr_markdown
from specoracle.verify.compare import BehaviorDifference, CompareResult
from specoracle.verify.differential import (
    DifferentialResult,
    EVIDENCE_CAVEAT,
    RunObservation,
)
from specoracle.verify.project_runs import DifferentialReport
from specoracle.verify.sandbox import SandboxLimits


def render(
    run=None,
    comparison=None,
    *,
    status=None,
    changed=("z.md", "a.md"),
    replay=("specoracle", "pr", "--repo", "a `<>&\n", "--seed", "0"),
):
    return render_pr_markdown(
        status=status or ("FAIL" if run else "NOT CHECKED"),
        reason="reason\n## fake\x1b\u202e<script>",
        base="requested",
        head="head",
        effective_base="effective",
        changed=changed,
        run=run,
        comparison=comparison,
        replay=replay,
        notes=("note",),
        image_digest="sha256:image",
        lock_digest="sha256:lock",
    )


def test_no_run_report_is_safe_and_explicit():
    report = render()
    assert "NOT CHECKED" in report and "No project tests" in report
    assert report.index("a.md") < report.index("z.md")
    assert "\n## fake" not in report and "<script>" not in report
    assert "\x1b" not in report and "\u202e" not in report
    assert EVIDENCE_CAVEAT in report and "Not checked" in report
    assert "**Next step:**" in report
    assert "~~~sh" not in report


def test_replay_commands_preserve_spaces_quotes_and_metacharacters():
    import shlex

    args = ("specoracle", "pr", "--repo", "O'Brien & Sons/$project", "--seed", "0")
    text = render(replay=args)
    assert shlex.split(text.split("~~~sh\n")[1].split("\n~~~")[0]) == list(args)
    assert "& 'specoracle' 'pr' '--repo' 'O''Brien & Sons/$project'" in text


def test_pr_report_orders_evidence_and_preserves_argv():
    result = DifferentialResult(
        "FAIL",
        ("test_z", "test_a"),
        ("test_new",),
        None,
        ("test_fixed",),
        ("test_old",),
        ("test_warning",),
        ("cross failed",),
        ("test_skipped",),
    )
    run = DifferentialReport(
        result,
        tuple(
            RunObservation(
                side=side,
                tests=(("test_a", "failed"),),
                executed=1,
                python_version="3.12.3",
                origins=(("pkg", "src/pkg/__init__.py"),),
                failure_ids=(
                    (
                        "test_a",
                        json.dumps(
                            [
                                "call",
                                "AssertionError",
                                "tests/test_age.py:12",
                                "assert 17 == 18\n## fake",
                            ]
                        ),
                    ),
                ),
            )
            for side in ("B", "H", "X")
        ),
        ("configuration changed",),
        "sha256:image",
        "sha256:lock",
        SandboxLimits(),
        ("python", "-m", "pytest"),
    )
    comparison = CompareResult(
        "DIFFERENT",
        "base",
        "head",
        "image",
        "sha256:harness",
        0,
        (),
        (),
        (BehaviorDifference("changed-case", None, None),),
        (("src/a.py", 5),),
    )
    report = render(run, comparison)
    ordered = [
        "FAIL",
        "reason",
        "requested",
        "effective",
        "sha256:image",
        "sha256:lock",
        "pytest",
        "Limits",
        "B/H/X",
        "test_a",
        "test_z",
        "test_new",
        "Replay argv",
        "test_old",
        "test_fixed",
        "test_warning",
        "test_skipped",
        "Limitations",
        EVIDENCE_CAVEAT,
    ]
    indices = [report.index(word) for word in ordered]
    assert indices == sorted(indices)
    assert report.count("executed=1") == 3
    assert "tests/test_age.py:12" in report and "assert 17 == 18" in report
    assert "AssertionError" in report and "\n## fake" not in report
    assert "## How to rerun" in report and "**Next step:**" in report
    for value in (
        "sha256:harness",
        "seed=0",
        "changed-case",
        "src/a.py:5",
        "cross failed",
        "note",
        "configuration changed",
        "3.12.3",
        "src/pkg/__init__.py",
    ):
        assert value in report
    argv = report.split("Replay argv", 1)[1].split("`")[1]
    assert json.loads(argv) == [
        "specoracle",
        "pr",
        "--repo",
        "a `<>&\n",
        "--seed",
        "0",
    ]


def test_outcomes_distinguish_equal_counts_and_preserve_attempts():
    def report(node):
        observations = tuple(
            RunObservation(
                side=side,
                attempt=attempt,
                tests=((node, "passed"), ("a", "skipped")),
                executed=1,
            )
            for side, attempt in (("B", 0), ("H", 0), ("X", 0), ("H", 1))
        )
        return render(
            DifferentialReport(
                DifferentialResult("FAIL", (), (), None, (), (), (), ()),
                observations,
                (),
                None,
                None,
                SandboxLimits(),
                ("pytest",),
            )
        )

    text = report("test_one")
    assert text != report("test_two")
    rows = text.split("## Test outcomes\n\n")[1].split("\n\n")[0].splitlines()
    assert rows == [
        f"- `{side}` attempt {attempt}: `{node}` = `{outcome}`"
        for side, attempt in (("B", 0), ("H", 0), ("X", 0), ("H", 1))
        for node, outcome in (("a", "skipped"), ("test_one", "passed"))
    ]
    assert "\n## injected" not in report("test_`\n## injected")


def test_complete_warning_uses_original_assertion_and_requires_all_runs():
    node = "tests/test_age.py::test_age"
    identity = json.dumps(
        ["call", "AssertionError", "test_age.py:9", "assert 17 == 18"]
    )
    base = RunObservation(side="B", tests=((node, "passed"),), executed=1)
    head = replace(base, side="H")
    cross = replace(
        base, side="X", tests=((node, "failed"),), failure_ids=((node, identity),)
    )
    result = DifferentialResult(
        "WARN", (), (), None, (), (), (f"base expectation changed: {node}",), ()
    )
    run = DifferentialReport(
        result, (base, head, cross), (), None, None, SandboxLimits(), ("pytest",)
    )
    report = render(run, status="WARN", changed=("tests/test_age.py", "age.py"))
    assert "**Status:** COMPLETE" in report and "**Verdict:** WARN" in report
    assert "## Base expectation changed (X only)" in report
    assert "assert 17 == 18" in report and "test_age.py:9" in report
    assert "## Changed test files\n\n- `tests/test_age.py`" in report
    assert report.count("<details>") == report.count("</details>") > 0
    assert "None recorded" not in report
    assert "0 confirmed regressions" in report
    assert "2 passed, 1 failed" in report
    assert "Mutation testing" in report and "Not performed" in report
    assert "1 original test failed" in report
    for observations in [
        (base, head),
        (base, head, replace(cross, collection_error="broken")),
        (base, head, replace(cross, executed=0)),
        (base, head, replace(cross, incomplete_reason="timeout")),
    ]:
        partial = render(replace(run, observations=observations), status="WARN")
        assert "**Status:** INCOMPLETE" in partial and "**Verdict:** WARN" in partial
        assert "0 confirmed regressions" not in partial


def test_plain_report_never_turns_missing_evidence_into_zero():
    text = render()
    assert "Not checked" in text
    assert "0 confirmed regressions" not in text
    assert "None recorded" not in text
