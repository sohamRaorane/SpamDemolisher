# adult_eligibility

Hand-labeled inclusive integer boundary case.

- Ticket: `A customer is age-eligible at 18 years or older and must return `True`.`
- Correct rule: `age >= 18`
- Labeled bug: `age > 18`
- Witness: `age=18`; expected `True`, observed `False`.
- Weak PR suite checks `age=17` and `age=23`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
