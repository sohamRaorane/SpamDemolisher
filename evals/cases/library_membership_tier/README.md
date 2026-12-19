# library_membership_tier

Hand-labeled inclusive integer boundary case.

- Ticket: `A member reaches this tier at 30 visits or more and must return `True`.`
- Correct rule: `visits >= 30`
- Labeled bug: `visits > 30`
- Witness: `visits=30`; expected `True`, observed `False`.
- Weak PR suite checks `visits=29` and `visits=35`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
