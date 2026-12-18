# signal_quality_floor

Hand-labeled inclusive integer boundary case.

- Ticket: `A signal is usable at quality 40 or higher and must return `True`.`
- Correct rule: `quality >= 40`
- Labeled bug: `quality > 40`
- Witness: `quality=40`; expected `True`, observed `False`.
- Weak PR suite checks `quality=39` and `quality=45`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
