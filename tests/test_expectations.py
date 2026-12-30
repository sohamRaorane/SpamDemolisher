from dataclasses import replace
import json

import pytest

from specoracle.verify.compare import CompareResult, CompareRun
from specoracle.verify.expectations import evaluate, parse_expectations

DIGEST = "sha256:" + "a" * 64
RULE = {"case_id": "inverse", "input": ["html", "selector"], "result": ["a"]}


def manifest(*cases):
    return json.dumps(
        dict(schema_version=1, harness_digest=DIGEST, cases=cases)
    ).encode()


def observed(value, error=None):
    return {**RULE, "result": value, "exception_type": error, "visible_state": {}}


def comparison(base, head):
    run = CompareRun("PASS", 1, DIGEST, (), (("pkg", "pkg.py"),))
    return CompareResult(
        "DIFFERENT",
        "base",
        "head",
        "image",
        DIGEST,
        0,
        (run, run),
        (run, run),
        (),
        (),
        case_observations=(("inverse", base, head),),
    )


@pytest.mark.parametrize(
    "base,head,expected,status",
    [
        (["a"], [], ["a"], "FAIL"),
        ([], ["a"], ["a"], "PASS"),
        ([], [], ["a"], "WARN"),
        (["a"], ["a"], ["a"], "PASS"),
        (["str", ["b", "c"]], ["str", ["<iterator>"]], ["str", ["b", "c"]], "FAIL"),
        (["range", [1, 2]], ["range", [1, True]], ["range", [1, 2]], "FAIL"),
        (1, 1.0, 1, "FAIL"),
        (None, False, None, "FAIL"),
    ],
)
def test_typed_expectations(base, head, expected, status):
    rules = parse_expectations(manifest({**RULE, "result": expected}), DIGEST)
    actual, messages = evaluate(rules, comparison(observed(base), observed(head)))
    assert actual == status
    if base != head or status != "PASS":
        assert "inverse" in messages[0]
    if status == "FAIL":
        assert all(word in messages[0] for word in ("expected", "base", "head"))


def test_exception_or_value():
    case = dict(case_id="inverse", input=RULE["input"], exception_type="ValueError")
    rules = parse_expectations(manifest(case), DIGEST)
    assert (
        evaluate(rules, comparison(observed(None, "ValueError"), observed(None)))[0]
        == "FAIL"
    )
    assert (
        evaluate(rules, comparison(observed(None), observed(None, "ValueError")))[0]
        == "PASS"
    )


@pytest.mark.parametrize(
    "raw",
    [
        manifest(),
        manifest(RULE, RULE),
        manifest({**RULE, "extra": 1}),
        manifest({**RULE, "exception_type": "TypeError"}),
        manifest({**RULE, "result": float("inf")}),
        manifest({**RULE, "input": "x" * 8192}),
        manifest({**RULE, "result": "\ud800"}),
        manifest(RULE).replace(b'"schema_version": 1', b'"schema_version": true'),
        manifest(RULE).replace(b'"input":', b'"input":null,"input":'),
        manifest(RULE).replace(b"a" * 64, b"b" * 64),
        b" " * 65537,
        b"\xff",
        b"[]",
    ],
    ids=lambda raw: f"size-{len(raw)}",
)
def test_invalid_expectations(raw):
    with pytest.raises(ValueError):
        parse_expectations(raw, DIGEST)


def test_inconsistent_evidence_never_confirms_failure():
    rules = parse_expectations(manifest(RULE), DIGEST)
    c = comparison(observed(["a"]), observed([]))
    other = replace(c.head_runs[1], import_origins=(("pkg", "installed/pkg.py"),))
    for invalid in (
        replace(c, status="INCOMPLETE"),
        replace(c, harness_digest="wrong"),
        replace(c, base_runs=c.base_runs[:1]),
        replace(c, head_runs=(c.head_runs[0], other)),
        replace(c, case_observations=()),
        replace(c, case_observations=c.case_observations * 2),
        comparison(observed(["a"]), {**observed([]), "input": False}),
        comparison(observed(["a"]), None),
        comparison(observed(["a"]), {**observed([]), "case_id": "extra"}),
        comparison(observed(["a"]), {}),
    ):
        assert evaluate(rules, invalid)[0] == "INCOMPLETE"


def test_independent_confirmed_failure_survives_another_wrong_input():
    spec = parse_expectations(manifest(RULE, dict(RULE, case_id="second")), DIGEST)
    c = comparison(observed(["a"]), observed([]))
    runs = tuple(replace(r, case_count=2) for r in c.base_runs)
    other = dict(observed(["a"]), case_id="second", input=[])
    c = replace(
        c,
        base_runs=runs,
        head_runs=runs,
        case_observations=(("second", other, other), *c.case_observations),
    )
    status, messages = evaluate(spec, c)
    assert status == "FAIL"
    assert "inverse (regression)" in messages[0] and "inconsistent" in messages[1]
