# SpecOracle check report

**Status:** FAIL
**Checked revision:** `553746003ab863928b9c1d977ae13720a69d73eb`
**Ticket:** # Free shipping eligibility

`qualifies(total: int) -> bool` decides whether an order qualifies for free shipping.

For nonnegative whole-unit totals, shipping is free at 50 or more and paid below 50.

- A total of 50 or greater qualifies for free shipping (`True`).
- A total below 50 is paid shipping (`False`).

The lower boundary is inclusive: total 50 qualifies for free shipping.

## Completion

Checks complete: **yes**
Specification tests: **failed**

## Generation usage

- Mode: live
- Input tokens: 472
- Output tokens: 118
- Latency: 8.750s
- Cache: miss
- Generation cost: unavailable
- Total elapsed: 21.937s

## Provenance

- Base revision: `e41be609b37e7923621d98ce1dc4afc88dabeabf`
- Head revision: `553746003ab863928b9c1d977ae13720a69d73eb`
- Ticket source: `local-reviewer-file`
- Ticket digest: `sha256:8840cd86c642273782bf8a83c7014c73b3b58a4517d27c7e9c26736b474ad5c8`
- Plan source: `local-model-confirmed`
- Plan outcome: `confirmed`
- Resolved model: `qwen3:4b@sha256:359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`
- Generation attempts: 1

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
- Score: 50.0% (killed / (killed + survived))
- Killed: 1
- Survived: 1
- Errors: 0
- Timeouts: 0
- Unrun: 0

### Surviving edits

- `shipping.py:6` `L6C17:>-to->=` — replace > with >=

## Boundary observations

- Outcome: `confirmed_mismatch`
- Target: `qualifies`
- Argument: `total`
- Threshold: 50
- `total=49`: expected `False`, observed `False`, status `match`, replay `not_required`, mismatch reproduced: no
- `total=50`: expected `True`, observed `False`, status `mismatch`, replay `confirmed` (replay observed `False`, replay status `mismatch`), mismatch reproduced: yes
- `total=51`: expected `True`, observed `True`, status `match`, replay `not_required`, mismatch reproduced: no

## Limitations

- generated specification tests failed
- boundary witness reproduced a mismatch on a fresh sandbox run
