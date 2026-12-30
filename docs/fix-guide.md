# SpecOracle: fix and ship guide (v2)

Reviewed: `SpamDemolisher-main__2_.zip`, 29 December 2026. Save as `docs/fix-guide.md`. This replaces v1.

## 0. Read this first

**Phase 1 is not in this code.** `harness/coordinator.py:177` still mixes generated tests into mutation testing. `docs/handoff.md` says Phase 1 was finished at `5063ad0` on `phase/1-honest-verdicts`, and that **no push or merge was made**. So the commit is probably only on your computer. Recover it first (WP0).

**No guide can promise zero bugs.** This one gives you known bugs, tests that prove each fix, and a fixed scope. The 3-4 day release is:

> One command that checks a Python pull request from a trusted author, runs its tests on base and head, and says honestly what it did and did not check.

It is **not** "any pull request", live AI test generation, forks, other languages or a hosted product. Those stay on your roadmap.

### 0.1 Prompt for Codex (one work package per session)

```text
Read AGENTS.md, then sections 0, 2, 3, 4 and WP<N> of docs/fix-guide.md. Read nothing
else unless WP<N> names it. Implement only WP<N>.

I approve decisions: <list IDs from section 3>.
First write the listed tests and show that they fail. Then implement.
Run focused tests while working and the full gate (section 4.4) once at the end.
Never weaken or skip a test, except the two replaced under decision D5.
Stop after two failed attempts at the same problem.
Anything outside WP<N> goes to docs/backlog.md. Do not fix it.
Finish with: files changed, commands run, exit codes, what you did not verify.
Do not push or merge.
```

Review prompt, once per WP, in a fresh session:

```text
Review only the diff for WP<N>. Report only (a) unmet "Done when" items and
(b) violations of section 4 invariants, each with a failing test or command.
```

Do not send the whole file and ask Codex to "fix everything". That burns limits and produces changes you cannot verify.

### 0.2 Four-day plan (targets, not guarantees)

| Day | Work | You must have at the end |
|---|---|---|
| 1 | WP0, WP1 | Phase 1 really on `main`, gate green |
| 2 | WP2, WP3, WP4, WP5 | Phase 2 bugs closed |
| 3 | WP6, WP7 | `specoracle pr` runs end to end |
| 4 | WP8, WP9, WP10 | Docker evidence, honest docs, tag |

If you fall behind, cut in this order: WP9, WP6 run X, WP10's extra PRs. Never cut WP0, WP1 or the docs that state limits.

## 1. Status of Phases 1-3

### 1.1 How I checked

Linux, Python 3.12, **no Docker**. Suite: **969 passed, 3 failed, 32 skipped**. Ruff 0.17.8 and mypy 2.5.0. Phase 2 bugs were reproduced on small repos. The comparator ran with a local stand-in in place of Docker. **Not checked:** real Docker runs, Windows, Git history, your handoff's recorded Docker results.

### 1.2 Phase 1: make verdicts honest (NOT DONE in this zip)

Criteria from `docs/specs/p1-honest-verdicts.md`:

| Criterion | Result | Evidence |
|---|---|---|
| Mutation uses PR tests only | ❌ | line 177 concatenates generated tests |
| Confirmed mismatch stays `FAIL` if mutation is incomplete | ❌ | `report.py` tests `not complete` first |
| No mismatch + incomplete mutation = `INCOMPLETE` | ✅ | `report.py` |
| Surviving mutant = `WARN` | ⚠️ | rule exists, but generated tests can hide survivors |
| Zero mutants = `WARN` with explanation | ❌ | `score is None` counts as unresolved |
| Precise target rejection | ❌ | `cli.py` 1323, 1658, 1746 still say "absent or ambiguous" |

### 1.3 Phase 2: run real projects (PARTLY DONE, gate not met)

| Criterion (README) | Result | Note |
|---|---|---|
| Stage whole committed snapshot | ⚠️ | a symlink raises a traceback (reproduced) |
| Run project's own pytest in Docker | ⚠️ | code exists; no CLI command; I could not run it |
| Reviewer image from trusted lock; dependency change stops | ⚠️ | too strict: see below |
| No network, non-root, limits | ⚠️ | in code; not run; `/tmp` copy is writable by tests |
| Imports resolve to staged revision | ⚠️ | process-reported only |
| Record image, Python, command, lock, revisions, limits | ✅ | `ProjectRun` |
| **Gate:** HTTPX base and head run with expected counts | ❌ | verdict is hard-coded `INCOMPLETE`; full suite has 4 failures |

Reproduced:

- A Ruff-only edit in `pyproject.toml` gives `INCOMPLETE`.
- A bad `docs/requirements.txt` blocks the whole run.
- `--requirement=a.txt` is read as an empty value; `-rfoo=bar.txt` is read as `bar.txt`.

### 1.4 Phase 3: compare base and head (MOSTLY DONE, not closed)

| Criterion | Result | Note |
|---|---|---|
| `compare` command, reviewer harness, digest, seed | ✅ | |
| `DIFFERENT` / `NO DIFFERENCE OBSERVED` / `INCOMPLETE` | ✅ | all three seen |
| Each side runs twice; nondeterminism detected | ✅ | by code |
| Planted defect detected | ✅ | stand-in run; Docker record in artifacts |
| Unexecuted changed lines | ⚠️ | comments and blank lines are counted (reproduced) |
| `src/` layout | ❌ | `ModuleNotFoundError` (reproduced) |
| Bounded snapshot | ❌ | `_tree_entries` has no file or byte limit, one Git process per file |
| HTTPX gate | ⚠️ | your record: 31 cases, no difference, 707 lines unexecuted; not rerun by me |
| Independent re-review | ❌ | marked pending |

### 1.5 Other issues

| Issue | Fix in |
|---|---|
| 2 Windows tests fail on Linux (no `ctypes.WinDLL`) | WP0 |
| Ollama test compares a float exactly | WP0 |
| `ruff check` gives 131 errors on 0.17.8 (rules not pinned); `E4,E7,E9,F` is clean | WP0 |
| `ruff format --check` flags 5 files | WP0 |
| `mypy src` gives 31 errors on Linux; `--platform win32` is clean | WP0 |
| Phase 5 `PASS` artifact depends on the mutation bug | WP1 |
| Windows `compare` cannot keep executable bits, so such repos give `INCOMPLETE` | use WSL2 |

## 2. Why it kept failing

1. Phase 1 stayed on a local branch while the handoff called it complete.
2. A test asserts the mutation bug, so an agent told "never weaken tests" restores it.
3. The Phase 2 gate asks for proof that pytest cannot give from inside the PR's own process.
4. It also asks for a clean suite, while some HTTPX tests fail on base and head alike.
5. Snapshot reading and pip parsing are written several times, so fixes miss copies.
6. Reviews had no written threat model, so they never ended.

## 3. Decisions for you to approve

`AGENTS.md` requires approval for these.

| ID | Decision | Trade-off |
|---|---|---|
| D1 | PR code is dangerous to the host, but trusted authors are assumed not to forge test results. Forks are `NOT CHECKED` | A malicious author could fake a pass, as with normal CI |
| D2 | Judge the base/head difference, not a clean suite | Old failures are listed, not blocking |
| D3 | Compare only dependency fields of manifests | Field list must be maintained |
| D4 | Add `specoracle pr` | New public interface |
| D5 | Replace the two test functions that assert the mutation bug | Corrects wrong tests |
| D6 | Add Linux CI; pin `ruff`, `mypy` | CI and dependency change |

Recommended: approve all. **Without D1, project runs can only say `INCOMPLETE`.**

## 4. Shared rules

### 4.1 Verdicts for `pr`

| Verdict | Meaning | Exit |
|---|---|---|
| `PASS` | No regression in what ran | 0 |
| `FAIL` | Repeatable regression or requirement mismatch | 1 |
| `INCOMPLETE` | Something stopped the check | 2 |
| `WARN` | Weak or changed evidence | 3 |
| `NOT CHECKED` | Unsupported or untrusted | 4 |

```text
if confirmed FAIL:       FAIL        # even if a later stage breaks
elif anything incomplete: INCOMPLETE
elif nothing executed:    NOT CHECKED
elif any warning:         WARN
else:                     PASS
```

Existing `check` and `compare` exit codes do not change.

### 4.2 Invariants

- Read code only from committed Git objects with full SHAs.
- PR code runs only in the sandbox: no network, no secrets, no capabilities, resource limits, non-root.
- Missing, skipped, truncated or unreadable evidence is never success.
- Harness, lock and config come from outside the PR.
- Same pinned input gives the same verdict.
- Every report lists what was not checked.

### 4.3 Threat model and review stop rule

In scope: container escape, host secrets, resource exhaustion, Git path traversal, accidental false `PASS`. Out of scope with D1: deliberate evidence forging by a trusted author.

**Block** only if an invariant breaks or a supported input gets a wrong `PASS`/`FAIL`. Everything else goes to the backlog.

### 4.4 Full gate (WSL2 or Linux)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . -r requirements.txt ruff==0.17.8 mypy==2.5.0
python -c "import specoracle; print(specoracle.__file__)"   # must be this worktree
python -m pytest -q -rs
ruff check src tests && ruff format --check src tests
python -m mypy src && python -m mypy --platform win32 src
python -m compileall -q src && git diff --check
```

## WP0. Recover Phase 1 and get a clean baseline

**Do the recovery yourself.**

```bash
git worktree list
git branch -a --list '*phase*'
git log --oneline main..phase/1-honest-verdicts
git merge-base --is-ancestor 5063ad025ce484ceb4ff45d692ec1ef66ac3f92f main; echo $?
```

| What you see | Do |
|---|---|
| Branch has commits missing from `main` | `git switch -c fix/land-phase-1 main && git merge --no-ff 5063ad0` |
| Exit `0` (already an ancestor) | it was overwritten: `git log -p -S'generated}\n\n{test_source}' -- src/specoracle/harness/coordinator.py` |
| Commit not found on any machine or worktree | skip recovery; WP1 rebuilds it |

While resolving conflicts, keep the Phase 1 verdict rules **and** the Phase 2/3 code.

**Baseline fixes:**

```text
tests/test_cli_compare.py: skipif(os.name != "nt") on the two test_windows_report_* tests
tests/test_ollama_provider.py: assert 14.0 < chat_req["timeout"] <= 15.0
tests that run `git commit`: autouse fixture sets GIT_AUTHOR_* and GIT_COMMITTER_*
cli.py Windows-only functions: start with `if sys.platform != "win32": raise OSError(...)`
pyproject.toml: [tool.ruff.lint] select = ["E4","E7","E9","F"]
run `ruff format src tests` as its own commit
CI (D6): ubuntu job runs section 4.4
```

**Done when:** the gate is green on Linux.

## WP1. Phase 1: honest verdicts

If the merge delivered an item, prove it with a test and skip it.

### 1a. Mutation

```diff
-                {"pr_tests.py": f"{generated}\n\n{test_source}"},
+                {"pr_tests.py": test_source},
```

I tried this on a scratch copy. New failures come from exactly two test functions in `tests/test_coordinator.py`:

- `test_coordinator_preserves_other_stages` (6 cases): assert `== "test marker"`.
- `test_generated_specification_tests_are_included_in_mutation_baseline`: assert `captured["tests"] == submitted` and rename (D5).

### 1b. Precedence (`report.py`)

```text
mismatch = spec_passed is False or witness_confirmed_mismatch
if mismatch:                 FAIL
elif not complete:           INCOMPLETE
elif mutation.survived:      WARN
elif mutants_generated == 0: WARN   # "no mutants generated for these changed lines"
else:                        PASS
```

On my scratch copy this reorder added no test failures, so **write the missing tests**.

Also fix `delivery/cli_runner.py`: it accepts missing mutation counts only for `INCOMPLETE` (around lines 239 and 252). After this change, a real `FAIL` with skipped mutation would be turned into `INCOMPLETE`. Accept "unavailable" counts for `FAIL` too, and keep `FAIL` in the published summary. Check `publisher.py` and `coordinator.py` `exit_code` the same way.

`spec_passed is False` must mean a real assertion failure. Skips, timeouts and import errors stay `None`.

### 1c. Zero mutants

| Case | Verdict |
|---|---|
| none generated | `WARN`, no score |
| generated, all error or timeout | `INCOMPLETE` |
| some unrun | `INCOMPLETE`, list them |

Fix both `score is None` checks (`report.py`, `coordinator.py`).

### 1d. Target rejection (replace all three messages with one function)

```text
why_rejected(source, name):
    syntax error                    -> SYNTAX_ERROR(line)
    no def with that name anywhere  -> ABSENT
    only inside a class             -> METHOD
    only inside a function          -> NESTED
    starts with "_"                 -> PRIVATE
    async def                       -> ASYNC
    more than one top-level def     -> AMBIGUOUS
    signature unsupported           -> UNSUPPORTED_SIGNATURE(parameter)
```

### 1e. Records

Re-run `python -m evals.phase5_github_delivery --dry-run`. Demo PR #8 should now be `WARN` (its tests miss age 18). Remove the old `PASS` claim from `docs/handoff.md` and replace the artifact.

**Done when:** tests show buggy + skipped mutation = `FAIL`; weak suite = `WARN`; correct + strong suite = `PASS`; zero mutants = `WARN`; each rejection code; a generated test cannot kill a mutant in the PR score.

## WP2. One bounded snapshot reader

New `extract/snapshot.py`, used by `project_runs.py` **and** `compare.py`. Delete both private copies.

```text
git_env(): copy os.environ; drop every "GIT_*"; set GIT_NO_REPLACE_OBJECTS=1,
           GIT_CONFIG_NOSYSTEM=1, GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT=0

read_snapshot(repo, sha, limits) -> Snapshot(files, executable, unsupported):
    stream `ls-tree -rzl --full-tree sha` with byte cap and deadline
    160000 -> unsupported (submodule); 120000 -> unsupported (symlink)
    100644/100755 -> keep, checking file count and declared bytes while streaming
    validate paths (traversal, case collision, file/dir conflict, __specoracle__)
    read every blob through ONE `git cat-file --batch` process, checking type and size
```

`unsupported` non-empty gives `NOT CHECKED` with the paths, never a traceback.

**Tests:** symlink; submodule; shallow clone missing base; non-UTF-8 path; `A.py` and `a.py`; file becomes directory; limit and limit+1; hostile global Git config; both callers enforce the same limits.

## WP3. One pip line parser

Minimal fix in `_pip_include_references`:

```diff
-            elif name in {"-r", "-c", "--requirement", "--constraint"} or (
-                name.startswith("--") and not equals
-            ):
+            elif not equals and (
+                name in {"-r", "-c", "--requirement", "--constraint"}
+                or name.startswith("--")
+            ):
 ...
-            elif not equals:
-                value = name[2:]
+            elif not name.startswith("--"):
+                value = option[2:]
```

Then make `_is_pip_logical_line`, `_dependency_inputs` and this function share one `parse_line(line)`:

```text
line not starting with "-", "$" or a quote -> plain requirement (do not shlex it)
tokens = shlex.split(line)                  # error -> Unverifiable
long option: split on "="; resolve a unique prefix among known options
short option: first 2 chars; the rest is the value
missing or empty value, unknown or ambiguous option, "--", "$..." -> Unverifiable
follow only the first -r of a line, otherwise the first -c
```

**Table test:** `-r a`, `-ra`, `--requirement a`, `--requirement=a`, the same four for `-c`; `-rfoo=bar.txt`; `--requirement=` (error); `--r a` (ambiguous); `-e .`; markers; `\` continuation with `--hash`; BOM; UTF-16.

## WP4. Dependency drift by meaning (D3)

```text
view(pyproject.toml): parse TOML; keep build-system, project.{requires-python,
    dependencies, optional-dependencies, dynamic}, dependency-groups,
    tool.{poetry, uv, pdm, hatch} dependency and source tables
view(setup.cfg): install/setup/tests_require, python_requires, extras
view(setup.py, lock files, selected requirement closure): raw bytes
watched = root manifests + root locks + selected closure
changed watched view -> INCOMPLETE "dependencies changed, approve a new environment"
other manifests (docs/, examples/) -> note only, and their parse errors do not block
pytest config or conftest.py changed -> WARN "test configuration changed"
```

**Done when:** the Ruff-only and docs-requirements repros pass drift; a new dependency still blocks.

## WP5. Source layouts and limits

```text
roots = declared --source-root, else ("src",) if src/<pkg>/__init__.py exists
        and <pkg> is at the root, else ()
PYTHONPATH = roots + repo root        # in BOTH project runner and compare runner
compare origin check: also accept <root>/<module_path>...
pass roots as data, never by pasting strings into generated code
```

- Snapshot tmpfs: `max(64 MiB, 1.25 * sum of files rounded to 4 KiB + 16 MiB)`. Above 1 GiB is `NOT CHECKED`; make sure container memory covers it.
- Make the output cap a `SandboxLimits` field: 64 KiB default, 8 MiB for project runs.
- Report as named `INCOMPLETE` reasons: C extension needs a build, missing generated `_version.py`, project must be installed for metadata.
- An installed copy of the project in the image must fail the origin check.

## WP6. Differential verdict (D1, D2)

| Run | Code | Tests | Purpose |
|---|---|---|---|
| B | base | base | what worked before |
| H | head | head | what works now |
| X | head | base tests and `conftest.py` | catches tests weakened to hide a bug |

Evidence plugin: random nonce marker per run; per test ID `passed|failed|error|skipped|xfail|xpass` (setup or teardown failure = `error`); collection errors; import origins. Emit one compressed line, cap decompressed size, reject duplicates. Exit `3/4/5`, timeout or truncation = `INCOMPLETE`. Pass `-n 0` if xdist exists and `-p no:randomly` if pytest-randomly exists.

```text
B executed nothing or could not collect        -> INCOMPLETE
head collection error: missing third-party     -> INCOMPLETE, else candidate FAIL
B passed,  H failed/error                      -> candidate regression
absent in B, H failed/error                    -> candidate new-test failure
B failed,  H failed                            -> PREEXISTING (list it)
B failed,  H passed                            -> FIXED
B passed,  H absent/skipped/xfail              -> WARN test disabled
B passed,  X failed, H not failed              -> WARN base expectation changed
X cannot collect                               -> WARN
rerun each candidate twice (head, and base):
    consistent regression -> FAIL;  mixed -> WARN flaky;  cannot rerun -> INCOMPLETE
```

Every report prints: `Evidence is process-reported by the project's pytest run; valid only for trusted authors.`

**Tests (synthetic repos):** regression, fixed, pre-existing, deleted test, new skip, weakened assertion plus bug, flaky, head syntax error, all skipped, duplicate marker.

## WP7. The command (D4)

Small version first, using the image and lock support `run_project_tests` already has:

```text
specoracle pr --repo . --base SHA --head SHA
    --image NAME --lock reviewer.lock [--python 3.12] [--source-root src]
    [--test-path tests] [--harness h.py --expected-import m]
    --expected-import m --report ../out/report.md

preflight: full SHAs; base is ancestor of head (else merge-base, and say so); Docker up;
           image label matches lock digest; report path outside the repo
no Python behaviour or test change -> NOT CHECKED, list files
dependency drift                   -> INCOMPLETE
differential B/H/X; if --harness, also compare (DIFFERENT -> WARN)
write report atomically, print verdict, exit per 4.1; always clean up containers
```

Image recipe (build once, from a reviewed lock in an otherwise empty folder):

```dockerfile
FROM python:3.12-slim@sha256:<digest>
ARG REQUIREMENTS_LOCK_SHA256
COPY requirements.lock /tmp/requirements.lock
RUN pip install --require-hashes --only-binary :all: -r /tmp/requirements.lock
LABEL org.specoracle.requirements-lock-sha256="${REQUIREMENTS_LOCK_SHA256}"
```

Pass the label value in the same `sha256:<hex>` form that `run_project_tests` compares.

Report order: verdict and reason; SHAs, image, limits; regressions with replay command; pre-existing; warnings; not checked; evidence caveat.

**Done when:** a flat repo and a `src/` repo each produce a correct `PASS` and, with a planted bug, a correct `FAIL` in Docker.

Automatic environment preparation (`prepare-env`) comes after the release.

## WP8. Close Phase 3

```text
executable = union of co_lines() over compile(source) code objects, recursively
unexecuted = changed & executable - executed
report non-executable changed lines separately
```

State that import-time lines, subprocesses and already-running threads have limits. Then run the planted-defect test and the HTTPX comparison **once** in Docker, and get one independent review.

**Done when:** comment-only lines are no longer "unexecuted"; `src/` works; artifacts match the current commit.

## WP9. Windows report writing

Skip real-handle tests only when a probe returns `0xC0000022`, and print why. A failed write returns exit 2 and suggests WSL2. No path-based fallback. No further race hardening.

## WP10. Release check

1. Gate (4.4) green on a fresh clone, plus all Docker tests with **0 Docker skips**.
2. HTTPX #4002 through `specoracle pr`. Expect network and Click failures to appear as `PREEXISTING`, giving `PASS` or `WARN`. This is a prediction; record what really happens.
3. Freeze and tag. Write `validation/frozen.json` (repo, SHAs, known truth) **before** running.
4. Run 5 PRs, at least 2 known bugs, 3 times each.
5. README: a "Supported / Not supported" table, install and run steps, the evidence caveat.
6. Update `docs/handoff.md` with real commands and exit codes. Only you set `passes` and merge.

Five PRs is **less than your README's readiness gate of 10**. Call it a smoke test, not the Phase 9 gate.

### Release checklist

- [ ] Phase 1 code is in `main` (check: the `generated}` concatenation is gone)
- [ ] Gate green, no Docker skips on the release run
- [ ] Symlink, Ruff-only, docs-requirements and `--requirement=` repros fixed
- [ ] `src/` layout works in `pr` and `compare`
- [ ] Known bug gives `FAIL`; known good PR does not
- [ ] Same input, 3 runs, same verdict
- [ ] Every report lists what was not checked
- [ ] Limits written in README

## After the release (only when a real PR needs it)

| Phase | Do | Gate |
|---|---|---|
| 4. More targets | Reviewer-owned data-only adapter for methods, async, str, bytes, lists; AST lookup; fresh object per case; no arbitrary imports or attribute chains | positive and rejection test per kind |
| 5. Better mutation | Try `mutmut` in the sandbox first; add operators only for seen gaps; list every unrun mutant | HTTPX #4002 gives a reviewable set, or says none |
| 6. Whole-PR coverage | Account for added, modified, deleted, renamed files and lines; unmatched ticket clauses | uncovered behaviour is at least `WARN` |
| 7. Local model | Model proposes data only; human approves; never decides the verdict | finds a gap your harness missed, else remove |
| 8. Generic Actions | `pull_request` trigger, `contents: read`, no secrets, trusted files from base, SHA-pinned actions, forks `NOT CHECKED` | same-repo PR reports its head SHA without edits |
| 9. Full validation | 10+ frozen PRs from 2+ repos, 3 runs each | 7/10 completed, all known bugs `FAIL`, no false `FAIL` |

Note: with `pull_request`, the workflow file comes from the PR, so a PR editing `.github/` needs human review.

**What you can truthfully claim after WP10:** an early tool that checks Python PRs from trusted authors by comparing base and head test results in a network-isolated sandbox, with stated limits.
