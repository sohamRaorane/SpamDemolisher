# SpecOracle PR check

**Verdict:** INCOMPLETE

The check stopped before it could give a reliable verdict.

Reason: `Some required evidence was unavailable.`

**Next step:** Resolve the issue shown in the reason or Diagnostics, then rerun the check.

## Inputs

- Requested base: `2fcba76555fe5dec0ccccc6b30e6dda584b288d2`
- Effective base: `2fcba76555fe5dec0ccccc6b30e6dda584b288d2`
- Head: `a59ba81be87f92e6b75067837da1e21d8f5dd15e`
- Image digest: `sha256:e2a31b399934e5ec66aa3eddd8b91f120d02b01e579da8345b7dd6c7bc4612d2`
- Lock digest: `sha256:ff764ab24eb63152b9b668d70cdf9e3f332cbfa4b0480e5dd285f4933652b40d`
- Command argv: `["python", "-m", "pytest", "-q", "tests"]`
- Limits: 600s, 2 CPUs, memory `2g`, 256 PIDs, tmpfs `64m`, 8388608 bytes per stream

## Changed paths

- `more_itertools/more.py`
- `tests/test_more.py`

## B/H/X totals

B shows what worked before the change. H runs the pull request’s tests on its code. X runs the original tests on the new code to catch bugs that weaker tests might miss.

- `B` attempt 0: executed=unavailable, passed=0, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - `invalid pytest evidence: invalid pytest evidence`
- `H` attempt 0: executed=unavailable, passed=0, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - `invalid pytest evidence: invalid pytest evidence`
- `X` attempt 0: executed=unavailable, passed=0, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - `invalid pytest evidence: invalid pytest evidence`

## Regressions

None recorded.

## New test failures

None recorded.

## How to rerun

From the original working directory, run one of these commands with the same reviewer files and Docker image.

Linux, macOS or WSL

~~~sh
specoracle pr --repo /home/soham/mi10 --base 2fcba76555fe5dec0ccccc6b30e6dda584b288d2 --head a59ba81be87f92e6b75067837da1e21d8f5dd15e --image sha256:e2a31b399934e5ec66aa3eddd8b91f120d02b01e579da8345b7dd6c7bc4612d2 --lock /home/soham/real10/validation/real-10/inputs/mi/requirements.lock --python 3.12 --test-path tests --trusted-author --report /home/soham/real10/validation/real-10/results/mi1392/run-1/report.md --expected-import more_itertools --harness /home/soham/real10/validation/real-10/inputs/mi/harness.py --seed 0
~~~

PowerShell

~~~powershell
& 'specoracle' 'pr' '--repo' '/home/soham/mi10' '--base' '2fcba76555fe5dec0ccccc6b30e6dda584b288d2' '--head' 'a59ba81be87f92e6b75067837da1e21d8f5dd15e' '--image' 'sha256:e2a31b399934e5ec66aa3eddd8b91f120d02b01e579da8345b7dd6c7bc4612d2' '--lock' '/home/soham/real10/validation/real-10/inputs/mi/requirements.lock' '--python' '3.12' '--test-path' 'tests' '--trusted-author' '--report' '/home/soham/real10/validation/real-10/results/mi1392/run-1/report.md' '--expected-import' 'more_itertools' '--harness' '/home/soham/real10/validation/real-10/inputs/mi/harness.py' '--seed' '0'
~~~

Replay argv: `["specoracle", "pr", "--repo", "/home/soham/mi10", "--base", "2fcba76555fe5dec0ccccc6b30e6dda584b288d2", "--head", "a59ba81be87f92e6b75067837da1e21d8f5dd15e", "--image", "sha256:e2a31b399934e5ec66aa3eddd8b91f120d02b01e579da8345b7dd6c7bc4612d2", "--lock", "/home/soham/real10/validation/real-10/inputs/mi/requirements.lock", "--python", "3.12", "--test-path", "tests", "--trusted-author", "--report", "/home/soham/real10/validation/real-10/results/mi1392/run-1/report.md", "--expected-import", "more_itertools", "--harness", "/home/soham/real10/validation/real-10/inputs/mi/harness.py", "--seed", "0"]`

## Pre-existing failures (PREEXISTING)

None recorded.

## Fixed failures (FIXED)

None recorded.

## Warnings

None recorded.

## Diagnostics

- `Harness skipped because the project run was incomplete.`

## Not checked

- `No reviewer harness comparison recorded.`
- `base: invalid pytest evidence: invalid pytest evidence`
- `cross: invalid pytest evidence: invalid pytest evidence`
- `head: invalid pytest evidence: invalid pytest evidence`

## Limitations

Evidence is process-reported by the project's pytest run; valid only for trusted authors.

Only selected tests and any recorded harness cases were evaluated. Untested behavior remains unknown.
