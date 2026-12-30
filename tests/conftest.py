from __future__ import annotations

import os

import pytest


@pytest.fixture
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give test-created repositories a deterministic identity unless overridden."""
    defaults = {
        "GIT_AUTHOR_NAME": "SpecOracle Tests",
        "GIT_AUTHOR_EMAIL": "specoracle-tests@example.invalid",
        "GIT_COMMITTER_NAME": "SpecOracle Tests",
        "GIT_COMMITTER_EMAIL": "specoracle-tests@example.invalid",
    }
    for key, value in defaults.items():
        if not os.environ.get(key):
            monkeypatch.setenv(key, value)
