# Free shipping eligibility

`qualifies(total: int) -> bool` decides whether an order qualifies for free shipping.

For nonnegative whole-unit totals, shipping is free at 50 or more and paid below 50.

- A total of 50 or greater qualifies for free shipping (`True`).
- A total below 50 is paid shipping (`False`).

The lower boundary is inclusive: total 50 qualifies for free shipping.
