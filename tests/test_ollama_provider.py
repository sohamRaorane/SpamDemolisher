"""Transport boundary tests for the local Ollama provider using mocked openers."""

import io
import json
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from src.specoracle.extract import parse_public_functions
from src.specoracle.generate import ollama as ollama_module
from src.specoracle.generate.generator import generate_plan
from src.specoracle.generate.ollama import OllamaProvider
from src.specoracle.generate.provider import ProviderError, ProviderResponse

_SAMPLE_DIGEST = "a" * 64
_TAGS_BODY = json.dumps(
    {
        "models": [
            {
                "name": "qwen3:4b",
                "model": "qwen3:4b",
                "digest": _SAMPLE_DIGEST,
            }
        ]
    }
).encode("utf-8")


class _Response:
    def __init__(self, body: bytes, status: int = 200):
        self.body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body[:size]


def _make_opener(
    monkeypatch,
    chat_body: bytes,
    *,
    tags_body: bytes = _TAGS_BODY,
    chat_status: int = 200,
    tags_status: int = 200,
    seen: list[dict[str, object]] | None = None,
    handlers_seen: list[tuple[object, ...]] | None = None,
):
    class Opener:
        def open(self, request, timeout):
            if seen is not None:
                seen.append(
                    {
                        "url": request.full_url,
                        "method": request.get_method(),
                        "headers": dict(request.header_items()),
                        "body": json.loads(request.data) if request.data else None,
                        "timeout": timeout,
                    }
                )
            if request.full_url.endswith("/api/tags"):
                return _Response(tags_body, status=tags_status)
            return _Response(chat_body, status=chat_status)

    def build_opener(*handlers):
        if handlers_seen is not None:
            handlers_seen.append(handlers)
        return Opener()

    monkeypatch.setattr(ollama_module.urllib.request, "build_opener", build_opener)


def _valid_chat_body(
    content: str = "{}",
    *,
    prompt_eval_count: object = 18,
    eval_count: object = 7,
    done_reason: object = "stop",
) -> bytes:
    payload: dict[str, object] = {
        "model": "qwen3:4b",
        "done": True,
        "message": {"role": "assistant", "content": content},
        "prompt_eval_count": prompt_eval_count,
        "eval_count": eval_count,
    }
    if done_reason is not None:
        payload["done_reason"] = done_reason
    return json.dumps(payload).encode("utf-8")


def test_default_model_and_generation_settings():
    provider = OllamaProvider()
    assert provider.model == "qwen3:4b"
    settings = provider.generation_settings
    assert settings["stream"] is False
    assert settings["think"] is False
    assert settings["options"] == {
        "temperature": 0,
        "num_predict": 1024,
        "num_ctx": 8192,
    }
    assert settings["format"] == ollama_module._RESPONSE_SCHEMA

    schema = settings["format"]
    assert isinstance(schema, dict)
    assert set(schema.keys()) == {"oneOf"}
    branches = schema["oneOf"]
    assert isinstance(branches, list)
    assert len(branches) == 2

    plan_schema, unsupported_schema = branches
    assert plan_schema["type"] == "object"
    assert plan_schema["additionalProperties"] is False
    assert plan_schema["required"] == [
        "version",
        "target",
        "criterion",
        "input",
        "assertion",
    ]
    plan_props = plan_schema["properties"]
    assert plan_props["version"] == {"type": "integer", "enum": [1]}
    assert plan_props["input"]["additionalProperties"] is False
    assert plan_props["input"]["properties"]["kind"] == {
        "type": "string",
        "enum": ["integer_range"],
    }
    assert plan_props["input"]["properties"]["minimum"] == {
        "type": "integer",
        "minimum": -1_000_000,
        "maximum": 1_000_000,
    }
    assert plan_props["input"]["properties"]["maximum"] == {
        "type": "integer",
        "minimum": -1_000_000,
        "maximum": 1_000_000,
    }
    assert plan_props["assertion"]["additionalProperties"] is False
    assert plan_props["assertion"]["properties"]["kind"] == {
        "type": "string",
        "enum": ["true_at_or_above"],
    }
    assert plan_props["assertion"]["properties"]["threshold"] == {
        "type": "integer",
        "minimum": -1_000_000,
        "maximum": 1_000_000,
    }

    assert unsupported_schema == {
        "type": "object",
        "properties": {"unsupported": {"type": "boolean", "enum": [True]}},
        "required": ["unsupported"],
        "additionalProperties": False,
    }

    # Mutating the returned dict must not affect the module schema.
    plan_props["target"]["minLength"] = 999
    assert (
        ollama_module._RESPONSE_SCHEMA["oneOf"][0]["properties"]["target"]["minLength"]
        == 1
    )


def test_sends_only_loopback_requests_without_proxies_or_redirects(monkeypatch):
    seen: list[dict[str, object]] = []
    handlers_seen: list[tuple[object, ...]] = []
    _make_opener(
        monkeypatch,
        _valid_chat_body('{"ok":true}'),
        seen=seen,
        handlers_seen=handlers_seen,
    )

    provider = OllamaProvider(timeout_seconds=15.0)
    times = iter((100.0, 100.25, 100.5, 100.75))
    monkeypatch.setattr(
        ollama_module, "time", SimpleNamespace(monotonic=lambda: next(times))
    )
    response = provider.complete_metered("system prompt", '{"ticket":"sample"}')

    assert isinstance(response, ProviderResponse)
    assert response.text == '{"ok":true}'
    assert response.input_tokens == 18
    assert response.output_tokens == 7
    assert response.model == f"qwen3:4b@sha256:{_SAMPLE_DIGEST}"
    assert response.latency_seconds >= 0

    assert len(seen) == 3
    tags_req, chat_req, confirmation_req = seen
    assert tags_req["url"] == "http://127.0.0.1:11434/api/tags"
    assert tags_req["method"] == "GET"
    assert tags_req["timeout"] == 15.0
    assert tags_req["headers"] == {}

    assert chat_req["url"] == "http://127.0.0.1:11434/api/chat"
    assert chat_req["method"] == "POST"
    assert 14 < chat_req["timeout"] <= 15.0
    assert chat_req["headers"] == {"Content-type": "application/json"}
    assert chat_req["body"] == {
        "model": "qwen3:4b",
        "messages": [
            {
                "role": "system",
                "content": f"system prompt\n\n{ollama_module._SCHEMA_GUIDANCE}",
            },
            {"role": "user", "content": '{"ticket":"sample"}'},
        ],
        "stream": False,
        "format": ollama_module._RESPONSE_SCHEMA,
        "think": False,
        "options": {"temperature": 0, "num_predict": 1024, "num_ctx": 8192},
    }
    assert confirmation_req["url"] == "http://127.0.0.1:11434/api/tags"
    assert confirmation_req["method"] == "GET"
    assert "tools" not in chat_req["body"]

    (handlers,) = handlers_seen
    assert len(handlers) == 2
    proxy_handler, redirect_handler = handlers
    assert isinstance(proxy_handler, urllib.request.ProxyHandler)
    assert proxy_handler.proxies == {}
    assert (
        redirect_handler.redirect_request(
            None, None, 302, "", {}, "https://example.invalid"
        )
        is None
    )


def test_callable_interface_returns_text(monkeypatch):
    _make_opener(monkeypatch, _valid_chat_body('{"unsupported":true}'))
    assert OllamaProvider()("s", "u") == '{"unsupported":true}'


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), True])
def test_timeout_must_be_finite_and_positive(timeout):
    with pytest.raises(ValueError):
        OllamaProvider(timeout_seconds=timeout)


@pytest.mark.parametrize(
    "model",
    [
        "",
        "   ",
        " qwen3:4b",
        "qwen3:4b\n",
        "http://127.0.0.1:11434/qwen3:4b",
        "qwen3:cloud",
        "qwen3-coder:480b-cloud",
        "deepseek-v3.1-cloud",
        "model:custom_cloud",
        "model?foo=bar",
    ],
)
def test_rejects_invalid_or_cloud_model_names(model):
    with pytest.raises(ValueError):
        OllamaProvider(model=model)


def test_rejects_missing_installed_model(monkeypatch):
    tags = json.dumps(
        {"models": [{"name": "other:7b", "digest": _SAMPLE_DIGEST}]}
    ).encode()
    _make_opener(monkeypatch, _valid_chat_body(), tags_body=tags)
    with pytest.raises(ProviderError, match="not installed"):
        OllamaProvider(model="qwen3:4b")("s", "u")


def test_matches_implicit_latest_tag(monkeypatch):
    tags = json.dumps(
        {"models": [{"name": "qwen3:latest", "digest": f"sha256:{_SAMPLE_DIGEST}"}]}
    ).encode()
    _make_opener(monkeypatch, _valid_chat_body(), tags_body=tags)
    response = OllamaProvider(model="qwen3").complete_metered("s", "u")
    assert response.model == f"qwen3:latest@sha256:{_SAMPLE_DIGEST}"


@pytest.mark.parametrize(
    "entry",
    [
        {
            "name": "qwen3:4b",
            "digest": _SAMPLE_DIGEST,
            "remote_host": "https://ollama.com",
        },
        {"name": "qwen3:4b", "digest": _SAMPLE_DIGEST, "remote_model": "qwen3:4b"},
    ],
)
def test_rejects_remote_model_entry_from_tags(monkeypatch, entry):
    tags = json.dumps({"models": [entry]}).encode()
    _make_opener(monkeypatch, _valid_chat_body(), tags_body=tags)
    with pytest.raises(ProviderError, match="remote or cloud"):
        OllamaProvider()("s", "u")


@pytest.mark.parametrize(
    "tags_body",
    [
        b"[]",
        b"{}",
        b'{"models":{}}',
        b'{"models":[{"name":"qwen3:4b","digest":123}]}',
        b"not-json",
    ],
)
def test_rejects_malformed_tags_response(monkeypatch, tags_body):
    _make_opener(monkeypatch, _valid_chat_body(), tags_body=tags_body)
    with pytest.raises(ProviderError):
        OllamaProvider()("s", "u")


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        b"{}",
        b'{"done":false,"message":{"role":"assistant","content":"{}"}}',
        b'{"done":true,"done_reason":"length","message":{"role":"assistant","content":"{}"}}',
        b'{"done":true,"done_reason":"unload","message":{"role":"assistant","content":"{}"}}',
        b'{"done":true,"done_reason":"stop","message":{"role":"user","content":"{}"}}',
        b'{"done":true,"done_reason":"stop","message":{"role":"assistant","content":""}}',
        b'{"done":true,"done_reason":"stop","message":{"role":"assistant","content":123}}',
        b'{"done":true,"done_reason":"stop","message":{"role":"assistant","content":"{}","tool_calls":[{}]}}',
        b'{"error":"sensitive internal detail","done":true,"message":{"role":"assistant","content":"{}"}}',
        b"not-json",
    ],
)
def test_rejects_invalid_or_incomplete_chat_responses(monkeypatch, body):
    _make_opener(monkeypatch, body)
    with pytest.raises(ProviderError) as exc_info:
        OllamaProvider()("s", "u")
    assert "sensitive internal detail" not in str(exc_info.value)


@pytest.mark.parametrize(
    "prompt_eval_count,eval_count",
    [
        (None, None),
        (True, False),
        (-1, -5),
        (1.5, "2"),
    ],
)
def test_invalid_usage_counts_become_none(monkeypatch, prompt_eval_count, eval_count):
    _make_opener(
        monkeypatch,
        _valid_chat_body(prompt_eval_count=prompt_eval_count, eval_count=eval_count),
    )
    response = OllamaProvider().complete_metered("s", "u")
    assert response.input_tokens is None
    assert response.output_tokens is None


def test_model_identity_change_during_inference_is_rejected(monkeypatch):
    changed_tags = json.dumps(
        {
            "models": [
                {
                    "name": "qwen3:4b",
                    "model": "qwen3:4b",
                    "digest": "b" * 64,
                }
            ]
        }
    ).encode("utf-8")

    class Opener:
        def __init__(self):
            self.tag_reads = 0

        def open(self, request, timeout):
            if request.full_url.endswith("/api/tags"):
                self.tag_reads += 1
                body = _TAGS_BODY if self.tag_reads == 1 else changed_tags
            else:
                body = _valid_chat_body()
            return _Response(body)

    opener = Opener()
    monkeypatch.setattr(ollama_module.urllib.request, "build_opener", lambda *_: opener)

    with pytest.raises(ProviderError, match="identity changed"):
        OllamaProvider().complete_metered("s", "u")


def test_unavailable_service_fails_safely(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise urllib.error.URLError("connection refused 127.0.0.1:11434 secret")

    monkeypatch.setattr(
        ollama_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    with pytest.raises(ProviderError) as exc_info:
        OllamaProvider()("s", "u")
    assert str(exc_info.value) == "provider request failed"


def test_http_error_is_sanitized(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise urllib.error.HTTPError(
                request.full_url, 500, "internal stack trace", {}, io.BytesIO()
            )

    monkeypatch.setattr(
        ollama_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    with pytest.raises(ProviderError) as exc_info:
        OllamaProvider()("s", "u")
    assert str(exc_info.value) == "provider request failed"


def test_rejects_oversized_response(monkeypatch):
    _make_opener(monkeypatch, b" " * 1_048_577)
    with pytest.raises(ProviderError, match="size limit"):
        OllamaProvider()("s", "u")


def test_rejects_oversized_request(monkeypatch):
    def unopened():
        pytest.fail("context overflow must stop before opening a transport")

    monkeypatch.setattr(ollama_module, "_build_local_opener", unopened)
    with pytest.raises(ProviderError, match="size limit"):
        OllamaProvider()("s", "x" * 132_000)


def test_generation_rejects_full_multibyte_ticket_without_inference(monkeypatch):
    def unopened():
        pytest.fail("context overflow must stop before opening a transport")

    monkeypatch.setattr(ollama_module, "_build_local_opener", unopened)
    interface = parse_public_functions(
        "def qualifies(total: int) -> bool:\n    return total >= 50\n",
        "shipping.py",
    )[0]
    ticket = "é" * 2000 + " Except for exempt orders."
    outcome = generate_plan(ticket, interface, OllamaProvider(), max_attempts=1)
    assert outcome.disposition == "context_overflow"
    assert outcome.plan is None and outcome.attempt_count == 0
    assert outcome.diagnostic is not None and "estimated units" in outcome.diagnostic


def test_rejects_non_loopback_url_check():
    with pytest.raises(ProviderError, match="loopback"):
        ollama_module._assert_loopback_url("http://example.invalid:11434/api/chat")


def test_generator_integration_with_metered_response(monkeypatch):
    plan_json = json.dumps(
        {
            "version": 1,
            "target": "qualifies",
            "criterion": "returns true at 50 or more and false below 50",
            "input": {
                "kind": "integer_range",
                "argument": "total",
                "minimum": 0,
                "maximum": 100,
            },
            "assertion": {
                "kind": "true_at_or_above",
                "argument": "total",
                "threshold": 50,
            },
        }
    )
    _make_opener(monkeypatch, _valid_chat_body(plan_json))
    interface = parse_public_functions(
        'def qualifies(total: int) -> bool:\n    """Check threshold."""\n    return total >= 50\n',
        "shipping.py",
    )[0]
    outcome = generate_plan(
        "The rule returns true at 50 or more and false below 50.",
        interface,
        OllamaProvider(),
        max_attempts=1,
    )
    assert outcome.disposition == "success"
    assert outcome.plan is not None
    assert outcome.plan.target == "qualifies"
    assert outcome.attempt_count == 1
    assert outcome.usage.input_tokens == 18
    assert outcome.usage.output_tokens == 7
    assert outcome.usage.cache_hit is False


def test_generator_preserves_request_messages_and_handles_unsupported(monkeypatch):
    from src.specoracle.generate.request import build_request

    seen: list[dict[str, object]] = []
    _make_opener(monkeypatch, _valid_chat_body('{"unsupported":true}'), seen=seen)
    ticket = "The rule returns true at 50 or more and false below 50."
    interface = parse_public_functions(
        'def qualifies(total: int) -> bool:\n    """Check threshold."""\n    return total >= 50\n',
        "shipping.py",
    )[0]
    expected_system, expected_user = build_request(ticket, interface)
    outcome = generate_plan(ticket, interface, OllamaProvider(), max_attempts=1)

    assert outcome.disposition == "unsupported"
    assert outcome.plan is None
    assert outcome.attempt_count == 1
    assert len(seen) == 3
    chat_body = seen[1]["body"]
    assert isinstance(chat_body, dict)
    assert chat_body["messages"] == [
        {
            "role": "system",
            "content": f"{expected_system}\n\n{ollama_module._SCHEMA_GUIDANCE}",
        },
        {"role": "user", "content": expected_user},
    ]
    assert chat_body["format"] == ollama_module._RESPONSE_SCHEMA
    assert "return total >= 50" not in expected_user


def test_schema_guidance_is_general_and_system_only(monkeypatch):
    from src.specoracle.generate.request import build_request

    seen: list[dict[str, object]] = []
    _make_opener(monkeypatch, _valid_chat_body('{"unsupported":true}'), seen=seen)
    ticket = "Orders qualify when amount is at least 25."
    interface = parse_public_functions(
        "def is_eligible(amount: int) -> bool:\n"
        '    """Check eligibility."""\n'
        "    return amount > 25\n",
        "orders.py",
    )[0]
    expected_system, expected_user = build_request(ticket, interface)
    OllamaProvider().complete_metered(expected_system, expected_user)

    assert len(seen) == 3
    chat_body = seen[1]["body"]
    assert isinstance(chat_body, dict)
    messages = chat_body["messages"]
    assert isinstance(messages, list)
    assert len(messages) == 2
    system_msg, user_msg = messages
    assert system_msg["role"] == "system"
    assert system_msg["content"].startswith(expected_system + "\n\n")
    guidance = system_msg["content"][len(expected_system) + 2 :]
    assert guidance == ollama_module._SCHEMA_GUIDANCE
    assert "verbatim" in guidance
    assert "heading" in guidance
    assert "threshold - 1" in guidance
    assert "threshold + 1" in guidance
    assert "full schema integer range" in guidance
    assert "domain" in guidance
    for forbidden in ("50", "49", "51", "1000", "qualifies", "shipping"):
        assert forbidden not in guidance
    assert user_msg == {"role": "user", "content": expected_user}
    assert "return amount > 25" not in user_msg["content"]


def test_generator_reports_provider_error_when_unavailable(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(
        ollama_module.urllib.request, "build_opener", lambda *_: Opener()
    )
    interface = parse_public_functions(
        "def qualifies(total: int) -> bool:\n    return total >= 50\n",
        "shipping.py",
    )[0]
    outcome = generate_plan(
        "The rule returns true at 50 or more and false below 50.",
        interface,
        OllamaProvider(),
        max_attempts=1,
    )
    assert outcome.disposition == "provider_error"
    assert outcome.plan is None
    assert outcome.diagnostic == "provider call failed"
    assert outcome.usage.input_tokens is None
    assert outcome.usage.output_tokens is None
