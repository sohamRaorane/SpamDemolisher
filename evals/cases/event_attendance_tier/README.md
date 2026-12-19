# event_attendance_tier

Hand-labeled inclusive integer boundary case.

- Ticket: `An event reaches this attendance tier at 250 attendees or more and must return `True`.`
- Correct rule: `attendees >= 250`
- Labeled bug: `attendees > 250`
- Witness: `attendees=250`; expected `True`, observed `False`.
- Weak PR suite checks `attendees=249` and `attendees=255`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
