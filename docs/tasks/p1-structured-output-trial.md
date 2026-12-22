# Verify structured local generation on the shipping ticket

- ID `P1-04A`
- Approved spec [Phase 1 roadmap](../specs/implementation-roadmap.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Trial complete. Reviewer confirmation failed

## Goal

Find a local Ollama request format that produces a validated version 1 plan for the approved shipping example.

## Files allowed to change

- `src/specoracle/generate/ollama.py`
- `tests/test_ollama_provider.py`

## Constraints

Keep the existing request data allowlist and plan validator. Keep model selection explicit and local. Use only the synthetic shipping fixture for live requests. Do not send source bodies, PR tests or reviewer-approved plans to Ollama. No dependency, CLI, schema version or CI changes.

## Acceptance criteria

- [ ] The request format describes the existing version 1 response and still permits an explicit unsupported result.
- [ ] A focused test covers the output shape and proves the existing messages stay unchanged.
- [ ] A live response validates against the reviewer ticket, names the approved target and argument, uses inclusive threshold 50, and uses approved input bounds.
- [ ] Record model identity, response disposition, attempt count and usage. Keep invalid results visible and do not change acceptance rules to make a model pass.

## Dependencies

Independent of the boundary-witness work. The live Docker demonstration follows both tasks.

## Observed result

The isolated schema trial passed 50 focused transport tests, lint, format, mypy and compile checks. Neither installed model produced a reviewer-confirmed plan. Qwen accepted the shape on its first request but set its minimum at 50. Its second attempt in the retry-enabled run produced a valid v1 plan at threshold 50 with sampling bounds 0 to 1,000,000. The approved maximum is 1,000, so the CLI would reject it. Gemma did not return a verbatim criterion. The schema patch remains in the delegate worktree while its usefulness is assessed.

The live trial used the corrected synthetic fixture's interface. Phase 1 still requires an accepted live plan derived from the buggy head's public interface, followed by a reproduced sandbox observation.
