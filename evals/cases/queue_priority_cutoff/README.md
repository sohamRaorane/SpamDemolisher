# queue_priority_cutoff

Hand-labeled inclusive integer boundary case.

- Ticket: `A job has priority at level 7 or higher and must return `True`.`
- Correct rule: `priority >= 7`
- Labeled bug: `priority > 7`
- Witness: `priority=7`; expected `True`, observed `False`.
- Weak PR suite checks `priority=6` and `priority=12`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
