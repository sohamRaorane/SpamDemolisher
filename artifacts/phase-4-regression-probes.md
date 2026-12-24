# Temporary regression probe report

**Status:** FAIL
**Base revision:** `7f6ab1886f58ad499683f93c4d8f9a0243462474`
**Head revision:** `buggy=f28b7b6a164913b409a1d38f6b9ea24cf0c28411; loss-at-120=a18c798e0b70dd6ee681c5059be92d2398c76ba6`

## Ticket evidence

- Status: approved ticket checked against synthetic committed heads
- Summary: Reviewer-owned free-shipping ticket; all observations used immutable Docker image sha256:d497f3e5689c500c07dd6c13dee73cd21ed4da604e09ecd99059843c09ab8cd6, PYTHONHASHSEED=0, and random.seed(0).
- `inclusive-boundary` (checked): Totals \>= 50 qualify.
- `below-boundary` (checked): Totals below 50 do not qualify.
- Expected-outcome checks: 3
- Expected-outcome mismatches: 1
- Incomplete checks: 0

### Approved expected outcomes

- `impl.qualifies` input `{"args":[49],"kwargs":{}}`: expected `false`, observed `false` — matches the approved ticket (The below-boundary ticket clause requires paid shipping.)
- `impl.qualifies` input `{"args":[50],"kwargs":{}}`: expected `true`, observed `false` — mismatch with approved ticket (The buggy head and base both return false; the approved ticket requires true.)
- `impl.qualifies` input `{"args":[51],"kwargs":{}}`: expected `true`, observed `true` — matches the approved ticket (The head's true result matches the approved ticket and is an intended base-to-head change.)

## Regression evidence

- Probes: 2
- Confirmed stable differences: 1
- Incomplete probes: 0
- Intended changes: 1
- Unchanged probes: 0

Outcomes are normalized before comparison.

### Confirmed stable differences

- `impl.qualifies`
  - Input: `{"args":[120],"kwargs":{}}`
  - Base outcome: returned `true`
  - Head outcome: returned `false`
  - Repeats: 1
  - Detail: confirmed base-to-head difference without approved expected outcome
  - Reproduce locally: `python -m evals.phase4_regression_probes`
    - Step 1: Run the Phase 4 command to recreate a fresh synthetic Git history and rerun all probes.
    - Step 2: Inspect the newly written report for impl.qualifies(120) and its new temporary revision IDs.
  - Reproduction note: Reported commit IDs belong to a temporary repository removed after the run; the command creates equivalent new commits.

### Incomplete probes

No incomplete probes.

### Intended changes

- `impl.qualifies` — base-to-head difference matches the approved expected outcome

### Unchanged probes

No unchanged probes recorded.

## Mutation evidence

- Status: not run by the Phase 4 regression-probe acceptance command
- Summary: Mutation evidence remains separate and is not inferred from these probes.
