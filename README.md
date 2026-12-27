# SpecOracle

**Executable evidence for ticket compliance and pull-request test quality.**

SpecOracle extracts changed Python interfaces from committed Git revisions, builds or replays validated test plans, and runs tests and changed-line mutations in a restricted Docker environment. It reports what was checked, what passed or failed, and what remains unverified.

> **Project status:** Early-stage research prototype. The GitHub Actions install flow and Stage 5 pilot kit are merged. Stage 4 first-user acceptance and the real Stage 5 pilot are still open. See the [roadmap](docs/specs/product-vision-and-roadmap.md) and [current handoff](docs/handoff.md).

[Architecture](#architecture) · [Install and try it](#install-and-try-it) · [Testing](#development-and-tests) · [Roadmap](#roadmap-and-human-verification)

## What it does

- Inventories all committed changes between a base and head revision.
- Extracts public Python callable signatures and docstrings from Git objects.
- Builds test-plan requests from reviewer-approved ticket text and interface fields; validates plans before compiling tests.
- Runs generated tests and the submitted PR tests in a restricted Docker sandbox.
- Measures whether PR tests catch mutations on changed lines.
- Produces a Markdown report with explicit evidence and status.
- Supports a separate, strict adapter check for in-process WSGI and disposable SQLite examples.

The generator does not receive implementation bodies. Execution and mutation outcomes come from code, not an LLM verdict. Generated tests can still misunderstand an ambiguous ticket, so a failure needs human review.

## Architecture

```mermaid
flowchart LR
  subgraph TRUST[Trusted review inputs]
    PR[Pull request<br/>base SHA + head SHA]
    TICKET[Reviewer-owned ticket]
    PLAN[Approved plan<br/>or local generator]
    POLICY[Target + test selection]
  end

  subgraph ANALYZE[Host-side analysis]
    INV[Committed change inventory]
    AST[Python AST interface extraction]
    VALIDATE[Plan schema<br/>+ target validation]
    COMPILE[Temporary pytest compilation]
  end

  subgraph ISOLATE[Restricted Docker sandbox]
    INPUT[Read-only staged source<br/>+ tests]
    SPEC[Generated specification tests]
    PRTEST[Project PR tests]
    MUT[Changed-line mutants]
    RESULT[Bounded execution outcomes]
  end

  subgraph REVIEW[Review evidence]
    REPORT[Markdown report<br/>status + coverage + limitations]
    LOCAL[CLI output / report file]
    ACTIONS[GitHub Actions summary]
  end

  PR --> INV --> AST --> VALIDATE
  TICKET --> VALIDATE
  PLAN --> VALIDATE
  POLICY --> VALIDATE
  VALIDATE --> COMPILE --> INPUT
  PR --> INPUT
  INPUT --> SPEC
  INPUT --> PRTEST
  INPUT --> MUT
  SPEC --> RESULT
  PRTEST --> RESULT
  MUT --> RESULT
  RESULT --> REPORT
  REPORT --> LOCAL
  REPORT --> ACTIONS

  classDef trusted fill:#e8f1ff,stroke:#3569a8,color:#132b48,stroke-width:1.5px;
  classDef analysis fill:#f1eaff,stroke:#7651a6,color:#2b1944,stroke-width:1.5px;
  classDef sandbox fill:#fff3d9,stroke:#b87916,color:#422b08,stroke-width:1.5px;
  classDef output fill:#e5f6ec,stroke:#348255,color:#163d27,stroke-width:1.5px;
  class PR,TICKET,PLAN,POLICY trusted;
  class INV,AST,VALIDATE,COMPILE analysis;
  class INPUT,SPEC,PRTEST,MUT,RESULT sandbox;
  class REPORT,LOCAL,ACTIONS output;
```

### Main code areas

| Area | Location | Responsibility |
|---|---|---|
| CLI and coordination | `src/specoracle/cli.py` | Check and scope commands, status aggregation |
| Git and Python extraction | `src/specoracle/extract/` | Committed revisions, changed callables, public interface fields |
| Plans and generation | `src/specoracle/generate/` | Requests, provider adapters, schemas, plan validation and compilation |
| Verification | `src/specoracle/verify/` | Restricted sandbox, specification tests, mutation runs, temporary adapters |
| Reports | `src/specoracle/report.py` | Markdown evidence and safe report output |
| Labeled evaluations | `evals/` | Golden cases, repeatable evaluation and baseline comparison |
| GitHub demo | `.github/workflows/specoracle-demo.yml` | Trusted-base same-repository PR workflow |

## Install and try it

### Requirements

- Python 3.11 or newer
- Git
- Docker for sandbox-backed checks and evaluations

Install the package and inspect the available commands:

```powershell
python -m pip install -e .
specoracle --help
specoracle check --help
```

The deterministic replay demos use checked-in plans and do not need a model API key. Live plan generation requires a configured provider.

### Run the labeled evaluations

Build the sandbox image, then run the golden evaluation set:

```powershell
docker build -f evals/cases/boundary_eligibility/Dockerfile -t specoracle-boundary-eligibility:latest .
python -m evals.run
```

Run the Stage 3 multi-callable evaluation:

```powershell
python -m evals.stage3_realistic
```

These evaluations use synthetic, labeled cases. They are regression evidence for those cases, not estimates of general bug-detection performance.

### Run the labeled demo check

Install the CLI, build the case's sandbox image, and run the checked-in replay plan against the labeled Git revisions:

```powershell
python -m pip install -e .
docker build -f evals/cases/boundary_eligibility/Dockerfile -t specoracle-boundary-eligibility:latest .
specoracle check --base cb91570 --head 857fef0 --case-dir evals/cases/boundary_eligibility --ticket ticket.md --plan spec_plan.json --implementation good_impl.py --tests pr_tests.py --target is_eligible --image specoracle-boundary-eligibility:latest --report artifacts/t7-demo.md
```

The report is written to `artifacts/t7-demo.md`. With the current checkout, the target evidence passes and the age-18 boundary mutant is killed; the PR-wide result is **WARN** because this historical revision includes other changed paths outside the selected target. Exit code 2 is an explicit review result, not a failed target check. A missing baseline, sandbox/setup failure, timeout, incomplete mutation run, or absent score must be reported as **INCOMPLETE** with a nonzero exit. The checked-in plan is used without a model API key.

### Use it on a real project PR

The command above is only a fixture smoke test. For a real project PR, select its actual ticket and exact base/head commits, keep the reviewer-owned ticket and approved plan outside the evaluated checkout, and build an image with that project's test dependencies. Follow the [manual real-PR walkthrough](docs/manual-real-pr-check.md) for local and GitHub Actions runs. The checked-in workflow is a configured demo, so adapt its target paths, plan, tests, and image before using it in another project.

The repository's GitHub Actions example is in the [installation guide](docs/installation/github-actions.md). It runs for same-repository pull requests opened, synchronized, or reopened against `main`. Fork pull requests receive a tokenless **NOT CHECKED** result. Manual dispatch is unsupported. The workflow publishes the report to the Actions summary and does not post PR comments.

**Current CI setup blocker:** GitHub is currently blocking this public repository's `pull_request_target` event before jobs start. An Actions administrator must explicitly allow that event in the repository's or organization’s Actions event policy before hosted PR checks can run. See [GitHub's `pull_request_target` security and default policy](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target). This is an external repository policy setting; changing workflow source alone cannot enable it. Do not switch to `pull_request` solely to get a green run because that changes which workflow definition runs and needs a separate security review.

## Reading a report

The top-level status includes whole-PR coverage; `Target status` describes the selected callable.

changes outside the selected boundary target may be reported as **NOT CHECKED**.

| Status | Exit | Meaning |
|---|---:|---|
| **PASS** | 0 | Eligible target evidence passed and all relevant changes were accounted for. |
| **FAIL** | 1 | Completed evidence confirms a requirement mismatch. |
| **WARN** | 2 | Some usable evidence exists, but another changed path, callable, or hunk remains unverified. |
| **INCOMPLETE** | 1 | Required inventory, execution, or report evidence could not be established. |
| **NOT CHECKED** | 2 | No eligible behavior target was checked, or the event is outside the supported boundary. |

Documentation, assets, tests, configuration, unsupported languages, and unknown paths remain visible and prevent a PR-wide **PASS** when they are unverified. Exit code 2 is a review result; the GitHub demo keeps it non-blocking while publishing the report.

### Open a saved report locally

Install Node.js 22.12 or newer and open a terminal at the repository root.

```text
cd ui
npm install
npm run dev
```

Open the local URL printed in the terminal. Use **Report file** to select the
Markdown file written by `specoracle check --report` or `specoracle scope --report`.
For a sample, choose [artifacts/t7-demo.md](artifacts/t7-demo.md). Expand
**Original Markdown** to read the complete report as plain text. The React viewer
reads the file on your device without uploads or model calls.

Press Ctrl+C to stop the development server. From `ui`, run `npm run build`
to build the app into `ui/dist`. Run `npm run preview` and open the printed
local URL to check that build.

## Security and trust boundaries

- Read evaluated source from committed Git revisions, not uncommitted worktree files.
- Send only reviewer-approved ticket text and public interface fields to plan generation.
- Keep reviewer-owned ticket and plan inputs outside the evaluated checkout.
- Run PR code and generated tests only in the restricted Docker sandbox.
- Keep credentials outside the sandbox; the demo workflow uses read-only repository contents permission.
- Treat ticket text, repository content, paths, and generated plans as untrusted data.
- Report missing execution and missing evidence as **INCOMPLETE**, never as a pass.

See [architecture and safety decisions](docs/architecture.md) for details.

## Evaluation evidence

Evaluation results should always include denominators and limitations.

- The Stage 3 fixture set covers three supported callables across two files, two labeled defects, a regression, unclear and unsupported cases, and partial failure. See the [Stage 3 task](docs/tasks/stage-3-s3-03-realistic-evaluation.md).
- The historical T-010 comparison covers 20 synthetic inclusive-threshold cases. PR tests detected **0/20** seeded defects; ticket-based model review and implementation-visible generation each detected **20/20**; each reported **0/20** false positives. These results do not generalize beyond that synthetic dataset. See the [comparison artifact](artifacts/baseline-comparison.md) and [analysis](artifacts/phase-0-evaluation-analysis.md).
- Stage 1 sampled 50 public PRs from a purposive frame. Its recommendation is **revise**; the sample is not representative and no human labels or team interviews were completed. See the [Stage 1 analysis](artifacts/stage-1/analysis.md).

To replay saved model recordings for the three-baseline comparison:

```powershell
python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json
```

The replay validates recordings against current inputs and runs code only in Docker. It does not measure live model cost or latency.

## Roadmap and human verification

The stage numbers below are the product roadmap stages. They are distinct from older implementation-phase numbers.

| Stage | Goal | Current state / remaining gate |
|---:|---|---|
| 0 | Stable base | The latest recorded full suite passed **897 tests, 2 skipped** before the documentation-only Stage 5 merge. Re-run it for a fresh snapshot. |
| 1 | Proof of need | Public-data study recommends **revise**. Human annotation and team feedback remain outstanding. |
| 2 | Any pull request | Implementation is merged; broader product acceptance remains subject to the roadmap gates. |
| 3 | Real Python functions | Per-callable generation and evaluation implementation is merged; see Stage 3 evidence above. |
| 4 | Easy install | Workflow and guide are merged in [PR #14](https://github.com/sohamRaorane/SpamDemolisher/pull/14). S4-03 clean-synthetic first-user acceptance remains pending after two Git revision-resolution failures. |
| 5 | Pilot | Pilot kit is merged in [PR #15](https://github.com/sohamRaorane/SpamDemolisher/pull/15). A human must recruit 3–5 teams and run the four-week pilot; the real-world result is pending. |
| 6 | APIs and databases | WSGI and SQLite adapter code exists. Product-stage acceptance follows the Stage 5 pilot gate. |
| 7 | Paid product and Java | Future target. Billing, support, and Spring Boot acceptance are not complete. |

### What the project owner needs to do

1. Review and complete the Stage 1 human annotation and team-interest work, then decide whether to keep the **revise** recommendation.
2. Resolve Stage 4 S4-03 with a clean synthetic success/known-defect run and a first-user review. The two failed Git revision-resolution attempts were not retried under the repository's stop rule.
3. Recruit 3–5 volunteer teams for Stage 5, get active opt-in, and run the four-week pilot using the [pilot kit](docs/pilot/stage-5/participant-guide.md). Recruitment and pilot data remain with the project owner.
4. Review the pilot report and decide whether Stage 5 passes before beginning the product roadmap's Stage 6 gate.
5. Define and approve acceptance criteria for Stage 7 before billing or Java work begins.

### What can be completed in the repository

- Fix code, documentation, workflow, evaluation, and verification issues within an approved stage.
- Prepare onboarding, test commands, review evidence, and pilot analysis templates.
- Run local unit, integration, Docker, static, and evaluation checks.
- Re-review changes, maintain the handoff, and prepare a branch/PR.

Code changes cannot establish that real teams want the product, keep it enabled, or accept its data handling. Those outcomes need human participation.

## Development and tests

Run from the repository root:

```powershell
python -m pip install -r requirements.txt
python -m pip install ruff mypy
python -B -m pytest -q -p no:cacheprovider
python -m ruff check src tests evals
python -m ruff format --check src tests evals
python -m mypy src
python -m compileall -q src evals
git diff --check
```

Docker-backed tests require a working Docker engine. The [handoff](docs/handoff.md) records the latest commands, results, and known acceptance gaps.

## Risks and limitations

- Generated tests can misunderstand ambiguous requirements and produce false positives.
- Mutation testing can be slow; equivalent mutants can survive without indicating a weak test.
- The sandbox is a security boundary and must not be bypassed for convenience.
- The current GitHub workflow demonstrates one configured target; a pull-request event does not mean every changed function was checked.
- No real-world pilot results are available yet. The Stage 5 kit is ready, but recruitment and the four-week pilot remain pending.
- This is not a universal PR reviewer, multi-language product, or paid service.

## Historical evaluation and design notes

The following sections preserve the project's original evaluation and learning context. Treat proposed future ideas as proposals, not shipped features.

### Evaluation methods

The golden set uses a ticket, known-good implementation, labeled buggy implementations, and a weak PR test suite. Hand-label every bug. Report bug detection, false positives, mutation kill score, weak-test detection, cost, latency, denominators, and incomplete runs.

Compare three baselines on the same cases:

1. PR tests only.
2. Ticket-based model review.
3. Test generation with implementation-visible inputs.

The comparison recordings live in `evals/recordings/`; format and provenance requirements are documented in [recordings README](evals/recordings/README.md). Reproducing a recording does not prove a model's live behavior.

### Glossary

- **Property-based testing:** checking rules across generated inputs, not only hand-picked examples.
- **Mutation testing:** inserting small changes and checking whether tests detect them.
- **Kill score:** killed mutants divided by the scored mutant count.
- **Tautological test:** a test that restates the implementation and does not distinguish correct behavior from a bug.
- **Information isolation:** keeping implementation bodies away from the test-plan generator.
- **Golden set:** hand-labeled cases used to measure system behavior.
- **False positive:** correct code reported as broken.
- **Structured output:** model output constrained to a schema and validated.

### Contributor learning path

For contributors learning the system, useful topics include Python packaging and types; structured model output; property-based and mutation testing; Git object and diff parsing; Docker sandboxing; evaluation design; and GitHub Actions. Build only the fundamentals needed for a change; do not add model frameworks, dashboards, Redis, or other proposed infrastructure without an approved task.

### Future ideas

- TypeScript support with Stryker and fast-check.
- Jira or Linear ticket integration.
- Retrieval over repository documentation.
- Model routing and comparisons with local models.
- Tracing or cost dashboards.
- Billing and Spring Boot support under Stage 7 acceptance.

### Research and portfolio notes

Earlier research references in this repository are exploratory and may be stale. Verify them before making market or competitor claims. Ask developers about recent bugs that passed CI and what evidence would make an independent counterexample useful.

Only publish evaluation numbers that the harness produced. A possible resume description is: “Built SpecOracle, a Python PR reviewer prototype that generates ticket-based tests and measures changed-line mutation coverage; on a hand-labeled dataset of N cases it detected X% of seeded defects with Y% false positives.” Replace every placeholder with measured results.

## License

No license file is currently present. Add and review a license before redistributing the project. SpecOracle provides evidence to support review; it does not replace human review.
