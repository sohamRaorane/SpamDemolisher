# quality_review_floor

Hand-labeled inclusive integer boundary case.

- Ticket: `An item meets the review floor at rating 4 or higher and must return `True`.`
- Correct rule: `rating >= 4`
- Labeled bug: `rating > 4`
- Witness: `rating=4`; expected `True`, observed `False`.
- Weak PR suite checks `rating=3` and `rating=9`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
