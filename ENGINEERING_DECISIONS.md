# SpecOracle engineering decisions

Architecture review, 2026-12-18. [README.md](README.md) contains the original project spec, milestones, and learning map. Record changes here with the reason and the evidence behind them. See [.agent/PROGRESS.md](.agent/PROGRESS.md) for the latest handoff.

## What we are building

SpecOracle is a Python CLI that turns a ticket and a pair of Git refs into a Markdown review report. The report answers two questions. Does the PR behave as the ticket specifies for the cases SpecOracle ran? Would the PR's own tests catch small changes to that behavior? The eventual GitHub Action runs the same CLI for AI-tagged PRs and publishes the result against the checked commit.

## How a check runs

| Component | Place in the workflow and responsibility |
|---|---|
| `src/specoracle/cli.py` | Coordinates the run from the host. Loads the local ticket, resolves the base and head refs to commit SHAs, and records the configuration. Later, the GitHub wrapper resolves a linked issue into the same input. |
| `extract/` | Uses the base/head merge base and the head commit to identify changed Python lines. Reads the committed head source and parses it with `ast`, without importing the PR. Produces public callable signatures and docstrings for the generator and a separate changed-line map for the verifier. |
| `generate/` | Sends the ticket and public interface to the model. Validates the returned JSON, rejects unsupported cases, retries within a fixed budget, and caches successful test plans. Trusted Python code compiles the plan into pytest and Hypothesis tests. |
| `verify/` | Runs two independent suites in Docker. The specification suite runs the generated tests against the head snapshot and replays failures. The mutation suite runs the PR's own tests against the unchanged head and then one changed-line mutant at a time. |
| `report/` | Renders the recorded results into Markdown, with the ticket criterion, callable, counterexample, expected and observed behavior where available, mutation counts and locations, limitations, time, and model usage. |
| `evals/` | Exercises the same CLI pipeline with controlled tickets, implementations, and test suites. Keeps false positives, missed bugs, and incomplete runs visible across versions. |

For example, a ticket says `is_eligible(age)` returns `True` from age 18 onward. If the PR implements the threshold as `age > 18`, the independent suite can report `age=18`, expected `True`, observed `False`. The PR suite might only check ages 17 and 21. A boundary mutation can then survive because both of those assertions still pass.

## Architecture decisions

1. **Use a single CLI first.** Start with Python 3.11+, `pyproject.toml`, a local ticket, and the command `specoracle check --ticket ticket.md --base main --head my-branch`. Use committed Git inputs so worktree edits cannot silently alter the result. The first vertical slice covers importable, synchronous module-level functions with simple inputs. Report skipped or unsupported changes, including deletions with no remaining callable. Expand support as the fixture set demands it.
2. **Make the generator boundary explicit.** Pass a typed payload of ticket text, callable identifier, normalized signature, supported annotations, and bounded public docstrings. Keep raw diffs, executable default expressions, decorators, function bodies, repository tests, and execution logs out of that payload. Preserve literal defaults where useful and describe complex defaults as optional. Docstrings and ticket text are untrusted data. The structural guarantee concerns what the extractor copies from source. It cannot guarantee that a user never pasted code into a ticket or docstring. Use a leak regression test and a ticket with prompt injection text to check the boundary.
3. **Use structured test plans.** Start with one runtime provider, the OpenAI API, and Pydantic. Use a small vocabulary of typed input strategies and assertions, such as expected examples, bounds, ordering, and idempotence. Require a reference to the ticket criterion for each assertion. Reject unknown targets, invalid arguments, arbitrary Python, and unsupported assertions. If the ticket leaves behavior open, record the gap. Cache validated plans by the normalized input, provider, model, and prompt and schema versions. Keep the generated plan with the run so replay works without a fresh model call. Record provider token counts, cache hits, wall time, and cost estimates when rates are available.
4. **Build the sandbox before executing either suite.** Run a pinned Linux container with no external network, an unprivileged user, CPU, memory and process limits, a read-only root filesystem, temporary writable space, and a host-enforced wall-clock timeout that removes the container. Give it only the staged head snapshot, the harness, and prepared dependencies. Keep credentials and the Docker socket on the host. Use a trusted pytest configuration and explicit generated test paths for the specification suite. Start the demo with a reproducible prebuilt image. Revisit general dependency preparation and the CI trust model before enabling arbitrary fork PRs. [Docker resource limits](https://docs.docker.com/engine/containers/resource_constraints/) and [no-network mode](https://docs.docker.com/engine/network/drivers/none/).
5. **Replay failures and start in advisory mode.** Pin the test dependencies and record the Hypothesis settings and seed. Re-run a shrunk counterexample on the same head in a fresh process. In evals, and when a known-good reference is available, run the same test plan against it. A reproducible failure initially produces **Needs review** with the ticket criterion and input. Flaky results, setup errors, and absent testable criteria are **Inconclusive** for the affected checks. A low mutation score can produce **Warn**. Show **Pass** only for completed checks with no findings, and report the scope evaluated. Consider merge blocking after measuring false positives and agreeing on the policy.
6. **Start with a small AST mutation engine.** Use `ast` to locate comparison boundaries and boolean constants and apply one source edit at a time within added or modified head lines. This preserves line locations and allows untested changed lines to produce survivors. Require the PR suite to pass on the unchanged head before scoring. Report `killed / (killed + survived)` alongside counts of invalid, timed-out, and unrun mutants. If zero mutants resolve, show no score. Label budget-limited results as partial and give each reported survivor a file, line, and edit. A survivor can be equivalent to the original. Mutmut remains worth comparing as its documented line filter uses executed coverage. [Mutmut configuration](https://mutmut.readthedocs.io/en/latest/#enable-coverage-py-filtering-of-lines-to-mutate).
7. **Build the golden set before tuning the prompt.** Use one hand-labeled boundary case for the first full run, then grow toward the README's 20–30 cases. For each case, reuse the same validated test plan across the good implementation and its buggy variants. Count false positives on the good implementations before filtering findings through a reference check. Track detection rate, false positives, mutation kill score, weak-suite detection, cost, latency, and skipped or inconclusive runs. Compare the PR suite alone, LLM review, and generation with implementation visible. The implementation-visible and LLM-review variants belong in the eval harness. Start with local cache files and run artifacts.

## Build order and acceptance

1. Implement M1 with a temporary Git fixture and a test proving the generator payload excludes body text. Include a hand-labeled ticket, a reference, a buggy implementation, and a weak PR suite for the first demo.
2. Compile a fixed JSON test plan and run it in Docker before connecting the runtime model. Confirm replay on the buggy implementation, success on the known-good reference, and termination of an infinite loop.
3. Connect structured generation, validation and retries, then add the changed-line mutator, Markdown report, and local caching and usage tracking.
4. Expand the golden set and run all three baselines. Use recorded results to tune the prompt and calibrate the advisory thresholds. Add the optional GitHub wrapper once the CLI and CI trust model are ready.

The first end-to-end demo is complete when one CLI command finds a known bug in the committed head, reproduces the input, shows surviving changed-line mutants from the PR suite, and produces the report. The extractor leak test and sandbox timeout test are independent acceptance checks.

## Extractor design and scaling

The extractor has two responsibilities. Git supplies the changed lines and source at the selected revision. The AST parser turns that source into a small public interface. Keeping the parser independent of Git lets a unit test exercise it with a string and a list of line ranges.

| Input | Decision | Reason |
|---|---|---|
| Base and head | Resolve both to commit IDs before reading files. Compare their merge base to the head. | Branch movement and uncommitted edits must not change a run midway. |
| Hunk with additions | Intersect the head line interval with each public function's span. Include decorators in the span and omit them from the payload. | Body-only or decorator changes can affect behavior. |
| Deletion | Treat a zero-length head hunk as a gap. Include a function when the gap falls inside it. Surface unsupported or removed targets separately. | A gap beside an unrelated function must not select it by accident. |
| Signature | Preserve parameter kinds, safe defaults, and type hints. Use a placeholder for executable expressions. | Even a default can contain a lambda or a call. |
| Generator request | Serialize only the ticket and approved interface fields. Test the serialized payload with distinctive body markers. | A clean display string alone cannot prove that the request excludes source. |

Use one process to coordinate the CLI. Each spec run or mutation can later run as a bounded job keyed by commit, environment, test plan and mutation ID. Each job gets fresh scratch space. Aggregate results by job ID so retries cannot inflate counts. Measure elapsed time and queue depth before expanding concurrency. A run that exhausts its budget reports outstanding work.

## Sandbox runner and limits

The verifier calls the Docker CLI through `subprocess`, so no SDK becomes a runtime dependency. Each run creates a fresh staging directory, copies only the requested source/test files into it, and mounts that directory read-only at `/work`. Source paths must be regular files inside a caller-supplied trusted source root; symlink components and escaping paths are rejected. Destination paths must be relative POSIX paths; no other host path, the Docker socket, or credential files are mounted. The container runs as uid/gid 65534 with `--network none`, `--read-only`, `--cap-drop ALL`, `--security-opt no-new-privileges`, CPU/memory/swap/pid caps and `noexec,nosuid,nodev` tmpfs mounts for `/tmp` and `/var/tmp`; only fixed non-secret environment values are set. A unique container name plus `--rm` provides normal cleanup. Output pipes are drained in bounded head/tail excerpts instead of buffered with `communicate()`. On host timeout the runner kills the Docker CLI and waits for it to exit, then force-removes the named container with short retries for delayed creation, so a runaway process cannot leave a container or staging directory behind. Tests assert the exact argument vector, bounded capture and cleanup ordering; Docker-dependent integration tests skip only when the engine or the pinned image is unavailable, never pretending to pass.

## Models and session handoff

- **Engineering decisions and independent review.** GPT‑6.3 Astra, medium effort. The first milestone uses the standard library for extraction. Defer packaging and runtime dependencies to their own tasks.
- **Implementation.** Use a free OpenCode coding model with explicit medium effort. The catalog lists Muse Ember 1.1 Free with this option. Recheck availability before assignment.
- **Orchestration and maintenance.** The user selected GPT‑6 Luna at medium effort. The thread configuration was verified on 2026-12-18.
- **Runtime test generator.** Its provider, model, prompts, and usage metrics are independent of the models used to build SpecOracle. Choose and pin the exact runtime model when implementing M2.
- **Context.** Follow [AGENTS.md](AGENTS.md). Keep durable rationale here, task status in [.agent/tasks.json](.agent/tasks.json), and short verification records in the handoff.
