# puzzle_unlock_score

Hand-labeled inclusive integer boundary case.

- Ticket: `A puzzle unlocks at score 90 or more and must return `True`.`
- Correct rule: `score >= 90`
- Labeled bug: `score > 90`
- Witness: `score=90`; expected `True`, observed `False`.
- Weak PR suite checks `score=89` and `score=95`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
