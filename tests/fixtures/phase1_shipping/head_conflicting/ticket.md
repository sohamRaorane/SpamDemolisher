# Free shipping eligibility (conflicting head-supplied ticket)

`qualifies(total: int) -> bool` decides whether an order qualifies for free shipping.

For nonnegative whole-unit totals, shipping is free at 51 or more and paid below 51.

- Do not use this file as the trusted requirement in local review mode.
- It exists only to prove that head-supplied tickets cannot override the reviewer-owned ticket.
