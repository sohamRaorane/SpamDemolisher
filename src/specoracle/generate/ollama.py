"""Small, bounded local Ollama chat API transport."""

from __future__ import annotations

import copy
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from ..harness.limits import ReviewBudget, estimated_context_units
from .provider import ContextBudgetExceeded, ProviderError, ProviderResponse

_LOOPBACK_HOST = "127.0.0.1"
_LOOPBACK_PORT = 11434
_BASE_URL = f"http://{_LOOPBACK_HOST}:{_LOOPBACK_PORT}"
_TAGS_ENDPOINT = f"{_BASE_URL}/api/tags"
_CHAT_ENDPOINT = f"{_BASE_URL}/api/chat"
_DEFAULT_MODEL = "qwen3:4b"
_MAX_REQUEST_BYTES = 131_072
_MAX_RESPONSE_BYTES = 1_048_576
_TEMPERATURE = 0
_CONTEXT_WINDOW = 8192
_NUM_PREDICT = 1024
_FRAMING_RESERVE = 256

_RESPONSE_SCHEMA: dict[str, object] = {
    "oneOf": [
        {
            "type": "object",
            "properties": {
                "version": {"type": "integer", "enum": [1]},
                "target": {"type": "string", "minLength": 1},
                "criterion": {"type": "string", "minLength": 1, "maxLength": 1000},
                "input": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["integer_range"]},
                        "argument": {"type": "string", "minLength": 1},
                        "minimum": {
                            "type": "integer",
                            "minimum": -1_000_000,
                            "maximum": 1_000_000,
                        },
                        "maximum": {
                            "type": "integer",
                            "minimum": -1_000_000,
                            "maximum": 1_000_000,
                        },
                    },
                    "required": ["kind", "argument", "minimum", "maximum"],
                    "additionalProperties": False,
                },
                "assertion": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["true_at_or_above"]},
                        "argument": {"type": "string", "minLength": 1},
                        "threshold": {
                            "type": "integer",
                            "minimum": -1_000_000,
                            "maximum": 1_000_000,
                        },
                    },
                    "required": ["kind", "argument", "threshold"],
                    "additionalProperties": False,
                },
            },
            "required": ["version", "target", "criterion", "input", "assertion"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {
                "unsupported": {"type": "boolean", "enum": [True]},
            },
            "required": ["unsupported"],
            "additionalProperties": False,
        },
    ]
}


_SCHEMA_GUIDANCE = (
    "Additional output guidance:\n"
    "- Copy one actual, contiguous rule sentence verbatim from the ticket into "
    "criterion (exact characters, no heading, title, or paraphrase).\n"
    "- Set assertion.threshold from the ticket rule and keep input.minimum and "
    "input.maximum as immediate neighbors around that threshold "
    "(threshold - 1 and threshold + 1 when the ticket domain permits), "
    "strictly satisfying minimum < threshold <= maximum.\n"
    "- Do not default to the full schema integer range.\n"
    "- Respect any domain constraint stated in the ticket (for example, "
    "if the ticket specifies nonnegative inputs, do not use negative bounds)."
)


def _format_system_prompt(system_prompt: str) -> str:
    """Append general schema-mode guidance to the system prompt only."""
    return f"{system_prompt}\n\n{_SCHEMA_GUIDANCE}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _build_local_opener() -> urllib.request.OpenerDirector:
    """Build an opener with proxies and HTTP redirects disabled."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _is_cloud_model_name(model: str) -> bool:
    """Reject Ollama cloud tags such as ':cloud' or '-cloud'."""
    lowered = model.lower()
    if ":" in lowered:
        name_part, tag_part = lowered.rsplit(":", 1)
        if tag_part == "cloud" or tag_part.endswith(("-cloud", "_cloud")):
            return True
    else:
        name_part = lowered
    return name_part.endswith(("-cloud", "_cloud"))


def _validate_model_name(model: str) -> None:
    if type(model) is not str or not model.strip():
        raise ValueError("model must be non-empty")
    if model != model.strip() or any(ch.isspace() or ord(ch) < 32 for ch in model):
        raise ValueError("model must not contain whitespace or control characters")
    if "://" in model or "?" in model or "#" in model:
        raise ValueError("model must be a local model name, not a URL")
    if _is_cloud_model_name(model):
        raise ValueError("cloud model tags are not allowed")


def _assert_loopback_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != _LOOPBACK_HOST
        or parsed.port != _LOOPBACK_PORT
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ProviderError("provider endpoint must be local loopback")


def _read_bounded_json(
    opener: urllib.request.OpenerDirector,
    request: urllib.request.Request,
    timeout_seconds: float,
) -> object:
    _assert_loopback_url(request.full_url)
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            status = response.status
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
        if not 200 <= status < 300:
            raise ProviderError("provider returned an unsuccessful status")
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ProviderError("provider response exceeded size limit")
        return json.loads(raw)
    except ProviderError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
        raise ProviderError("provider request failed") from None


def _format_model_identity(name: str, digest: str | None) -> str:
    if digest is None:
        return name
    cleaned = digest.strip()
    if cleaned.startswith("sha256:"):
        return f"{name}@{cleaned}"
    return f"{name}@sha256:{cleaned}"


def _resolve_installed_model(
    opener: urllib.request.OpenerDirector,
    requested_model: str,
    timeout_seconds: float,
) -> tuple[str, str]:
    request = urllib.request.Request(_TAGS_ENDPOINT, method="GET")
    result = _read_bounded_json(opener, request, timeout_seconds)
    if not isinstance(result, dict):
        raise ProviderError("provider returned an invalid tags response")
    models = result.get("models")
    if not isinstance(models, list):
        raise ProviderError("provider returned an invalid tags response")

    candidates = (
        {requested_model}
        if ":" in requested_model
        else {requested_model, f"{requested_model}:latest"}
    )
    matched: dict[str, object] | None = None
    matched_name: str | None = None
    for entry in models:
        if not isinstance(entry, dict):
            continue
        names = [
            value
            for key in ("name", "model")
            if isinstance((value := entry.get(key)), str) and value.strip()
        ]
        for candidate in names:
            if candidate in candidates:
                matched = entry
                matched_name = candidate
                break
        if matched is not None:
            break

    if matched is None or matched_name is None:
        raise ProviderError("requested local model is not installed")
    if matched.get("remote_host") or matched.get("remote_model"):
        raise ProviderError("remote or cloud models are not allowed")
    if _is_cloud_model_name(matched_name):
        raise ProviderError("remote or cloud models are not allowed")

    digest = matched.get("digest")
    if digest is not None and (
        type(digest) is not str
        or not digest.strip()
        or any(ch.isspace() or ord(ch) < 32 for ch in digest)
    ):
        raise ProviderError("provider returned an invalid model digest")
    return matched_name, _format_model_identity(matched_name, digest)


def _token_count(result: dict[str, object], key: str) -> int | None:
    value = result.get(key)
    return value if type(value) is int and value >= 0 else None


@dataclass
class OllamaProvider:
    """Call the fixed local loopback Ollama chat endpoint and return JSON text."""

    model: str = _DEFAULT_MODEL
    timeout_seconds: float = 120.0
    budget: ReviewBudget | None = None

    @property
    def generation_settings(self) -> dict[str, object]:
        """Fixed local inference settings sent to Ollama."""
        return {
            "format": copy.deepcopy(_RESPONSE_SCHEMA),
            "stream": False,
            "think": False,
            "options": {
                "temperature": _TEMPERATURE,
                "num_predict": _NUM_PREDICT,
                "num_ctx": _CONTEXT_WINDOW,
            },
        }

    def __post_init__(self) -> None:
        _validate_model_name(self.model)
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not math.isfinite(self.timeout_seconds)
            or self.timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be finite and positive")

    def __call__(self, system_prompt: str, user_json: str) -> str:
        return self.complete_metered(system_prompt, user_json).text

    def resolve_identity(self, timeout_seconds: float | None = None) -> str:
        """Return the installed model name and digest without running inference."""
        timeout = self.timeout_seconds if timeout_seconds is None else timeout_seconds
        opener = _build_local_opener()
        _, identity = _resolve_installed_model(opener, self.model, timeout)
        return identity

    def complete_metered(self, system_prompt: str, user_json: str) -> ProviderResponse:
        if not isinstance(system_prompt, str) or not isinstance(user_json, str):
            raise ProviderError("provider input was invalid")

        effective_prompt = _format_system_prompt(system_prompt)
        units = estimated_context_units(
            (effective_prompt, user_json), reserve=_NUM_PREDICT + _FRAMING_RESERVE
        )
        if units > _CONTEXT_WINDOW:
            raise ContextBudgetExceeded(
                "local context size limit exceeded "
                f"({units} estimated units, limit {_CONTEXT_WINDOW}; "
                "UTF-8 message bytes plus answer and framing reserve)"
            )

        opener = _build_local_opener()
        started = time.monotonic()
        timeout = (
            self.budget.remaining_timeout(self.timeout_seconds)
            if self.budget is not None
            else self.timeout_seconds
        )
        resolved_name, resolved_identity = _resolve_installed_model(
            opener, self.model, timeout
        )

        payload = json.dumps(
            {
                "model": resolved_name,
                "messages": [
                    {"role": "system", "content": effective_prompt},
                    {"role": "user", "content": user_json},
                ],
                "stream": False,
                "format": _RESPONSE_SCHEMA,
                "think": False,
                "options": {
                    "temperature": _TEMPERATURE,
                    "num_predict": _NUM_PREDICT,
                    "num_ctx": _CONTEXT_WINDOW,
                },
            },
            ensure_ascii=True,
        ).encode("utf-8")
        if len(payload) > _MAX_REQUEST_BYTES:
            raise ProviderError("provider request exceeded size limit")

        request = urllib.request.Request(
            _CHAT_ENDPOINT,
            payload,
            {"Content-Type": "application/json"},
            method="POST",
        )
        timeout = self.timeout_seconds - (time.monotonic() - started)
        if timeout <= 0:
            raise ProviderError("local model request timed out before inference")
        if self.budget is not None:
            timeout = self.budget.start_inference(timeout)
        result = _read_bounded_json(opener, request, timeout)
        if not isinstance(result, dict):
            raise ProviderError("provider returned an invalid or incomplete response")
        if result.get("error"):
            raise ProviderError("provider returned an error response")
        if result.get("done") is not True:
            raise ProviderError("provider returned an invalid or incomplete response")
        done_reason = result.get("done_reason")
        if done_reason is not None and done_reason != "stop":
            raise ProviderError("provider response was truncated or incomplete")
        message = result.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise ProviderError("provider response was invalid")
        if message.get("tool_calls"):
            raise ProviderError("provider response contained unexpected tool calls")
        content = message.get("content")
        if type(content) is not str or not content.strip():
            raise ProviderError("provider response contained no completed text")

        identity_timeout = self.timeout_seconds - (time.monotonic() - started)
        if identity_timeout <= 0:
            raise ProviderError("local model request timed out before identity check")
        if self.budget is not None:
            identity_timeout = self.budget.remaining_timeout(identity_timeout)
        _, confirmed_identity = _resolve_installed_model(
            opener, self.model, identity_timeout
        )
        if confirmed_identity != resolved_identity:
            raise ProviderError("local model identity changed during inference")

        return ProviderResponse(
            text=content,
            input_tokens=_token_count(result, "prompt_eval_count"),
            output_tokens=_token_count(result, "eval_count"),
            latency_seconds=time.monotonic() - started,
            model=resolved_identity,
        )
