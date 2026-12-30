# WP10 runbook, PR support and resume rating

This runbook is the controlled release check for the current SpecOracle candidate. It is based on WP1–WP9 and the observed implementation. Complete the steps in order.

## Instructions for Codex

Read `AGENTS.md` and this runbook. Execute WP10 one step at a time. Stop at the end of each step, show evidence, and wait for the user's `proceed`. Do not change `src/` during WP10. If the tool has a bug, record it and stop. Never edit a frozen file, delete or replace a result, or claim a command passed without its recorded exit code. Do not push, merge, or set a `passes` field.

### Hard rules

1. Freeze first and run second. Commit the manifest and input files before any target PR run.
2. Use one tool commit and one image ID for every run of a PR.
3. Keep all 15 results, including crashes and timeouts.
4. Never change expected truth after the first run. If truth is wrong, void and preserve the round.
5. Any source change ends the round. A new candidate requires new PR inputs and a new freeze.
6. Label planted bugs as `planted`, never historical.
7. Write and hash every reviewer harness before the first run.

### Evidence folders

```text
validation/
  frozen.json
  frozen.sha256
  inputs/<pr-id>/requirements.lock
  inputs/<pr-id>/Dockerfile
  inputs/<pr-id>/harness.py
  inputs/<pr-id>/truth.md
  results/<pr-id>/run-{1,2,3}/{report.md,stdout.txt,stderr.txt,meta.json}
  summary.md
```

Add `validation/** -text` to `.gitattributes` before freezing. Clone target repositories outside SpecOracle with full history.

## Step 0: preflight, no target PR runs

Record tool SHA, clean/dirty Git status, OS, Python, Docker version and image inventory. Run `specoracle pr --help`. Read the parser, `_run_pr`, `run_differential`, report writer and verdict reducer. Confirm actual flags, exit codes, verdicts, timeout defaults, report fields, and B/H/X behavior against this document. Stop and ask if they differ.

Create a fresh clone of the exact candidate in a new folder and a new virtual environment. Run the complete gate:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e . -r requirements.txt ruff==0.17.8 mypy==2.5.0
python -c "import specoracle; print(specoracle.__file__)"
python -m pytest -q -rs
ruff check src tests
ruff format --check src tests
python -m mypy src
python -m mypy --platform win32 src
python -m compileall -q src
git diff --check
```

Require exit 0 and zero skips mentioning Docker. List each other skip and reason. Run in WSL2 or Linux.

The current intended mapping is `PASS` 0, `FAIL` 1, `INCOMPLETE` 2, `WARN` 3, and `NOT CHECKED` 4. Verify this mapping against the code.

## Step 1: choose five PRs

| ID | Candidate | Expected |
|---|---|---|
| P1 | HTTPX #4002 refactor, if same-repository trust is verifiable | PASS, or predeclared WARN with reason |
| P2 | Good `src/`-layout change | PASS |
| P3 | Existing test fails on head | FAIL |
| P4 | Head adds a failing test | FAIL |
| P5 | PR weakens a test to hide a bug | WARN naming changed expectation |

The checker can find only behavior exposed by base tests, head tests, or the frozen harness. A bug that every check misses can produce PASS. Planted examples in an owned repository are allowed and must be labeled. Verify each candidate's head repository matches the base repository and author is owner/collaborator. Record how this was verified. Do not use a candidate whose trust cannot be verified. HTTPX #4002's origin is currently unverified. If it is a fork, replace it and preserve it as a separately labeled extra.

Do not run candidates before freeze. Image building is allowed. An unrelated commit may be used to test an image, with that test recorded separately.

## Step 2: prepare immutable inputs

For each selected PR record full 40-character base/head SHAs, with base an ancestor of head. Dependencies must not change. Build the lock from base. Build the image from a directory containing only the reviewed Dockerfile and lock, using wheels only. Record the image ID (not tag), lock hash, label, Python version, test selection, roots and import names. Write `truth.md` with source of truth and expected failing IDs. Hash each harness before first run.

## Step 3: freeze before running

Use this manifest shape and replace every placeholder:

```json
{
  "schema": 1,
  "tool_sha": "<40 hex>",
  "thresholds": {
    "completed_prs_min": 4,
    "known_bug_detected": "all",
    "good_pr_fail_max": 0,
    "repeat_agreement": "3 of 3 for every PR"
  },
  "prs": [{
    "id": "P3", "repo": "<url>", "base": "<sha>", "head": "<sha>",
    "trust_basis": "<verification>", "origin": "planted",
    "lock_sha256": "<hex>", "image_id": "sha256:<hex>", "python": "3.12",
    "test_paths": ["tests"], "source_roots": [], "expected_imports": ["pkg"],
    "harness_sha256": null, "timeout_s": 600,
    "expected_verdict": "FAIL", "expected_evidence": ["tests/test_rule.py::test_boundary"]
  }]
}
```

The user must approve thresholds before hash. Validate five distinct PRs, at least two known bugs, and complete non-placeholder fields. Completed means PASS, FAIL, or WARN. Sort the manifest, calculate SHA-256, then commit `validation/frozen.json`, `validation/frozen.sha256`, and `validation/inputs/`. Record that commit as `FREEZE_COMMIT`. No target run before this commit.

## Step 4: run exactly three times per PR

A runner script may be added before freeze and tested on fake results. For every run verify the manifest hash, that source at `tool_sha` is unchanged, and all input hashes and image IDs. Abort before running on any mismatch. Abort if the result directory exists.

Run the exact frozen command with a distinct external report path and an outer timeout longer than the tool timeout. Save report, stdout, stderr, actual exit code, start time, duration, and container list in `results/<id>/run-n/`. If no report exists, retain logs and mark `NO_REPORT`. Record and then remove leftover containers. Continue later runs after failures. If the host fails, keep that run and cause, then use `run-n-extra`; never replace the original result.

## Step 5: compare the results

Normalize reports by removing timestamps, durations, temp paths, container names and random markers. Keep verdict, exit code, SHAs, image ID, sorted test outcomes, warnings and unchecked paths. For every PR, record whether all three normalized results agree, exit matches verdict, expected evidence is in the right category, and actual verdict matches frozen truth.

A FAIL for a timeout, import error or other wrong cause is not bug detection. If runs differ, inspect and classify the discrepancy, and count that PR as missing repeat agreement.

## Step 6: summary and release decision

`summary.md` must show all five PRs, all 15 runs, expected and actual results, threshold denominators, misses, false alarms, incomplete causes and planted bug count. Update root README and `docs/handoff.md` with actual counts, commands, exits, `FREEZE_COMMIT`, and unverified items. Get an independent review that checks hashes, all 15 results and every summary claim against evidence files.

Release passes only if the full gate has zero Docker skips, WP1 behavior is demonstrated on the intended main revision, all 15 results are present, all verdicts are stable, every known bug is detected for its expected reason, there are no false FAIL results, and no evidence is unexplained. A blocked run remains recorded. Re-freeze a changed candidate and keep the prior round. Five PRs are a smoke test. The later readiness gate is ten or more PRs from two repositories, three runs each, at least seven completed, all known bugs caught, and no false FAIL.

## Edge cases and stop conditions

| Case | Action |
|---|---|
| Shallow clone missing base | Fetch full history before freeze. |
| Rebase or force-push | Use frozen SHAs only. |
| Squash merge | Freeze PR base/head, not merge commit. |
| Base is not ancestor | Select and record a reviewed merge base before freeze. |
| Wheels-only image cannot be built | Replace PR before freeze. |
| Image lock label mismatch | INCOMPLETE; fix before freeze. |
| Network-requiring tests | Compare errors on both revisions and classify environment failures. |
| External Postgres, Redis, Kafka or service required | Tests may fail or skip; disclose this. |
| Native extension or generated version file required | INCOMPLETE. |
| Symlink or submodule | NOT CHECKED. |
| Size, time, memory or output cap exceeded | INCOMPLETE or NOT CHECKED as implemented. |
| Behavior has no test or harness | It may incorrectly look fine. |
| Zero collected/executed tests | Never PASS. |
| Truncated output | INCOMPLETE. |
| Harness IDs differ | INCOMPLETE; fix only before freeze. |
| Docker disk full | Keep host failure result and cause. |
| Secret appears in output | Stop and do not commit logs. |
| Good PR returns FAIL | Preserve it and fail release. |

Stop immediately on hash mismatch, changed tool source, existing result directory, unverifiable trust, PASS with no executed tests, or the same preparation failure twice.

## PR support guide

| Requirement | If absent |
|---|---|
| Same repository and trusted author | Unsupported. Do not run. |
| Python and pytest tests | NOT CHECKED. |
| Full committed base/head SHAs | Reject or require a reviewed effective merge base. |
| Flat or `src/` layout and known imports | INCOMPLETE. |
| Reviewed lock with matching image label | INCOMPLETE. |
| Unchanged dependency meaning | INCOMPLETE pending a newly approved environment. |
| Python matches the image | INCOMPLETE. |
| Tests work offline | Network tests may show pre-existing errors. |
| No external service requirement | Tests may fail or skip. |
| No native extension or generated version requirement | INCOMPLETE. |
| No symlink or submodule | NOT CHECKED. |
| Within bounded resource limits | INCOMPLETE or NOT CHECKED. |
| Behavior is exposed by tests or a reviewer harness | Bug may be missed. |

## Worked example: a difficult refactor

A PR splits pricing into modules and adds coupons. It uses `src/`, dataclasses, `Decimal`, fixtures, parametrized tests, an async API test and SQLite under `tmp_path`. It can be checked if the lock contains the plugins and the tests run offline.

Rule: delivery is free if the post-discount amount is at least ₹500, otherwise it costs ₹40. Base computes `payable = subtotal - discount` and passes payable to the shipping calculation. Head mistakenly calls `shipping_fee(subtotal)`. A base test with a ₹540 order and 10% coupon expects ₹526.00.

| Variant | B | H | X | Verdict |
|---|---|---|---|---|
| Test unchanged | Pass | Fail | Fail | FAIL |
| PR changes expected total to ₹486 | Pass | Pass | Fail | WARN, expectation changed |
| No test covers coupon near threshold | Pass | Pass | Pass | PASS, bug missed |

A reviewer harness with ₹540/10%, ₹499.99, ₹500 and ₹500.01 could expose the behavior difference and yield WARN. The tool does not generate that harness from the ticket. If refactor renames the function, base imports may fail. That means comparison is incomplete evidence, not proof of a product bug.

## After WP10 and resume rating

WP10 is readiness validation for the current narrow product. If it passes, describe it as an early local checker for trusted Python PRs with stated limits. It does not make the product universal.

| Product stage | Gate before advancing |
|---|---|
| 1. Proof of need | Study real PRs, testable task frequency and team interest. |
| 2. Any PR | Account for every changed file. No silent ignore or wrong PASS. |
| 3. Live test generation | Catch real bugs while measuring false alarms. |
| 4. Easy install | A new user can set it up without help. |
| 5. Pilot | Three to five teams keep it enabled after a month. |
| 6. APIs and databases | Each adapter passes a good case and catches a known bug. |
| 7. Paid product and Java | Meet separately approved billing and Java/Spring criteria. |

The wide readiness gate requires at least ten PRs, two repositories and three runs per PR before claiming more than a smoke test. These later stages do not block putting the current project on a resume if its actual limits and numbers are stated.

Resume rating is an opinion, not a measurement: current WP1–WP9 with no frozen results 7/10; WP10 passes 8/10; stages 1–3 have real numbers 9/10; stages 4–5 with teams still using the product 9.5/10; stages 6–7 add product value without a large further resume score increase. Be prepared to explain why process-reported evidence assumes trusted authors, why base tests run on head, how Docker isolation works, what a missing test misses, and what coding agents wrote.

Use only verified numbers in a resume:

- Built a Python PR checker comparing base and head test behavior in a network-isolated Docker sandbox.
- Validated on `<N>` frozen PRs with `<R>` runs each: detected `<X>/<Y>` known or planted bugs and had `<Z>` false failures.
- Added evidence-based verdicts for unsupported and incomplete checks.
