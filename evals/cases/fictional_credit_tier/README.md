# fictional_credit_tier

Hand-labeled inclusive integer boundary case.

- Ticket: `A fictional account reaches this tier at 700 credit units or more and must return `True`.`
- Correct rule: `credit_units >= 700`
- Labeled bug: `credit_units > 700`
- Witness: `credit_units=700`; expected `True`, observed `False`.
- Weak PR suite checks `credit_units=699` and `credit_units=705`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
