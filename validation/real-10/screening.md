# Ten historical PRs — screening record

The [candidate list](candidates.json) records the original GitHub base and head, role, repository, task link and changed paths for each candidate. This is a draft. No candidate tests or harnesses have run. The earlier five-case smoke test remains separate.

| Repository | PRs | Same-repository author |
|---|---|---|
| more-itertools/more-itertools | 1383, 1392, 1393 | bbayles, collaborator |
| facelessuser/soupsieve | 306, 310, 316, 347, 348, 349, 360 | facelessuser, owner |

The selection deliberately includes related changes. The cases are not independent or representative. GitHub's closed PR list supplied the recorded metadata. Both external clones reported full history. For each pair, Git confirmed ancestry and the committed trees contained no symlinks or submodules. The tool's static preflight accepted all ten pairs with no dependency drift. Its changed paths matched the Git diff in all ten cases. These checks exited 0. All seven Soup Sieve cases include non-Python changes that can only be assessed indirectly.

## Historical evidence to verify before scoring

- [SequenceView change](https://github.com/more-itertools/more-itertools/pull/1383) — [the regression report](https://github.com/more-itertools/more-itertools/pull/1389) identifies broken slicing of strings and ranges. [The revert](https://github.com/more-itertools/more-itertools/pull/1392) names the original PR.
- [Recursion rewrite](https://github.com/facelessuser/soupsieve/pull/306) — [the subsequent fix](https://github.com/facelessuser/soupsieve/pull/310) attributes missing-attribute behavior to recursion removal. Check the exact introducing diff against [issue 309](https://github.com/facelessuser/soupsieve/issues/309) before labeling it.

## Before the first scored run

1. Confirm each behavior from the task and subsequent history. Merged status alone does not establish correctness. Keep bug cases even if existing tests miss them.
2. Prepare base-derived hashed locks, immutable images, test selections, expected imports and reviewer harnesses. The PR report lists unexecuted changed lines through the optional comparison. A harness difference alone gives WARN. It cannot satisfy the FAIL requirement for a known regression.
3. Freeze the inputs, truth, evidence IDs, thresholds and manifest hash in this directory before running. Keep the original WP10 manifest intact.
4. Retain three runs per PR. Apply the [readiness gate](../../README.md#readiness-gate) with at least seven completed cases, all known introductions reported FAIL, no false FAIL, repeat agreement and changed-line evidence. Publish misses, incomplete checks and manual effort.
