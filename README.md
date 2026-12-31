<div align="center">

# SpecOracle

**Would the original tests still pass after this pull request?**

Compare two Python revisions, rerun the original tests on the proposed code, and inspect the evidence behind each verdict.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-test%20runner-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-isolated%20runs-2496ED?style=flat-square&logo=docker&logoColor=white)
![React](https://img.shields.io/badge/React-report%20viewer-087EA4?style=flat-square&logo=react&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-local%20UI-646CFF?style=flat-square&logo=vite&logoColor=white)

[Example report](validation/recovery/results/ss304/run-1/report.md) · [Architecture](#architecture) · [Run locally](#run-locally) · [Report viewer](#report-viewer) · [Validation](#validation)

</div>

## A regression the project tests missed

[Soup Sieve #304](https://github.com/facelessuser/soupsieve/pull/304) added caching to CSS sibling matching. Consider three elements in document order.

```html
<div><a id="2"></a><b id="3"></b><c id="4"></c></div>
```

The selector `div > :has(~ b)` asks which children have a **later** sibling named `b`. Only the first child qualifies. The proposed code also selected the last child, even though the only `b` came before it.

| Reviewer case | Expected | Base | Pull request | Verdict |
|---|---|---|---|---|
| `later-sibling` | `["2"]` | `["2"]` | `["2", "4"]` | **FAIL** |

A reviewer supplied the [example](validation/recovery/inputs/ss304/harness.py) and [expected result](validation/recovery/inputs/ss304/expectations.json) before validation. SpecOracle ran the example twice on each revision. All three PR checks reproduced the same regression.

[Read the report](validation/recovery/results/ss304/run-1/report.md) · [Inspect the upstream fix](https://github.com/facelessuser/soupsieve/pull/316)

## Architecture

The CLI reads committed Git objects on the host. Project code, pytest and reviewer examples run inside separate Docker containers. The host compares their results and writes a Markdown report.

```mermaid
flowchart TB
    Git["Git repository<br/>Base and head commits"] --> Pre["Preflight<br/>Check revisions, paths and dependencies"]
    Env["Reviewer inputs<br/>Lock file and Docker image ID"] --> Pre
    Pre -->|Eligible| Stage["Stage committed snapshots"]
    Pre -->|Blocked or unsupported| Decision
    subgraph Docker["Isolated Docker runs"]
        B["B · Base code<br/>Base tests"]
        H["H · Head code<br/>Head tests"]
        X["X · Head code<br/>Base tests and conftest.py"]
        Cases["Optional reviewer harness<br/>Twice per revision"]
    end
    Stage --> B
    Stage --> H
    Stage --> X
    Stage -.-> Cases
    B --> Compare["Compare test IDs and outcomes<br/>Repeat candidate failures"]
    H --> Compare
    X --> Compare
    Compare --> Decision["Determine verdict"]
    Cases --> Rules["Compare observations<br/>Check optional expectations"]
    Rules --> Decision
    Decision --> Report["report.md and CLI exit code"]
    Report --> UI["Local React viewer"]
```

| Run | Question it answers |
|---|---|
| **B** · Original code and tests | Which tests already failed before the change? |
| **H** · Proposed code and tests | Which tests broke, disappeared, or started passing? |
| **X** · Original tests on proposed code | Did the PR change a test in a way that hides a behavior change? |

A candidate test regression triggers two more base and head runs. A repeatable new failure can produce `FAIL`. A failure in X alone raises a warning because the intended behavior may have changed. Existing failures are listed separately.

The sandbox disables networking, drops Linux capabilities, runs as a non-root user and limits CPU, memory, processes, runtime and output. The report records the input revisions, image and lock digests, test outcomes, warnings, unchecked items and replay command.

## Run locally

Use **Python 3.11+**, Git and a Docker engine running Linux containers. The commands below use Bash on Linux or WSL2. Run them from a full clone so the demo revisions are available.

```bash
git clone https://github.com/sohamRaorane/SpamDemolisher.git SpecOracle
cd SpecOracle
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
specoracle pr --help
```

### Inspect the results without Docker

```bash
python validation/recovery/verify.py
```

This checks the archived inputs and reports against the frozen manifest, recomputes the comparison metrics and prints the verdicts. It does not execute the PRs. Look for `'passed': True` in the printed metrics.

### Reproduce the sibling selector check

The example uses a separate checkout of Soup Sieve and the reviewed Python 3.12 environment from the validation archive. Docker needs network access to build the image. The test containers run offline.

```bash
WORK=$(mktemp -d)
INPUT="$PWD/validation/recovery/inputs/ss304"
git clone https://github.com/facelessuser/soupsieve.git "$WORK/soupsieve"
git -C "$WORK/soupsieve" fetch origin refs/pull/304/head

mkdir "$WORK/image"
cp "$INPUT/Dockerfile" "$INPUT/requirements.lock" "$WORK/image/"
LOCK_SHA=$(sha256sum "$WORK/image/requirements.lock" | cut -d ' ' -f 1)
docker build --build-arg REQUIREMENTS_LOCK_SHA256="$LOCK_SHA" \
  -t specoracle-soupsieve:local "$WORK/image"
IMAGE_ID=$(docker image inspect --format '{{.Id}}' specoracle-soupsieve:local)

specoracle pr --repo "$WORK/soupsieve" \
  --base 537d072664390021db756f9d158f4a68b85ff930 \
  --head 5dcff9849fd0168e41436eaae0763bfa07854340 \
  --image "$IMAGE_ID" --lock "$INPUT/requirements.lock" \
  --python 3.12 --test-path tests --expected-import soupsieve \
  --harness "$INPUT/harness.py" --expectations "$INPUT/expectations.json" \
  --trusted-author --report "$WORK/report.md"
```

The expected outcome is **FAIL (exit 1)** for `later-sibling`. Open `$WORK/report.md` and find **Diagnostics** to compare the values. A local rebuild can produce a different image ID from the archived image.

### Check your own project

1. Verify that the PR comes from the same repository and a trusted author. `--trusted-author` records your assertion. The CLI does not check GitHub membership.
2. Use full base and head commit IDs. For divergent histories, review the proposed merge base before passing it through `--approved-base`.
3. Prepare a reviewed lock and matching image for the target project. Include pytest, its plugins and the dependencies needed offline. The [example Dockerfile](validation/recovery/inputs/ss304/Dockerfile) expects a complete wheel lock and labels the image with the SHA-256 of the lock bytes.
4. Replace the paths, revisions, image ID and import name in the example. Repeat `--expected-import` for additional imports. Use `--source-root src` for an explicit source layout. Keep reviewer files and the report outside the target repository.

If dependencies changed, the default check stops. Review the changes and prepare a lock and image that work for **both** commits. Add `--approve-dependencies "$HEAD_SHA"` using the exact full PR head ID. A new head needs fresh approval. This compares behavior in one environment and leaves independent installation unverified.

If pytest needs a place to write, add `--writable-dir logs --writable-dir data` as needed. Each name must be an unused top-level directory. Its contents disappear after each run. Tracked files stay read-only.

**Status** tells you whether the checks finished. **Verdict** tells you what they found. For example, `COMPLETE` with `WARN` can mean that the PR suite passed but an original assertion failed on the new code. Open the original failure before deciding whether the new behavior is intentional.

Omit both `--harness` and `--expectations` for a pytest-only check. A harness alone can flag a stable difference as `WARN`. To define correct behavior, bind the expectations file to the exact harness SHA-256 and supply each case ID, input and expected result or exception type.

## Reading a verdict

| Verdict | Exit | What to review |
|---|---:|---|
| `PASS` | 0 | No regression was observed in the checks that ran. Read **Not checked** for gaps. |
| `FAIL` | 1 | Inspect the repeated failure or the reviewer rule that passed on base and failed on head. |
| `INCOMPLETE` | 2 | Resolve missing evidence, environment mismatches, timeouts or collection problems. |
| `WARN` | 3 | Review skipped or removed tests, changed expectations, unstable results or behavior differences. |
| `NOT CHECKED` | 4 | Check trust, supported files and whether the change is eligible. |

A report write failure also returns exit 2. The computed verdict remains on stdout. Changed lines missed by a reviewer harness describe that harness only. They do not measure pytest coverage.

## Report viewer

Use Node.js 20.19+ or 22.12+ and npm.

```bash
npm --prefix ui ci
npm --prefix ui run dev
```

Open the URL printed by Vite and drop a Markdown report into the viewer. Files up to 16 MiB are read locally. The viewer can copy replay commands for Bash or PowerShell. Review the paths and trust flag before running one.

| Try a recorded report | What to look for |
|---|---|
| [more-itertools #1401](validation/recovery/results/mi1401/run-1/report.md) | **PASS** · The combination index stayed at 20. |
| [more-itertools #1420](validation/recovery/results/mi1420/run-1/report.md) | **WARN** · The PR removed a test for seeking past the end. |
| [Soup Sieve #304](validation/recovery/results/ss304/run-1/report.md) | **FAIL** · A selector returned an extra element. |

## Validation

The [v1 validation round](validation/recovery/summary.md) covered **10 historical PRs across two repositories**. Each PR ran three times with frozen revisions, reviewer inputs and image IDs. One PR passed, eight raised warnings and one failed for the expected regression.

| Measure | Recorded result |
|---|---:|
| PRs with a completed verdict on every run | 10/10 |
| PRs with matching reports and exit codes across all three runs | 10/10 |
| Known regressions detected for the expected reason | 1/1 |
| False failures on intended changes | 0/9 |
| Reports with changed-line evidence | 30/30 |

Only one PR in this sample was a known regression. These counts describe the sample and cannot estimate detection accuracy across Python projects. The [earlier failed round](validation/real-10/summary.md) remains available alongside the [diagnostic findings](validation/recovery/diagnostics/README.md).

## Engineering details

| Component | Responsibility |
|---|---|
| [CLI](src/specoracle/cli.py) | Validate arguments, coordinate runs and publish reports |
| [Snapshot reader](src/specoracle/extract/snapshot.py) | Read bounded snapshots from committed Git objects |
| [Project runner](src/specoracle/verify/project_runs.py) | Stage code, select tests and verify import origins |
| [Sandbox](src/specoracle/verify/sandbox.py) | Apply container restrictions and clean up runs |
| [Evidence decoder](src/specoracle/verify/pytest_evidence.py) | Validate pytest records and distinguish subtests from their parents |
| [Differential verdict](src/specoracle/verify/differential.py) | Classify new, existing and fixed failures |
| [Reviewer rules](src/specoracle/verify/expectations.py) | Check repeated observations against typed expectations |
| [Markdown renderer](src/specoracle/report.py) and [viewer](ui/README.md) | Present results, limitations and replay instructions |

### Run the labeled demo check

The separate `check` command evaluates a structured requirement and tests whether the submitted suite catches small code changes. This fixture uses a checked-in plan and needs no model credentials.

```bash
DEMO_OUT=$(mktemp -d)
docker build -f evals/cases/boundary_eligibility/Dockerfile \
  -t specoracle-boundary-eligibility:latest .
specoracle check --base cb91570b59672ec728c96c1cd7bce83f080565cc \
  --head 857fef0bb699b241b4902481b40c535eb97a3bd7 \
  --case-dir evals/cases/boundary_eligibility \
  --ticket ticket.md --plan spec_plan.json --implementation good_impl.py \
  --tests pr_tests.py --target is_eligible \
  --image specoracle-boundary-eligibility:latest --report "$DEMO_OUT/report.md"
```

Inspect the mutation results for the age-18 boundary. Generated requirement tests are kept separate from the submitted suite when measuring mutation detection.

### Run the development checks

```bash
python -m pip install -r requirements.txt
python -m pytest -q -rs
ruff check src tests
ruff format --check src tests
python -m mypy src
python -m mypy --platform win32 src
python -m compileall -q src
git diff --check
```

<a id="phase-1--make-verdicts-honest"></a>

## Supported scope

**Evidence is process-reported by the project's pytest run; valid only for trusted authors.**

SpecOracle v1 targets same-repository Python PRs with pytest suites that run offline in a reviewed environment. Forks, symlinks and submodules are unsupported. Dependency changes require a new reviewed environment. Tests that depend on external services, generated files or native builds may leave the check incomplete.

A bug can pass unnoticed when neither the tests nor the reviewer examples exercise it. The `pr` command does not generate examples from a ticket. Review the untested behavior before merging.

[Original design and readiness plan](https://github.com/sohamRaorane/SpamDemolisher/blob/v1/README.md#real-pr-readiness-plan)
