# course_completion_mark

Hand-labeled inclusive integer boundary case.

- Ticket: `A learner completes the course at 75 percent or more and must return `True`.`
- Correct rule: `percent >= 75`
- Labeled bug: `percent > 75`
- Witness: `percent=75`; expected `True`, observed `False`.
- Weak PR suite checks `percent=74` and `percent=80`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
