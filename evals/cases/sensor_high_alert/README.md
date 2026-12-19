# sensor_high_alert

Hand-labeled inclusive integer boundary case.

- Ticket: `A sensor reading is high at 60 units or more and must return `True`.`
- Correct rule: `reading >= 60`
- Labeled bug: `reading > 60`
- Witness: `reading=60`; expected `True`, observed `False`.
- Weak PR suite checks `reading=59` and `reading=65`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
