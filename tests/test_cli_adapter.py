"""Normal CLI entry-point coverage for adapter plans and evidence reports."""

from __future__ import annotations

import json
from pathlib import Path

from src.specoracle import cli
from src.specoracle.verify.sandbox import SandboxResult


def test_check_adapter_cli_runs_wsgi_plan_and_reports_pass(
    tmp_path: Path, monkeypatch
) -> None:
    plan = tmp_path / "plan.json"
    app = tmp_path / "app.py"
    report = tmp_path / "report.md"
    app.write_text("def application(e, s): return []\n", encoding="utf-8")
    plan.write_text(
        json.dumps(
            {
                "version": 1,
                "kind": "wsgi",
                "app": "application",
                "method": "GET",
                "path": "/health",
                "expected_status": 200,
                "expected_body": "ok",
                "body": "",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:test")
    monkeypatch.setattr(
        cli,
        "run_wsgi_plan",
        lambda **_kwargs: SandboxResult(
            0, False, "SPECORACLE_WSGI:passed", "", 0.1, "test"
        ),
    )

    result = cli.main(
        [
            "check-adapter",
            "--plan",
            str(plan),
            "--app",
            str(app),
            "--report",
            str(report),
        ]
    )

    assert result == 0
    assert "**Status:** PASS" in report.read_text(encoding="utf-8")
    assert "Adapter status: PASS" in report.read_text(encoding="utf-8")


def test_check_adapter_cli_writes_incomplete_report_for_invalid_plan(
    tmp_path: Path, monkeypatch
) -> None:
    plan = tmp_path / "plan.json"
    report = tmp_path / "report.md"
    plan.write_text('{"version":1,"kind":"unknown"}', encoding="utf-8")
    monkeypatch.setattr(cli, "_resolve_image_id", lambda _image: "sha256:test")

    result = cli.main(["check-adapter", "--plan", str(plan), "--report", str(report)])

    assert result == 2
    rendered = report.read_text(encoding="utf-8")
    assert "**Status:** INCOMPLETE" in rendered
    assert "unsupported adapter plan kind" in rendered
