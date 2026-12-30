import pytest

from specoracle.verify import cross_snapshot as module
from specoracle.verify.cross_snapshot import CrossUnavailable, cross_snapshot


def test_overlay_replaces_tests_and_ancestor_fixtures_without_changing_inputs():
    base = {
        "pkg.py": b"old",
        "conftest.py": b"old fixture",
        "sub/tests/test_age.py": b"strong",
        "sub/tests/data": b"18",
        "sub/tests/pytest.ini": b"old config",
        "sub/tests/conftest.py": b"nested",
    }
    head = {
        "pkg.py": b"new",
        "conftest.py": b"new fixture",
        "sub/conftest.py": b"head only",
        "sub/tests/test_age.py": b"weak",
        "sub/tests/test_new.py": b"head only",
        "sub/tests/pytest.ini": b"new config",
        "sub/tests_more/conftest.py": b"unrelated",
        "pyproject.toml": b"head config",
    }
    originals = base.copy(), head.copy()
    files, modes = cross_snapshot(
        base,
        head,
        {"sub/tests/data", "conftest.py", "sub/tests/pytest.ini"},
        {"pkg.py", "sub/tests/test_age.py", "sub/tests/test_new.py"},
        "sub/tests",
        ["pkg.py"],
    )
    assert (base, head) == originals
    assert files == {
        **base,
        "pkg.py": b"new",
        "sub/tests/pytest.ini": b"new config",
        "sub/tests_more/conftest.py": b"unrelated",
        "pyproject.toml": b"head config",
    }
    assert modes == frozenset({"pkg.py", "sub/tests/data", "conftest.py"})


def test_overlay_restores_deleted_single_test_without_replacing_siblings():
    files, _ = cross_snapshot(
        {"tests/test.py": b"original", "tests/conftest.py": b"fixture"},
        {"tests/test_more.py": b"new"},
        (),
        (),
        "tests/test.py",
        (),
    )
    assert files == {
        "tests/test.py": b"original",
        "tests/conftest.py": b"fixture",
        "tests/test_more.py": b"new",
    }


@pytest.mark.parametrize(
    "path", ["", ".", "../tests", "/tests", "-q", "@selection", "tests::case"]
)
def test_overlay_rejects_invalid_selection(path):
    with pytest.raises(CrossUnavailable):
        cross_snapshot({path: b""}, {}, (), (), path, ())


@pytest.mark.parametrize("production", ["tests/pkg.py", "tests", "conftest.py"])
def test_overlay_rejects_production_overlap(production):
    with pytest.raises(CrossUnavailable, match="overlap"):
        cross_snapshot(
            {"tests/test.py": b""}, {"conftest.py": b""}, (), (), "tests", [production]
        )


def test_overlay_requires_selected_base_tests():
    with pytest.raises(CrossUnavailable, match="base"):
        cross_snapshot({"conftest.py": b""}, {"tests/a.py": b""}, (), (), "tests", ())


@pytest.mark.parametrize("head_path", ["Tests/a.py", "TESTS", "../bad", "tests/../bad"])
def test_overlay_revalidates_combined_paths(head_path):
    with pytest.raises(CrossUnavailable):
        cross_snapshot({"tests/a.py": b""}, {head_path: b""}, (), (), "tests", ())


def test_overlay_rechecks_combined_limits(monkeypatch):
    monkeypatch.setattr(module, "MAX_SNAPSHOT_TOTAL_BYTES", 2)
    monkeypatch.setattr(module, "MAX_SNAPSHOT_FILES", 2)
    base = {"tests/a.py": b"1"}
    head = {"pkg.py": b"2"}
    assert cross_snapshot(base, head, (), (), "tests", ())[0] == {**head, **base}
    for extra in ({"other": b""}, {"pkg.py": b"23"}):
        with pytest.raises(CrossUnavailable, match="limit"):
            cross_snapshot(base, {**head, **extra}, (), (), "tests", ())
