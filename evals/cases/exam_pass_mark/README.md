# exam_pass_mark

Hand-labeled inclusive integer boundary case.

- Ticket: `An exam attempt passes at 50 points or more and must return `True`.`
- Correct rule: `score >= 50`
- Labeled bug: `score > 50`
- Witness: `score=50`; expected `True`, observed `False`.
- Weak PR suite checks `score=49` and `score=55`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
