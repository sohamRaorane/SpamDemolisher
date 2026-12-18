# shipment_weight_class

Hand-labeled inclusive integer boundary case.

- Ticket: `A shipment enters this class at 25 weight units or more and must return `True`.`
- Correct rule: `weight >= 25`
- Labeled bug: `weight > 25`
- Witness: `weight=25`; expected `True`, observed `False`.
- Weak PR suite checks `weight=24` and `weight=30`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
