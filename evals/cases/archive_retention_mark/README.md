# archive_retention_mark

Hand-labeled inclusive integer boundary case.

- Ticket: `A record reaches the archive mark at 365 days or more and must return `True`.`
- Correct rule: `days >= 365`
- Labeled bug: `days > 365`
- Witness: `days=365`; expected `True`, observed `False`.
- Weak PR suite checks `days=364` and `days=370`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
