import base64
import json
import zlib

import pytest

from specoracle.verify import pytest_evidence as evidence


def record():
    return dict(
        version=1,
        python="3.12.5",
        origins=[["pkg", "src/pkg/__init__.py"]],
        exit=0,
        collected=1,
        ids=["a"],
        deselected=[],
        collection_skips=[],
        phases=[
            ["a", "setup", "passed", False, None],
            ["a", "call", "passed", False, None],
            ["a", "teardown", "passed", False, None],
        ],
        errors=[],
        interrupted=False,
    )


def line(data, tail=b""):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return (
        "SPECORACLE_PYTEST:abc:" + base64.b64encode(zlib.compress(raw) + tail).decode()
    )


@pytest.mark.parametrize(
    "outcome,xfail,expected",
    [
        ("passed", False, "passed"),
        ("passed", True, "xpass"),
        ("skipped", True, "xfail"),
        ("skipped", False, "skipped"),
        ("failed", False, "failed"),
    ],
)
def test_call(outcome, xfail, expected):
    r = record()
    r["phases"][1][2:] = [outcome, xfail, None]
    r["exit"] = int(outcome == "failed")
    observation = evidence.decode(line(r), "abc", r["exit"])
    assert observation.tests == (("a", expected),)
    assert observation.executed == 1


@pytest.mark.parametrize("when", ["setup", "teardown"])
def test_error(when):
    r = record()
    r["phases"][0 if when == "setup" else 2][2:] = [
        "failed",
        False,
        ["ValueError", "test.py:9", "bad input"],
    ]
    if when == "setup":
        del r["phases"][1]
    r["exit"] = 1
    obs = evidence.decode(line(r), "abc", 1)
    assert obs.tests == (("a", "error"),)
    assert json.loads(obs.failure_ids[0][1]) == [
        when,
        "ValueError",
        "test.py:9",
        "bad input",
    ]
    assert obs.executed == int(when == "teardown")


@pytest.mark.parametrize(
    "invalid",
    [
        dict(collected=True),
        dict(collected=2),
        dict(version=True),
        dict(extra=None),
        dict(deselected=["a"]),
        dict(ids=["a", "a"], collected=2),
        dict(phases=[]),
        dict(interrupted=True),
        dict(origins=[["pkg", "../pkg.py"]]),
        dict(origins=[["pkg", "pkg.py"], ["pkg", "pkg.py"]]),
        dict(origins=[["pkg", "\ud800"]]),
        dict(exit=1),
        dict(exit=2),
        dict(exit=3),
        dict(exit=4),
        dict(exit=5),
    ],
)
def test_bad_fields(invalid):
    with pytest.raises(ValueError):
        evidence.decode(line(record() | invalid), "abc", invalid.get("exit", 0))


def test_bad_transport(monkeypatch):
    good = line(record())
    for output in [
        good + "\n" + good,
        good + "!",
        good[:-4],
        line(record(), b"tail"),
        line(b'{"exit":1,' + json.dumps(record()).encode()[1:]),
        good.replace("abc", "xyz"),
    ]:
        with pytest.raises(ValueError):
            evidence.decode(output, "abc", 0)
    monkeypatch.setattr(evidence, "MAX_DECOMPRESSED", 32)
    with pytest.raises(ValueError):
        evidence.decode(good, "abc", 0)


def test_process_exit_disagrees_with_marker():
    with pytest.raises(ValueError):
        evidence.decode(line(record()), "abc", 1)


def test_setup_skip_does_not_count_as_execution():
    r = record()
    r["phases"][0][2] = "skipped"
    del r["phases"][1]
    observed = evidence.decode(line(r), "abc", 0)
    assert observed.executed == 0
    assert observed.tests == (("a", "skipped"),)


def test_invalid_phase_sequence():
    r = record()
    setup, call, teardown = r["phases"]
    for phases in [
        [setup, call],
        [setup, call, call, teardown],
        [call, setup, teardown],
        [setup, teardown],
        [["a", "setup", "failed", False, None], call, teardown],
    ]:
        with pytest.raises(ValueError):
            evidence.decode(line(r | dict(phases=phases)), "abc", 0)


def test_collection():
    r = record() | dict(
        phases=[], exit=2, errors=[["tests/test_a.py", "SyntaxError", "src/pkg.py"]]
    )
    obs = evidence.decode(line(r), "abc", 2)
    assert obs.collection_error
    assert obs.syntax_path == "src/pkg.py"
    with pytest.raises(ValueError):
        evidence.decode(line(r | dict(interrupted=True)), "abc", 2)


def test_skipped_module_is_unchecked_and_not_executed():
    r = record() | dict(collection_skips=["tests/test_optional.py"])
    observed = evidence.decode(line(r), "abc", 0)
    assert observed.tests == (("a", "passed"), ("tests/test_optional.py", "skipped"))
    assert observed.executed == 1


@pytest.mark.parametrize(
    "skips", [["a"], ["b"], ["c", "c"], [" "], [None], "not-a-list"]
)
def test_collection_skips_must_be_unique_and_disjoint(skips):
    r = record() | dict(collection_skips=skips, deselected=["b"])
    with pytest.raises(ValueError):
        evidence.decode(line(r), "abc", 0)


def test_failure_identity_preserves_hex_values():
    from specoracle.verify.pytest_evidence import _ADDRESS_PATTERN
    import re

    def normalize(message):
        return re.sub(_ADDRESS_PATTERN, "<address>", message)

    assert normalize("status 0x1234") != normalize("status 0x5678")
    assert normalize("<A at 0x1234>") == normalize("<A at 0x5678>")


def test_phase_diagnostic_is_specific_and_bounded():
    r = record()
    r["phases"].insert(1, r["phases"][1])
    with pytest.raises(ValueError, match="PHASE_SEQUENCE.*setup,call,call,teardown"):
        evidence.decode(line(r), "abc", 0)


@pytest.mark.parametrize("child", ["passed", "failed", "skipped"])
def test_subtest_outcomes(child):
    r = record()
    r["phases"].insert(1, ["a", "subtest:" + "a" * 32, child, False, None])
    r["exit"] = int(child == "failed")
    result = evidence.decode(line(r), "abc", r["exit"])
    assert result.executed == int(child != "skipped")
    assert any("subtest" in name and outcome == child for name, outcome in result.tests)
    if child != "passed":
        assert ("a", "passed") not in result.tests


def test_orphan_subtest_rejected():
    r = record()
    r["phases"].append(["a", "subtest:" + "a" * 32, "passed", False, None])
    with pytest.raises(ValueError):
        evidence.decode(line(r), "abc", 0)


def test_repeated_child_context_preserves_xpass():
    r = record()
    child = "subtest:" + "a" * 32
    r["phases"][1:1] = [
        ["a", child, "passed", True, None],
        ["a", child, "skipped", True, None],
    ]
    result = evidence.decode(line(r), "abc", 0)
    assert result.tests[:2] == (
        ("a::" + child + ":1", "xpass"),
        ("a::" + child + ":2", "xfail"),
    )
    assert result.executed == 1


def test_failed_child_keeps_identity_when_parent_also_fails():
    r = record()
    r["exit"] = 1
    r["phases"][1][2] = "failed"
    marker = "subtest:" + "a" * 32
    identity = ["AssertionError", "tests/test_a.py:12", "assert False"]
    r["phases"][1:1] = [
        ["a", marker, "passed", False, None],
        ["a", marker, "skipped", False, None],
        ["a", marker, "failed", False, identity],
    ]
    result = evidence.decode(line(r), "abc", 1)
    assert result.executed == 1
    assert [x[1] for x in result.tests] == ["passed", "skipped", "failed", "failed"]
    assert json.loads(dict(result.failure_ids)["a::" + marker + ":3"]) == [
        "call",
        *identity,
    ]
