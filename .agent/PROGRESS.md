# Progress

## Current focus

T-001 — Extract changed public Python interfaces on `feature/spec-extractor`.

## Handoff log (append only, newest last)

### 2026-12-18 12:12 · T-001 · partial · parent cb91570

- Changed the operating contract, task list and [architecture decisions](../ENGINEERING_DECISIONS.md). OpenCode owns the first implementation in an isolated checkout.
- Verified Python 3.12.3, pytest 9.1.1, Ruff 0.11.8 and mypy 2.3.1 are available. The baseline fast command found no test file in the original documentation-only commit.
- Next, review the OpenCode diff and run the acceptance checks independently before setting T-001 to passing.
- The user selected GPT-6 Luna medium for coordination and maintenance. Verified the thread setting. Astra medium owns design and evaluation. OpenCode medium owns coding.

## Gotchas

- A deletion-only Git hunk points at a gap. Avoid assigning it to the next function. See [extractor design](../ENGINEERING_DECISIONS.md#extractor-design-and-scaling).

## Backlog

- No unrelated issues recorded.
