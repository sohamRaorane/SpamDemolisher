# Add the internal local Ollama provider

- ID `P1-01`
- Approved spec [Local-first PR review](../specs/local-first-pr-review.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated

## Goal

Implement a callable internal adapter usable by the existing plan generator. Use one installed local model and preserve the existing version 1 plan and provider response contract.

## Files allowed to change

- `src/specoracle/generate/ollama.py`
- `tests/test_ollama_provider.py`

## Files to read

- `src/specoracle/generate/provider.py`
- `src/specoracle/generate/generator.py`
- `src/specoracle/generate/request.py`

## Constraints

Use the Python standard library and default to `qwen3:4b` on loopback `127.0.0.1:11434`. Disable redirects and proxies. Bind the model choice to a locally installed model identity. No cloud fallback, remote URL, model pull, new dependency, CLI change or public API export.

## Acceptance criteria

- [x] A recording transport test sees only the existing system and user messages plus bounded local inference settings.
- [x] The adapter uses the Ollama chat endpoint with a non-streamed JSON response and returns model identity, available token counts, latency and text through the existing provider response.
- [x] Unavailable service, malformed response, missing installed model and truncated response fail explicitly and safely.
- [x] Tests verify loopback confinement, request settings, validation, and generator compatibility without live network access.

## Test commands

`python -m pytest -q tests/test_ollama_provider.py`, `ruff check src tests`, `ruff format --check src tests`, and `python -m mypy src`.

## Dependencies

The CLI integration follows the adapter. A live smoke test will run against the local installation after integration.
