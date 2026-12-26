"""Unit tests for WSGI adapter preflight validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.specoracle.verify import api_adapter as adapter
from src.specoracle.verify.sandbox import SandboxResult

APP = Path(__file__).parent / "fixtures" / "phase6_api" / "good_app.py"


def test_wsgi_adapter_stages_one_source_and_uses_in_process_harness(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return SandboxResult(0, False, "SPECORACLE_WSGI:passed\n", "", 0.1, "test")

    monkeypatch.setattr(adapter, "run_sandbox", fake_run)
    result = adapter.run_wsgi_check(
        app_path=APP,
        app_name="application",
        method="GET",
        path="/health",
        expected_status=200,
        expected_body="ok",
    )
    assert result.exit_code == 0
    assert "wsgi" in captured["command"][3].lower()
    assert captured["files"] == {"app.py": APP}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"method": "CONNECT"}, "unsupported HTTP method"),
        ({"path": "/../secret"}, "bounded local URL path"),
        ({"app_name": "not-valid"}, "Python identifier"),
        ({"expected_status": True}, "HTTP status code"),
    ],
)
def test_wsgi_rejects_unsupported_input_before_sandbox(
    monkeypatch, changes, message
) -> None:
    monkeypatch.setattr(
        adapter,
        "run_sandbox",
        lambda *_args, **_kwargs: pytest.fail("sandbox must not run"),
    )
    options = {
        "app_path": APP,
        "app_name": "application",
        "method": "GET",
        "path": "/health",
        "expected_status": 200,
        "expected_body": "ok",
    }
    options.update(changes)
    with pytest.raises(ValueError, match=message):
        adapter.run_wsgi_check(**options)
