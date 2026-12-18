from __future__ import annotations

import json

import pytest

from src.specoracle.generate.cache import PlanCache, cache_key


def test_cache_key_is_canonical_and_does_not_add_credentials() -> None:
    first = {"request": {"system": "fixed", "user": "ticket"}, "model": "m"}
    reordered = {"model": "m", "request": {"user": "ticket", "system": "fixed"}}

    assert cache_key(first) == cache_key(reordered)


def test_plan_cache_round_trips_atomically(tmp_path) -> None:
    cache = PlanCache(tmp_path / "cache")
    key = cache_key({"request": "approved input"})

    cache.put(key, '{"version":1}')

    assert cache.get(key) == '{"version":1}'
    assert list(cache.directory.glob("*.tmp")) == []
    document = json.loads((cache.directory / f"{key}.json").read_text(encoding="utf-8"))
    assert document == {"key": key, "plan": '{"version":1}', "version": 1}


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"version":1,"version":1,"key":"KEY","plan":"{}"}',
        '{"version":2,"key":"KEY","plan":"{}"}',
        '{"version":true,"key":"KEY","plan":"{}"}',
        '{"version":1.0,"key":"KEY","plan":"{}"}',
        '{"version":1,"key":"wrong","plan":"{}"}',
        '{"version":1,"key":"KEY","plan":[]}',
    ],
)
def test_corrupt_or_mismatched_entries_are_cache_misses(tmp_path, content: str) -> None:
    cache = PlanCache(tmp_path)
    key = cache_key({"request": "input"})
    (tmp_path / f"{key}.json").write_text(content.replace("KEY", key), encoding="utf-8")

    assert cache.get(key) is None


def test_cache_rejects_non_digest_keys_and_non_string_plans(tmp_path) -> None:
    cache = PlanCache(tmp_path)
    with pytest.raises(ValueError, match="SHA-256"):
        cache.get("not-a-key")
    with pytest.raises(TypeError, match="plan_json"):
        cache.put(cache_key({}), None)  # type: ignore[arg-type]
