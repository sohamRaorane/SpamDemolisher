"""Small, bounded OpenAI Responses API transport."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

_ENDPOINT = "https://api.openai.com/v1/responses"
_MAX_RESPONSE_BYTES = 1_048_576


class ProviderError(RuntimeError):
    """A safe-to-display provider failure."""


class ContextBudgetExceeded(ProviderError):
    """The full prompt exceeds the local estimated context budget."""


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    latency_seconds: float
    model: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass
class OpenAIProvider:
    """Call the fixed Responses endpoint and return its JSON text output."""

    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = 30

    @property
    def generation_settings(self) -> dict[str, object]:
        """Stable response-generation options included in cache identity."""
        return {"max_output_tokens": 4096, "text_format": "json_object"}

    def __post_init__(self) -> None:
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise ValueError("api_key must be non-empty")
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be non-empty")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not math.isfinite(self.timeout_seconds)
            or self.timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be finite and positive")

    def __call__(self, system_prompt: str, user_json: str) -> str:
        return self.complete_metered(system_prompt, user_json).text

    def complete_metered(self, system_prompt: str, user_json: str) -> ProviderResponse:
        if not isinstance(system_prompt, str) or not isinstance(user_json, str):
            raise ProviderError("provider input was invalid")
        payload = json.dumps(
            {
                "model": self.model,
                "instructions": system_prompt,
                "input": user_json,
                "store": False,
                "max_output_tokens": 4096,
                "text": {"format": {"type": "json_object"}},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            _ENDPOINT,
            payload,
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        opener = urllib.request.build_opener(_NoRedirect)
        started = time.monotonic()
        try:
            with opener.open(request, timeout=self.timeout_seconds) as response:
                status = response.status
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
            if not 200 <= status < 300:
                raise ProviderError("provider returned an unsuccessful status")
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise ProviderError("provider response exceeded size limit")
            result = json.loads(raw)
        except ProviderError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError):
            raise ProviderError("provider request failed") from None
        if not isinstance(result, dict) or result.get("status") != "completed":
            raise ProviderError("provider returned an invalid or incomplete response")
        output = result.get("output")
        if not isinstance(output, list):
            raise ProviderError("provider response was invalid")
        text_fragments: list[str] = []
        for item in output:
            if not isinstance(item, dict):
                raise ProviderError("provider response contained unexpected output")
            if item.get("type") == "reasoning":
                if item.get("status") not in {None, "completed"}:
                    raise ProviderError("provider reasoning output was incomplete")
                continue
            if item.get("type") != "message":
                raise ProviderError("provider response contained unexpected output")
            if item.get("status") != "completed":
                raise ProviderError("provider message was incomplete")
            content = item.get("content")
            if not isinstance(content, list):
                raise ProviderError("provider response was invalid")
            for part in content:
                if not isinstance(part, dict):
                    raise ProviderError("provider response was invalid")
                if part.get("type") == "refusal":
                    raise ProviderError("provider refused the request")
                if part.get("type") == "output_text" and isinstance(
                    part.get("text"), str
                ):
                    text_fragments.append(part["text"])
                else:
                    raise ProviderError(
                        "provider response contained unexpected content"
                    )
        if not text_fragments:
            raise ProviderError("provider response contained no completed text")
        usage = result.get("usage")

        def token_count(key: str) -> int | None:
            value = usage.get(key) if isinstance(usage, dict) else None
            return value if type(value) is int and value >= 0 else None

        return ProviderResponse(
            text="".join(text_fragments),
            input_tokens=token_count("input_tokens"),
            output_tokens=token_count("output_tokens"),
            latency_seconds=time.monotonic() - started,
            model=self.model,
        )
