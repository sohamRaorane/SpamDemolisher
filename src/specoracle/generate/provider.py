"""Small, bounded OpenAI Responses API transport."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

_ENDPOINT = "https://api.openai.com/v1/responses"
_MAX_RESPONSE_BYTES = 1_048_576


class ProviderError(RuntimeError):
    """A safe-to-display provider failure."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass
class OpenAIProvider:
    """Call the fixed Responses endpoint and return its JSON text output."""

    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = 30

    def __call__(self, system_prompt: str, user_json: str) -> str:
        payload = json.dumps({
            "model": self.model,
            "instructions": system_prompt,
            "input": user_json,
            "store": False,
            "max_output_tokens": 4096,
            "text": {"format": {"type": "json_object"}},
        }).encode("utf-8")
        request = urllib.request.Request(
            _ENDPOINT, payload,
            {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=self.timeout_seconds) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise ProviderError("provider response exceeded size limit")
            result = json.loads(raw)
        except ProviderError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise ProviderError("provider request failed") from None
        if not isinstance(result, dict):
            raise ProviderError("provider returned an invalid response")
        if result.get("status") != "completed":
            raise ProviderError("provider response was incomplete")
        for item in result.get("output", []):
            if isinstance(item, dict) and item.get("type") == "message":
                if item.get("status") == "incomplete":
                    raise ProviderError("provider message was incomplete")
                for part in item.get("content", []):
                    if isinstance(part, dict) and part.get("type") == "refusal":
                        raise ProviderError("provider refused the request")
                    if isinstance(part, dict) and part.get("type") == "output_text":
                        return part.get("text", "")
        raise ProviderError("provider response contained no completed text")
