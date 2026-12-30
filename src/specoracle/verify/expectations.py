"""Evaluate explicit reviewer rules only against repeatable comparison evidence."""

from dataclasses import dataclass
from decimal import Decimal
import json
import re
from typing import Any
from .compare import CompareResult, _dumps_json, _json_value

MAX_EXPECTATIONS_BYTES = 65536


@dataclass(frozen=True)
class Expectations:
    digest: str
    rules: dict[str, tuple[str, str]]


def _object(items: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate expectation field")
    return obj


def parse_expectations(data: bytes, harness_digest: str) -> Expectations:
    if len(data) > MAX_EXPECTATIONS_BYTES:
        raise ValueError("Expectations exceed 64 KiB")
    try:
        doc = json.loads(
            data.decode("utf8"), object_pairs_hook=_object, parse_float=Decimal
        )
    except RecursionError as exc:
        raise ValueError("Expectations nested too deeply") from exc
    if (
        not isinstance(doc, dict)
        or set(doc) != {"schema_version", "harness_digest", "cases"}
        or type(doc["schema_version"]) is not int
        or doc["schema_version"] != 1
        or doc["harness_digest"] != harness_digest
        or not re.fullmatch("sha256:[0-9a-f]{64}", harness_digest)
        or not isinstance(doc["cases"], list)
        or not doc["cases"]
    ):
        raise ValueError("Invalid expectation schema or harness digest")
    rules = {}
    for rule in doc["cases"]:
        if (
            not isinstance(rule, dict)
            or set(rule)
            not in (
                {"case_id", "input", "result"},
                {"case_id", "input", "exception_type"},
            )
            or not _json_value(rule)
            or len(_dumps_json(rule).encode()) > 8192
        ):
            raise ValueError("Invalid or oversized expectation")
        key = rule["case_id"]
        if (
            not isinstance(key, str)
            or not key.strip()
            or len(key.encode()) > 128
            or key in rules
        ):
            raise ValueError("Invalid or duplicate expectation ID")
        if "exception_type" in rule and (
            not isinstance(rule["exception_type"], str)
            or not rule["exception_type"].strip()
        ):
            raise ValueError("Invalid expected exception")
        rules[key] = (
            _dumps_json(rule["input"]),
            _dumps_json(
                {k: v for k, v in rule.items() if k in ("result", "exception_type")}
            ),
        )
    return Expectations(harness_digest, rules)


def evaluate(spec: Expectations, c: CompareResult) -> tuple[str, tuple[str, ...]]:
    invalid = (
        "INCOMPLETE",
        ("Expectation evidence missing, inconsistent or for another input.",),
    )
    if (
        c.status not in ("DIFFERENT", "NO DIFFERENCE OBSERVED")
        or c.harness_digest != spec.digest
        or c.incomplete_reason
    ):
        return invalid
    for runs in (c.base_runs, c.head_runs):
        if (
            len(runs) != 2
            or runs[0].import_origins != runs[1].import_origins
            or not runs[0].import_origins
            or any(r.status != "PASS" or r.case_count != len(spec.rules) for r in runs)
        ):
            return invalid
    if len(c.case_observations) != len(spec.rules) or {
        k for k, _, _ in c.case_observations
    } != set(spec.rules):
        return invalid
    messages = []
    status = "PASS"
    invalid_case = False
    for key, b, h in c.case_observations:
        inputs, expected = spec.rules[key]
        values = []
        for obs in (b, h):
            if (
                not obs
                or set(obs)
                != {"case_id", "input", "result", "exception_type", "visible_state"}
                or obs["case_id"] != key
                or _dumps_json(obs["input"]) != inputs
            ):
                invalid_case = True
                break
            field = "result" if obs["exception_type"] is None else "exception_type"
            values.append(_dumps_json({field: obs[field]}))
        if len(values) != 2:
            continue
        before, after = values
        if after == expected:
            label = "met" if before == expected else "fixed"
        elif before == expected:
            status = "FAIL"
            label = "regression"
        else:
            if status != "FAIL":
                status = "WARN"
            label = "already violated"
        messages.append(
            f"{key} ({label}): expected {expected}, base {before}, head {after}"
        )
    if invalid_case:
        if status != "FAIL":
            return invalid
        messages.extend(invalid[1])
    return status, tuple(messages)
