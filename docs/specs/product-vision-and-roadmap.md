# SpecOracle product vision and roadmap

This is the user's product direction for work after the current implementation. Read it in every new implementation or planning thread alongside [AGENTS.md](../../AGENTS.md) and the current [handoff](../handoff.md).

**Status:** Product vision and future plan. It is not a claim that the described features are implemented, and it does not change existing milestone acceptance criteria. The user's roadmap numbering is the product roadmap and supersedes earlier draft phase numbering when planning future product work. Existing task records still describe the implementation currently in progress.

## Vision

**Does this pull request do what was asked? SpecOracle checks, and shows you the proof.**

SpecOracle addresses the gap between code that looks right or passes its tests and code that actually satisfies the task. Tests written by the same AI that wrote the code can share the same misunderstanding. SpecOracle aims to write tests from the task description without looking at implementation bodies, then run those tests against the code and provide a small reproducible test for a possible mismatch.

The product promises:

1. Every pull request gets an honest answer: checked, partly checked, or not checked.
2. Unchecked code is never described as safe.
3. Every reported problem comes with evidence.

## Planned review flow

1. A pull request opens on GitHub.
2. SpecOracle sorts changes into behavior changes and changes that do not affect behavior.
3. It reads the task from the linked GitHub issue.
4. It lists testable rules from the task.
5. It writes tests for each rule from the task and public function names, without reading function bodies.
6. It runs tests safely on old and new code.
7. It checks whether the pull request's own tests catch small mistakes planted in changed code.
8. It posts one result comment with the evidence.

Old-versus-new results are evidence rather than an automatic verdict:

| Old code | New code | Interpretation |
| --- | --- | --- |
| Fails | Passes | The change may satisfy the rule |
| Fails | Fails | The rule may still be missing |
| Passes | Fails | The change may have caused a regression |
| Passes | Passes | This test does not establish whether the change matters |

An AI-generated test can be wrong. A mismatch is a possible mismatch for a person to judge, supported by a runnable test.

## Planned pull request coverage

| Change type | Intended behavior |
| --- | --- |
| Python logic with a clear task | Generate and run tests |
| Python logic without a clear task | Check existing tests where possible and report that the task is unclear |
| Tests only | Assess whether the tests catch mistakes, where possible |
| Documents, images, comments | Skip and state why |
| Settings, dependencies, CI, MCP configuration | Do not execute as behavior tests; flag for human review |
| Other languages or unsupported setup | Say not supported yet |
| Mixed changes | Check supported parts and list what was not checked |

Skipped does not mean safe; it means SpecOracle did not check that change.

## Intended result vocabulary

| Result | Meaning |
| --- | --- |
| **PASS** | The rules that could be tested passed |
| **WARN** | Tests are weak or rules are unclear |
| **FAIL** | A repeatable test contradicts a rule |
| **NOT CHECKED** | Skipped or unsupported, with the reason |
| **INCOMPLETE** | Something stopped the check before it finished |

An example of the intended product comment is:

```text
SpecOracle: FAIL

Rule: "Orders above ₹500 get free delivery"
Possible mismatch: an order of ₹501 was charged ₹40.
Run it yourself: pytest specoracle_tests/test_delivery.py

Existing tests: missed 1 of 4 planted mistakes
Not checked: config/settings.yaml (needs human review)
```

## Current capability statement

The product is early stage. The prototype currently supports a narrow kind of Python function, one target function, saved test plans, isolated Docker execution, comparison-sign mutation testing, and Markdown reports. The current GitHub flow is built for one demo. It is not currently a universal PR reviewer, live general-purpose test generator, multi-language product, or paid service.

## Product roadmap after Phase 7

This is the user's product roadmap. Its stage numbers are distinct from the implementation-phase numbering in older roadmap drafts.

| Stage | Goal | Done when |
| --- | --- | --- |
| 0. Stable base | Finish and verify current work | All tests pass and a fresh review finds no serious problem |
| 1. Proof of need | Study real pull requests and talk to teams | The team understands how many PRs have a testable task and whether teams want the product |
| 2. Any pull request | Sort changes and report honestly | No PR is silently ignored or wrongly passed |
| 3. Real Python functions | Generate tests live with AI and check all changed functions | Real bugs are caught with few false alarms |
| 4. Easy install | Make GitHub setup straightforward | A new user can set it up without help |
| 5. Pilot | Run with 3 to 5 teams | Teams keep it enabled |
| 6. APIs and databases | Add temporary test environments | Each adapter passes a good example and catches a known bug |
| 7. Paid product and Java | Add billing, support, and Spring Boot | Paid product and Java goals are demonstrated against approved acceptance criteria |

The roadmap's stage 7 is a product target, not a promise that billing or Java support already exists. Each stage must meet its gate before the next begins.

## First users

Small teams using Python, pytest, GitHub, and AI coding tools.

## Planned safety properties

- Run the checker in the customer's own GitHub Actions and on their machines.
- Let customers use their own AI key; task text and function descriptions go to their chosen AI provider.
- Run code under test without network access and with time and memory limits.
- Never pass the comment-writing key to code under test.
- Read task text from the issue, not from files the PR can edit.
- Do not expose secrets to pull requests from outside forks.

## Product boundaries and success measures

SpecOracle does not prove code has no bugs, replace human review, act as a style or security scanner, or make vague tasks testable.

Measure success by real bugs caught, false alarms, the share of PRs that can actually be checked, time and AI cost per PR, and teams still using the product after a month.

## Scope rule for future threads

Treat the product roadmap above as intended direction, not automatic authorization to implement every future stage. Keep current work within the user's currently approved phase and task. For every PR, report checked, partially checked, unsupported, skipped, and incomplete areas honestly. Do not hard-code the current demo case as a universal product capability. Expand supported cases through explicit adapters and acceptance evidence.
