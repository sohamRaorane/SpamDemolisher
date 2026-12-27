# Install SpecOracle in GitHub Actions

This guide adds SpecOracle to a workflow owned by your repository. It describes
the supported deterministic replay path: the ticket and approved plan are
reviewer-controlled files, so the job does not need a model provider key. The
workflow runs for same-repository pull requests. Fork pull requests are
**NOT CHECKED** and must be identified as such before any step that can access
a token, secret, checkout credentials, or other credential-bearing context.
Manual dispatch is not supported because GitHub runs the workflow definition
from the selected dispatch ref, which cannot establish that the workflow itself
came from protected `main`.

## Requirements

- A Python project with a `pytest` target supported by SpecOracle.
- GitHub Actions with an Ubuntu runner and Python 3.11 or newer.
- Docker available on the runner to build the image and run the restricted
  sandbox.
- A reviewer-owned ticket and approved plan. For a first integration, use the
  checked-in boundary demo files shown below.
- Only `contents: read` permission for the check. Do not grant pull-request
  write permission or pass a PR write token to the job.

## Configure the trigger and fork gate

Use `pull_request_target` only when the workflow needs the base repository's
read token to fetch the requested commits. Keep the workflow definition and
every action/script executed before the fork gate trusted. Put the same-repo
condition on the complete evaluation job so that a fork job never reaches
checkout, fetch, provider, or sandbox setup. Add a separate tokenless job to
write an explicit fork result to the Actions summary:

```yaml
name: SpecOracle
on:
  pull_request_target:
    branches: [main]

permissions:
  contents: read

jobs:
  fork-not-checked:
    if: >-
      github.event_name == 'pull_request_target' &&
      github.event.pull_request.head.repo.full_name != github.repository
    runs-on: ubuntu-latest
    permissions: {}
    steps:
      - name: Mark the fork PR as not checked
        run: |
          echo '## SpecOracle demo check' >> "$GITHUB_STEP_SUMMARY"
          echo 'Status: NOT CHECKED - fork pull requests are not evaluated.' >> "$GITHUB_STEP_SUMMARY"

  specoracle:
    if: >-
      github.event_name == 'pull_request_target' &&
      github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    permissions:
      contents: read
```

Keep the fork `if` on the **job**, not only on a later step. This ensures a
fork cannot run an earlier credential-bearing step. The fork job has no token
permission and reports **NOT CHECKED**. Manual dispatch is omitted: GitHub
selects the workflow definition from the dispatch ref, so a workflow cannot
reliably prove its own source branch before running. Do not add `pull_request`
as a second trigger unless you separately define and review its trust and
reporting behavior.

For `pull_request_target`, use the event's immutable
`pull_request.base.sha` and `pull_request.head.sha`. Accept only full commit
SHAs, then fetch and verify that each resolved commit exactly matches the
requested SHA. Never use a
branch name or a moving PR ref as the evaluated identity. Check out the trusted
base SHA only; fetch the PR head into Git objects without checking out its
files. The CLI reads committed revisions by SHA and stages PR files for
sandbox execution.

## Install, build, and run

Add these steps under the `specoracle` job above. The expressions select the
immutable base and head SHAs from the pull request event:

```yaml
    env:
      BASE_SHA: ${{ github.event.pull_request.base.sha }}
      HEAD_SHA: ${{ github.event.pull_request.head.sha }}
    steps:
      - name: Check out trusted base revision
        id: trusted-base-checkout
        uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.base.sha }}
          fetch-depth: 0
          persist-credentials: false

      - name: Copy trusted reviewer inputs outside the checkout
        id: reviewer-input-copy
        run: |
          mkdir -p "$RUNNER_TEMP/specoracle-reviewer"
          cp evals/cases/boundary_eligibility/ticket.md "$RUNNER_TEMP/specoracle-reviewer/ticket.md"
          cp evals/cases/boundary_eligibility/spec_plan.json "$RUNNER_TEMP/specoracle-reviewer/approved-plan.json"

      - name: Fetch and verify exact commits without checking out PR files
        id: fetch-and-verify-commits
        env:
          GITHUB_TOKEN: ${{ github.token }}
          PR_NUMBER: ${{ github.event.pull_request.number }}
        run: |
          set -e
          for sha in "$BASE_SHA" "$HEAD_SHA"; do
            if ! [[ "$sha" =~ ^([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$ ]]; then
              echo "Base and head must be full commit SHAs." >&2
              exit 1
            fi
          done
          auth_header="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w 0)"
          git -c http.extraheader="$auth_header" fetch --no-tags "https://github.com/$GITHUB_REPOSITORY.git" "$BASE_SHA"
          fetched_base="$(git rev-parse 'FETCH_HEAD^{commit}')"
          if [ "${fetched_base,,}" != "${BASE_SHA,,}" ]; then
            echo "Fetched base commit does not match BASE_SHA." >&2
            exit 1
          fi
          if ! [[ "$PR_NUMBER" =~ ^[0-9]+$ ]]; then
            echo "Pull request number is malformed." >&2
            exit 1
          fi
          git -c http.extraheader="$auth_header" fetch --no-tags "https://github.com/$GITHUB_REPOSITORY.git" "refs/pull/$PR_NUMBER/head"
          fetched_head="$(git rev-parse 'FETCH_HEAD^{commit}')"
          if [ "${fetched_head,,}" != "${HEAD_SHA,,}" ]; then
            echo "Fetched head commit does not match HEAD_SHA." >&2
            exit 1
          fi

      - uses: actions/setup-python@v5
        id: python-setup
        with:
          python-version: "3.12"
      - name: Install SpecOracle
        id: install-specoracle
        run: python -m pip install -e .
      - name: Build the sandbox image
        id: build-sandbox-image
        run: >-
          docker build -f evals/cases/boundary_eligibility/Dockerfile
          -t specoracle-boundary-eligibility:latest .
      - name: Run check and publish report to job summary
        shell: bash
        run: |
          mkdir -p artifacts
          set +e
          specoracle check \
            --base "$BASE_SHA" \
            --head "$HEAD_SHA" \
            --local-ticket "$RUNNER_TEMP/specoracle-reviewer/ticket.md" \
            --approved-plan "$RUNNER_TEMP/specoracle-reviewer/approved-plan.json" \
            --replay-approved-plan \
            --implementation "$GITHUB_WORKSPACE/evals/cases/boundary_eligibility/good_impl.py" \
            --tests "$GITHUB_WORKSPACE/evals/cases/boundary_eligibility/pr_tests.py" \
            --target is_eligible \
            --image specoracle-boundary-eligibility:latest \
            --report artifacts/specoracle.md
          check_status=$?
          set -e
          report=artifacts/specoracle.md
          if [ ! -f "$report" ]; then
            echo "SpecOracle did not produce a report." >> "$GITHUB_STEP_SUMMARY"
            exit 1
          fi
          python - "$HEAD_SHA" "$report" "$GITHUB_STEP_SUMMARY" "$check_status" <<'PY'
          import html
          import pathlib
          import sys

          expected_head, report_name, summary_name, status_text = sys.argv[1:]
          status = int(status_text)
          report = pathlib.Path(report_name).read_text(encoding="utf-8")
          lines = report.splitlines()
          expected_revision = f"**Checked revision:** `{expected_head.lower()}`"
          exits = {
              "**Status:** PASS": 0,
              "**Status:** WARN": 2,
              "**Status:** FAIL": 1,
              "**Status:** INCOMPLETE": 1,
              "**Status:** NOT CHECKED": 2,
          }
          if (len(lines) < 4 or lines[0] != "# SpecOracle check report"
                  or lines[2] not in exits or lines[3] != expected_revision
                  or exits.get(lines[2]) != status):
              pathlib.Path(summary_name).write_text(
                  "SpecOracle report rejected: status, exit code, or checked revision did not match.\n",
                  encoding="utf-8",
              )
              raise SystemExit("Invalid SpecOracle report header")

          with pathlib.Path(summary_name).open("a", encoding="utf-8") as summary:
              summary.write("## SpecOracle check\n\n<pre>\n")
              summary.write(html.escape(report))
              summary.write("\n</pre>\n")
          PY
          if [ "$check_status" -eq 2 ]; then
            echo "SpecOracle completed without a PR-wide PASS; review the report above." >> "$GITHUB_STEP_SUMMARY"
            exit 0
          fi
          exit "$check_status"

      - name: Report setup prerequisite failure
        if: >-
          failure() &&
          (steps.trusted-base-checkout.outcome == 'failure' ||
          steps.reviewer-input-copy.outcome == 'failure' ||
          steps.fetch-and-verify-commits.outcome == 'failure' ||
          steps.python-setup.outcome == 'failure' ||
          steps.install-specoracle.outcome == 'failure' ||
          steps.build-sandbox-image.outcome == 'failure')
        env:
          REVIEWER_INPUT_STATUS: ${{ steps.reviewer-input-copy.outcome }}
          DOCKER_BUILD_STATUS: ${{ steps.build-sandbox-image.outcome }}
        run: |
          reason='trusted checkout, SHA fetch, Python setup, or SpecOracle installation failed'
          if [ "$REVIEWER_INPUT_STATUS" = 'failure' ]; then
            reason='trusted ticket or approved plan could not be copied; check the files in the base checkout'
          elif [ "$DOCKER_BUILD_STATUS" = 'failure' ]; then
            reason='Docker image build failed; check Docker availability and the documented requirements'
          fi
          echo '## SpecOracle demo check' >> "$GITHUB_STEP_SUMMARY"
          echo "**Status: INCOMPLETE** - $reason." >> "$GITHUB_STEP_SUMMARY"
```

The fetch step is the credential-bearing boundary. Keep it after the job-level
fork gate, use its token only for these trusted Git fetches, and do not checkout
or run the PR head on the host. The sample matches the repository's [demo
workflow](../../.github/workflows/specoracle-demo.yml).

## Bootstrap from a clean repository

The checked-in workflow is a demo, not a drop-in reviewer for arbitrary Python
projects. To reproduce it from a clean checkout:

1. Create an empty repository you control and clone it locally.
2. From a reviewed, pinned SpecOracle revision, copy the workflow to
   `.github/workflows/specoracle-demo.yml`, the package and `pyproject.toml` to
   the repository root, root `requirements.txt`, and the complete
   `evals/cases/boundary_eligibility/` directory (including its Dockerfile,
   ticket, approved plan, implementation, and tests). The Dockerfile copies
   root `requirements.txt`, so preserve that path and the directory layout.
3. Commit these trusted files to the protected `main` branch and enable GitHub
   Actions. Keep `contents: read`; no provider or comment secret is needed.
4. Open a same-repository PR that changes the demo's `good_impl.py` target to
   trigger the evaluation. Manual dispatch is not supported by this workflow.
5. Read the Actions summary. Confirm the checked revision and status before
   treating the run as evidence.

Do not use this demo as a general review configuration: it evaluates the
selected boundary case and its committed plan. To review another project,
maintain a reviewer-owned ticket and approved plan on the trusted base, select
the target inputs explicitly, and validate the resulting workflow and sandbox
boundary before requiring the check.

## Ticket and provider configuration

The workflow copies `--local-ticket` and `--approved-plan` from the trusted
base checkout into `$RUNNER_TEMP`, outside the evaluated checkout, then uses
`--replay-approved-plan`, so a PR cannot replace the expected
behavior. Both are committed evaluation inputs for this demo.
For your own project, select a case directory and ticket/plan files that match
your reviewed target; do not let PR-controlled ticket or plan content decide
the expected behavior. The approved plan is structured JSON validated by
SpecOracle.

This replay path makes no provider calls and requires no API key. Generate or
review the plan outside the PR job, then commit or otherwise provide the
reviewer-approved input through a trusted process. The CLI also has local live
generation options (`--local-ticket`, `--approved-plan`, and `--local-model`),
but they are not part of this workflow example. Do not expose a provider key to
PR-triggered jobs. If you later add a provider, first define a separate trusted
generation boundary and ensure fork PRs are reported **NOT CHECKED** before
that boundary runs.

## Sandbox and credentials

The GitHub job needs Docker to start the sandbox, but PR code runs only inside
SpecOracle's restricted container. The sandbox has no network, a read-only
root, dropped capabilities, resource limits, and a read-only mount of staged
files. It receives no workflow secrets or GitHub token. Never mount
`/var/run/docker.sock`, forward environment secrets, or add credential files to
the staged directory. Keep `GITHUB_TOKEN` confined to the trusted fetch step;
the sample workflow only needs `contents: read` and does not write PR comments
or checks.

## Events and Action results

- Same-repository pull requests targeting the configured branch are supported.
- The default `pull_request_target` activity types are `opened`, `synchronize`,
  and `reopened`.
- Fork pull requests are **NOT CHECKED**; the workflow must publish that result
  before any credential-bearing job or step.
- Manual dispatch is not supported because the selected ref supplies the
  workflow definition; use a same-repository pull request for this demo.
- The checked-in sample filters pull requests to the `main` target branch and
  does not use a path filter. Every same-repository PR to `main` starts the
  workflow; changes outside the selected behavior target remain visible as
  unsupported or **NOT CHECKED**. If you add a path filter to your own workflow,
  remember that a skipped workflow has no SpecOracle verdict.

Validate the generated report's status line, exit code, and checked revision
before writing its contents to `$GITHUB_STEP_SUMMARY`. Then map the result as
follows:

| SpecOracle status | CLI exit | Suggested GitHub Actions result |
| --- | ---: | --- |
| `PASS` | 0 | Success |
| `FAIL` | 1 | Failure |
| `INCOMPLETE` | 1 | Failure; required evidence is missing |
| `WARN` | 2 | Let the job succeed as non-blocking; preserve `WARN` in the summary |
| `NOT CHECKED` | 2 | Let the job succeed as non-blocking; preserve the reason in the summary |

Keep `WARN` and `NOT CHECKED` visible in the summary. The example converts exit
code 2 into a successful, non-blocking Actions job; that does not mean
SpecOracle returned `PASS`.
