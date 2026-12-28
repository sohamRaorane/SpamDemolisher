# Build trusted HTTPX behavior harness and planted-defect check

- ID: R3-03
- Approved spec: [Phase 3 deterministic compare](../specs/real-pr-phase-3-deterministic-compare.md)
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Create a reviewer-owned deterministic public-API harness for HTTPX #4002 and a synthetic planted-defect self-test that the comparator must report as DIFFERENT.

## Files allowed to change

- `artifacts/phase-3/httpx-behavior-harness.py`
- `artifacts/phase-3/httpx-harness-cases.json`
- `tests/test_httpx_behavior_harness.py`
- `artifacts/phase-3/acceptance.md`

## Constraints

- Do not copy or execute the absent owner prototype.
- Use seeded, bounded public inputs and records; avoid network and credentials.
- Include response decoding/content-type and charset cases relevant to #4002.
- Record exact harness digest and the process-sharing/hostile-code limitation.
- Keep any planted defect in a synthetic test fixture or synthetic committed repository.

## Acceptance criteria

- [ ] Same seed yields the same unique case IDs, inputs, and observations.
- [ ] Harness emits the bounded protocol required by R3-01.
- [ ] A planted charset defect produces a stable DIFFERENT result in Docker.
- [ ] Actual HTTPX output is limited to “no difference observed” for covered inputs.

## Test commands

`python -B -m pytest -q -p no:cacheprovider tests/test_httpx_behavior_harness.py`

## Dependencies

R3-01 comparator protocol, R3-02 report contract, and the approved Phase 2 image.
