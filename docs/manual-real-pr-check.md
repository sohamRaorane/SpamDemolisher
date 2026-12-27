# Manually check a real project PR

This walkthrough uses the actual commits, ticket, Python implementation, and
tests from a real project pull request. The `boundary_eligibility` example in
the root README is only a fixture smoke test; it is not evidence about another
project.

## Before you start

Install Git, Python 3.11 or newer, and Docker Desktop. Start Docker Desktop and
wait until `docker info` succeeds. Open PowerShell and clone SpecOracle:

```powershell
git clone https://github.com/sohamRaorane/SpamDemolisher.git
Set-Location SpamDemolisher
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install -r requirements.txt
specoracle --help
```

If PowerShell blocks venv activation, do not change a machine-wide execution
policy just for this check. Invoke the installed CLI from the SpecOracle venv
by its full path instead:

```powershell
& "C:\path\to\SpamDemolisher\.venv\Scripts\specoracle.exe" --help
```

Keep this environment active for the check. In the next steps, change directory
to the real project checkout; the installed `specoracle` command remains
available from this environment. Never copy PR code into the SpecOracle source
checkout to run it on the host.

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

For version 1 plans, `criterion` must be an exact, non-empty substring of the
ticket. Here is a complete example pair for a simple integer threshold; use it
to learn the shape, then replace the function, criterion, argument, bounds, and
threshold with facts from your real ticket:

`C:\review-inputs\ticket.md`:

```text
For integer subtotal from 0 to 1000, qualify_for_discount(subtotal) is true at or above 100 and false below 100.
```

`C:\review-inputs\approved-plan.json`:

```json
{
  "version": 1,
  "target": "qualify_for_discount",
  "criterion": "For integer subtotal from 0 to 1000, qualify_for_discount(subtotal) is true at or above 100 and false below 100.",
  "input": {
    "kind": "integer_range",
    "argument": "subtotal",
    "minimum": 0,
    "maximum": 1000
  },
  "assertion": {
    "kind": "true_at_or_above",
    "argument": "subtotal",
    "threshold": 100
  }
}
```

The values must agree with the real acceptance criteria and the selected
function signature. Never copy this sample threshold into a real review unless
the real ticket says that is the required behavior.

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

Build from a trusted base checkout, not from the PR head. A Dockerfile or build
script from the PR can execute code on the host during `docker build`, before
SpecOracle's sandbox starts. First check out the base SHA, review the Dockerfile
and dependency files there, and build an image containing the Python version
and dependencies needed by the selected pytest file. If the PR introduces a
new dependency, review it and add it to a trusted build definition before
building. Do not run a PR-controlled Dockerfile, setup script, or package build
on the host. Do not put credentials, production data, GitHub tokens, or
provider keys in the image or staged test files.

```powershell
git switch --detach <base-sha>
docker build -f <trusted-base-dockerfile> -t <review-image>:local .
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

Before opening the PR, an Actions administrator must allow the
`pull_request_target` event in the repository's or organization’s Actions
event policy. GitHub currently blocks that event by default for public
repositories without an applicable policy, which produces a startup failure
before any job exists. See [GitHub's policy and security guide](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target).
This setting cannot be repaired in a workflow commit. Do not change the trigger
to `pull_request` just to make the status green; that changes the workflow trust
model and needs a separate review.

For the repository policy, an administrator opens the repository's **Settings**
tab, selects **Actions → Policies**, and creates or updates a workflow execution
policy scoped as narrowly as the account allows. Allow `pull_request_target`
for `.github/workflows/specoracle-demo.yml` only if the policy UI supports
workflow-level targeting. Keep the workflow's existing read-only token,
trusted-base, and fork-result guards. GitHub can also apply organization or
enterprise policies, so a repository policy may not override a higher-level
restriction. See [GitHub's administrator instructions](https://docs.github.com/en/actions/how-tos/administer/control-workflow-execution).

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
