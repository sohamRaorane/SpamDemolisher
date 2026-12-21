# SpecOracle architecture

SpecOracle checks a Python pull request against a ticket and evaluates the PR's tests. The CLI reads the chosen base and head commits and writes a local Markdown report.

## Components and data flow

1. [Extraction](../src/specoracle/extract/) uses Git objects and Python AST to identify changed public callables and extract their signatures and docstrings.
2. [Generation](../src/specoracle/generate/) builds a request from the ticket and approved interface fields, validates structured plans and compiles them into Hypothesis tests. Validated plans can be cached locally. The [CLI](../src/specoracle/cli.py) replays a plan from the evaluated commit.
3. [Verification](../src/specoracle/verify/) stages the selected source and tests for execution in restricted Docker containers. It runs generated spec tests and measures whether the PR tests kill mutations on changed lines.
4. [Reporting](../src/specoracle/report.py) records the evaluated revision, spec evidence, mutation outcomes and available usage measurements. Incomplete checks return a nonzero status.
5. [Evaluation](../evals/) replays plans and recordings against labeled reference and buggy implementations. Result artifacts live in [artifacts](../artifacts/).

## External systems

- Git supplies committed inputs. Docker supplies the offline execution boundary.
- The generation package has a standalone OpenAI Responses adapter. The CLI replay needs no provider call.
- The [GitHub Actions demo](../.github/workflows/specoracle-demo.yml) runs trusted workflow code against selected commits and publishes the report to the Actions summary.

See [engineering decisions](../ENGINEERING_DECISIONS.md) for constraints and rationale.
