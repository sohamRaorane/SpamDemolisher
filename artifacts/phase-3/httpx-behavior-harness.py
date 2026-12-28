"""Deterministic, bounded public HTTPX observations for SpecOracle compare."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
from pathlib import Path
from typing import Any

MAX_CASES = 64
MAX_INPUT_BYTES = 8192
MAX_OUTPUT_BYTES = 65536
FIXED_CASES = [
    {
        "case_id": "utf8-json-no-charset",
        "action": "text",
        "content_type": "application/json",
        "body_hex": "7b226f6b223a747275657d",
    },
    {
        "case_id": "utf8-json-explicit",
        "action": "text",
        "content_type": "application/json; charset=utf-8",
        "body_hex": "7b226f6b223a747275657d",
    },
    {
        "case_id": "latin1-text",
        "action": "text",
        "content_type": "text/plain; charset=iso-8859-1",
        "body_hex": "636166e9",
    },
    {
        "case_id": "unknown-charset-fallback",
        "action": "text",
        "content_type": "text/plain; charset=x-unknown",
        "body_hex": "68656c6c6f",
    },
    {
        "case_id": "mixed-case-content-type",
        "action": "text",
        "content_type": "Text/Plain; Charset=UTF-8",
        "body_hex": "6869",
    },
    {
        "case_id": "header-parameters",
        "action": "text",
        "content_type": "text/html; boundary=abc; charset=utf-8",
        "body_hex": "3c703e68693c2f703e",
    },
    {
        "case_id": "empty-body",
        "action": "text",
        "content_type": "text/plain; charset=utf-8",
        "body_hex": "",
    },
    {
        "case_id": "replacement-decode",
        "action": "text",
        "content_type": "text/plain; charset=utf-8",
        "body_hex": "ff",
    },
    {
        "case_id": "explicit-encoding-override",
        "action": "text-override",
        "content_type": "text/plain; charset=iso-8859-1",
        "body_hex": "636166e9",
        "encoding": "utf-8",
    },
    {
        "case_id": "read-identity",
        "action": "read",
        "content_type": "text/plain",
        "body_hex": "616263",
    },
    {
        "case_id": "iter-bytes-chunk-size",
        "action": "iter-bytes",
        "content_type": "text/plain",
        "body_hex": "616263646566",
        "chunk_size": 3,
    },
    {
        "case_id": "iter-text-chunk-size",
        "action": "iter-text",
        "content_type": "text/plain; charset=utf-8",
        "body_hex": "61e38388e38386",
        "chunk_size": 2,
    },
    {
        "case_id": "iter-lines-newlines",
        "action": "iter-lines",
        "content_type": "text/plain",
        "body_hex": "6f6e650d0a74776f0b7468726565e280a8",
    },
    {
        "case_id": "aread-identity",
        "action": "aread",
        "content_type": "text/plain",
        "body_hex": "616263",
    },
    {
        "case_id": "aiter-bytes-chunk-size",
        "action": "aiter-bytes",
        "content_type": "text/plain",
        "body_hex": "616263646566",
        "chunk_size": 3,
    },
    {
        "case_id": "aiter-text-chunk-size",
        "action": "aiter-text",
        "content_type": "text/plain; charset=utf-8",
        "body_hex": "61e38388e38386",
        "chunk_size": 2,
    },
    {
        "case_id": "aiter-lines-newlines",
        "action": "aiter-lines",
        "content_type": "text/plain",
        "body_hex": "6f6e650d0a74776f0b7468726565e280a8",
    },
    {
        "case_id": "gzip-content",
        "action": "text",
        "content_type": "text/plain; charset=utf-8",
        "content_encoding": "gzip",
        "body_hex": "1f8b08000000000002034b494dce4f494d512849ad280100f48d4c0d0c000000",
    },
    {
        "case_id": "invalid-gzip-request-context",
        "action": "content",
        "content_type": "text/plain",
        "content_encoding": "gzip",
        "body_hex": "626164",
        "attach_request": True,
    },
]


def build_inputs(seed: int) -> list[dict[str, Any]]:
    """Return fixed public cases plus seeded bounded chunk/charset probes."""
    cases = [dict(case) for case in FIXED_CASES]
    rng = random.Random(seed)
    charsets = ["utf-8", "iso-8859-1", "ascii", "x-unknown"]
    for index in range(12):
        payload = bytes(rng.randrange(32, 127) for _ in range(rng.randrange(0, 33)))
        charset = charsets[rng.randrange(len(charsets))]
        cases.append(
            {
                "case_id": f"seeded-{index:02d}-{hashlib.sha256(payload).hexdigest()[:8]}",
                "action": "text",
                "content_type": f"text/plain; charset={charset}",
                "body_hex": payload.hex(),
            }
        )
    if len(cases) > MAX_CASES:
        raise ValueError("case limit exceeded")
    if len(json.dumps(cases, separators=(",", ":")).encode()) > MAX_INPUT_BYTES:
        raise ValueError("input limit exceeded")
    return cases


def observe(case: dict[str, Any], *, httpx_module: Any | None = None) -> dict[str, Any]:
    """Observe a response using only local public Response APIs."""
    if httpx_module is None:
        import httpx as httpx_module

    httpx = httpx_module

    body = bytes.fromhex(case["body_hex"])
    headers = {"content-type": case["content_type"]}
    if case.get("content_encoding"):
        headers["content-encoding"] = case["content_encoding"]
    request = (
        httpx.Request("GET", "https://example.invalid/")
        if case.get("attach_request")
        else None
    )
    try:
        response = httpx.Response(200, headers=headers, content=body, request=request)
    except Exception as exc:
        request_attached: bool | None = None
        if request is not None:
            try:
                request_attached = exc.request is request
            except Exception:
                request_attached = False
        return {
            "case_id": case["case_id"],
            "input": {key: case[key] for key in case if key not in {"case_id", "action"}},
            "result": {"value": None, "encoding": None, "content_type": headers.get("content-type")},
            "exception_type": type(exc).__name__,
            "visible_state": {
                "status_code": None,
                "is_closed": None,
                "request_attached": request_attached,
            },
        }
    expected = Path(__file__).resolve().parents[1] / "httpx"
    if Path(httpx.__file__).resolve().parent != expected:
        raise RuntimeError("wrong httpx import origin")
    if case.get("action") == "text-override":
        response.encoding = case["encoding"]
    try:
        action = case.get("action", "text")
        if action == "text" or action == "text-override":
            value = response.text
        elif action == "content":
            value = response.content.hex()
        elif action == "read":
            value = response.read().hex()
        elif action == "iter-bytes":
            value = [chunk.hex() for chunk in response.iter_bytes(case["chunk_size"])]
        elif action == "iter-text":
            value = list(response.iter_text(case["chunk_size"]))
        elif action == "iter-lines":
            value = list(response.iter_lines())
        elif action == "aread":
            value = asyncio.run(response.aread()).hex()
        elif action == "aiter-bytes":

            async def collect_bytes() -> list[str]:
                return [
                    chunk.hex()
                    async for chunk in response.aiter_bytes(case["chunk_size"])
                ]

            value = asyncio.run(collect_bytes())
        elif action == "aiter-text":

            async def collect_text() -> list[str]:
                return [
                    chunk async for chunk in response.aiter_text(case["chunk_size"])
                ]

            value = asyncio.run(collect_text())
        elif action == "aiter-lines":

            async def collect_lines() -> list[str]:
                return [line async for line in response.aiter_lines()]

            value = asyncio.run(collect_lines())
        else:
            raise ValueError("unsupported action")
        error = None
        request_attached = None
    except Exception as exc:  # output only public exception type, never traceback
        value = None
        error = type(exc).__name__
        request_attached = None
        if case.get("attach_request"):
            try:
                request_attached = exc.request is response.request
            except Exception:
                request_attached = False
    return {
        "case_id": case["case_id"],
        "input": {key: case[key] for key in case if key not in {"case_id", "action"}},
        "result": {
            "value": value,
            "encoding": response.encoding,
            "content_type": response.headers.get("content-type"),
        },
        "exception_type": error,
        "visible_state": {
            "status_code": response.status_code,
            "is_closed": response.is_closed,
            "request_attached": request_attached,
        },
    }


def run(seed: int, *, httpx_module: Any | None = None) -> dict[str, Any]:
    records = [observe(case, httpx_module=httpx_module) for case in build_inputs(seed)]
    payload = {"schema_version": 1, "cases": records}
    encoded = json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode()
    if len(encoded) > MAX_OUTPUT_BYTES:
        raise ValueError("output limit exceeded")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    output = json.dumps(
        run(args.seed), ensure_ascii=True, sort_keys=True, separators=(",", ":")
    )
    if len(output.encode()) > MAX_OUTPUT_BYTES:
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
