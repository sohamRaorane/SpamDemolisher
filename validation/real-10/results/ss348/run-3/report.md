# SpecOracle PR check

**Verdict:** INCOMPLETE

The check stopped before it could give a reliable verdict.

Reason: `Some required evidence was unavailable.`

**Next step:** Resolve the issue shown in the reason or Diagnostics, then rerun the check.

## Inputs

- Requested base: `d0e5402eb70f1885a1101a8fbec0102fd9523e63`
- Effective base: `d0e5402eb70f1885a1101a8fbec0102fd9523e63`
- Head: `331a67ab9f5838e6ae89dbe404b292691d9b9f9f`
- Image digest: `sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a`
- Lock digest: `sha256:aeb0a4dcc6bd6f70f5930a76aa1067894a64146c6055a873dc56162ca5bb1295`
- Command argv: `["python", "-m", "pytest", "-q", "tests"]`
- Limits: 600s, 2 CPUs, memory `2g`, 256 PIDs, tmpfs `64m`, 8388608 bytes per stream

## Changed paths

- `docs/src/dictionary/en-custom.txt`
- `docs/src/markdown/about/changelog.md`
- `soupsieve/css_match.py`
- `tests/test_level3/test_namespace.py`
- `tests/test_level4/test_dir.py`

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
specoracle pr --repo /home/soham/ss10 --base d0e5402eb70f1885a1101a8fbec0102fd9523e63 --head 331a67ab9f5838e6ae89dbe404b292691d9b9f9f --image sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a --lock /home/soham/real10/validation/real-10/inputs/ss/requirements.lock --python 3.12 --test-path tests --trusted-author --report /home/soham/real10/validation/real-10/results/ss348/run-3/report.md --expected-import soupsieve --harness /home/soham/real10/validation/real-10/inputs/ss/harness.py --seed 0
~~~

PowerShell

~~~powershell
& 'specoracle' 'pr' '--repo' '/home/soham/ss10' '--base' 'd0e5402eb70f1885a1101a8fbec0102fd9523e63' '--head' '331a67ab9f5838e6ae89dbe404b292691d9b9f9f' '--image' 'sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a' '--lock' '/home/soham/real10/validation/real-10/inputs/ss/requirements.lock' '--python' '3.12' '--test-path' 'tests' '--trusted-author' '--report' '/home/soham/real10/validation/real-10/results/ss348/run-3/report.md' '--expected-import' 'soupsieve' '--harness' '/home/soham/real10/validation/real-10/inputs/ss/harness.py' '--seed' '0'
~~~

Replay argv: `["specoracle", "pr", "--repo", "/home/soham/ss10", "--base", "d0e5402eb70f1885a1101a8fbec0102fd9523e63", "--head", "331a67ab9f5838e6ae89dbe404b292691d9b9f9f", "--image", "sha256:c3cb80ae4aee9a7ac1cf873c15af130109e8f914743d1769a8afc717eef0092a", "--lock", "/home/soham/real10/validation/real-10/inputs/ss/requirements.lock", "--python", "3.12", "--test-path", "tests", "--trusted-author", "--report", "/home/soham/real10/validation/real-10/results/ss348/run-3/report.md", "--expected-import", "soupsieve", "--harness", "/home/soham/real10/validation/real-10/inputs/ss/harness.py", "--seed", "0"]`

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
