# Manually check a real project PR

This walkthrough uses the actual commits, ticket, Python implementation, and
tests from a real project pull request. The `boundary_eligibility` example in
the root README is only a fixture smoke test; it is not evidence about another
project.

## 1. Choose a suitable PR

Start with a same-repository PR that changes a supported Python function and
has a clear ticket or acceptance criteria. Record the full base and head commit
SHAs from the PR. Choose one behavior target that is part of the PR's change.
The first local run is easiest with one target and one pytest file.

SpecOracle evaluates committed revisions. Make sure both SHAs are available in
the local repository:

```powershell
git fetch origin
git cat-file -e "<base-sha>^{commit}"
git cat-file -e "<head-sha>^{commit}"
```

Use the exact SHAs in the check, rather than a branch name that can move while
the review is running.

## 2. Prepare reviewer-owned inputs

Create a ticket file and an approved JSON plan outside the repository checkout.
The ticket should be the real requirement from the issue or PR. Review the plan
against that requirement and the extracted public function signature before
running the check. Do not take the ticket or plan from the PR head.

The CLI accepts validated version 1 and version 2 plan families. Plans describe
supported Python function behavior; they are not arbitrary pytest files. If
the PR's requirement cannot be represented by a supported plan, record it as
unsupported or not checked instead of weakening the requirement. Multi-callable
work may require a requirement map and a reviewer-approved plan per callable.

Example locations (replace them with files you create outside the checkout):

```text
C:\review-inputs\ticket.md
C:\review-inputs\approved-plan.json
```

## 3. Build the real project's sandbox image

From the real project checkout, build an image that contains the Python version
and dependencies needed by the selected pytest file. Use the project's
reviewed Dockerfile when it is suitable; otherwise create a review-specific
Dockerfile that installs only the test dependencies required for this check.
Do not put credentials, production data, GitHub tokens, or provider keys in the
image or staged test files.

```powershell
docker build -f <project-dockerfile> -t <review-image>:local .
docker info
```

## 4. Run the exact real-PR check locally

Run from the project checkout. Set `--case-dir` to the project directory that
contains the implementation and test paths; paths for those two options are
relative to that directory. The reviewer inputs are absolute paths outside the
checkout.

```powershell
specoracle check `
  --base <full-base-sha> `
  --head <full-head-sha> `
  --case-dir <project-relative-directory> `
  --local-ticket C:\review-inputs\ticket.md `
  --approved-plan C:\review-inputs\approved-plan.json `
  --replay-approved-plan `
  --implementation <path-to-changed-module.py> `
  --tests <path-to-project-test-file.py> `
  --target <changed-public-function> `
  --image <review-image>:local `
  --report artifacts\specoracle-real-pr.md
```

`--replay-approved-plan` avoids a provider call. For a live local generation
attempt, omit that flag and add the explicitly configured `--local-model`; the
reviewer-approved plan remains the boundary for the generated plan. Never send
implementation bodies, PR tests, or credentials to the provider.

Read the report, not only the command exit code. Confirm that the checked head
SHA is the PR head, the target is the intended changed callable, tests ran in
Docker, mutation counts have a nonzero denominator when expected, and every
uncovered path or requirement is visible. **WARN** and **NOT CHECKED** are
review results, not passes; **INCOMPLETE** means required evidence is missing.
An unsupported or ambiguous requirement needs a reviewer decision.

## 5. Run it from GitHub Actions on the real PR

After the local run is understood, adapt the [GitHub Actions installation guide](installation/github-actions.md) in the project being reviewed:

1. Put the reviewed SpecOracle package, workflow, sandbox build definition, and
   reviewer-owned ticket/plan source on the trusted base branch.
2. Change the workflow's selected implementation path, test path, target,
   Dockerfile/image, and reviewer-input copy step to match the real project.
3. Keep the trusted-base checkout and exact-SHA verification, read-only
   `contents` permission, same-repository job gate, and tokenless fork
   **NOT CHECKED** job. Do not add manual dispatch.
4. Open or synchronize the real same-repository PR. Check that the Actions run
   names the exact PR head SHA and includes the full report in the job summary.
5. Compare the result with the project's own CI and human review. The workflow
   checks its configured target; it does not claim every changed path was
   verified.

The sample workflow in this repository still targets its checked-in fixture.
It will not automatically analyze arbitrary repositories or infer a trustworthy
ticket from a PR description. Configure each real project with its own reviewed
inputs and target.

## 6. Validate real behavior without damaging production work

For a known-good result, use a real PR whose reviewed implementation and tests
meet the ticket. To check defect detection, use a historical real bug/fix PR
with its original ticket and commits, or a disposable staging repository. Do
not inject a deliberate defect into a production branch. Record the ticket,
base/head SHAs, target, report status, mutation denominator, uncovered paths,
and the human conclusion for each run.

A few real PR checks are useful workflow evidence, not a representative product
study. Stage 1 still needs human annotation and team feedback; Stage 5 still
needs the four-week pilot described in the [roadmap](specs/product-vision-and-roadmap.md).
