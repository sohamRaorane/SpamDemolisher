# delivery_distance_band

Hand-labeled inclusive integer boundary case.

- Ticket: `A route is long-distance at 100 distance units or more and must return `True`.`
- Correct rule: `distance >= 100`
- Labeled bug: `distance > 100`
- Witness: `distance=100`; expected `True`, observed `False`.
- Weak PR suite checks `distance=99` and `distance=105`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
