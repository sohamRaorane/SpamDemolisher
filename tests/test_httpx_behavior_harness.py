from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HARNESS_PATH = (
    Path(__file__).parents[1] / "artifacts" / "phase-3" / "httpx-behavior-harness.py"
)
spec = importlib.util.spec_from_file_location("httpx_behavior_harness", HARNESS_PATH)
assert spec and spec.loader
harness = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = harness
spec.loader.exec_module(harness)


class FakeRequest:
    def __init__(self, method: str, url: str) -> None:
        self.method = method
        self.url = url


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        *,
        headers: dict[str, str],
        content: bytes,
        request: FakeRequest | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers
        self._content = content
        self.request = request
        self.is_closed = True
        content_type = headers.get("content-type", "")
        charset = next(
            (
                part.split("=", 1)[1].strip().strip('"')
                for part in content_type.split(";")
                if part.strip().lower().startswith("charset=")
            ),
            "utf-8",
        )
        self.encoding = charset

    @property
    def content(self) -> bytes:
        return self._content

    @property
    def text(self) -> str:
        return self._content.decode(self.encoding, errors="replace")

    def read(self) -> bytes:
        return self._content

    def iter_bytes(self, chunk_size: int | None = None):
        size = chunk_size or max(1, len(self._content))
        for index in range(0, len(self._content), size):
            yield self._content[index : index + size]

    def iter_text(self, chunk_size: int | None = None):
        for chunk in self.iter_bytes(chunk_size):
            yield chunk.decode(self.encoding, errors="replace")

    def iter_lines(self):
        yield from self.text.splitlines()

    async def aread(self) -> bytes:
        return self._content

    async def aiter_bytes(self, chunk_size: int | None = None):
        for chunk in self.iter_bytes(chunk_size):
            yield chunk

    async def aiter_text(self, chunk_size: int | None = None):
        for chunk in self.iter_text(chunk_size):
            yield chunk

    async def aiter_lines(self):
        for line in self.iter_lines():
            yield line


fake_httpx = SimpleNamespace(
    __file__=str(HARNESS_PATH.parents[1] / "httpx" / "__init__.py"),
    Request=FakeRequest,
    Response=FakeResponse,
)


def test_seed_is_repeatable_and_case_ids_are_unique() -> None:
    first = harness.build_inputs(77)
    second = harness.build_inputs(77)
    assert first == second
    ids = [item["case_id"] for item in first]
    assert len(ids) == len(set(ids)) <= harness.MAX_CASES


def test_seed_changes_generated_cases_but_not_fixed_cases() -> None:
    first = harness.build_inputs(77)
    second = harness.build_inputs(78)
    assert first[: len(harness.FIXED_CASES)] == second[: len(harness.FIXED_CASES)]
    assert first[len(harness.FIXED_CASES) :] != second[len(harness.FIXED_CASES) :]


def test_case_definitions_and_protocol_shape_are_bounded() -> None:
    result = harness.run(4, httpx_module=fake_httpx)
    assert set(result) == {"schema_version", "cases"}
    assert result["schema_version"] == 1
    assert len(result["cases"]) <= 64
    for case in result["cases"]:
        assert set(case) == {
            "case_id",
            "input",
            "result",
            "exception_type",
            "visible_state",
        }
        assert isinstance(case["case_id"], str)
        assert isinstance(case["input"]["action"], str)
        assert case["exception_type"] is None or isinstance(case["exception_type"], str)
    assert len(json.dumps(result).encode()) <= harness.MAX_OUTPUT_BYTES


def test_harness_contains_fail_closed_import_origin_assertion() -> None:
    source = HARNESS_PATH.read_text(encoding="utf-8-sig")
    assert "wrong httpx import origin" in source


def test_cases_artifact_matches_executable_fixed_corpus_and_limits() -> None:
    artifact = json.loads(
        (HARNESS_PATH.parent / "httpx-harness-cases.json").read_text()
    )
    assert artifact["max_cases"] == harness.MAX_CASES
    assert artifact["max_input_bytes"] == harness.MAX_INPUT_BYTES
    assert artifact["max_output_bytes"] == harness.MAX_OUTPUT_BYTES
    assert artifact["fixed_cases"] == harness.FIXED_CASES
    gzip_case = next(
        case for case in harness.FIXED_CASES if case["case_id"] == "gzip-content"
    )
    assert gzip_case["body_hex"] == (
        "1f8b08000000000002034b494dce4f494d512849ad280100f48d4c0d0c000000"
    )
    assert artifact["seeded_cases"]["count"] == len(harness.build_inputs(4002)) - len(
        harness.FIXED_CASES
    )


def test_planted_charset_defect_changes_observation_without_host_httpx() -> None:
    case = next(
        case for case in harness.FIXED_CASES if case["case_id"] == "latin1-text"
    )
    baseline = harness.observe(case, httpx_module=fake_httpx)

    class DefectiveResponse(FakeResponse):
        @property
        def text(self) -> str:
            return self.content.decode("utf-8", errors="replace")

    defective_httpx = SimpleNamespace(
        __file__=fake_httpx.__file__, Request=FakeRequest, Response=DefectiveResponse
    )
    defective = harness.observe(case, httpx_module=defective_httpx)
    assert baseline["case_id"] == defective["case_id"]
    assert baseline["result"]["value"] != defective["result"]["value"]


def test_constructor_failure_checks_exception_request_and_marks_state_unavailable() -> (
    None
):
    case = {
        "case_id": "ctor-failure-request",
        "action": "content",
        "content_type": "text/plain",
        "body_hex": "626164",
        "attach_request": True,
    }

    class MissingRequestError(RuntimeError):
        pass

    class DetachedRequestError(RuntimeError):
        def __init__(self) -> None:
            super().__init__("detached")
            self.request = None

    class AttachedRequestError(RuntimeError):
        def __init__(self, request: FakeRequest) -> None:
            super().__init__("attached")
            self.request = request

    for exc_factory, expected_attached in (
        (lambda _req: MissingRequestError("missing"), False),
        (lambda _req: DetachedRequestError(), False),
        (lambda req: AttachedRequestError(req), True),
    ):

        class FailingResponse:
            def __init__(
                self,
                _status_code: int,
                *,
                headers: dict[str, str],
                content: bytes,
                request: FakeRequest | None = None,
            ) -> None:
                raise exc_factory(request)

        failing_httpx = SimpleNamespace(
            __file__=fake_httpx.__file__,
            Request=FakeRequest,
            Response=FailingResponse,
        )
        observed = harness.observe(case, httpx_module=failing_httpx)
        assert observed["exception_type"] in {
            "MissingRequestError",
            "DetachedRequestError",
            "AttachedRequestError",
        }
        assert observed["visible_state"] == {
            "status_code": None,
            "is_closed": None,
            "request_attached": expected_attached,
        }
