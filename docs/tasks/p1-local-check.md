# Connect the local model to the existing check command

- ID `P1-03`
- Approved spec [Local-first PR review](../specs/local-first-pr-review.md)
- Assigned tier Builder, Antigravity `gemini-helium`
- Status Integrated. Path regressions verified, live acceptance pending

## Goal

Allow a reviewer to run one local ticket-based check against committed Python revisions and replay the accepted v1 plan offline.

## Files allowed to change

- `src/specoracle/cli.py`
- `src/specoracle/report.py`
- `src/specoracle/generate/generator.py`
- `tests/test_cli_local.py`

## Files to read

- `src/specoracle/generate/ollama.py`
- `src/specoracle/generate/plan.py`
- `src/specoracle/verify/spec_runner.py`
- [Shipping fixture](../../tests/fixtures/phase1_shipping/README.md)

## Constraints

Preserve existing replay arguments, function behavior and report header. Use `--local-ticket` and `--approved-plan` for the local path and `--replay-approved-plan` to run a frozen v1 plan without Ollama. Reviewer inputs are explicitly selected files outside the evaluated checkout. The approved plan confirms the assertion, target and argument, with permitted sampling bounds. Use only the ticket and extracted public interface for generation. Reuse the existing sandbox and mutation path. Use one generation attempt and no cache. No new dependencies, provider endpoints, schema versions, CI edits or publishing.

## Acceptance criteria

- [ ] Local generation ignores head-provided ticket and plan and records immutable revisions, model identity, ticket digest, plan, usage and interpretation.
- [ ] A wrong threshold paired with a valid quote cannot enter the execution path. Reject samples outside the approved plan bounds. Report invalid, unsupported and unavailable outcomes separately and return nonzero.
- [ ] A saved accepted plan can be passed as the approved plan to replay against a new committed head without inference.
- [ ] Recorded request tests verify that the body and PR tests are outside the generation payload. Local mode and legacy replay share the sandbox path and retain failure handling.

## Test commands

`python -m pytest -q tests/test_cli_local.py`, existing CLI and report tests, Ruff check and format, mypy, and Git diff check.

## Dependencies

The Ollama adapter is integrated. A follow-up acceptance task will add the explicit boundary witness and repeat check, then exercise the live workflow with Docker and the shipping revisions.

## Independent review follow-up

- Resolve the real Git worktree root for local-mode file checks, including a run from a subdirectory.
- Check the lexical and resolved reviewer paths. A path controlled by the checkout must be rejected before following a link to an external file.
- Validate the report destination before inference. Reject aliases of reviewer inputs and symlink redirection. Keep legacy compatible report paths.
- Identify ticket and plan provenance in legacy reports while keeping the first four lines compatible with the hosted workflow.

The follow-up also checks raw path prefixes before normalizing parent segments and detects Windows reparse points. The Windows focused run had 22 passes and one platform skip. The POSIX traversal case passed separately in Ubuntu under WSL.
