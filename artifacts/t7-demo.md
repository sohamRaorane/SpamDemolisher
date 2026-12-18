# SpecOracle check report

**Status:** WARN
**Checked revision:** `857fef0bb699b241b4902481b40c535eb97a3bd7`
**Ticket:** # Eligibility boundary

`is_eligible(age: int) -> bool` decides whether a person may sign up.

- Anyone aged 18 or older is eligible and must return `True`.
- Anyone younger than 18 is not eligible and must return `False`.

The lower boundary is inclusive: age 18 is eligible.

## Completion

Checks complete: **yes**
Specification tests: **passed**


## Mutation results

- Baseline: passed
- Score: 0.0% (killed / (killed + survived))
- Killed: 0
- Survived: 1
- Errors: 0
- Timeouts: 0
- Unrun: 0

### Surviving edits

- `good_impl.py:6` `L6C15:>=-to->` — replace >= with >

## Limitations

No additional limitations were recorded.
