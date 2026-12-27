# SpecOracle

**A CI gate that checks AI-written pull requests against the ticket, not against the PR's own tests.**

SpecOracle ignores the tests an AI agent wrote, generates independent tests from the ticket alone, runs them against the PR, and fault-injects the changed code to see whether the PR's own tests would even notice a bug. The verdict comes from executed code, not from an LLM's opinion.

> Status: planning. This README is the project spec and the learning map.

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

## Pull request scope and status

For setup in your own GitHub Actions workflow, see the
[GitHub Actions installation guide](docs/installation/github-actions.md).

Use `specoracle scope` to inventory every committed path between the merge base
and the requested head without running repository code, tests, Docker, or a
model:

```bash
specoracle scope --base main --head my-branch --report artifacts/scope.md
```

The scope report is always `NOT CHECKED` for behavior. A normal
`specoracle check` also records that inventory before it starts Docker or
test-plan generation. Its top-level status describes the whole pull request, while
`Target status` describes the selected Python callable:

- `PASS` (exit 0): the eligible changed Python implementation passed and every
  changed hunk is accounted for inside that callable, with no other changed
  endpoint left unverified.
- `FAIL` (exit 1): completed evidence for an eligible changed target confirms
  a mismatch.
- `WARN` (exit 2): target evidence is usable, but another changed path, callable,
  or hunk remains unverified. Documentation, assets, tests, configuration,
  unsupported languages, and unknown paths are visible and block a PR-wide
  `PASS`.
- `INCOMPLETE` (exit 1): inventory, target selection, required execution, or
  report safety could not be established.
- `NOT CHECKED` (exit 2): no eligible changed production Python target exists.

Reports are written atomically only after their destinations are checked
against Git metadata, tracked files, and reviewer inputs. Paths and ticket text
are rendered as inert report content. Stage 2 does not run non-Python changes
or infer safety from their file names.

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

After the GitHub Actions workflow is merged to `main`, it starts for same-repository pull requests opened, synchronized, or reopened against `main`. It evaluates the boundary demo; changes outside the selected boundary target may be reported as **NOT CHECKED**. The workflow runs the trusted base-branch CLI and image, reads the requested PR commit through Git objects, and executes staged PR files only in Docker. The report appears in the Actions run summary after its revision header is verified. Fork pull requests are reported as **NOT CHECKED**. Manual dispatch is not supported because GitHub runs the workflow definition from the selected ref. The workflow has read-only contents permission and does not post PR comments.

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

### Run the Stage 3 callable evaluation

Build the sandbox image if needed, then run the deterministic saved-plan replay:

```powershell
docker build -f evals/cases/boundary_eligibility/Dockerfile -t specoracle-boundary-eligibility:latest .
python -m evals.stage3_realistic
```

This synthetic fixture set checks three supported callables across two files, two labeled defects, a regression, unclear and unsupported cases, and a partial target failure. Counts are limited to these fixtures and are not estimates of general PR performance.

For local multi-callable reviews, pass `--approved-target-plan path/to/file.py::callable=plan.json` once per linked callable whose approved argument or assertion differs from the primary plan. These reviewer-owned plan files are supported in replay and live generation modes and are protected inputs during report writes.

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

## 17. License and disclaimer

Choose a license (MIT is common for portfolio projects). This tool produces evidence to help review code; it does not replace human review.
