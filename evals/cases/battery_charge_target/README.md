# battery_charge_target

Hand-labeled inclusive integer boundary case.

- Ticket: `A battery reaches its target at 80 charge units or more and must return `True`.`
- Correct rule: `charge >= 80`
- Labeled bug: `charge > 80`
- Witness: `charge=80`; expected `True`, observed `False`.
- Weak PR suite checks `charge=79` and `charge=85`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
