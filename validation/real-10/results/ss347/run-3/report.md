# SpecOracle PR check

**Verdict:** INCOMPLETE

The check stopped before it could give a reliable verdict.

Reason: `Some required evidence was unavailable.`

**Next step:** Resolve the issue shown in the reason or Diagnostics, then rerun the check.

## Inputs

- Requested base: `b7bc7d78ae5db77335ca39cc164daffe10ae3d32`
- Effective base: `b7bc7d78ae5db77335ca39cc164daffe10ae3d32`
- Head: `ede6e95d744347318e5be6bcee0fbaff5e4b3f85`
- Image digest: `sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a`
- Lock digest: `sha256:aeb0a4dcc6bd6f70f5930a76aa1067894a64146c6055a873dc56162ca5bb1295`
- Command argv: `["python", "-m", "pytest", "-q", "tests"]`
- Limits: 600s, 2 CPUs, memory `2g`, 256 PIDs, tmpfs `64m`, 8388608 bytes per stream

## Changed paths

- `docs/src/markdown/about/changelog.md`
- `docs/src/markdown/about/development.md`
- `docs/src/markdown/selectors/pseudo-classes.md`
- `soupsieve/bidi.py`
- `soupsieve/css_match.py`
- `soupsieve/css_parser.py`
- `tests/test_level4/test_dir.py`
- `tools/gen_bidi.py`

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
specoracle pr --repo /home/soham/ss10 --base b7bc7d78ae5db77335ca39cc164daffe10ae3d32 --head ede6e95d744347318e5be6bcee0fbaff5e4b3f85 --image sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a --lock /home/soham/real10/validation/real-10/inputs/ss/requirements.lock --python 3.12 --test-path tests --trusted-author --report /home/soham/real10/validation/real-10/results/ss347/run-3/report.md --expected-import soupsieve --harness /home/soham/real10/validation/real-10/inputs/ss/harness.py --seed 0
~~~

PowerShell

~~~powershell
& 'specoracle' 'pr' '--repo' '/home/soham/ss10' '--base' 'b7bc7d78ae5db77335ca39cc164daffe10ae3d32' '--head' 'ede6e95d744347318e5be6bcee0fbaff5e4b3f85' '--image' 'sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a' '--lock' '/home/soham/real10/validation/real-10/inputs/ss/requirements.lock' '--python' '3.12' '--test-path' 'tests' '--trusted-author' '--report' '/home/soham/real10/validation/real-10/results/ss347/run-3/report.md' '--expected-import' 'soupsieve' '--harness' '/home/soham/real10/validation/real-10/inputs/ss/harness.py' '--seed' '0'
~~~

Replay argv: `["specoracle", "pr", "--repo", "/home/soham/ss10", "--base", "b7bc7d78ae5db77335ca39cc164daffe10ae3d32", "--head", "ede6e95d744347318e5be6bcee0fbaff5e4b3f85", "--image", "sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a", "--lock", "/home/soham/real10/validation/real-10/inputs/ss/requirements.lock", "--python", "3.12", "--test-path", "tests", "--trusted-author", "--report", "/home/soham/real10/validation/real-10/results/ss347/run-3/report.md", "--expected-import", "soupsieve", "--harness", "/home/soham/real10/validation/real-10/inputs/ss/harness.py", "--seed", "0"]`

## Pre-existing failures (PREEXISTING)

None recorded.

## Fixed failures (FIXED)

None recorded.

## Warnings

None recorded.

## Diagnostics

- `Harness skipped because the project run was incomplete.`
- `Non-Python changes are covered only through observed test behavior.`

## Not checked

- `No reviewer harness comparison recorded.`
- `base: invalid pytest evidence: invalid pytest evidence`
- `cross: invalid pytest evidence: invalid pytest evidence`
- `head: invalid pytest evidence: invalid pytest evidence`

## Limitations

Evidence is process-reported by the project's pytest run; valid only for trusted authors.

Only selected tests and any recorded harness cases were evaluated. Untested behavior remains unknown.
