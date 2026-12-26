# Stage 2: Any pull request — change scope and honest coverage

**Plan status:** Approved by GPT-6.2-Sol medium on 2026-12-26. Stage 1's research recommendation remains `revise`; proceeding with Stage 2 is explicitly authorized by the user and does not pass or revise that earlier gate.

## Problem

The current `specoracle check` evaluates a selected Python implementation and test input. It does not inventory every path in the PR, so documentation, settings, dependencies, CI, test-only files, other languages, deletions, or extra Python files can be absent from its report. A passing selected-target result can be mistaken for a pass on the whole PR.

Stage 2 must account for every committed path changed by a PR and show which changes were checked, unverified, require human review, are unsupported, or could not be classified. An incomplete inventory or untested behavior must never be shown as a whole-PR `PASS`.

## Users

Small Python teams using pytest, GitHub, and AI coding tools; reviewers who need to see exactly which parts of a PR SpecOracle checked.

## In scope

- Build a deterministic file-change inventory from the merge base of `--base` and `--head` through the committed head. Ignore working-tree-only files.
- Preserve each change kind, Git object modes, and old/new paths for additions, modifications, deletions, renames, copies, and type/mode changes. Parse raw NUL-delimited Git output as bytes. Keep raw path identity internally and render escaped JSON-style path strings so tabs, newlines, Unicode, Markdown punctuation, and invalid byte sequences remain distinct and visible.
- Classify every changed endpoint with deterministic, documented path rules into Python behavior, Python tests, configuration/dependencies/CI/MCP, documentation, non-code assets, other-language code, special Git objects, or unknown. Classification is a routing hint, not a semantic proof; comments-only Python edits remain Python changes.
- Use a fixed priority: configuration/dependency/CI/MCP first; then Python tests; Python behavior; documentation candidates; raster asset candidates; known other-language source; unknown. A path cannot fall through to a documentation or asset category when a higher-priority rule matches. Documentation and asset classification is routing only: Stage 2 cannot prove these paths are not runtime inputs, so they remain unverified and block PR-wide `PASS`.
- Classify both old and new endpoints of renames and carry the more restrictive disposition forward. A deletion is classified by its old path. For a detected copy, retain source and destination as provenance but count only the destination as changed; an undetected copy is still an added destination and cannot disappear from the inventory. Detect Git mode changes. Symlinks, gitlinks/submodules, and other non-regular objects are explicit human-review/unsupported items and block `PASS`.
- Add `specoracle scope` to write a standalone Markdown inventory. It does no model calls and executes no PR code. Its top-level result is always `NOT CHECKED` for behavior, with the inventory completion state reported separately; it must never emit `PASS`.
- Make the complete inventory a prerequisite in legacy, replay, and live `check` modes. Resolve requested base/head refs and merge base once, record all three SHAs, and use that exact range for inventory and extraction. Preserve inventory evidence through Docker preflight, target selection, model, and execution failures; write a protected-path-safe `INCOMPLETE` report when a report path is safe to write.
- Add the complete inventory and per-path disposition to normal `specoracle check` reports. Separate the selected target's evidence from the PR-wide result. List every changed endpoint and explain skipped, untested, human-review, unsupported, and unknown items.
- Require positive accounting before a behavior path is called covered: every changed hunk/line and changed or deleted public callable must map to the supported selected evidence. Module-level, private/unattributed changes, unsupported constructs, extra changed callables, and deletions without evidence remain uncovered. If current checker evidence cannot establish that accounting, retain its target verdict but cap the PR result at `WARN` when usable evidence exists; never infer full-file or whole-PR coverage from one passing function.
- Reconcile coverage against both old-side and new-side ranges for every changed hunk. Replacements can remove behavior outside the selected target even when all added lines are inside it. Missing, binary, transformed, or unparseable patch evidence is uncovered. Invoke Git with explicit `--ignore-submodules=none` for inventory and patch reads, and `--no-ext-diff`, `--no-textconv`, and `--submodule=short` for patch reads. Neutralize system/global Git config and external diff environment overrides for those subprocesses. Inventory and coverage must derive from the same resolved commits.
- Aggregate results with this precedence and exit mapping:

  | Condition | Visible PR result | Exit |
  | --- | --- | ---: |
  | Inventory or required check execution did not complete | `INCOMPLETE` | 1 |
  | Completed supported evidence confirms a repeatable mismatch | `FAIL` | 1 |
  | No supported production behavior was checked, including tests-only/docs-only/unsupported-only PRs | `NOT CHECKED` | 2 |
  | Usable target evidence exists but coverage has gaps, or any human-review/unsupported/unknown/documentation/asset/test-only item remains unverified, or target evidence is `WARN` | `WARN` | 2 |
  | All changed behavior-bearing paths are positively accounted for and checked, target evidence passes, and no other changed path remains unverified (the initial version has no automatic documentation or asset skips) | `PASS` | 0 |

  Preserve any confirmed mismatch in the report if a later required stage makes the final result `INCOMPLETE`. `scope` returns `NOT CHECKED` with exit 2 after a complete inventory and `INCOMPLETE` with exit 1 when inventory fails.
- Define an eligible production target as a changed regular-file `.py` head endpoint classified as `python_behavior`; it must not be a test path, `.pyi` stub, configuration path, or deleted-only endpoint. Deletion-only, stub-only, tests-only, and configuration-only changes have no eligible target and return `NOT CHECKED` with exit 2 and no Docker/model call unless inventory itself fails. If an eligible endpoint exists but the requested selected implementation is unchanged or is not one of the eligible endpoints, target selection fails with `INCOMPLETE` and exit 1 before Docker/model work; evidence from an unchanged or ineligible selection cannot contribute to PR `FAIL`. For an eligible selected path, inability to resolve the requested target is `INCOMPLETE`. Usable target evidence means the existing checker completed its required stages and returned `PASS`, `FAIL`, or `WARN`; a target `FAIL` produces PR `FAIL` only when its evidence completed against an eligible changed endpoint, while a target `WARN` can produce only PR `WARN`. A changed Python test file is unverified behavior/test-quality work and blocks PR `PASS` even when a production target passes.
- Keep tests-only PRs `NOT CHECKED` for behavior unless a supported production behavior target is actually included and checked. A test-file change alone is not proof that tests are effective.
- State reasons directly: documentation and assets are categorized but unverified because they may be runtime inputs; configuration/dependency/CI/MCP changes require human review; other-language and unknown changes are not checked. None of these categories is an automatic non-behavioral skip in Stage 2.
- Keep PR source and generated tests inside the existing restricted Docker execution path. The scope inventory itself reads Git metadata and does not import or execute PR code.

## Out of scope

- General live test generation for every Python function; Stage 3 owns expanded real-function coverage.
- Executing other languages, configuration, dependency installers, CI workflows, MCP servers, or code from PRs outside the existing sandbox.
- Inferring behavior semantics from comments, filenames, or model output; model-assisted file labels; network access during classification.
- GitHub webhooks, posting comments/checks, authentication or credential changes, new dependencies, UI, billing, or changing existing milestone `passes` fields.
- Claiming all PR behavior is supported. A path can be fully inventoried and explicitly `NOT CHECKED` or `UNSUPPORTED`.

## Design

Use a small typed change-record model with old path, new path, Git change kind, old/new modes, deterministic endpoint categories, and coverage disposition/reason. Resolve refs and merge base once and pass the exact immutable SHA range to both inventory and existing extraction. Pin inventory to `git -c core.quotePath=true -c diff.interHunkContext=0 -c diff.suppressBlankEmpty=false diff --raw -z --no-abbrev --find-renames=50% --find-copies=50% --find-copies-harder -l0 --no-ext-diff --no-textconv --ignore-submodules=none BASE HEAD --`; parse raw NUL-delimited metadata and fail closed on malformed output. Pin patch coverage to `git -c core.quotePath=true -c diff.interHunkContext=0 -c diff.suppressBlankEmpty=false diff --patch --no-color --no-prefix --full-index --binary --find-renames=50% --find-copies=50% --find-copies-harder -l0 --no-ext-diff --no-textconv --submodule=short --ignore-submodules=none --diff-algorithm=myers --no-indent-heuristic --inter-hunk-context=0 --unified=0 BASE HEAD --`. These commands pin output quoting, prefixes, similarity/candidate limits, patch algorithm and context, and ignore behavior independent of local Git settings; also clear external diff/textconv environment overrides and neutralize system/global Git config. Match patch records to inventory records by decoded raw old/new paths and status; if records do not agree exactly, treat patch coverage as unavailable and block `PASS`. Binary, transformed, or unparseable patch evidence is uncovered. If Git cannot classify a copy, keep its destination as an added path.

Use one classifier for both `scope` and `check` reports. There are no automatic documentation or asset skips: all documentation and asset candidates remain unverified because they may be runtime inputs, and they block PR-wide `PASS`. Generic text and raster-image paths outside the candidate classification rules remain unknown and also block `PASS`. Configuration/dependency/CI/MCP recognition takes precedence over test/docs/assets rules. Preserve both rename endpoints, classify deletions from the old path, and expose file-type/mode changes instead of treating them as ordinary files.

| Priority | Category | Deterministic first-version rule |
| ---: | --- | --- |
| 1 | `configuration_review` | Any path under `.github/`, `.gitlab/`, `.circleci/`, `.devcontainer/`, `.mcp/`, `mcp/`, or `config/`; basename `.mcp.json`, `pyproject.toml`, `setup.py`, `setup.cfg`, `tox.ini`, `pytest.ini`, `mypy.ini`, `.pre-commit-config.yaml`, `Dockerfile*`, `compose*.yaml/yml`, `Pipfile*`, `poetry.lock`, `uv.lock`, `pdm.lock`, `package.json` or its lockfiles; `requirements*.txt` or `constraints*.txt`; or suffix `.toml`, `.yaml`, `.yml`, `.json`, `.ini`, `.cfg`. This category always requires human review and is never executed by scope. |
| 2 | `python_tests` | A `.py` or `.pyi` path matching the existing `is_test_path` rule, unless priority 1 matched. A test-only change does not establish behavior or test quality by itself. |
| 3 | `python_behavior` | A remaining `.py` or `.pyi` path. Comments-only and module-level changes remain here. |
| 4 | `documentation_candidate` | Markdown/reStructuredText/AsciiDoc/plain-text files only under explicit documentation directories (`docs/`, `documentation/`) or exact root names: `README`, `README.md`, `README.rst`, `README.adoc`, `CHANGELOG`, `CHANGELOG.md`, `CHANGELOG.rst`, `CHANGELOG.adoc`, `CONTRIBUTING`, `CONTRIBUTING.md`, `CONTRIBUTING.rst`, `CONTRIBUTING.adoc`, `LICENSE`, `LICENSE.txt`, or `LICENSE.md`. Prefix lookalikes such as `README-runtime.txt` remain unknown. This category is unverified and blocks `PASS`, because these files may be runtime inputs. |
| 5 | `asset_candidate` | Raster images `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, and `.ico` only under the explicit documentation directories above. Raster images elsewhere are unknown because they may be runtime inputs. All asset candidates remain unverified and block `PASS`; other binary/asset extensions are not presumed safe. |
| 6 | `other_language_unsupported` | Known source/script extensions outside Python, including JavaScript/TypeScript, Java/Kotlin/Swift, C/C++/C#, Go, Rust, Ruby, PHP, Scala, and SQL. Report unsupported; do not execute. |
| 7 | `unknown` | Any remaining path or object type. Keep visible and block `PASS`. |

For a rename, apply this table independently to the old and new path and combine dispositions using the more restrictive endpoint. For a copy, source is provenance and destination is the only changed endpoint. For symlink/gitlink or any change between Git object modes, report a `special_object`/`mode_change` disposition that requires human review and blocks `PASS`, regardless of extension.

`scope` is an inventory command, not a behavioral verdict. A completed inventory always says behavior `NOT CHECKED`; it cannot say `PASS`. `check` retains its current target evidence, but its top-level status is the PR-wide result. The PR-wide result is derived from every inventory item, actual selected target/test paths, changed hunks, and changed/deleted callables. Non-behavioral skips do not become evidence that runtime behavior is safe. Any untested Python behavior, configuration requiring human review, special Git object, unsupported language, unknown path, or uncovered deletion prevents whole-PR `PASS`.

Reports must include requested and resolved base/head commits, resolved merge-base commit, inventory completion, total changed endpoints, category/disposition counts, target evidence, PR-wide status, and a row for every changed endpoint with its reason. Compute the PR status once in a shared result object; both the renderer and process exit must consume that exact value. Treat all repository-controlled paths, ticket text, and other untrusted text as inert escaped text or code blocks throughout Markdown, including headings, code-fence delimiters, and table structure. `scope` and every `check` mode, including legacy and failure paths, must use the existing protected, atomic report writer. Before inventory or any possible failure report, every mode must resolve and protect the actual Git directory, common directory, and checkout `.git` entry (file or directory, including linked-worktree pointer files), reject destinations inside or aliasing any of them, and reject destinations that alias any tracked file at resolved base or head. In addition, legacy protects selected implementation, tests, ticket, and plan paths; live/replay protect selected implementation/tests plus local ticket, approved plan, and optional requirement-map paths. Establish the complete protected set and validate the destination before inventory, Docker, model, or execution; if that cannot be done, fail without writing a report. Early failure must leave all protected inputs and any rejected report destination unchanged. Empty diffs produce `NOT CHECKED` with an explicit no-change reason. Invalid refs, no merge base, malformed Git output, or inventory failures produce `INCOMPLETE` and a nonzero exit; no partial inventory can produce `PASS`.

Run inventory before Docker image resolution or generation in every `check` mode. A complete inventory with no eligible production behavior produces `NOT CHECKED` without a Docker or model call. If a later target selection or required stage fails, retain and render the completed inventory as `INCOMPLETE`. Only write reports after the existing report-path checks succeed; preserve those path protections. Do not pass inventory, file bodies, or scope labels to test-plan generation; preserve the current ticket/interface payload allowlist.

## Failure cases

- Invalid refs, no merge base, Git timeout/error, malformed status/path records, or unreadable metadata: `INCOMPLETE`, nonzero exit, and no claim that all files were accounted for.
- Rename/delete/type change: retain the old and new paths as applicable; never drop the removed path because it has no head blob.
- Mixed Python, tests, docs, config, assets, and unsupported files: report every path; a completed mismatch in an eligible target is `FAIL`; with usable passing target evidence any remaining test/config/unsupported/unknown/documentation/asset or otherwise blocking item forces PR `WARN` regardless of how fully the supported slice was checked; without usable target evidence report `NOT CHECKED`, and incomplete required execution is `INCOMPLETE`.
- Tests-only or docs-only PR: show the inventory and explicitly report `NOT CHECKED` for behavior.
- Unknown extension or path: include the path as unknown and block `PASS`.
- Empty diff: report `NOT CHECKED`, not `PASS`.
- A narrow target check passes while another behavior-bearing path is not covered: retain the target evidence but aggregate the PR result as `WARN`/partly checked.
- One selected function passes while the same file also changes another function, a deleted callable, a private helper, module-level behavior, or an unattributed hunk: retain selected-target evidence but do not mark the file/PR fully covered.
- Rename crosses from Python/configuration into documentation/assets, or a symlink/gitlink/mode change is present: report both endpoints/type and carry the blocking disposition; do not downgrade it to a safe skip.
- A production Python target passes alongside a changed test file, runtime template/text file, or raster asset outside the documentation allowlist: retain target evidence but report `WARN` because the remaining change is unverified.
- An eligible changed implementation exists but `--implementation` selects an unchanged or configuration/test/stub endpoint: return `INCOMPLETE` before execution; that selection's evidence cannot produce a PR-wide `FAIL`.
- A replacement hunk has added target lines but removes module-level/private behavior outside the selected callable: reconcile old and new hunk sides and keep the PR at `WARN`.
- A changed gitlink remains visible even with repository ignore settings; binary or transformed patch evidence cannot be accounted for and blocks `PASS`.
- A ticket contains Markdown that resembles a forged status heading: render it inertly; protected destinations are rejected consistently by scope, legacy, replay, live, and failure reports.
- Docker or generation preflight fails after inventory completes: render the complete inventory with final `INCOMPLETE` status and nonzero exit.

## Acceptance criteria

- [ ] The inventory equals Git's committed merge-base-to-head changed-path set and represents add/modify/delete/rename/copy/type/mode cases without dropping identity for whitespace, Unicode, control characters, Markdown syntax, symlinks, or gitlinks.
- [ ] Every changed endpoint receives one deterministic category and explicit handling disposition/reason; configuration rules take precedence over test/docs/assets; unknown and unsupported items remain visible.
- [ ] `specoracle scope --base ... --head ... --report ...` reports the full inventory, uses no model or sandbox, and cannot return `PASS`.
- [ ] Normal `specoracle check` inventories before Docker/model preflight in legacy, replay, and live modes, retains that inventory on later failures, separates target evidence from PR-wide coverage, and never passes an uncovered PR.
- [ ] Tests prove same-file multi-function/private/module-level/deletion accounting on both sides of replacement hunks; mixed, tests-only, docs-only, config, unsupported-language, unknown, empty-diff, deleted-file, renamed-file, copy, mode/symlink/gitlink (including ignore settings), configured diff-driver/textconv, prefix/quote, `diff.interHunkContext`, and `diff.suppressBlankEmpty` config, malformed/binary/transformed inventory, Docker-preflight, and target-selection behavior. Assert both visible status and process exit for each decision-table row; assert `.pyi`-only, test-only, deletion-only, and configuration-only cases return `NOT CHECKED`/2 without Docker or model calls, and an eligible endpoint with an unchanged/ineligible selected implementation returns `INCOMPLETE`/1 before Docker/model calls.
- [ ] Tests verify protected report paths and unchanged protected inputs for scope and every check mode including legacy/early failure; assert every mode rejects destinations inside the actual Git and common directories, the checkout `.git` entry/pointer file, and destinations aliasing tracked base/head files, including linked worktrees; test inert Markdown rendering for forged ticket headings, code-fence delimiters and table-breaking paths in both scope and check; test scope report path escaping, sandbox boundary, credential separation, and that scope data is not added to the model-generation payload. Root `README-runtime.txt` and prefix-lookalike docs remain unknown; even allowlisted `docs/prompt.md` plus a passing Python target produces `WARN`, never `PASS`.
- [ ] Full relevant tests, Ruff lint/format, build checks, and `git diff --check` pass; reports preserve current committed-input and sandbox safety rules.
- [ ] Fresh independent GPT-6.2-Sol medium review finds no unresolved serious issues; fixes are made with GPT-6 Luna low.
- [ ] The Stage 1 `revise` result stays recorded. No claim of product need, no outreach without separate authorization, and no existing milestone `passes` field changes.

## Planned task split after plan approval

1. **S2-01 inventory and classifier:** typed Git change records, NUL-safe parsing, deterministic path taxonomy, unit and committed-fixture tests.
2. **S2-02 scope command/report:** CLI options, complete inventory report, no-execution and fail-closed behavior.
3. **S2-03 check integration:** attach full scope to normal check reports and enforce the conservative PR-level coverage/result rules.
4. **S2-04 verification and docs:** mixed-change acceptance fixtures, command/docs updates, full relevant verification, and recorded reviewer evidence.

## Plan authorization

Stage 1 merged with recommendation `revise` on 2026-12-26. The user explicitly instructed the lead to continue directly to Stage 2 without waiting for user review and asked GPT-6.2-Sol to approve the plan. This is authorization to proceed; it is not evidence that Stage 1's product-need gate passed.

## Approval status

Approved by GPT-6.2-Sol medium on 2026-12-26 after review of Git command determinism, documentation/asset disposition, linked-worktree report protection, target eligibility, and PR status precedence. Review record: [Review corrected Stage 2 spec](t3-thread://v2/eac4440d-bce2-49a3-93de-ecee14aa85af/thread:delegated-task:command%3Amcp%3A2d6b5ae7-e656-47df-90e9-1f818132ecbd%3Adelegate-task%3A98fd8bea-ac60-4a49-baa5-8f56025d1c38).
