# SpecOracle

SpecOracle checks trusted Python pull requests in Docker. Use `pr` for
base and head test comparisons and reviewer-written rules. The separate
`check` command evaluates structured requirements and test quality.

## Check a trusted Python pull request locally

Use `specoracle pr` to compare a project's pytest results on two committed
revisions. The command also runs the original tests against the proposed code
to catch weakened expectations. It does not generate tests or verify a ticket.

Install with `python -m pip install -e .` from this checkout. Start Docker
and prepare a [reviewed image and lock](docs/fix-plan/README.md#wp7) outside
the evaluated repository. Supply the local image ID and full commit SHAs.

```sh
specoracle pr --repo "$REPO" --base "$BASE" --head "$HEAD" \
  --image "$IMAGE_ID" --lock "$LOCK" --test-path tests \
  --expected-import pkg --trusted-author --report "$OUT/report.md"
```

Replace `pkg` with the import name exercised by the tests. Repeat
`--expected-import` for additional modules. Use `--source-root src` for an
explicit import root. Keep the report outside the evaluated repository.
Use `--trusted-author` only after confirming same-repository origin and
trusted authorship. Forks are unsupported. If the histories diverge, review
the reported merge base before supplying its full SHA with `--approved-base`.

| Exit | Result | What to do |
|---|---|---|
| 0 | PASS | Review what ran and what was left unchecked. |
| 1 | FAIL | Open the repeated failure and replay it after fixing the change. |
| 2 | INCOMPLETE or report write error | Read the diagnostic and retry. A write error preserves the computed verdict on stdout. |
| 3 | WARN | Review changes in test coverage, expectations or behavior. |
| 4 | NOT CHECKED | Review the trust decision or unsupported change. |

Evidence is process-reported by the project's pytest run; valid only for trusted authors.
Passing tests cannot rule out untested bugs. For a local visual summary, follow
the [React and Vite viewer instructions](ui/README.md) and open `report.md`.

### Check an explicit reviewer rule

Add `--harness /review/harness.py --expectations /review/expectations.json`
to the command above. Keep both files outside the target repository. See
the [sibling selector harness](validation/recovery/inputs/ss304/harness.py)
and [matching rule](validation/recovery/inputs/ss304/expectations.json).

Use schema version 1. Set `harness_digest` to `sha256:` followed by the
lowercase SHA-256 of the exact harness bytes. Supply one entry per case with
its `case_id`, exact JSON `input` and either `result` or `exception_type`.
The file limit is 64 KiB. Review the rule before running either revision.

The harness runs twice on each side. A base that meets the rule and a head
that repeatedly breaks it gives FAIL. The Diagnostics section shows the
expected value and both observations. A repaired rule leaves other warnings
intact. A rule already broken on both sides gives at least WARN. Without
rules a stable difference triggers a warning. Missing or inconsistent
evidence cannot establish success. Independent line observations describe
the harness only. They do not measure pytest coverage.

Pytest subtests appear as child outcomes. The execution count counts each
collected parent once, so the sum of individual outcomes can be larger.

## Version 1 readiness

The [recovery candidate](validation/recovery/summary.md) met the scoped
gate on ten fresh historical PRs from two repositories. All 30 runs
produced line evidence and matched across three attempts per PR.
One PR passed, eight raised warnings and one correctly failed the
reviewer's sibling-selector rule. There were no false failures on the
nine intended changes. Only one known regression was in this round.
Run `python validation/recovery/verify.py` to audit the evidence offline.

### Previous round

The [ten-PR validation](validation/real-10/summary.md) **failed the release gate**.
Three cases returned WARN and seven were INCOMPLETE. Neither historical
regression received FAIL. All 30 reports are available. The results repeated
consistently, including the incomplete checks. A failed evidence check leaves
the PR unresolved.

To verify the archive offline, run
`python validation/real-10/verify.py` with Python 3.12.
Exit 0 means the archived evidence agrees with the recorded results.
The release decision is in the summary.

## WP10 validation and support boundaries

The [WP10 smoke test](validation/summary.md) met its thresholds in 15 runs.
Two historical changes passed their selected tests. Three planted cases
produced two repeatable failures and one warning about a weakened test.
All five cases agreed across three runs each. The sample covers one repository
and one test file per case. The [runbook](docs/wp10-runbook.md) describes
the broader validation still needed.

| Supported by this check | Outside this check |
|---|---|
| Trusted authors in the same repository | Forks and hostile authors |
| Committed Python revisions, flat or src layout | Other languages, symlinks and submodules |
| Offline pytest with a reviewed lock and pinned image | New dependencies or live services requiring another environment |
| Behavior covered by selected tests or an optional harness | Untested behavior or automatic proof of ticket compliance |

The rest of this README describes the original project specification and roadmap.

---

## 1. The problem

When an AI agent writes both the code and its tests from the same prompt, both inherit the same misunderstanding of the requirements. The result is a green CI run that asserts what the buggy code does, not what the ticket asked for.

Reported side effects of AI-assisted development (from a research pass over Reddit, Hacker News, GitHub issues and engineering blogs, late 2026; not all independently verified):

- Tautological AI-generated tests passing broken logic (Pie Engineering blog, Forbes Tech Council, Oct 2026).
- PR review volume and size growing sharply after AI adoption (Faros AI data via LevelUpGo, Sep 2026).
- Maintainers pushing back on AI-generated submissions (e.g. QGIS discussion on Hacker News, Oct 2026).

Treat the numbers in those sources as indicative until you check them yourself. Part of your validation work is confirming that this pain is real for the people you interview.

## 2. The idea

For every AI-tagged PR:

1. Find the **linked ticket** (acceptance criteria) and the **changed functions**.
2. Extract only the **public signatures and docstrings** of those functions. Implementation bodies are never shown to the test generator.
3. Ask an LLM to turn the ticket plus signatures into **property-based tests** (structured JSON, validated).
4. Run those spec tests against the PR's code inside a **sandbox**.
5. Run **mutation testing** on the changed lines using the **PR's own tests** to measure whether they would catch injected bugs.
6. Post a report: failing spec tests with **counterexample inputs**, plus **surviving mutants** (proof the PR's tests are weak).

The key design principle is **information isolation**: the test author never sees the implementation, so it cannot copy the implementation's mistakes.

## 3. What makes the verdict deterministic

The LLM is used for exactly one job: drafting tests from the ticket. Everything that decides pass or fail is executed code.

| Signal | How it is produced | LLM involved? |
|---|---|---|
| Spec test failure + counterexample | Hypothesis runs generated tests against the PR code | Only to write the tests |
| Mutation kill score | mutmut (or a custom AST mutator) mutates changed lines, runs the PR's tests | No |
| Surviving mutants | Mutants that no PR test killed | No |
| Cost, latency, token counts | Measured per run | No |

**Honest caveat:** an LLM-written test can itself be wrong (misreading the ticket). So a spec-test failure is reported as *"needs human review with this counterexample"*, not an automatic block, unless it fails reproducibly and passes your validation checks (see section 8). Measuring and reducing this false-positive rate is the central engineering problem of the project.

## 4. Architecture (3 components)

```
 PR diff + ticket
        |
        v
+--------------------+     +-------------------------+     +--------------------+
| 1. Spec Extractor  | --> | 2. Test Generator       | --> | 3. Verifier        |
|  - parse diff      |     |  - LLM (structured out) |     |  - Docker sandbox  |
|  - ast: signatures |     |  - Pydantic validation  |     |  - run spec tests  |
|  - strip bodies    |     |  - retries, caching     |     |  - run mutation    |
|  - fetch ticket    |     |  - cost tracking        |     |  - build report    |
+--------------------+     +-------------------------+     +--------------------+
                                                                    |
                                                                    v
                                                      GitHub Check / PR comment
```

1. **Spec Extractor.** Parses the diff and Python `ast` to get changed functions' signatures and docstrings, and fetches the ticket text. Guarantees no implementation body reaches the generator.
2. **Test Generator.** Prompts the LLM to output a JSON list of properties and example cases, validates it with Pydantic, converts it into Hypothesis tests, retries on invalid output, caches results, logs token cost.
3. **Verifier.** Runs everything in a Docker container with CPU, memory, time and network limits. Executes spec tests, then mutation testing, then produces the report.

## 5. MVP scope (4 to 6 weeks of focused work)

In scope:
- Python projects only, `pytest` + `hypothesis` + `mutmut`.
- CLI: `specoracle check --ticket ticket.md --base main --head my-branch`.
- Mutation testing limited to **lines changed in the PR**, to keep runtime short.
- Markdown report; optional GitHub Action wrapper at the end.
- An eval harness with a hand-built golden set (section 9).

Out of scope for the MVP:
- Other languages (TypeScript with Stryker and fast-check is a later extension).
- Jira/Linear integrations (read the ticket from a file or GitHub issue first).
- Dashboards, auth, multi-user SaaS.
- Fine-tuning or agent frameworks. Write the plain loop yourself.

## 6. Tech stack

| Area | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | Where the tooling lives |
| Env/packaging | `uv` or `venv` + `pip` | Simple, reproducible |
| LLM access | Anthropic or OpenAI API (pick one first) | Structured output, token usage reporting |
| Validation | Pydantic | Schema-check every model output |
| Testing | pytest, Hypothesis | Property-based tests |
| Mutation | mutmut (check current docs; its config changed across versions) | Deterministic mutants |
| Parsing | stdlib `ast`, `git diff` | Signatures and changed lines |
| Sandbox | Docker (Python Docker SDK or subprocess) | Run untrusted generated code safely |
| Cache | Redis or a local file cache | Avoid paying twice for the same prompt |
| Storage | Postgres or SQLite | Eval results over time |
| CI | GitHub Actions | Ship as an Action |
| Optional tracing | Langfuse or structured JSON logs | See every LLM call |

## 7. Repo layout (suggested)

```
specoracle/
  README.md
  pyproject.toml
  src/specoracle/
    cli.py               # entry point
    extract/             # diff parsing, ast signatures, ticket loading
    generate/            # prompts, schemas, LLM client, caching
    verify/              # sandbox runner, spec-test runner, mutation runner
    report/              # markdown / GitHub Check output
    cost.py              # token + cost accounting
  evals/
    cases/               # golden set (see section 9)
    run_evals.py         # computes metrics, compares against baselines
    results/             # stored run outputs
  tests/                 # unit tests for SpecOracle itself
  examples/              # small demo repo with a buggy AI-style PR
  .github/workflows/
```

## 8. How a run works, step by step

1. **Input:** a base ref, a head ref, and a ticket (file or issue).
2. **Diff:** list changed Python files and changed line ranges.
3. **Extract:** for each changed function, record name, signature, type hints, docstring. Discard the body.
4. **Generate:** send the ticket + signatures to the LLM with a strict JSON schema asking for properties (e.g. "output is sorted", "never negative", "idempotent") and concrete example cases. Validate; retry up to N times.
5. **Compile:** turn validated JSON into Hypothesis test files.
6. **Validate the tests themselves** (reduces false positives):
   - they must run and import cleanly,
   - they must be stable across repeated runs (fixed seeds, reproducible failures),
   - optionally they must pass against a known-good reference when one exists (used heavily in evals).
7. **Run in sandbox:** execute spec tests on the PR code; capture failures and the minimal counterexample.
8. **Mutate:** run mutmut on changed lines against the PR's own tests; record killed vs surviving mutants.
9. **Report:** show failing spec tests with counterexamples, the mutation kill score, the top surviving mutants (with the line changed), and cost/latency.

### Run the labeled demo check

Install the local command once, build the pinned sandbox image, then run the check against the selected Git refs:

```powershell
python -m pip install -e .
docker build -f evals/cases/boundary_eligibility/Dockerfile -t specoracle-boundary-eligibility:latest .
specoracle check --base cb91570 --head 857fef0 --case-dir evals/cases/boundary_eligibility --ticket ticket.md --plan spec_plan.json --implementation good_impl.py --tests pr_tests.py --target is_eligible --image specoracle-boundary-eligibility:latest --report artifacts/t7-demo.md
```

The Markdown report at `artifacts/t7-demo.md` records the evaluated revision, spec-test result, mutation score, surviving edits and stated limitations. The weak labeled suite should leave the age-18 boundary mutant alive. A missing baseline, sandbox/setup failure, timeout, incomplete mutation run, or absent score must be reported as **INCOMPLETE**, and the command must return a nonzero status rather than silently passing. This demo uses the checked-in structured plan so it does not require a model API key.

The report also shows elapsed check time and generation usage. This offline demo labels the checked-in plan as a replay, with zero provider calls, no model token usage and `$0.00` generation spend. A measured generation run reports input/output tokens, latency and cache status; cost is shown only when a token rate is configured.

After the GitHub Actions workflow is merged to `main`, it runs for pull requests targeting `main` that change the boundary demo implementation. The workflow runs the trusted base-branch CLI and image, reads the requested PR commit through Git objects, and executes staged PR files only in Docker. The report appears in the Actions run summary after its revision header is verified. Manual dispatch accepts base and head commit SHAs from this repository. The workflow has read-only contents permission and does not post PR comments.

Suggested verdict levels (tune with your eval data):
- **Fail:** reproducible spec-test failure with a counterexample.
- **Warn:** mutation kill score below a threshold, or many surviving mutants.
- **Pass:** neither.

## 9. Evaluation plan (the core of the project)

Build this **before** tuning prompts. Every change you make is judged by these numbers.

**Golden dataset.** Each case is a folder with:
- `ticket.md` (the requirement),
- `good_impl.py` (a correct implementation),
- `buggy_impl_*.py` (several implementations with realistic, labeled bugs: off-by-one, missed edge case, wrong boundary, swapped condition),
- `pr_tests.py` (a tautological test suite that passes the buggy code, in the style an AI would write).

Start with 20 to 30 cases, grow over time. Hand-label every bug.

**Metrics:**

| Metric | Meaning |
|---|---|
| Bug detection rate | % of buggy implementations that fail the spec tests |
| False positive rate | % of correct implementations that fail the spec tests |
| Mutation kill score | killed mutants / total mutants for the PR's own tests |
| Weak-test detection | % of tautological suites flagged by surviving mutants |
| Cost per case | tokens and dollars |
| Latency per case | wall-clock seconds |

**Baselines to beat (and report honestly):**
1. Run only the PR's own tests (expected: passes buggy code).
2. Ask an LLM "review this PR against the ticket" (an LLM-as-judge baseline). Compare its catch rate and consistency with your executed-test approach.
3. Spec-test generation *with* the implementation visible, to show that isolation matters.

### Run the checked-in golden set

Build the sandbox image shown in section 8 if it is not already present, then run the deterministic, offline replay from the repository root:

```powershell
python -m evals.run
```

The command requires 20–30 case folders and runs each checked-in plan against its reference and labeled buggy implementation in the restricted sandbox. It also verifies that each weak PR suite passes its labeled bug and evaluates comparison mutants against the reference's declared full source-line scope. It writes `artifacts/golden-evaluation.md`, prints all six metrics with numerators and denominators, and lists incomplete runs. Replay reports zero model calls, tokens, and spend; it does not measure live generation cost. The initial dataset covers integer inclusive thresholds and strict-boundary off-by-one defects, so its rates do not represent general ticket interpretation.

### Compare the three baselines

T-010 compares the PR suite, ticket-based model review, and implementation-visible generated tests over the same cases. Export exact prompts and input hashes first:

```powershell
python -m evals.compare --export-prompts artifacts/t10-prompts.json
```

Capture each requested model response in a fresh context and record its model, timestamp, unique attempt ID, T3 thread link, prompt/input fingerprints, and raw response in `evals/recordings/t10.json`. The recording format and required groups are documented in `evals/recordings/README.md`. Then run:

```powershell
python -m evals.compare --recordings evals/recordings/t10.json
```

The command validates records against the current ticket and implementation files, runs PR tests and generated tests in the restricted Docker sandbox, and writes `artifacts/baseline-comparison.md`. Missing, stale, duplicate, malformed, or incomplete evidence is reported as incomplete; the command exits nonzero. A repeated group counts only when all three attempts complete; detection uses the majority and consistency requires all three to agree. Replaying captures needs no API key, and the report does not infer live model cost or token usage.

The completed comparison uses the corrected cohort and can be replayed with:

```powershell
python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json
```

#### Measured result (2026-12-22)

The [completed comparison artifact](artifacts/baseline-comparison.md) covers all 20 cases for all three methods: PR tests detected **0/20** labeled defects, direct model review detected **20/20**, and implementation-visible generation detected **20/20**. Each method produced **0/20** false positives. Model-review and visible-generation decisions were unanimous for **40/40** groups each. The [analysis](artifacts/phase-0-evaluation-analysis.md) explains the denominators and limits.

This is a synthetic dataset of inclusive integer thresholds and strict-boundary off-by-one defects. The results do not estimate performance on other requirement types. The earlier incomplete Docker replay is retained as historical evidence in [the first corrected replay](artifacts/baseline-comparison-2026-12-21-v2.md); the successful v2 replay is [here](artifacts/baseline-comparison-2026-12-21-v2-replay.md).

**Experiments worth running:**
- Prompt variants, with and without few-shot examples.
- Small vs large model, with cost vs detection tradeoff.
- Number of generated properties vs detection and false positives.
- Caching effect on cost.

## 10. Risks and open problems

- **False positives from wrong tests.** The generator may misread an ambiguous ticket. Mitigations: reproducibility checks, "needs review" wording, measuring the rate.
- **Ambiguous tickets.** If the spec is vague, tests will be vague. Consider reporting "ticket too ambiguous" rather than guessing.
- **Mutation testing is slow.** Restrict to changed lines and set a timeout. Equivalent mutants (changes that don't alter behavior) inflate survivor counts, so report them cautiously.
- **Sandboxing generated code.** Never run it on the host. Use Docker with no network, memory/CPU/time limits, and a read-only mount where possible.
- **Prompt injection.** Ticket text is untrusted input. Treat it as data, constrain output through the schema, and test with a malicious ticket.
- **Competition.** Related tools exist (e.g. CodeRabbit, Qodo, Greptile for AI review; Stryker and mutmut for mutation testing). Your differentiator is the combination: spec-only test generation plus mutation-based proof. Verify the current feature sets of these tools yourself before claiming novelty.
- **Native platform risk.** GitHub, Cursor and others may build something similar. This is a learning and portfolio project first; do not plan around beating them commercially.

## 11. Milestones and acceptance tests

| # | Milestone | Done when |
|---|---|---|
| M1 | Spec extractor | Given a sample file, returns signatures with bodies stripped; a test proves no body text leaks |
| M2 | Test generator | Given a ticket + signatures, returns schema-valid JSON in at least 9 of 10 runs; invalid output triggers retry |
| M3 | Spec tests run | Generated Hypothesis tests execute and report a counterexample on a known-buggy function |
| M4 | Sandbox | Generated code runs in Docker with no network and a hard timeout; an infinite loop is killed cleanly |
| M5 | Mutation | Kill score computed for changed lines only; a tautological suite scores visibly lower than a good one |
| M6 | Eval harness | One command runs all golden cases and prints the metrics table |
| M7 | Baselines | The three baselines from section 9 are implemented and compared |
| M8 | Cost and caching | Per-run cost shown; repeat run hits cache and costs near zero |
| M9 | GitHub Action | Runs on a demo PR and publishes the report in the Actions summary |
| M10 | Write-up | Blog or README results section with real numbers and failure analysis |

## 12. What you need to learn (in order)

1. **Python for a Java developer:** venv, type hints, dataclasses, Pydantic, `async`, FastAPI basics, `subprocess`.
2. **LLM fundamentals:** tokens, tokenization (build a small BPE tokenizer), embeddings, next-token generation, temperature, context windows, calling an LLM API.
3. **Prompting and structured output:** system vs user messages, few-shot examples, JSON schema output, validation and retries, tool calling, prompt injection basics.
4. **RAG (only as needed):** chunking, vector search with pgvector, hybrid search, reranking, citing sources. Useful later for pulling in related docs and code as context.
5. **Evals:** golden datasets, precision/recall, false positives, regression runs, why LLM-as-judge is unreliable and how to calibrate it.
6. **Testing theory this project depends on:** pytest, property-based testing (Hypothesis), mutation testing (mutants, killed vs survived, equivalent mutants), coverage vs real test quality, Python `ast`.
7. **Sandboxing:** Docker resource limits, no-network containers, running untrusted code safely.
8. **Production basics:** cost tracking, caching with Redis, retries and timeouts, logging LLM calls, GitHub Actions.
9. **Side modules for fundamentals (optional but recommended):** a tokenizer from scratch and a tiny GPT-style model from scratch, to understand what happens inside the models you call.

Suggested approach: finish topics 1 to 3 and 5 to 6 at a basic level, then start the project and learn the rest as milestones demand.

## 13. Glossary

- **Property-based testing:** testing rules that must hold for all inputs (e.g. "reversing a list twice returns the original") instead of single examples.
- **Mutation testing:** deliberately inserting small bugs (mutants) into code and checking whether the tests fail. A mutant that no test catches *survives*.
- **Kill score:** killed mutants divided by total mutants.
- **Tautological test:** a test that only restates what the code already does, so it cannot detect a wrong implementation.
- **Information isolation:** keeping the test author from seeing the implementation.
- **Golden set:** a small, hand-labeled dataset used to measure your system.
- **False positive:** the tool flags correct code as broken.
- **Structured output:** forcing model output into a fixed schema (e.g. JSON) and validating it.

## 14. Validation before and during the build

Because this is a learning project, validation is optional, but it makes the portfolio story stronger. Ask a few developers who use AI coding tools:

1. "Describe the last bug that passed CI but should have been caught in review. What did your tests miss?"
2. "If a PR check generated tests only from the ticket and showed you a failing counterexample, would you trust it? What would make you ignore it?"

Their answers tell you which false-positive rate is tolerable.

## 15. Resume framing (fill in with your real numbers)

> Built SpecOracle, a CI gate that verifies AI-written PRs by generating spec-only property tests from tickets and fault-injecting changed code with mutation testing; on a hand-labeled set of N cases it caught X% of seeded bugs with a Y% false-positive rate at $Z per PR.

Only claim numbers your eval harness actually produced.

## 16. Stretch goals

- TypeScript support (Stryker, fast-check).
- Jira/Linear ticket integration.
- RAG over the repo and docs to enrich the spec context.
- Model routing: small model for easy functions, larger one for hard ones.
- Comparing against a local quantized model to study the cost vs quality tradeoff.
- Tracing dashboard (Langfuse) for every LLM call.

## Real-PR readiness plan

This is the proposed engineering plan for making SpecOracle useful on real
pull requests. It is a plan, not a claim that the phases below are implemented
or passed. Keep this section as the durable source of context across sessions.
Each phase gets its own branch and independent review. Do not score a validation
round while changing the tool, and do not merge or post a GitHub review until
the owner has reviewed the evidence and explicitly authorized that action.

### Readiness gate

Before scoring, freeze a list of at least 10 real PRs from at least two
repositories, their exact base/head SHAs, linked task sources, and known ground
truth. Proposed thresholds to approve before the first scored run:

1. At least 7 of 10 PRs receive a completed verdict without editing the PR.
2. Every known bug-introducing PR in the frozen set is reported **FAIL**.
3. No known-good PR in the set is reported **FAIL**.
4. Three runs of the same pinned input produce the same verdict and evidence.
5. Every report lists changed lines the selected checks never executed.

Passing this gate means only that the frozen PRs met these thresholds. It does
not establish a general detection rate or prove that code is bug-free.

### Phase 0 — Reconcile the baseline

Use the current `main` branch as the comparison baseline. At the start of this
phase it points to `a730a2782bef50ad56ad668d00ed6fc36c312020`. Compare each
finding below against that exact commit and current phase worktree; record it
as present, fixed, or not verifiable with file and line evidence. Keep all
pre-existing feature-branch edits intact and out of the baseline branch. The
uploaded zip was an earlier reference; the owner has clarified that current
`main`, not commit `248e3fb`, is the code baseline for this phase.

| Finding to reconcile | Known evidence at `248e3fb` | Phase |
|---|---|---:|
| Generated tests are concatenated with PR tests for mutation | **PRESENT** — `harness/coordinator.py:158-177` | 1 |
| Third-party imports can be rejected during staging | **PRESENT** — `verify/staging.py:128-209` allows stdlib or staged modules only | 2 |
| Only one test file is staged and `conftest.py` is absent | **PRESENT** — `verify/mutation_runner.py:21-28, 112-154` invokes one `pr_tests.py`; no project `conftest.py` is staged | 2 |
| Plans are bounded integer inputs with Boolean or built-in exception results | **PRESENT** — `generate/plan.py:15, 193-219, 589-592` | 3 |
| Extraction is limited to public top-level synchronous functions | **PRESENT** — `extract/parser.py:1-3, 179-192` | 4 |
| Mutation operators cover comparisons only | **PRESENT** — `verify/mutation.py:13, 39-56` | 5 |
| Ollama response schema only emits the threshold plan | **PRESENT** — `generate/ollama.py:11-64` | 7 |
| GitHub Actions workflow is fixture-specific | **PRESENT** — `.github/workflows/specoracle-demo.yml:8, 86-98` | 8 |

The baseline audit is recorded in
`artifacts/phase-0-baseline-reconciliation.md` against `main` at the SHA above.
The full baseline suite result and skip reasons are recorded there as well.
The HTTPX #4002 dry-run is recorded in
`artifacts/httpx-4002-independent-evidence.md` as `blocked: unsupported`; it
is independent evidence, not a SpecOracle result.

**Gate:** one named baseline commit, a completed finding-by-finding comparison,
and recorded skip reasons. Do not mark a finding fixed based on a later branch
without checking its actual code and tests.

### Phase 1 — Make verdicts honest

- Run mutation against PR tests only. If generated tests are also evaluated
  against mutants, report that as a separate, clearly named measurement.
- A confirmed requirement mismatch remains **FAIL** even if mutation testing
  is skipped or incomplete.
- Explain target rejection precisely (for example, private, method, async, or
  unsupported signature) instead of collapsing causes into “absent or
  ambiguous.”
- Zero generated mutants means “no mutants for these lines”; it is not a pass.
- Add regression cases for both a buggy implementation and a weak test suite,
  including FAIL with skipped mutation and WARN with no requirement mismatch.

**Gate:** the known buggy case is **FAIL**, the weak-test case is **WARN**, and
the requirement failure remains visible when mutation cannot run.

### Phase 2 — Run real projects reproducibly

- Stage a committed snapshot of the whole repository at each exact revision so
  package context, relative imports, `conftest.py`, fixtures, and plugins are
  available.
- Run the project's own test command inside Docker. Do not silently omit a
  test file or skip a dependency-related failure.
- Build images only from reviewer-approved Dockerfiles and lockfiles from the
  trusted base. If the PR changes dependencies, stop with **INCOMPLETE** until
  a reviewer approves the image change.
- Keep network disabled, source read-only, the process non-root, capabilities
  dropped, and resource/output limits enforced.
- Verify and report that imports resolve to the staged revision, not an
  installed copy. Distinguish missing dependencies from unsupported or unsafe
  imports.
- Record image digest, Python version, project command, dependency lock, exact
  revisions, timeouts, and resource budgets.

**Gate:** HTTPX base and head suites run inside the sandbox with the observed
counts from the independent dry run, subject to pinned dependencies and any
clearly recorded environment differences.

### Phase 3 — Compare base and head behavior

Implement a deterministic command such as
`specoracle compare --base <sha> --head <sha> --harness <reviewer-owned-file> --image <tag> --expected-import <module> --report <path>`.
The harness is executable code, so it must be supplied and reviewed by a
trusted reviewer. It must not come from the PR or be generated directly by a
model. Record its digest, seed, and public inputs. Its output should contain
one bounded record per case: case ID, result or exception type, and visible
state.

| Verdict | Meaning |
|---|---|
| **DIFFERENT** | A repeatable base/head difference exists; list cases for human review. Expected differences require a reviewer allowlist and reason. |
| **NO DIFFERENCE OBSERVED** | No difference for the recorded inputs only; never proof of equivalence. |
| **INCOMPLETE** | A side failed, timed out, imported the wrong revision, was nondeterministic, or produced truncated/invalid output. |

Run each side twice and detect side-to-self nondeterminism. Bound output and
input sizes; reject malformed records and duplicate case IDs. Report changed
head lines the harness did not execute. State that code-under-test and harness
share a process and hostile PR code could forge observations; this path checks
honest regressions, not hostile code. Add a harness self-test with planted
defects that must be detected.

**Gate:** HTTPX #4002 reports cases, differences, unexecuted changed lines,
repeatability, and planted-defect results. A clean result is phrased only as
“no difference observed for these inputs.”

### Phase 4 — Reach more targets safely

Extend requirement-plan extraction to methods, private helpers, and async
functions only through an explicit reviewer-owned setup adapter. Add strings,
bytes, lists, or object/state inputs only when a real PR requires them. Every
adapter must be data-only or allowlisted, bounded, and isolated; it must reject
arbitrary imports, expressions, constructors, and attribute traversal.

**Gate:** each supported target kind has a positive test and a clear rejection
test for unsupported cases. Reports name the exact reason a target was not
selected.

### Phase 5 — Make mutation useful

First evaluate an existing mutation tool such as mutmut inside the sandbox.
Only add custom operators if the evaluation shows a concrete gap. Candidate
operators include Boolean logic, `not`, arithmetic, numeric constants, slice
bounds, removed statements, and return values. Mutate changed lines across all
changed files; make runtime and mutant budgets configurable and report every
error, timeout, survivor, and unrun mutant. A reviewer may label an equivalent
survivor only with a recorded reason.

**Gate:** a refactor like HTTPX #4002 produces a nonzero, reviewable mutant set
or the report explicitly says no useful mutants were generated.

### Phase 6 — Account for whole-PR coverage

Check every changed behavior function, not just one selected target. For each
changed line, report whether it was executed and compared, executed only, or
never executed. Account for added, modified, deleted, and renamed paths,
unmatched ticket clauses, and changes outside selected callables.

**Gate:** a multi-file PR report accounts for every changed behavior file and
line, with uncovered items blocking a clean PR-wide result.

### Phase 7 — Keep local-model use optional

Do this only after the deterministic path works. A local model may propose
inputs, edge cases, or a harness draft from the ticket and approved public
interface. A human reviews, edits, and saves the proposal. The model never
decides PASS or FAIL. Do not send implementation bodies or PR test bodies to
generation unless the information-isolation policy is separately reviewed and
changed. Validate every added plan family with good and bad cases and preserve
older replay behavior.

**Gate:** show proposed cases that found gaps in the reviewed hand-written
harness. If the model finds none, remove or defer the feature.

### Phase 8 — Generalize GitHub Actions

Use a generic workflow that reads `.specoracle.toml` and harness files from a
trusted base revision. Pin SpecOracle to a full commit SHA. Grant only
`contents: read`, keep secrets out of jobs that execute PR code, and show fork
PRs as **NOT CHECKED**. Review `pull_request_target` trust boundaries before
public use. Do not modify workflow permissions or repository policy as part of
this plan without separate approval.

**Gate:** a real same-repository PR reports its exact head SHA and full report
without a workflow edit per PR; fork behavior is **NOT CHECKED** and tokenless.

### Phase 9 — Freeze and score a validation set

Run only after phases 0–3 pass. Freeze at least 10 PRs across at least two
repositories, including refactors, bug fixes, and historically
bug-introducing changes. Record known truth and thresholds before any run.
Do not modify the tool during scoring; fix afterwards and use fresh PRs for a
new score.

| PR | Type | Known truth | Verdict | Changed lines unexecuted | Manual effort | Correct? |
|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |

**Gate:** publish per-PR results, misses, false alarms, incomplete cases, and
denominators. Do not call the sample representative of all pull requests.

### HTTPX #4002: independent dry-run evidence and Docker follow-up

The reported run compared `encode/httpx` base `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
and head `2710ee095137b83f1c81cd9d25d1b05e8f14f479`, with Python 3.12.3,
directly on the host. It is **independent evidence**, not a SpecOracle result:

- 54,649 public `Response` observations had 0 base/head differences.
- 468 of 48,229 unique content-type strings reached the new regex fast path.
- Planted chunker and charset defects were caught (645 and 164 differences).
- A planted byte-counter defect was not observable because construction reset
  the counter immediately afterward.
- Selected project tests reported base 874 passed and head 914 passed; head
  tests against base had 21 expected optimization-specific failures.
- Unpinned `chardet` caused 4 additional failures on both sides; pin
  `chardet==5.2.0` for reproduction.

Allowed conclusion: no behavior difference was found for the listed inputs and
methods. Not covered: real network streams, subclassed or monkeypatched
responses, custom stream classes, callable `default_encoding`, concurrency,
`elapsed`, and performance. Keep this record labelled **independent evidence**
and **blocked: unsupported** for SpecOracle until the deterministic compare
command is implemented.

The submitted `observe.py` and `compare.py` are references, not drop-in product
code. The observer description allows a zero-sized chunk choice that may leave
the offset unchanged for an iteration; the prototype was not available for
reproduction here, so an indefinite hang is not established. Before adapting
it, guarantee progress and add a bounded case/time budget. The comparator also
needs bounded input size, schema checks, unique case IDs, and explicit
missing-vs-null handling. Keep the useful parts: seeded input generation,
public behavior observations, deterministic JSON, and listing counterexamples.
Reproduce inside Docker with network disabled, exact imported checkout paths
printed to stderr, and a planted defect that must produce **DIFFERENT**. Record
dependency pins and any unmet environment requirement; never silently skip
tests.

### Order of work and current planning state

1. Phase 0 baseline reconciliation.
2. Phase 1 honest verdict and mutation separation.
3. Phase 2 whole-project staging and own-test execution.
4. Phase 3 deterministic base/head comparison.
5. Phase 9 frozen validation round.
6. Phases 4–8 only when the validation round or a real PR shows that capability
   is needed.

Phase 0's baseline comparison and suite outcome are recorded in
`artifacts/phase-0-baseline-reconciliation.md`. Keep the prior `248e3fb`
interim branch and the original feature worktree intact. After Phase 0 review
and closeout, begin Phase 1 on its own branch; do not start scoring until
phases 0–3 pass.

## 17. License and disclaimer

Choose a license (MIT is common for portfolio projects). This tool produces evidence to help review code; it does not replace human review.
