# SpecOracle check report

**Status:** WARN
**Checked revision:** `c45d389b33fe982e8a06fb304910c5b1519e995e`
**Ticket:** # Eligibility boundary

`is_eligible(age: int) -> bool` decides whether a person may sign up.

- Anyone aged 18 or older is eligible and must return `True`.
- Anyone younger than 18 is not eligible and must return `False`.

The lower boundary is inclusive: age 18 is eligible.

## Completion

Checks complete: **yes**
Specification tests: **passed**

## Generation usage

- Mode: reviewer-approved plan replay
- Provider calls: 0
- Model token usage: none
- Generation spend: $0.00
- Total elapsed: 32.875s

## Provenance

- Base revision: `7035f18110705cce17c649b84658b39fadeb66ef`
- Head revision: `c45d389b33fe982e8a06fb304910c5b1519e995e`
- Ticket source: `local-reviewer-file`
- Ticket digest: `sha256:5ec3047c453f5a069e61b1a7fe204ce28d11cb22f63d5741543b6990f1b82069`
- Plan source: `approved-plan-replay`
- Plan outcome: `replayed`
- Generation attempts: 0
- Compiler: `specoracle-hypothesis-compiler-v1`
- Image: `specoracle-boundary-eligibility:latest`
- Docker image ID: `sha256:afd36a3b068ee1707e3b8840cf804f316a56560948d3a74cc04f8bef6f98afae`
- Coordinator stages:
  - `property`: `pending`
  - `witness`: `pending`
  - `mutation`: `pending`
  - `property`: `running`
  - `property`: `complete`
  - `mutation`: `running`
  - `mutation`: `complete`
  - `witness`: `running`
  - `witness`: `complete`
- Plan digest: `sha256:889224470e866f30276c777c56dece47ff8bb994d9f7eebb02cf8fe5c37f06d1`
- Generated test digest: `sha256:30a72f260763150eed37b3e7ca0a3c31c2b41ff7cd3a7a3b6b87aa5ff8db7748`

## Accepted plan

```json
{
  "version": 1,
  "target": "is_eligible",
  "criterion": "Anyone aged 18 or older is eligible and must return `True`.",
  "input": {
    "kind": "integer_range",
    "argument": "age",
    "minimum": 0,
    "maximum": 100
  },
  "assertion": {
    "kind": "true_at_or_above",
    "argument": "age",
    "threshold": 18
  }
}
```


## Mutation results

- Baseline: passed
- Score: 0.0% (killed / (killed + survived))
- Killed: 0
- Survived: 1
- Errors: 0
- Timeouts: 0
- Unrun: 0

### Surviving edits

- `good_impl.py:6` `L6C16:>=-to->` — replace >= with >

## Boundary observations

- Outcome: `agreed`
- Target: `is_eligible`
- Argument: `age`
- Threshold: 18
- `age=17`: expected `False`, observed `False`, status `match`, replay `not_required`, mismatch reproduced: no
- `age=18`: expected `True`, observed `True`, status `match`, replay `not_required`, mismatch reproduced: no
- `age=19`: expected `True`, observed `True`, status `match`, replay `not_required`, mismatch reproduced: no

## Limitations

No additional limitations were recorded.
