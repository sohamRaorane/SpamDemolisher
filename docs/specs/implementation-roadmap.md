# SpecOracle implementation roadmap

Discussion draft, 21 December 2026. Approval pending. Read alongside the [local-first design](local-first-pr-review.md). This document sets delivery order and evidence required at each phase. The design has the example plan and request rules.

## Problem

A green PR suite can miss the exact boundary a ticket changes. A model can also invent the wrong boundary, and a comparison with the old release can flag a change the user requested. A reviewer needs to see which expectation came from the ticket, what actually ran and which questions remain open.

## Users

The maintainer selects trusted requirements and execution limits. The developer reproduces failures locally. The reviewer decides whether a change is intentional and whether the evidence is sufficient to merge.

## In scope

Start with committed Python revisions, local inference and an offline Docker runner. Grow from one reproducible finding to a review covering several requirements, then a GitHub integration. Treat extra model roles and application adapters as separate experiments.

## Out of scope

This draft authorizes no product changes, new dependencies, public interfaces, CI edits, credential use or publication. No automatic merge, arbitrary model-written code, paid fallback or production data. Preserve the current demo and all existing milestone criteria.

## Design

### Starting point

- [Milestones](../../.agent/tasks.json) T-001 through T-009 are marked passed. Reuse Git/AST extraction, the restricted request, generation retries and cache, trusted compiler, Docker isolation, mutation evaluator and Markdown output.
- [Current CLI](../../src/specoracle/cli.py) reads the ticket and plan from head, selects one target, stages one implementation as `impl.py` and expects two named tests. The head can supply its own expectations. Keep that useful fixture path visibly labeled replay.
- The [golden run](../../artifacts/golden-evaluation.md) caught 20/20 labeled defects with 0/20 reference false alarms. All 20 weak suites let a mutation survive. The 0/20 kill score measures those suites. All cases use the same inclusive integer rule and saved plans. This cannot establish live planning quality.
- The [earlier comparison](../../artifacts/baseline-comparison.md) stopped at Docker preflight. The [progress log](../../.agent/PROGRESS.md) records 180 saved responses and a GitHub startup failure. Treat local execution, recording quality and GitHub delivery as separate checks.

### One example to carry through every phase

Old policy grants free shipping from 100. The approved ticket lowers it to 50 inclusive. The developer writes `total > 50` and tests only 40 and 80.

| Input | Base | Head | Required | Reviewer conclusion |
| --- | --- | --- | --- | --- |
| 49 | Paid | Paid | Paid | Lower neighbor agrees |
| 50 | Paid | Paid | Free | Ticket violation invisible to a diff of outputs |
| 51 | Paid | Free | Free | Intended change |
| 120 | Free | Free | Free | Preserved example. A new charge here needs investigation |

Changing `>` to `>=` repairs the bug and can survive those PR tests. Show the missed distinction separately. A reviewer should be able to add the 50 example, fix the comparison, rerun the frozen plan and see the repaired suite detect the reverse mutation.

### Delivery sequence

Each phase ends with a demonstration, failure evidence, a clean rerun of earlier relevant checks, independent review and a user decision. If a gate fails, retain the evidence, resolve the cause in that phase and repeat the gate. Do not silently promote a prototype.

#### Phase 0 — Close the existing evidence gaps

**21 December Docker rerun** — The [new comparison](../../artifacts/baseline-comparison-2026-12-21.md) exited 1. Weak PR tests caught 0/20, recorded direct review caught 20/20 and implementation-visible generation caught 10/10 among only 10/20 complete cases. Each had zero false alarms among its completed references. The missing half prevents a full comparison. Repeating Docker with the same inputs will not repair this.

The [evaluation prompt](../../evals/compare.py) permits `minimum <= threshold`. The [plan validator](../../src/specoracle/generate/plan.py) requires `minimum < threshold` to exercise the negative side. In the [saved responses](../../evals/recordings/t10.json), 14/60 generated plans across 10 distinct cases chose equality. One invalid attempt makes a three-attempt group incomplete. The production request already uses the strict rule.

**First proposed correction after approval** — Preserve this first experiment. Add a regression check that the evaluation instructions require a below-boundary example and agree with validation. Version the corrected prompt, regenerate its hashes and collect all 60 visible-generation first responses afresh under the same conditions. Reuse direct-review records only if their inputs, prompts and provenance still validate unchanged. Keep both reports. Never edit individual replies, drop invalid attempts, widen bounds behind the model's back or retry until a favorable score appears. If the new run is incomplete, quantify the remaining gaps and return for review.

**Phase 0 result** — The [v2 cohort](../../evals/recordings/t10-2026-12-21-v2.json) contains 60 fresh responses and the original 120 direct-review records. The [replay after restart](../../artifacts/baseline-comparison-2026-12-21-v2-replay.md) completed all three methods on all 20 cases. The [measured analysis](../../artifacts/phase-0-evaluation-analysis.md) records the results and limits. The [hosted manual run](https://github.com/sohamRaorane/SpamDemolisher/actions/runs/50843580629) successfully executed the demo for PR #8 and passed the report-header check for its exact commit. Automatic triggering remains unverified. The user approved starting Phase 1 on this evidence.

1. T-010. Validate saved response provenance and run all three methods on identical case versions. Inspect missing groups and disagreements before quoting rates. Preserve the original incomplete report until the replacement is reviewed.
2. T-011. Confirm approved event and publishing scope, identify the demo head and diagnose startup before changing anything. Verify a real job runs, its summary names the checked SHA and a newer push cannot inherit that result. Record run link, head and conclusion.
3. T-012. Link every number to its artifact and denominator. Explain missed defects, reference failures, unsupported cases, timeouts and the narrow dataset. If there are no false alarms, state the observed count and sample size.

**Gate** — All three comparison rows have complete denominators, a demo run can be traced to its exact commit, and another reader can reconstruct the claims. Only the user or independent evaluator changes milestone flags. If Actions remains blocked, request an explicit sequencing exception before starting Phase 1.

#### Phase 1 — Demonstrate one independent local check

1. Freeze base and head IDs, reviewer-owned ticket outside the checkout, ticket digest and one approved target. Demonstrate that contradictory head files cannot select the ticket, model, plan or commands in local mode.
2. Use one Ollama adapter with the installed `qwen3:4b` as the proposed first trial. Pin the resolved model identity and settings. Start with one request at a time. Measure cold start, warm latency, memory and valid replies before comparing `gemma3:4b`. No cloud route.
3. Connect [request construction](../../src/specoracle/generate/request.py) and [plan generation](../../src/specoracle/generate/generator.py) to the CLI. Capture a synthetic request and assert exact fields. Use the existing v1 plan. Compare its argument, direction and threshold against a reviewer-confirmed expectation before treating it as authoritative.
4. Compile explicit neighboring inputs within bounds plus existing property tests. Run the saved plan on buggy and corrected commits in fresh sandboxes. Repeat the failing input. Keep the PR suite baseline and changed-line mutations separate.
5. Report ticket source, interpretation, model identity, revisions, input, expected and observed value, repeat outcome, gaps and local replay instructions. Retain enough trusted artifacts to reproduce without inference.

**Gate** — A live call finds the example at 50 twice and the same plan passes the fix. A valid-looking plan for 51 stays unconfirmed. Replay works with the model offline. Tests cover withheld body markers, malicious docstrings, unavailable runtime, unsupported criterion and zero collected tests. No automatic fallback.

#### Phase 2 — Make the harness reliable

**Start status** — The [Phase 1 acceptance run](../../artifacts/phase-1-shipping-acceptance.md) reproduced the mismatch at 50 and the frozen plan passed the corrected revision without inference. The user approved starting Phase 2 after this gate. Start with the [verification coordinator](../tasks/p2-verification-coordinator.md).

1. Extract sequencing from the CLI into a deterministic coordinator. Keep CLI options and rendering thin. Record each selected check as pending, running and finally completed or explicitly unresolved with a reason. Preserve completed observations when another check fails.
2. Give each job only its permitted inputs. Budget fixed prompt, complete ticket, interface and answer together. Keep existing character limits. Reject overflow visibly instead of clipping exceptions. Bound attempts, elapsed time, concurrent containers and mutants for the entire review.
3. Separate plan reuse from execution. Key plans by approved input, model revision, settings and prompt/plan versions. Revalidate on read. Always execute against the selected commits. Record the compiler, image identity and concrete examples for replay.
4. Test cancellation during inference, sandbox startup and mutation runs. Confirm cleanup, cache isolation across repositories, escaped output and bounded logs. Never send execution output to the planner.

**Gate** — A cache hit avoids inference and still runs tests. A changed ticket invalidates the plan. Injecting a timeout after a valid finding preserves it, lists unfinished work, leaves no running container and exits nonzero.

#### Phase 3 — Account for the whole ticket

1. Start with approved numbered clauses. Track every clause and every changed public callable separately. Link by stable requirement ID and internal path plus qualified name. Review uncertain mappings before execution. Preserve unmatched entries on both sides.
2. Replace fixed test names with compiler-declared expected test identities. Stage packages with imports intact in Docker. Reject ambiguous names and unsupported dependency layouts explicitly.
3. Add one plan family at a time after schema approval. Begin with exact examples, then expected exceptions, intervals and multiple arguments. Each needs validation, compilation, a good/bad pair and a rejection case. Keep v1 replay working.
4. Show per-clause evidence and gaps. A clause needing two functions remains partial if one is missing. A refactor with no linked requirement gets a separate note.

**Gate** — Demonstrate two modules with identical function names, a clause spanning both, an absent implementation and a contradictory clause. Reconcile counts to the original ticket. Skipping one expected test makes the review incomplete.

#### Phase 4 — Add temporary regression probes

1. Select compatible base/head interfaces and freeze deterministic inputs, fixtures and seeds. Keep probes ephemeral and outside the PR. Run each version separately with the same approved environment.
2. Compare normalized return values and exceptions. Distinguish intended change, unexplained difference, incompatible interface, unstable observation and execution failure. Repeat differences before surfacing them.
3. Group repeated examples under the same finding while preserving separate ticket, regression and mutation evidence. Save a minimal local reproduction. Never assume the old output is the specification.

**Gate** — In the shipping fixture, report the violation at 50, suppress a regression alarm at 51 and flag a deliberately introduced loss at 120. A flaky example and a missing base function cannot become confirmed regressions.

#### Phase 5 — Deliver reviews through GitHub

1. Start with manual dry runs on an allowlisted repository. Use an installed trusted worker that polls outbound for approved jobs. Bind each review to repository, PR, base, head, ticket digest and policy version. Ignore PR-controlled configuration.
2. Keep fetch, local inference, isolated execution and publishing separate. Give only the publisher the approved write access. Sanitize Markdown, limit output and exclude private prompts and logs. Require separate security review before accepting untrusted forks.
3. Recheck head and ticket before publishing. Deduplicate deliveries, cancel obsolete jobs and recover interrupted work after restart. Update a single summary for a given review. Never equate an offline worker with a successful check.
4. Offer a short summary with scope, unresolved requirements, strongest reproduced example, mutation counts and a route to local replay. Add setup and worker commands only after the workflow is proven and the public interface is approved.

**Gate** — On an approved demo PR, submit the same event twice, push a new commit during execution and restart the worker. Verify only the current result is presented as current, credentials never reach Docker, and a failed publish is distinguishable from a failed test.

#### Phase 6 — Measure whether more model roles help

1. Start collecting diverse examples during Phase 3. Target 30 independently labeled bug/fix pairs across boundaries, exceptions, multiple arguments, package changes and preserved behavior. Add separate ambiguous and unsupported controls. Keep tuning examples out of the held-out set.
2. Compare the PR suite, recorded direct review, implementation-visible generation in the isolated evaluation only, independent ticket planning and the combined approach. Run on identical pairs. Label live calls, replays and cache hits. For stochastic methods record three fresh attempts per variant and report individual outcomes, majority and unanimity.
3. Add one role at a time. Try a requirement mapper for missed clauses, then an independent reader for incorrect interpretations. Keep the planner isolated. Use deterministic regression probes unless a separate policy authorizes new model inputs. A model cannot run tools, waive a missing check or decide to merge.
4. Before opening held-out results, agree on false-alarm, runtime and resource limits. Record paired wins and losses, missed defects, correct versions flagged, incomplete runs, calls, tokens, peak memory and median and p95 duration. Compare models under equal budgets. Record unavailable measurements as unknown.

**Gate** — Retain an extra role only if it adds reproducible detections or reduces false alarms without breaching the agreed limits or hiding incomplete runs. Publish the cases where it made results worse. A tie keeps the single planner. Treat a small pilot as exploratory.

#### Phase 7 — Expand one application boundary at a time

1. Python API first. Freeze request, response and error examples. Start with an in-process test client in the restricted sandbox. Demonstrate one broken response and its fix.
2. Add disposable database fixtures with synthetic records, deterministic migrations, reset between runs and cleanup on timeout. Prove two runs cannot see each other's writes. Keep production endpoints unavailable.
3. Introduce Java only after a language-neutral evidence format is approved. Supply a Java extractor, trusted test compiler and offline runner. Prove a plain Java pair before trying a Spring Boot application slice. Keep language-specific build failures distinct from behavioral mismatches.

**Gate** — Each adapter independently passes a known-good example, catches the labeled bug, reproduces the observation and reports unsupported setup honestly. Rerun the Python suite after each addition. Defer adapters without real examples or a safe execution strategy.

## Failure cases

| Observation | Decision |
| --- | --- |
| A correct quote accompanies a wrong threshold | Show the proposed interpretation and require confirmation. Block a confirmed verdict |
| The PR suite fails before mutation | Report the baseline failure. Withhold the mutation score |
| A mutant survives | Show the changed behavior to investigate. A survivor can be equivalent or even a fix |
| A test is missing, skipped, times out or cannot import | Preserve available observations, list the missing evidence and exit nonzero |
| A required clause is unsupported or the budget expires | Identify every uncovered clause. Never count it as passed |
| A repeat disagrees or a newer commit arrives | Mark unstable or stale. Withhold a current confirmed finding |

## Acceptance criteria

- [ ] Phase 0 has a reproducible three-way comparison, a verified demo SHA and an artifact-backed analysis.
- [ ] Phases 1–2 reproduce the same independently derived local finding offline and fail visibly on incomplete execution.
- [ ] Phases 3–4 reconcile every approved clause and distinguish the three shipping outcomes.
- [ ] Phase 5 delivers a sanitized, current, deduplicated review with reproducible evidence.
- [ ] Phase 6 records an evidence-based keep or reject decision for each extra role. Phase 7 verifies each adapter separately.

### Feedback and handoff after every phase

Run the relevant focused tests, then `python -m pytest -q`, `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src` and `python -m compileall -q src` for code changes. Record exits, skips, failures, revision, image and report paths. Repeat `python -m evals.run` when compiler, runner or mutation behavior changes. Use `python -m evals.compare --recordings evals/recordings/t10.json` for comparable baseline changes.

Show the reviewer one caught defect, one correct example and one incomplete run. Ask which finding was actionable, which was misleading and what was missing. Convert confirmed mistakes into regression fixtures outside the held-out set. Record the decision to proceed, revise or defer and the reason in the handoff.

Follow the [workflow](../workflow.md) and [model tiers](../models.md). After scope approval, write bounded task files with dependencies and file ownership. Announce each eligible model before dispatch. Use isolated worktrees for concurrent workers. Verify integration and obtain a fresh independent review. The user owns merge and scope expansion.

### Proposed Phase 0 assignments

Use this roadmap as the shared reference. Each approved task file and its delegate brief should point to the relevant phase, deliverable and acceptance criteria here.

| Owner | Assignment | Dependency |
| --- | --- | --- |
| Codex `gpt-6.2-sol` on the existing ChatGPT subscription | Own the T-010 experiment design, preserve the original recordings, verify prompt hashes and provenance, run the Docker comparison and write the T-012 analysis | Report T-012 after T-010 and T-011 evidence is available |
| Antigravity `gemini-helium` within free quota | Align the T-010 comparison prompt with the validator and add a regression test. Proposed file scope is `evals/compare.py` and `tests/test_eval_comparison.py` in an isolated worktree | Start after the user approves the task. Use a base that includes the current T-010 changes |
| OpenCode `opencode/hy4-flash-free` as Helper | Write a read-only checklist for labeling complete and incomplete groups using a synthetic example in an isolated synthetic workspace | Check current free access and provider terms first. The checklist can proceed in parallel once approved |
| Codex Lead, then a fresh Codex `gpt-6-luna` reviewer | Lead verifies T-011 run provenance within existing authorization. The reviewer inspects the integrated T-010 change and Phase 0 evidence independently | T-011 inspection can proceed alongside T-010 once approved. Independent review follows integration and verification |

Before collecting new model responses for the evaluation, confirm that the provider, model and capture conditions match the original experiment. Engineering delegation uses the model tiers above. Evaluation attempts follow the experiment design. Check fair comparisons, current availability and entitlements before dispatch. Raise any necessary CI configuration or publishing change for separate approval.

## Approval status

The user approved starting Phase 0 on 21 December 2026 and directed the team to proceed to Phase 1 once Phase 0 meets its gates. While quota is tight, use Antigravity for implementation and most routine work, or the approved high-effort OpenCode model on public or synthetic inputs when Antigravity quota is exhausted. Reserve Codex for orchestration and independent review. Reviews use Codex `gpt-6.2-sol` per the user's 22 December direction. Phase 1 starts with a reviewer-owned local ticket, one installed Ollama model and human-confirmed interpretation. CI, publishing, trust boundaries, schemas, dependencies and public API changes require their own explicit authorization.
