# capacity_warning_mark

Hand-labeled inclusive integer boundary case.

- Ticket: `A system reaches the warning mark at load 65 or more and must return `True`.`
- Correct rule: `load >= 65`
- Labeled bug: `load > 65`
- Witness: `load=65`; expected `True`, observed `False`.
- Weak PR suite checks `load=64` and `load=70`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
