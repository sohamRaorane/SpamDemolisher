# Bound local review context and execution

- ID `P2-02`
- Approved spec [Phase 2 roadmap](../specs/implementation-roadmap.md)
- Assigned tier OpenCode Hy4 Flash Free on high effort for synthetic design, then Codex integration
- Status In progress

## Goal

Reject an oversized local context before inference and enforce a shared budget across local review execution. Keep every completed observation when the remaining requests can no longer run.

## Files allowed to change

- `src/specoracle/harness/limits.py` and `coordinator.py`
- `src/specoracle/generate/ollama.py`, `provider.py` and `generator.py`
- `src/specoracle/verify/mutation_runner.py`
- `src/specoracle/cli.py` and focused tests for these paths

## Constraints

Preserve reviewer-controlled inputs, the v1 plan and existing CLI arguments. Estimate UTF-8 message size with an explicit answer and framing reserve. Never trim an approved ticket to fit. Use an injected clock for tests, a shared deadline, and sequential restricted sandbox execution. Preserve legacy replay behavior. Use existing Docker cleanup when a call times out.

## Acceptance criteria

- [x] Oversized local messages produce a distinct incomplete result. No provider request is made.
- [x] Shared review limits bound sandbox starts, mutations and generation, preserving prior observations and identifying budget-exhausted work.
- [x] Focused tests cover UTF-8 accounting, remaining-time calculation, and a timeout or exhausted allowance after successful evidence.

## Dependencies

The verification coordinator is integrated. The Docker shipping replay completed on both commits after the restart. Cache policy and cancellation follow in separate tasks.
