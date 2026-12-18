# batch_size_threshold

Hand-labeled inclusive integer boundary case.

- Ticket: `A batch is large at 32 items or more and must return `True`.`
- Correct rule: `items >= 32`
- Labeled bug: `items > 32`
- Witness: `items=32`; expected `True`, observed `False`.
- Weak PR suite checks `items=31` and `items=37`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
