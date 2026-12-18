# game_level_unlock

Hand-labeled inclusive integer boundary case.

- Ticket: `A player unlocks the level at 120 points or more and must return `True`.`
- Correct rule: `points >= 120`
- Labeled bug: `points > 120`
- Witness: `points=120`; expected `True`, observed `False`.
- Weak PR suite checks `points=119` and `points=125`, so it passes the labeled bug.
- Plan: `spec_plan.json`; the supported plan exercises integers below and from the inclusive threshold upward.
