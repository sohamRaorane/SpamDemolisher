# SpecOracle implementation README · trusted Python pull requests

Use this implementation plan for one work package at a time. Start with the shared contract, then jump to the assigned row. The [original v2 review](../fix-guide.md) remains a historical reference. All packages are **planned**. The decisions below settle the design. No package has been executed as part of this review.

| Package | Deliverable | Requires | Decision |
|---|---|---|---|
| [WP0](#wp0) | Reproducible Linux baseline | current Git audit | D6 |
| [WP1](#wp1) | Honest check and delivery results | 0 | D5 |
| [WP2](#wp2) | Shared bounded Git reader | 0 | snapshot and security review |
| [WP3](#wp3) | One requirements grammar | 2 | existing support preserved |
| [WP4](#wp4) | Dependency comparison | 3 | D3 |
| [WP5](#wp5) | Layout, origin and resource handling | 2, integrate after 4 | limits and API review |
| [WP6](#wp6) | Differential pytest evidence | 4, 5 | D1, D2 |
| [WP7](#wp7) | Local pr command | 1, 6 | D4 |
| [WP8](#wp8) | Executable line accounting and replay | 5, integrate after 7 | report changes |
| [WP9](#wp9) | Windows publication | 7 | Windows verification |
| [WP10](#wp10) | Frozen release smoke test | 0–8 and claimed platforms | owner release decision |

## Local recovery map for Luna

Start from the commit containing this README on `fix/codex-setup`. The audited code baseline is `4b69b59a`. Each subsequent worker starts from the accepted integration revision that includes earlier packages. A fresh worktree from main alone will miss this plan. Do not run all eleven packages concurrently.

| Package | Local source | Reuse decision |
|---|---|---|
| WP0–1 | `phase/1-honest-verdicts` at `5063ad02`, implementation `4cdbfb10` | Port selected tests first. Reuse the submitted-only mutation input, zero-mutant handling, malformed score guards, mismatch precedence and delivery parsing. Review _target_rejection_reason against all eight required codes before extending it. |
| WP1 | `4cdbfb10` also changes requirements/mapping.py and verify/mutation_runner.py | Trace dependencies before copying helpers. Include these paths only for required WP1 changes. Inspect test_cli_failure_classification.py, test_cli_git_acceptance.py, test_requirements.py and test_phase3_gate.py alongside the focused list. |
| WP2–5 | `phase/2-reproducible-project-runs` at `d2327230` | project_runs.py and test_project_runs.py match the baseline byte for byte in Git. Extend the current reader, parser and origin checks in place. |
| WP2, WP5, WP8–9 | `phase/3-deterministic-compare` at `36487ec7` | compare.py, test_compare.py and test_cli_compare.py match the baseline. Reuse deterministic checks and Windows publication machinery. |
| WP1, WP5 | `feature/real-pr-e2e` at `faa26066`, parent `248e3fb8` | Inspect the parent's staging and doctest regressions if a fixture exposes a gap. The staging and mutation runner files match `f5abeb2e` at that parent. Avoid duplicate ports. Preserve the later mixed work in its own branch. |
| Beyond WP10 | `product/stage-2-any-pull-request`, `product/stage-3-real-python-functions` | Revisit changed-file accounting and callable coverage later. Their historical incomplete-first rule conflicts with WP1. |

The local worktree scan also found uncommitted sandbox and mutation experiments. Current sandbox.py already has tmpfs validation. Do not count arbitrary call errors as verified requirement mismatches. Leave private worktree changes and the baseline-comparison report stash intact. No separate ready-to-use differential runner or pr command was identified in the local branch review.

```bash
git rev-parse HEAD
git show --stat 4cdbfb10
git diff 4cdbfb10^ 4cdbfb10 -- tests/test_coordinator.py tests/test_delivery_cli_runner.py
git diff 4cdbfb10^ 4cdbfb10 -- src/specoracle/harness/coordinator.py src/specoracle/report.py
git diff d2327230 HEAD -- src/specoracle/verify/project_runs.py tests/test_project_runs.py
git diff 36487ec7 HEAD -- src/specoracle/verify/compare.py tests/test_compare.py tests/test_cli_compare.py
```

For each candidate hunk, record the source SHA, target path and whether it was reused, adapted, already present or rejected. Compare against the actual starting revision. Existing ancestry does not guarantee identical files. Port a failing regression before adapting production code. Preserve newer APIs and limits. Do not cherry-pick the complete Phase 1 commit or restore old files wholesale.

## Shared contract

One reviewer checks two committed Python snapshots with a reviewed image and lock. The result describes observed test changes. A green result cannot establish ticket compliance, whole-PR coverage or safety against forged output. Keep generation, generic hosted CI, automatic installation, fork execution and the [future roadmap](../specs/product-vision-and-roadmap.md) outside this release.

## Decisions adopted for this plan

The owner delegated the six design choices. Adopt all six with the following boundaries. This resolves the implementation approach. Future execution still follows AGENTS.md for changes and publication.

| ID | Decision | Why and how to check it |
|---|---|---|
| D1 | Accept process-reported results only after explicit same-repository trust confirmation. Reject forks. | Local commit IDs cannot establish authorship. Require the trust flag and retain isolation and the caveat even on PASS. |
| D2 | Judge differences against the effective base. | Identical existing failures remain visible without blocking. Changed failure identities warn. Confirm new failures twice before FAIL. |
| D3 | Compare dependency projections and selected file closures. | Avoid blocking lint edits. Unknown dependency-bearing data stays watched. Unreadable watched inputs block the run. |
| D4 | Add a local pr command with explicit trust, import and lock inputs. | Separate its five exits from existing commands. Treat report publication failure as an operational error. |
| D5 | Replace exactly the two mutation expectations named in WP1. | The old assertions require generated tests to inflate PR mutation results. Preserve all other assertions and parameter cases. |
| D6 | Pin Ruff 0.17.8 and mypy 2.5.0 and run the Linux gate. | Reproduce the guide's toolchain, retain Windows type checks and disclose the narrower lint scope. |

Keep X in this release. It detects changed expectations that B/H alone cannot expose. Keep WP9 in the plan, with Windows support limited to demonstrated behavior. Use all five smoke cases. The four-day estimate does not override evidence requirements.

**Dispatch.** Builder owns one row in an isolated worktree based on the last accepted integration SHA. Lead reviews independently. Run serially by default because project_runs.py, cli.py and sandbox.py recur. Read AGENTS.md, this contract, the row, its named sources and associated tests. Paths below are relative to src/specoracle/ for modules and tests/ for test files. Proposed new files are marked new. Use existing helpers where equivalents exist. Keep old check and compare exit conventions. Preserve milestone history and leave passes to the owner or independent evaluator.

```text
record WP, branch, full start SHA, OS, Python, Docker/image identity, approvals
write the smallest failing case per missing behavior and capture command, exit and reason
if behavior already exists, record a passing characterization and omit that edit
if import/fixture setup fails, repair the environment before calling it a reproduction
apply only named changes -> focused command -> full gate once -> independent review
after two failed attempts at one problem, stop and record both attempts
append unrelated findings to docs/backlog.md with a reproducer
hand back changed files, end SHA or dirty diff, red/green evidence, skips and residual risk
```

Block review on broken invariants, wrong verdicts or unmet acceptance items. Require a reproducer. Preserve unrelated edits and the reference branch. No automatic merge, push, tag or milestone change.

**Full gate** runs in a fresh Linux or WSL2 checkout using Python 3.12. Capture each exit separately. A failed setup invalidates later results. Use the D6 pins for the baseline and final gate.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e . -r requirements.txt ruff==0.17.8 mypy==2.5.0
python -c "import pathlib,specoracle; p=pathlib.Path(specoracle.__file__).resolve(); print(p); assert p.parent == pathlib.Path('src/specoracle').resolve()"
python -m pytest -q -rs
ruff check src tests
ruff format --check src tests
python -m mypy src
python -m mypy --platform win32 src
python -m compileall -q src
git diff --check
```

Record collected, passed, failed and every skip reason. A Linux gate can leave Windows runtime coverage open. A Docker skip leaves Docker acceptance open. Run evaluated code and generated tests only in restricted containers. Synthetic host tests may construct Git objects and inspect data or mock orchestration.

## WP0

**Baseline audit.** On fix/codex-setup at 4b69b59a the parent 8237a96d has parents 7035f181 and 5063ad02. Its first-parent diff adds only three Phase 1 documents. The coordinator still concatenates generated tests at line 177. Ancestry alone proves neither implementation nor a later overwrite. The zip's counts are historical.

```bash
git status --short --branch
git worktree list
git rev-parse HEAD main phase/1-honest-verdicts
git merge-base --is-ancestor 5063ad025ce484ceb4ff45d692ec1ef66ac3f92f main
git diff --stat 8237a96d^1 8237a96d
git show 4cdbfb10 -- src tests
git grep -n 'pr_tests.py' HEAD -- src/specoracle/harness/coordinator.py
```

```text
if ancestor exit 0 -> compare current behavior with old patch, map missing hunks to WP1
if exit 1 -> inspect unique commits, propose integration on isolated branch for owner
if Git error -> distinguish unavailable history from invalid repo, record missing objects
if patch unavailable -> rebuild from WP1 fixtures and Phase 1 spec
never replace whole current modules with old copies
```

Run the baseline before edits. In test_cli_compare.py identify the actual failing ctypes calls by traceback. The two unguarded WinDLL references are in test_windows_directory_creation_requests_directory_file and test_windows_temporary_file_denies_write_and_delete_sharing (lines 415 and 441). The guide’s test_windows_report_* selector is inaccurate. Preserve portable mocked tests, gate only genuine NT API cases with an explicit reason. In cli.py guard native-only entry points with sys.platform before accessing ctypes.WinDLL. Keep simulated platform paths testable. In test_ollama_provider.py bound the remaining timeout to (14,15] with a controlled clock. In tests/conftest.py use monkeypatch.setenv for author and committer name/email with synthetic values, scoped to tests creating commits. Preserve explicit overrides.

For D6 pin both versions in the dev install path, set pyproject.toml lint select to E4, E7, E9, F and document excluded diagnostics. Run `ruff format src tests` in its own reviewed commit. Add an Ubuntu job under .github/workflows/ running the gate with read-only permissions, reviewed pinned actions and no secrets. Keep existing delivery triggers separate.

**Acceptance** — `python -m pytest -q -rs tests/test_cli_compare.py tests/test_ollama_provider.py` and the full gate succeed. Record Linux skips and the actual Phase 1 delta separately.

## WP1

Work in harness/coordinator.py, verify/spec_runner.py, report.py, cli.py, delivery/cli_runner.py and delivery/publisher.py. Read docs/specs/p1-honest-verdicts.md and the old patch. Trace the actual mutation result fields and stage completion before editing.

```text
run approved generated checks independently
spec = False only for a verified requirement assertion failure
spec = True only for all expected cases executed and passed
otherwise spec = unknown, retain collection/setup/timeout/skip reasons
stage pr_tests.py with exactly submitted test_source for mutation
require completed, positive-count, passing submitted baseline
validate unique mutant IDs, generated total and disjoint outcome counts
empty = valid baseline and enumerated successfully and generated == 0
resolved = valid baseline and valid counts and no errors/timeouts/unrun
           and (empty or valid score with killed + survived == generated)
complete = all required stages complete including resolved
if spec is False or any confirmed witness mismatch -> FAIL
else if incomplete or spec unknown -> INCOMPLETE
else if empty -> WARN with "no mutants generated for these changed lines", score absent
else if survived > 0 -> WARN
else -> PASS
always include limitations, unrun IDs and baseline failure details
```

**Assertion evidence.** The current _classify_spec_result checks phase outcomes but a failed call can also be an arbitrary exception. Extend the existing pytest hook in verify/spec_runner.py to record a structured failure kind from the call exception and the failing frame. Require a generated assertion site in the expected test module. A target raising AssertionError internally, an unexpected ValueError or an exception during fixture teardown is execution evidence only. Do not search traceback text for “assert”. Keep exact node IDs, setup/call/teardown completeness, one marker and exit consistency. Test each exception separately, including a real failed assertion whose message mentions an import error. Keep the existing property and witness paths independent.

Distinguish missing enumeration from an empty set. A partial assertion log alone cannot confirm a mismatch. Keep a separately confirmed witness even if another stage fails. Share the mutation completion predicate across coordinator and report. For the existing coordinator map PASS and WARN to 0, FAIL and INCOMPLETE to 1. Preserve other existing CLI usage and operational error paths. Delivery may parse explicitly unavailable counts for FAIL or INCOMPLETE only. Reject contradictory, negative, partial or malformed counts. Preserve FAIL in the published summary with its caveat.

Under D5 change test_coordinator_preserves_other_stages to expect exactly "test marker" in all six cases. Rename test_generated_specification_tests_are_included_in_mutation_baseline to describe exclusion and assert exact submitted bytes. Use tests/fixtures/phase1_shipping for buggy plus timeout → FAIL, corrected weak → WARN, corrected strong → PASS. Add zero generated, all errored, partial unrun, invalid baseline, skipped assertion, import error, missing delivery counts and a mutant killed only by generated checks.

```text
why_rejected(source, name):
    parse AST once, on SyntaxError return SYNTAX_ERROR(line)
    collect matching sync/async defs with enclosing class/function stack
    no matches -> ABSENT
    no module-level match -> METHOD if nearest scope is class, else NESTED
    multiple module definitions -> AMBIGUOUS
    private -> PRIVATE
    async -> ASYNC
    reuse extractor signature validation -> UNSUPPORTED_SIGNATURE(first offending parameter)
    otherwise use extractor result, never import the target
```

At this baseline use cli.py lines 1323, 1658 and 1746. Use the same helper at all three cli.py rejection sites. For mixed nested matches use earliest source position. Preserve extractor eligibility for conditional definitions. Test every code, duplicate private async names, decorated definitions and valid targets.

**Acceptance** — `python -m pytest -q tests/test_coordinator.py tests/test_cli_report.py tests/test_cli_local.py tests/test_delivery_cli_runner.py tests/test_delivery_publisher_process.py tests/test_mutation_runner.py`. Run `python -m evals.phase5_github_delivery --dry-run` once with authorized access. Verify PR #8 identity and surviving age-18 case before claiming WARN. Update artifacts/phase-5-github-delivery.md and docs/handoff.md from actual evidence. Mark the old PASS superseded if replay is blocked.

## WP2

Create extract/snapshot.py. Move the bounded Git process handling from verify/project_runs.py and route verify/compare.py through it. Preserve Windows job cleanup and existing caller exception types. Retire duplicate readers after both callers use the same limits.

```text
Snapshot = files[path -> bytes], executable[path], unsupported[(path, mode, reason)]
git_env = environment minus every GIT_* key, case insensitive on Windows
set GIT_NO_REPLACE_OBJECTS=1, GIT_CONFIG_NOSYSTEM=1, GIT_CONFIG_GLOBAL=os.devnull
set GIT_TERMINAL_PROMPT=0 and GIT_NO_LAZY_FETCH=1
require full hex object ID of repo hash width and exact commit type
start monotonic deadline shared across listing, reads and cleanup
stream git ls-tree -rzl --full-tree SHA, frame by NUL across chunk boundaries
    charge listing bytes before buffering, require final complete record
    split once at TAB, parse mode/type/OID/size, decode path strict UTF-8
    count all entries, validate paths and collision index before writing anything
    160000 commit or 120000 blob -> record unsupported, never follow
    accept only 100644 or 100755 blob with nonnegative decimal size
    charge declared size per path, including repeated OIDs
if unsupported -> return reasons without staging a partial tree
start one git cat-file --batch process
for each regular entry in deterministic order:
    send one validated OID plus LF, flush, read bounded header
    require same OID, blob, exact listed size, exact bytes and one LF
    store bytes and executable flag
close stdin, require successful exit, reject unexpected trailing output
finally drain bounded stderr concurrently, terminate and reap process tree on error
```

Keep the current 16 MiB listing cap. Derive effective file and byte limits from staging's 10,000 files and 64 MiB minus all injected files and bytes. Keep manifest and per-file caps. Enforce deadlines during blocked reads and writes. Validate path components before normalization. Reject empty, absolute, drive, UNC, backslash, dot segments, reserved __specoracle__ names, platform aliases and case-folded file/directory prefix collisions. A file becoming a directory across revisions is valid when each tree is safe. Use separate fresh staging directories.

Map known unsupported modes to pr NOT CHECKED with escaped paths. Missing shallow objects, malformed streams, deadline expiry and unreadable data yield INCOMPLETE. Keep compare's existing incomplete contract. Never fall back to the checkout.

**Acceptance** — new test_snapshot.py plus test_project_runs.py and test_compare.py via `python -m pytest -q tests/test_snapshot.py tests/test_project_runs.py tests/test_compare.py`. Exercise synthetic Git index symlink and gitlink, missing base, invalid UTF-8, A.py/a.py, prefix conflict, mode-only change, zero-byte blob, nested paths, exact limits and +1, short/trailing batch frames, stderr flood, timeout cleanup, hostile global config and replacement refs. Assert one batch per snapshot and equivalent rejection in both callers.

## WP3

In verify/project_runs.py route _is_pip_logical_line, _pip_include_references and _dependency_inputs through one classifier. Extend _PIP_LONG_OPTIONS with --requirement and --constraint before resolving prefixes so --r also considers --require-hashes. Preserve the existing option table, supported lock formats, codec handling and parse budgets. A selected malformed input cannot disappear through format detection.

```text
decode with existing BOM/encoding rules, reject invalid bytes
join continued physical lines, remove whitespace-delimited comments, preserve URL fragments
for each nonempty logical line:
    reject a variable in an include path or where it can change option selection
    preserve literal placeholders in editable VCS and index URLs, including quoted forms
    if ordinary requirement -> preserve marker quotes and hashes, validate existing grammar
    else tokenize once with shlex, reject malformed quotes and bare --
    for each option, consuming its operand exactly once:
        long -> partition at first '=', use exact name else one unique known prefix
        short -> option = first two chars, attached = all remaining characters
        flag -> reject supplied value
        value option -> use attached value or consume next token if no attachment
        reject empty attachment, missing operand, unknown or ambiguous option
    return first requirement include else first constraint include else plain/option
walk selected roots with active stack and completed set
    resolve each local include relative to its containing file inside snapshot
    reject escapes, remote includes, cycles, missing targets and budget overflow
    deduplicate completed paths, retain parent chain in diagnostics
```

Use this same classifier in the external_lockfile branch near line 1485. Reject every external include because the image label covers only the top-level bytes. For a committed lock, compare the closure first to identify drift. Even an unchanged transitive closure remains unattested by a root-only image label. Preserve the existing rejection of ambiguous and unsupported lock formats. A value such as -deps.in after -r is a valid filename. Preserve the current logical-line behavior for multiple continuation backslashes. Treat -r=deps.in as a short option followed by the literal filename =deps.in. Do not execute pip or expand variables. Treat -e . as editable input and keep local project manifest checks. Preserve 1 MiB per-file and 20,000-line guards. Bound cumulative traversal by the snapshot budget and use an iterative stack.

**Acceptance** — `python -m pytest -q tests/test_project_runs.py`. Parameterize -r a, -ra, --requirement a, --requirement=a and all four constraint forms. Expect -rfoo=bar.txt to preserve foo=bar.txt. Reject --requirement= even before another token, --r a, missing value and malformed quotes. Cover first -r over -c, repeated includes, nonstandard ci.requirements → nested constraints, quoted editable VCS placeholders, markers, continuations with --hash, UTF-8 BOM and UTF-16. Assert detection, extracted path and final watched closure together.

## WP4

In verify/project_runs.py separate selected dependency inputs from informational discovery. Keep the reviewed external lock digest separate from the in-tree dependency comparison.

```text
for side in base, head:
    select recognized root manifests, root locks and reviewer-selected pip roots
    expand WP3 closure independently, including nested docs paths if referenced
    parse pyproject.toml with tomllib and setup.cfg with interpolation disabled
    store typed projections, distinguish missing from empty, retain list order
    keep setup.py, lockfiles and selected requirements as raw bytes
    record unselected nested manifests by path only
for path in sorted(union of watched paths):
    missing on one side or unequal projection -> INCOMPLETE, list changed paths
if watched parse failed -> INCOMPLETE with path and reason
if pytest settings or conftest changed -> add WARN independently
```

Project TOML keys include build-system, project.requires-python, dependencies, optional-dependencies, dynamic and dependency-groups. For Poetry include dependencies, dev-dependencies, group, extras and source. For uv include sources, index, constraints, overrides, workspace and dependency groups. For PDM include dev-dependencies, source and resolution. For Hatch include environment dependencies, features and metadata hooks. Preserve unfamiliar fields under those packaging tools conservatively unless proven cosmetic. Dynamic dependency files must be tracked transitively or reported unverifiable. Never run setup.py. For setup.cfg retain options install_requires, setup_requires, tests_require, python_requires and options.extras_require. Track tool.pytest.ini_options, tool.pytest.ini, pytest.ini, .pytest.ini, tox.ini pytest sections, setup.cfg tool:pytest and all conftest.py additions, edits and deletions.

**Acceptance** — `python -m pytest -q tests/test_project_runs.py`. Ruff-only or comment-only TOML edits and invalid unselected docs/requirements.txt allow execution. A selected invalid docs file, new dependency, changed source, deleted lock, changed nested constraint or malformed watched TOML blocks before Docker. Config-only changes warn. Combined drift and config changes preserve both reasons.

## WP5

Update verify/project_runs.py, verify/compare.py and verify/sandbox.py. Reuse _normalize_source_roots and _is_expected_module_origin. Pass validated strings in serialized data to both runners.

```text
if explicit roots -> validate each relative directory against both snapshots
else per snapshot infer src when src/<pkg>/__init__.py exists without root <pkg>
if ambiguous duplicate package -> require explicit selection or report INCOMPLETE
set search order = absolute staged roots, staged repository, trusted runtime paths
ensure Python's automatic cwd insertion cannot override that order
for each expected import actually observed:
    resolve its file under the selected staged root
    require exact module.py or package/__init__.py present in this snapshot
    reject installed copy, missing origin, wrong package or absent expected import
rounded = sum(ceil(file_size / 4096) * 4096 for all staged files)
tmpfs = round_up_to_MiB(max(64 MiB, ceil(5 * rounded / 4) + 16 MiB))
if tmpfs > 1 GiB -> NOT CHECKED for pr
if configured memory cannot cover copy plus runtime allowance -> INCOMPLETE before launch
```

Reserve 256 MiB beyond the snapshot for the interpreter and tests, retain the existing 2 GiB project default and report runtime OOM as INCOMPLETE. Keep raw staging limits independent. Test the 1 GiB branch directly with synthetic sizes. Account for separate /tmp, /var/tmp and /snapshot mounts and actual copy destination. Keep read-only host mount, isolated disposable copy, non-root, dropped capabilities, no network, no secrets and existing CPU, PID and time bounds. Disclose that pytest can modify its private copy. Add a positive bounded output limit to SandboxLimits, default 64 KiB per stream and 8 MiB for project tests. Thread through streaming capture, temporary-file reads, truncation flags and report metadata. Never parse truncated output as success.

**Acceptance** — `python -m pytest -q tests/test_sandbox.py tests/test_project_runs.py tests/test_compare.py`. Cover flat, src, explicit nested roots, duplicate installed package, missing module, root traversal, executable modes, small-file rounding, exact cap/+1 on both streams and timeout cleanup. Prove origins in Docker for both runners. Report explicit INCOMPLETE reasons for demonstrated extension build, missing generated _version.py or missing distribution metadata. Keep unknown import errors generic.


## WP6

Extend _pytest_evidence_plugin and _read_pytest_evidence in verify/project_runs.py. Put pure comparisons in verify/differential.py (new). Keep legacy ProjectRun.status and python_version_verified semantics. The current successful marker still produces INCOMPLETE at project_runs.py:1618. Expose validated observations separately to the trusted caller. Never strip an incomplete reason by matching message text.

| Run | Composition | Interpretation |
|---|---|---|
| B | effective base plus its tests | reference |
| H | head plus its tests | current behavior |
| X | head with selected test subtree replaced by base subtree and base conftest files | changed expectations |

For X remove head-only test paths from the in-memory map before overlaying base. Replace conftest.py files including ancestors, remove head-only ones, preserve file modes and validate the combined tree again. Never modify a checkout. Retain head project config and disclose differences. If test and production paths overlap or fixtures outside the selection prevent collection, label X unavailable with WARN. Validate the same image ID, lock digest, Python, command, environment, test selection and limits throughout.

```text
start fresh container per run with random nonce and fixed hash seed
invoke python -m pytest on selected relative test path
disable xdist workers with -n 0 and randomly with -p no:randomly when installed
collect ordered node IDs, deselection, collection failures and setup/call/teardown reports
for each collected ID:
    reject duplicate phase, missing required phase or impossible transition
    setup/teardown failure -> error
    expected skip with wasxfail -> xfail
    other skip -> skipped
    passing expected failure -> xpass
    failing call including strict xpass -> failed
    successful call -> passed
emit one nonce-tagged base64(zlib(JSON)) line at session finish
include format version, IDs, phases, collection details, exit, Python and origins
```

Separate transport validation from run classification. The current exit filter near line 1601 and _read_pytest_evidence near line 1291 discard collection details. Decode the structured record first for completed exits 0, 1 and 2. Retain the strict legacy wrapper for existing callers. Never promote an interrupted or truncated process to a candidate.

Validate one matching marker, strict encoding, bounded decompression (32 MiB), stream end, no unused tail, unique JSON keys and IDs, allowed fields/types and collected totals. Reject mismatched process exit, missing origins, timeout, truncation, invalid version, exits 3/4/5 or unknown exits. Exit 1 requires matching failures. Exit 2 needs an explicit collection record and no interruption to enter collection triage. Never infer a product failure from arbitrary stderr. Nonces distinguish runs and do not authenticate evidence.

```text
if B invalid, collection failed or no executed calls -> INCOMPLETE
if H transport invalid -> INCOMPLETE\nif H collection failed:
    missing external dependency, ambiguous cause or broken environment -> INCOMPLETE
    reproducible source syntax/collection error in staged head -> candidate by path and type
else if H invalid or no executed calls -> INCOMPLETE
else for id in sorted(B.ids union H.ids):
    B passed and H failed/error -> candidate regression
    B absent and H failed/error -> candidate new failure
    B failed/error and H same outcome and same stable failure identity -> PREEXISTING
    B failed/error and H passed -> FIXED
    H absent/skipped/xfail for previously active ID -> WARN disabled
    B skipped/xfail/xpass and H failed/error -> candidate newly failing test\n    changed failure identity, changed skip state or unexpected pass -> WARN, show both
    new skip, deselection or narrower collection -> WARN with counts
    B passed and X failed/error while H did not fail -> WARN changed expectation
if X has valid collection-error evidence -> WARN, preserve B/H evidence
if X infrastructure or evidence invalid -> INCOMPLETE unless another finding confirms FAIL
if any candidates:
    repeat fresh full B and H twice each, reuse these two pairs for every candidate
    classify only after comparing original plus two repeats by ID or collection key
    stable base state and same head failure all three times -> confirmed FAIL
    valid mixed outcomes -> WARN flaky
    missing or invalid required repeat -> INCOMPLETE
    report newly observed instability in any other ID as WARN
```

**Tie-breaking examples** apply to trustworthy, complete observations unless the row says otherwise. A warning never erases an incomplete required run.

| B | H | Extra observation | Result |
|---|---|---|---|
| 10 pass | same 10 pass | X clean | PASS |
| 9 pass, one failure | same IDs and same failure | X has no new failure | PASS with PREEXISTING |
| fails at test_a | fails at test_b, test_a passes | test_b previously passed, repeats agree | FAIL plus FIXED |
| passing test | removed while other tests run | X fails it | WARN disabled and changed expectation |
| passing suite | zero executed | every call skipped | INCOMPLETE even with valid marker |
| passing suite | one new failure | one repeat passes | WARN flaky |
| passing suite | one new failure | one required repeat timed out | INCOMPLETE |
| passing suite | repeated regression | optional harness later times out | FAIL with missing harness evidence |
| passing suite | repeated regression | report cannot be published | stdout FAIL, operational exit 2 |
| no executed calls | any | no reference evidence | INCOMPLETE |

**Run contract.** Use one immutable observation per side and attempt. Store side, attempt index, source SHA, test SHA, environment digest, collection status, deselected IDs, node results, failure identities, origins, execution counts and invalidity reasons. Do not infer the X source revision from its test SHA. Treat missing fields as invalid. Reduce sorted observations into separate lists of confirmed, incomplete, pre-existing, fixed, warning and unchecked records. Do not return early on the first unmatched ID. Preserve prior confirmed findings on later failure.

Use (phase, exception class, repository-relative location, normalized assertion summary) for failure identity. Remove temporary roots and volatile addresses. If identity is unavailable, report uncertainty. For a previously skipped case require the same non-failing base state in all three pairs. A new failing test must stay absent on B. Replaying a missing ID in isolation would produce a selection error. For collection failures, allow a narrowly classified staged syntax error before import only when the marker, interpreter and snapshot are valid and the missing origin is explained by that error. Otherwise keep INCOMPLETE. List stable skips/xfails as unchecked and use WARN when execution is partial. Count calls that actually ran. A suite containing only skips or expected failures supplies no passing or failing comparison and is INCOMPLETE. Report both pre-existing and fixed IDs even when another ID regresses.

**Acceptance** — `python -m pytest -q tests/test_project_runs.py tests/test_differential.py` (second file new). Parameterize every transition above. Synthetic commits should change a boundary from >=18 to >18, remove the age-18 test, weaken it, fix an old failure, add a new failing case and introduce a syntax error separately. Inject mixed reruns, duplicate markers, oversized decompression, interrupted collection, teardown failure, all-skipped runs, missing X and a failed optional step after confirmation. Assert exact labels, run counts, caveat and precedence. Use Docker for real pytest observations.

## WP7

Add the pr parser and thin orchestration in cli.py, render in report.py. Use the existing secure external report writer. The D4 invocation below includes the D1 trust decision. Reviewer supplies full SHAs, an immutable image reference, a reviewed lock outside the evaluated repository and an explicit trust assertion.

```bash
specoracle pr --repo . --base "$BASE" --head "$HEAD" --image "$IMAGE" \
  --lock ../review/requirements.lock --python 3.12 --test-path tests \
  --expected-import pkg --trusted-author --report ../out/report.md
```

The flag --trusted-author attests same-repository origin and trusted authorship. Git SHAs alone cannot identify forks. Reject known forks even with the flag. Missing trust → NOT CHECKED before execution. Allow repeatable --expected-import and --source-root, optional --harness, default Python 3.12 and test path tests. Validate dotted import names and relative paths. Reject paths interpreted as options, traversal and symlink aliases. Use argv arrays. Require a safe output location distinct from all trusted inputs.

```text
validate report destination, trust and full committed IDs
if base is not ancestor:
    compute all merge bases, require one and disclose requested and effective SHA
    require reviewer trust covers effective base, else INCOMPLETE
load both snapshots using WP2, collect path changes including deletes, renames and modes
evaluate drift and pytest configuration before filtering irrelevant changes
if only demonstrably unrelated docs -> NOT CHECKED, list paths
if uncertain behavior including fixtures or package data -> run and disclose scope
inspect Docker and resolve image once to ID, never pull or install during evaluation
require org.specoracle.requirements-lock-sha256 == "sha256:" + sha256(raw lock).hex
run WP6 using effective base as trusted_revision and external_lockfile as reviewed lock
if harness requested -> call compare_revisions with same inputs and fixed recorded seed
    DIFFERENT -> WARN, incomplete -> INCOMPLETE, stable equality -> no extra warning
finally clean each container and staging directory, retain cleanup failures
reduce evidence, render once, publish atomically and print status
```

Build the reviewer image separately from an empty reviewed context containing only a Dockerfile and requirements.lock. Replace the digest placeholder with an approved digest. Supply REQUIREMENTS_LOCK_SHA256 as sha256: followed by the lowercase digest of the exact copied bytes. Record the resulting image ID. Never build from the PR context.

```dockerfile
FROM python:3.12-slim@sha256:<approved-digest>
ARG REQUIREMENTS_LOCK_SHA256
COPY requirements.lock /tmp/requirements.lock
RUN python -m pip install --require-hashes --only-binary :all: -r /tmp/requirements.lock
LABEL org.specoracle.requirements-lock-sha256="${REQUIREMENTS_LOCK_SHA256}"
```

| First matching condition | Verdict | Exit |
|---|---|---|
| Confirmed regression or verified mismatch | FAIL | 1 |
| Required evidence invalid, missing or interrupted | INCOMPLETE | 2 |
| Unsupported, untrusted or intentionally no applicable work | NOT CHECKED | 4 |
| Weak or changed evidence | WARN | 3 |
| Valid executed comparison with no regression or warning | PASS | 0 |

A failed attempt collecting zero tests is incomplete. A deliberate unsupported preflight has no required execution. Preserve confirmed failures when later evidence breaks. On publication failure emit the computed verdict to stdout, error to stderr and return operational exit 2 per WP9. Never claim a report was written.

**Integration seams.** In cli.py use _resolve_git_root with the supplied repo, _validate_local_report_path with the lock and harness protected, and _write_local_report_atomic. Keep the lock and harness outside both the worktree and common Git directory. Resolve paths relative to the invocation directory before changing context. Never pass raw ticket contents, PR-supplied flags or an arbitrary shell command. Pass the resolved image ID to every run. Keep the same approved harness bytes and seed across B/H. Use seed 0 unless the reviewed case specifies another seed. Include the actual seed in the replay command. Verify that the trusted bytes have not changed between digesting and staging.

Order the report by verdict and reason, requested/effective revisions, image and lock digests, command and limits, B/H/X totals, regressions and replay argv, pre-existing and fixed cases, warnings, unchecked items and limitations. Escape untrusted Markdown and control characters. Sort paths and IDs. Always include “Evidence is process-reported by the project's pytest run; valid only for trusted authors.”

**Acceptance** — new `python -m pytest -q tests/test_cli_pr.py`. Assert all five exits, absent trust, divergent histories, missing merge base, changed lock, unavailable daemon, unsafe output, cleanup on interruption and optional harness precedence. Prove flat and src layouts each give PASS on a clean fixture and FAIL on the planted boundary bug in Docker. Confirm no leftover containers and existing check/compare exit mappings.


## WP8

Change verify/compare.py, the comparison renderer and tests/test_compare.py, tests/test_cli_compare.py and tests/test_httpx_behavior_harness.py. _changed_lines currently supplies head coordinates and the final subtraction counts every unseen changed line. Keep deterministic diff settings and mode handling.

```text
group changed head coordinates by exact Git path
inside the bounded sandbox using the same Python version as the head run:
    compile each affected Python blob as bytes in exec mode with dont_inherit=True
    walk the root and every nested CodeType constant with an explicit stack
    collect positive line numbers with nonempty bytecode spans from co_lines()
    return sorted intersection with requested coordinates, bounded by input cardinality
validate response coordinates, paths, types and completeness on host
if syntax/encoding failure, budget hit or missing classification -> INCOMPLETE
if either side's two runs disagree on case IDs, values or executed sets -> INCOMPLETE
eligible = changed_head intersect executable
observed = eligible intersect stable_head_trace
unexecuted = eligible minus observed
non_executable = changed_head minus eligible
assert three disjoint sets cover changed_head
compare stable case values by ID, preserve DIFFERENT or NO DIFFERENCE OBSERVED
```

Do not execute compiled objects for classification. Preserve exact staged filenames for trace matching, including src paths. Exclude line 0, None and zero-width ranges. Account separately for deletion-only paths, non-Python files and unavailable binary diffs. A comment-only diff can have zero eligible lines. Never calculate 100% from a zero denominator. Report limits for imports before tracing, subprocesses, existing threads and multiple statements on one line. An observed line does not prove a meaningful assertion.

**Acceptance** — exercise comments, blank lines, nested defs, lambdas, comprehensions, decorators, multiline expressions, changed but uncalled branches, rename, deletion, encoding cookie, syntax failure, inconsistent traces and src origins. Run the following dedicated Docker test once for the acceptance record. If already run in the final gate on the identical candidate, retain that invocation's evidence.

```bash
python -m pytest -q -rs tests/test_compare.py::test_planted_defect_and_corrected_revisions_in_docker
```

For HTTPX use an external trusted SpecOracle checkout and the local evaluated HTTPX repository. Export absolute SO, HTTPX and OUT paths, with OUT outside both repositories. Use the reviewed image ID and exact committed harness bytes. The historical report and handoff contain different harness digests, so recompute and record the actual input. Never mix old counts with new output.

```bash
BASE=e347fb5e93b91f7cf63a575f595f33db8d90fe20
HEAD=2710ee095137b83f1c81cd9d25d1b05e8f14f479
git -C "$SO" show HEAD:artifacts/phase-3/httpx-behavior-harness.py > "$OUT/harness.py"
sha256sum "$OUT/harness.py"
cd "$HTTPX"
specoracle compare --base "$BASE" --head "$HEAD" --harness "$OUT/harness.py" \
  --image "$IMAGE" --seed 4002 --expected-import httpx --report "$OUT/httpx-comparison.md"
```

One comparator invocation already runs each side twice. Record the candidate SHA, input digests, OS, exits, case count, trace partitions and actual differences in artifacts/phase-3/acceptance.md and the associated reports. The historical 31 cases are a comparison point. Require planted difference, corrected equality, a valid HTTPX run and independent review of this exact diff before closure.

## WP9

In cli.py, tests/test_cli_compare.py and tests/test_cli_report.py preserve handle-relative publication. Keep this separate from Linux portability in WP0.

```text
real Windows integration test:
    probe equivalent temporary parent on same volume with required access
    close every successfully acquired handle in reverse order
    if probe NTSTATUS normalized to unsigned 32 bits equals 0xC0000022:
        skip with operation, status and permission reason
    otherwise propagate probe errors, then run actual test with no skip catch
writer:
    acquire validated chain, create unique temporary file relative to locked parent
    write complete UTF-8 bytes, flush, validate destination identity, rename by handle
    on failure clean only a temporary file successfully created by this call
    retain primary error, close handles, report exit 2 and suggest WSL2
```

Do not reinterpret generic PermissionError as the exact NT status. No path fallback. No extra race-hardening project. Failed writes must leave an existing destination intact. Do not remove a colliding filename. Keep portable mocks for denial, cleanup failure, UTF-16 lengths and success active where possible.

**Acceptance** — `python -m pytest -q -rs tests/test_cli_compare.py tests/test_cli_report.py` on Windows. Record probe-denied skips individually. A denied probe leaves runtime verification open. On Linux rerun portable paths and both mypy platforms. Until verified, direct users needing executable mode preservation to Linux or WSL2.

## WP10

Use a fresh clone of the exact candidate, including local unpublished commits where applicable. Freeze the evaluation before observing any results. Keep validation/frozen.json separate from output. Use artifacts/phase-2/httpx-image-build.md and the reviewed lock to reproduce the image. Check the actual label before treating the older comparison image as suitable for pr.

```text
prepare five distinct trusted same-repo PRs, including HTTPX #4002 and at least two known bugs
for each record repo identity, PR number, exact base/head, trust basis, truth and source
record expected failing IDs or behavioral witness, test selection, roots and import names
record candidate SHA, image ID, lock hash, Python, seed, limits and optional harness hash
reject placeholders, unreachable objects, ambiguous truth and duplicate pairs
serialize sorted frozen manifest, record its SHA-256 before first run
run full gate on candidate, inspect every skip, require zero Docker skips
for each frozen case in recorded order:
    run the exact pr command three independent times with distinct external report paths
    capture argv, actual exit, verdict, B/H/X counts, repeat outcomes, named failures
    keep every attempt including infrastructure failures, never substitute a different PR
    compare verdict and normalized evidence excluding nonce, duration and output paths
    flag discrepancies and preserve all raw reports for review
```

A manifest entry should follow this shape. Replace all placeholders before freezing.

```json
{
  "repo": "owner/project",
  "pr": 123,
  "base": "<full-base-sha>",
  "head": "<full-head-sha>",
  "trust_basis": "<reviewer verification>",
  "truth": {"kind": "known_bug", "source": "<reviewed evidence>", "ids": ["tests/test_rule.py::test_boundary"]},
  "environment": {"image": "sha256:<hex>", "lock": "sha256:<hex>", "python": "3.12"},
  "selection": {"path": "tests", "roots": ["src"], "imports": ["pkg"]},
  "harness_sha256": null,
  "seed": 4002
}
```

For HTTPX run from the same reviewed environment as WP8. Use the frozen full-suite selection and a distinct REPORT path per attempt.

```bash
specoracle pr --repo "$HTTPX" --base "$BASE" --head "$HEAD" --image "$IMAGE" \
  --lock "$LOCK" --python 3.12 --test-path tests --expected-import httpx \
  --trusted-author --report "$REPORT"
```

Compare the exact identities behind the historical network and Click failures. The same count can hide different regressions. A matching failure on both sides can be PREEXISTING. A changed failure or X disagreement needs disclosure. Do not force PASS or WARN. Count this case within the fifteen runs. A missing test for a known defect is a detection miss, even if the differential verdict correctly says no observed regression.

**Release decision.** Require a clean gate, zero Docker skips, WP1 behavior demonstrated on the intended main revision, all fifteen records, stable verdicts, every known bug detected for its expected reason, no false FAIL and no unexplained missing evidence. A blocked run stays recorded. Re-freeze a changed candidate and keep prior results. Five PRs constitute a smoke test. The later readiness gate requires at least ten PRs from two repositories, three runs each, at least seven of ten completed, all known bugs caught and no false FAIL.

Update the root README with supported and unsupported cases, install, image preparation, invocation, exit table, trust caveat and limitations. Record exact commands, exits, failures, skips and reviewer outcome in docs/handoff.md. Give the owner the candidate SHA and frozen manifest digest for the release decision. Tag only the accepted tested revision after explicit release authorization.

## Handoff form

```text
WP / status / owner / reviewer
Start SHA / end SHA / worktree / OS / interpreter / Docker image
Decision IDs applied / deviations and rationale
Changed paths / untouched out-of-scope findings
Reproducer and expected failure / actual exit and excerpt
Focused command / exit / counts / skips
Gate command per line / exit / counts / skips
Docker evidence paths / checksums / verdict / unchecked items
Review findings / reproducer / resolution / remaining blocker
Next eligible WP and exact prerequisite revision
```

Keep this record even when a package is blocked. Never infer acceptance from a merged branch name, an artifact's existence or a process exit alone.
