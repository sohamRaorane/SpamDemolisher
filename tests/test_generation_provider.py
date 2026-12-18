"""Transport boundary tests use only a mocked opener."""

import io
import json
import urllib.error

import pytest

from src.specoracle.generate import provider as provider_module
from src.specoracle.generate.provider import (
    OpenAIProvider,
    ProviderError,
    ProviderResponse,
)


class Response:
    status = 200

    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size=-1):
        return self.body[:size]


def test_sends_only_bounded_inputs_and_fixed_request(monkeypatch):
    seen = {}

    class Opener:
        def open(self, request, timeout):
            seen.update(
                url=request.full_url,
                headers=dict(request.header_items()),
                body=json.loads(request.data),
                timeout=timeout,
            )
            return Response(
                b'{"status":"completed","output":[{"type":"message","status":"completed","content":[{"type":"output_text","text":"{}"}]}]}'
            )

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    provider = OpenAIProvider("secret", "model-x", 2.5)
    assert provider("system", '{"ticket":"ticket only"}') == "{}"
    assert seen["url"] == "https://api.openai.com/v1/responses"
    assert seen["timeout"] == 2.5
    assert seen["body"] == {
        "model": "model-x",
        "instructions": "system",
        "input": '{"ticket":"ticket only"}',
        "store": False,
        "max_output_tokens": 4096,
        "text": {"format": {"type": "json_object"}},
    }
    assert seen["headers"]["Authorization"] == "Bearer secret"


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), True])
def test_timeout_must_be_finite_and_positive(timeout):
    with pytest.raises(ValueError):
        OpenAIProvider("key", "model", timeout)


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        b"{}",
        b'{"status":"failed","output":[]}',
        b'{"status":"completed","output":{}}',
        b'{"status":"completed","output":[{"type":"message","status":"completed","content":{}}]}',
    ],
)
def test_rejects_invalid_response_shapes(monkeypatch, body):
    class Opener:
        def open(self, *args, **kwargs):
            return Response(body)

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    with pytest.raises(ProviderError):
        OpenAIProvider("key", "model")("s", "u")


def test_accepts_completed_message_after_reasoning_output(monkeypatch):
    body = (
        b'{"status":"completed","output":[{"type":"reasoning",'
        b'"status":"completed"},{"type":"message","status":"completed",'
        b'"content":[{"type":"output_text","text":"{}"}]}]}'
    )

    class Opener:
        def open(self, *args, **kwargs):
            return Response(body)

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    assert OpenAIProvider("key", "model")("s", "u") == "{}"


def test_complete_metered_returns_usage_and_metadata(monkeypatch):
    body = b'{"status":"completed","usage":{"input_tokens":12,"output_tokens":3},"output":[{"type":"message","status":"completed","content":[{"type":"output_text","text":"{}"}]}]}'

    class Opener:
        def open(self, *args, **kwargs):
            return Response(body)

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    result = OpenAIProvider("key", "model").complete_metered("s", "u")
    assert isinstance(result, ProviderResponse)
    assert (result.text, result.input_tokens, result.output_tokens, result.model) == (
        "{}",
        12,
        3,
        "model",
    )
    assert result.latency_seconds >= 0


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"input_tokens": True, "output_tokens": -1},
        {"input_tokens": 1.5, "output_tokens": "2"},
    ],
)
def test_invalid_usage_counts_are_none(monkeypatch, usage):
    response = {
        "status": "completed",
        "usage": usage,
        "output": [
            {
                "type": "message",
                "status": "completed",
                "content": [{"type": "output_text", "text": "{}"}],
            }
        ],
    }

    class Opener:
        def open(self, *args, **kwargs):
            return Response(json.dumps(response).encode())

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    result = OpenAIProvider("key", "model").complete_metered("s", "u")
    assert result.input_tokens is None
    assert result.output_tokens is None


def test_rejects_http_error_safely_and_does_not_follow_redirect(monkeypatch):
    captured = {}

    class Opener:
        def open(self, request, timeout):
            captured["handler"] = request
            raise urllib.error.HTTPError(
                request.full_url, 302, "secret details", {}, io.BytesIO()
            )

    monkeypatch.setattr(
        provider_module.urllib.request,
        "build_opener",
        lambda *handlers: (captured.update(handlers=handlers) or Opener()),
    )
    with pytest.raises(ProviderError) as error:
        OpenAIProvider("key", "model")("s", "u")
    assert str(error.value) == "provider request failed"
    (handler,) = captured["handlers"]
    assert (
        handler().redirect_request(None, None, 302, "", {}, "https://example.invalid")
        is None
    )


def test_rejects_oversized_response(monkeypatch):
    class Opener:
        def open(self, *args, **kwargs):
            return Response(b" " * 1_048_577)

    monkeypatch.setattr(
        provider_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    with pytest.raises(ProviderError, match="size limit"):
        OpenAIProvider("key", "model")("s", "u")
