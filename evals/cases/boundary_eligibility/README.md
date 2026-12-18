# boundary_eligibility

First labeled golden case. It covers an inclusive lower bound where the
ticket makes the boundary explicit.

## Expected behavior

- `is_eligible(17)` is `False`.
- `is_eligible(18)` is `True`; the boundary is inclusive.
- `is_eligible(21)` is `True`.

## Files

- `ticket.md`: requirement that age 18 is eligible and younger ages are not.
- `good_impl.py`: reference implementation using `age >= 18`.
- `buggy_impl_off_by_one.py`: labeled off-by-one bug using `age > 18`, which
  returns `False` at age 18.
- `pr_tests.py`: weak PR suite that only checks ages 17 and 21. It passes both
  implementations because neither input lands on the boundary.

The implementation under test is provided to the PR suite as the module `impl`.

## Expected SpecOracle evidence

The generated spec test should fail on `buggy_impl_off_by_one.py` with
counterexample `age=18`: expected `True`, observed `False`. The same test
should pass on `good_impl.py`, so the correct implementation is not a false
positive. Changing the boundary comparison from `>=` to `>` leaves every PR
assertion passing, so that mutation should survive the PR suite.

## Run the sandbox replay

With Docker running, run these commands from the repository root:

```powershell
docker build -f evals/cases/boundary_eligibility/Dockerfile -t specoracle-boundary-eligibility:latest .
python -m pytest -q -rs tests/test_plan.py -k replays_in_sandbox
```

The replay must report one passing test. A skip means the Docker engine or the
Hypothesis image was unavailable and the fixtures did not run.
