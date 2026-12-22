# Improve local model guidance for the existing v1 plan

- ID `P1-05`
- Approved spec [Phase 1 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated. Live local generation verified

## Goal

Use general prompt guidance to request a verbatim ticket excerpt and a small input range around the stated threshold. Demonstrate that a local model can produce an acceptable plan from the buggy shipping revision's public interface.

## Files allowed to change

- `src/specoracle/generate/ollama.py`
- `tests/test_ollama_provider.py`

## Constraints

Begin with the isolated structured-output trial. Use the same v1 schema and validator. Keep local pricing, network scope and the request data allowlist intact. Do not send approved bounds, target implementation bodies, PR tests or the reviewer plan to the model. Keep the new instructions general to integer thresholds. Never correct, clip or rewrite a candidate response. Record invalid as well as accepted attempts. Limit live work to two probes on approved synthetic data.

## Acceptance criteria

- [x] A transport test verifies the system-only guidance and the unchanged allowlisted user message.
- [x] A real local model returns a valid v1 plan from the buggy interface with an exact quote, threshold 50, and sampling bounds inside the reviewer's permitted interval.
- [x] Record the configured model, resolved identity, result, usage and comparison against the approved plan. Keep the default model selection explicit and avoid fallback.

## Dependencies

The delegate's first probe finished inference but the worktree script used an unavailable generator field and exited 1 without capturing the outcome. Its second probe returned an acceptable plan via the metered adapter. The integrated generator repeated that result in one request and exited 0. See the [live generation evidence](../../artifacts/phase-1-live-generation.md). A separate Docker acceptance run will replay the [frozen plan](../../artifacts/phase-1-shipping-live-plan.json).

Astra found no blocking issues. Before enabling local plan caching, include the adapter's system guidance and resolved model digest in cache identity. The Phase 1 CLI keeps local plan caching disabled.
