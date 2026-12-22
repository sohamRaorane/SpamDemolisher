# Phase 1 shipping fixture (`P1-02`)

Synthetic fixture for the Phase 1 local-first shipping example. It contains
templates only: no Git history is stored here, and fixture implementations are
not meant to be executed directly on the host. Integration tests stage these
files into temporary Git commits and run them inside Docker.

Fixture test templates use `pr_tests_*.py` naming (not `test_*.py` or
`*_test.py`) so pytest in the parent repository does not collect them.

## Staging map

### Kept outside the evaluated checkout (reviewer-owned)

| Fixture file | Role |
| --- | --- |
| `reviewer/ticket.md` | Approved requirement: free shipping at `50` inclusive for nonnegative whole-unit totals. |
| `reviewer/approved_plan.json` | Reviewer-confirmed v1 plan (`target: "qualifies"`, `threshold: 50`, `integer_range` `0..1000`). |

### Committed into staged Git revisions

| Revision | Fixture file | Staged path | Purpose |
| --- | --- | --- | --- |
| `base` | `base/shipping.py` | `shipping.py` (or `impl.py` when run in the sandbox) | Old policy (`total >= 100`). |
| `head` (buggy) | `head_buggy/shipping.py` | `shipping.py` (or `impl.py` when run in the sandbox) | Incorrect PR change (`total > 50`). |
| `head` (corrected) | `head_corrected/shipping.py` | `shipping.py` (or `impl.py` when run in the sandbox) | Repaired PR change (`total >= 50`). |
| `head` | `pr_tests_weak.py` | `pr_tests.py` | Weak PR suite covering totals `40` and `80` only. |
| `head` (optional control) | `head_conflicting/ticket.md` | `ticket.md` | Conflicting head-supplied ticket (`51` or more). Must be ignored in local review mode. |
| `head` (optional control) | `head_conflicting/spec_plan.json` | `spec_plan.json` | Conflicting head-supplied v1 plan (`threshold: 51`). Must be ignored in local review mode. |

### Separate comparison suite (not part of the weak PR commit)

| Fixture file | Role |
| --- | --- |
| `pr_tests_strong.py` | Stronger suite checking `40`, `50`, and `80` against `from impl import qualifies`. |

## Expected behavior for key totals

| Total | Base (`>= 100`) | Buggy head (`> 50`) | Corrected head (`>= 50`) | Required (reviewer ticket) | Reviewer conclusion |
| --- | --- | --- | --- | --- | --- |
| 49 | `False` | `False` | `False` | `False` | Lower neighbor agrees. |
| 50 | `False` | `False` | `True` | `True` | Buggy head violates ticket; invisible to a base-vs-head output diff. |
| 51 | `False` | `True` | `True` | `True` | Intended change from old policy. |
| 120 | `True` | `True` | `True` | `True` | Preserved example above both thresholds. |

## Expected suite and mutation outcomes

- `pr_tests_weak.py` passes on both `head_buggy/shipping.py` and `head_corrected/shipping.py`. Changing `>` to `>=` (or `>=` to `>`) leaves both assertions (`40`, `80`) passing, so the mutation survives.
- `pr_tests_strong.py` fails on `head_buggy/shipping.py` at `total=50` (expected `True`, observed `False`), passes on `head_corrected/shipping.py`, and kills the `>=` to `>` mutation.
- All three implementation versions expose `qualifies(total: int) -> bool`.
