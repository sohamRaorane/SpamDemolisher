# SpecOracle check report

**Status:** WARN
**Checked revision:** `c12609ea260bc97628563e06d53288efa5968959`
**Ticket:** # Free shipping eligibility

`qualifies(total: int) -> bool` decides whether an order qualifies for free shipping.

For nonnegative whole-unit totals, shipping is free at 50 or more and paid below 50.

- A total of 50 or greater qualifies for free shipping (`True`).
- A total below 50 is paid shipping (`False`).

The lower boundary is inclusive: total 50 qualifies for free shipping.

## Completion

Checks complete: **yes**
Specification tests: **passed**

## Generation usage

- Mode: reviewer-approved plan replay
- Provider calls: 0
- Model token usage: none
- Generation spend: $0.00
- Total elapsed: 9.093s

## Provenance

- Base revision: `e41be609b37e7923621d98ce1dc4afc88dabeabf`
- Head revision: `c12609ea260bc97628563e06d53288efa5968959`
- Ticket source: `local-reviewer-file`
- Ticket digest: `sha256:8840cd86c642273782bf8a83c7014c73b3b58a4517d27c7e9c26736b474ad5c8`
- Plan source: `approved-plan-replay`
- Plan outcome: `replayed`
- Generation attempts: 0

## Accepted plan

```json
{
  "version": 1,
  "target": "qualifies",
  "criterion": "For nonnegative whole-unit totals, shipping is free at 50 or more and paid below 50.",
  "input": {
    "kind": "integer_range",
    "argument": "total",
    "minimum": 49,
    "maximum": 51
  },
  "assertion": {
    "kind": "true_at_or_above",
    "argument": "total",
    "threshold": 50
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

- `shipping.py:6` `L6C17:>=-to->` — replace >= with >

## Boundary observations

- Outcome: `agreed`
- Target: `qualifies`
- Argument: `total`
- Threshold: 50
- `total=49`: expected `False`, observed `False`, status `match`, replay `not_required`, mismatch reproduced: no
- `total=50`: expected `True`, observed `True`, status `match`, replay `not_required`, mismatch reproduced: no
- `total=51`: expected `True`, observed `True`, status `match`, replay `not_required`, mismatch reproduced: no

## Limitations

No additional limitations were recorded.
