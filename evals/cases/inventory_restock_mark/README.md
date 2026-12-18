# inventory_restock_mark

Hand-labeled inclusive integer boundary case.

- Ticket: `Inventory reaches the restock mark at 15 units or more and must return `True`.`
- Correct rule: `units >= 15`
- Labeled bug: `units > 15`
- Witness: `units=15`; expected `True`, observed `False`.
- Weak PR suite checks `units=14` and `units=20`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
