# S1-01: Public PR sample collection

- ID: S1-01
- Approved spec: [Stage 1: Proof of need](../specs/stage-1-proof-of-need.md)
- Assigned tier: Worker, GPT-6 Luna, low reasoning effort
- Status: complete

## Goal

Build the public candidate frame and reproducible 50-PR sample using factual fields only. Do not assign subjective labels.

## Files allowed to change

- `artifacts/stage-1/candidate-frame.csv`
- `artifacts/stage-1/public-pr-sample.csv`
- `docs/research/stage-1-collection-method.md`
- `scripts/stage1_collect_public_prs.py`
- `tests/test_stage1_collection.py`

## Constraints

- Public GitHub data only; no auth, no private data, no PR code execution.
- No model-assisted classification or imputed task labels.
- Record source URLs and retrieval date. Respect API rate limits and report unavailable fields.
- Preserve explicit unknown/missing values and the candidate frame.

## Acceptance criteria

- [ ] Candidate selection is reproducible from documented inputs and stable sampling.
- [ ] Sample has at most five PRs per repository and the target 50/10 coverage, or records a concrete shortfall.
- [ ] CSV/schema checks enforce required fields, unique PR URLs, and truthful dates/denominators.

## Test commands

- `python -m pytest -q tests/test_stage1_collection.py`
- `python scripts/stage1_collect_public_prs.py --help`

## Dependencies

- Approved Stage 1 spec.
