# SpecOracle as a local-first PR reviewer

**Phase 1 single-function pilot approved · future phases follow the roadmap**

## Problem

A reviewer wants to know what was promised, which behavior was actually exercised, and what still needs a human. Today a demo can supply its own exam. The head commit supplies the ticket and plan, one target is selected by name, and the runner expects two specific tests against a staged impl.py. A successful demo cannot establish coverage of an entire ticket.

## Users

- A developer runs a check locally before requesting review, possibly with a small offline model.
- A reviewer sees a short finding on the exact GitHub revision and can reproduce it.
- A maintainer controls which requirements, model endpoint, test limits and publishing permissions are trusted.

## In scope

The proposed first increment connects one local model to one existing Python threshold check. Keep replay for the demo. The rest of this document describes the destination and decisions to revisit after measuring that increment.

## Out of scope

No code, CI, credentials, schema or command changes in this proposal. No production traffic, automatic fixes, automatic merges, always-on service, free-form model-written tests or promise of complete review. Existing milestones keep their acceptance criteria.

## Design

### 1. Three separate questions

| Question | Source of expectation | Experiment | Safe conclusion |
| --- | --- | --- | --- |
| Did the PR implement the ticket? | Maintainer-selected ticket | Run a ticket-derived test on the proposed commit | Observed agreement or a specific mismatch under a stated interpretation |
| Did it break something else? | Previously working behavior worth preserving | Run the same probe on old and new commits | Behavior changed. Review whether that was intended |
| Would the submitted tests notice a mistake? | PR tests passing on the unchanged proposal | Plant one small change at a time, then rerun the PR tests | This particular change was detected or survived |

[Qodo's ticket integration](https://docs.qodo.ai/integrations/ticketing-integrations) motivates tracking requirements through review. [Meta's paper](https://arxiv.org/abs/2601.22832) and [engineering account](https://engineering.fb.com/2026/02/11/developer-tools/the-death-of-traditional-testing-agentic-development-jit-testing-revival/) motivate creating temporary tests at review time and filtering misleading failures. The design below is our proposal. We have no need to reproduce either company's internal system.

### 2. Follow one PR

Suppose the old policy was free shipping from 100 units. The approved ticket says “For nonnegative whole-unit totals, shipping is free at 50 or more and paid below 50.” The PR implements total > 50. Its tests check 40 and 80.

1. Record immutable old and new commit IDs. Freeze the ticket text, source, version and digest. A digest identifies content, while the maintainer's choice establishes authority. A PR link alone cannot establish authority.
2. Read committed source without importing it. Identify qualifies(total: int) -> bool and its docstring. Retain changed lines privately for mutation testing.
3. Ask the local model for a plan. Show the interpretation to the reviewer before presenting results.

~~~json
{
  "version": 1,
  "target": "qualifies",
  "criterion": "shipping is free at 50 or more and paid below 50",
  "input": {"kind": "integer_range", "argument": "total", "minimum": 0, "maximum": 1000},
  "assertion": {"kind": "true_at_or_above", "argument": "total", "threshold": 50}
}
~~~

4. Validate the plan. The upper test bound of 1000 is a sampling choice. It does not limit the policy. Quote the complete requirement alongside the plan. A real quote can still be paired with the wrong number or the wrong direction. For the first demonstration compare with a human-approved interpretation. Keep unconfirmed interpretations advisory. Reject contradictions and never silently drop exceptions.
5. Compile tests with trusted Python. Make 49, 50 and 51 explicit examples where in range, then let Hypothesis try additional values. Record actual failing inputs. Sampling cannot prove correctness for every total.
6. Execute in an isolated environment. Reproduce a failure with the same input in a fresh run. For 50 the expected result is true and the observed result is false. An import failure provides no such observation.
7. Separately, the PR tests can pass at 40 and 80 even if the comparison is changed from > to >=. A surviving mutation here actually repairs the defect. It still shows that those tests cannot distinguish the policies. Some other changes may have no observable effect at all.
8. Display one actionable finding with the exact requirement, input, expected and actual values, revision, repeat result and limitations. Keep the mutation detail separate.

### 3. The harness is an ordinary Python coordinator

Keep a single installed application. The coordinator owns the sequence, data access, time limits and decisions about completeness. The model supplies a candidate answer. A model adapter translates one request to the format a selected model server understands.

~~~text
Local command                Future GitHub worker
       |                              |
       +-------- trusted run inputs --+
                       |
              Python coordinator
                       |
              Git and AST extraction
                       |
       +---------------+------------------+
       |               |                  |
  Ticket plan     Future old/new      PR tests and
  and compiler    behavior probes     changed-line mutations
       |               |                  |
       +------ separate offline runs -----+
                       |
             Evidence and limitations
                       |
            Markdown, later GitHub
~~~

| Existing location | Keep | Smallest useful change |
| --- | --- | --- |
| cli.py | Argument handling and exit policy | Separate input selection and plan selection from execution. Both modes feed one verification path |
| extract/ | Git reads and public interface extraction | Resolve both revisions once. Later identify targets by file and qualified name internally |
| generate/request.py | Fixed instructions and approved fields | Reuse the current request unchanged for the first local run |
| generate/generator.py and cache.py | Validation, limited retries, usage and caching | Supply a local provider callable. Distinguish model versions and isolate trusted cache entries |
| generate/provider.py | Existing optional OpenAI support | Add one local adapter after selecting a runtime. Keep remote access explicitly opt-in |
| generate/plan.py and compiler.py | Small data format and trusted compilation | Keep version 1 initially. Later have the compiler supply expected test identities with the generated source |
| verify/ | Offline Docker, limits and mutation baseline | Add failure replay. Later stage approved package dependencies and both revisions separately |
| report.py | Markdown and incomplete results | Show input origin, plan interpretation, scope, evidence and gaps |

Do not start with services, a database, an agent framework or a vector search index. Revisit this only if measurements show a concrete problem such as queued reviews or missed dependencies.

### 4. What the model sees and how planning works

The current request already limits the ticket to 12,000 characters and each of name, signature and docstring to 2,000. These are character limits. The model measures capacity in tokens, which are pieces of text. Check both limits and reserve room for the answer. If the complete context cannot fit, report the gap. Cutting off “except for existing customers” changes the rule.

**One call first.** Use a fresh conversation with fixed instructions, the ticket and one approved public interface. No body, diff, PR tests, logs, paths, credentials, other PRs or repository tools. Treat all supplied text as data. A docstring can be wrong or contain instructions. It cannot override the ticket. Keep the existing structured reply or explicit unsupported response. A timeout, invalid answer or provider error is a different outcome from an unsupported rule.

**Check the answer in layers.** Check size, JSON, allowed fields, target, argument, bounds and quote. Then check meaning against approved examples or a supported unambiguous rule. A model can return valid JSON for the wrong policy. Until meaning is confirmed, label it as a proposed interpretation. Allow a bounded format repair with fixed feedback. Never send observed results back to change the expected answer until the test passes.

**Inspect the work.** Record model identity and revision, settings, prompt version, request digest, accepted plan, validation outcome, attempts, cache hit, elapsed time and available token counts. Mark unavailable measurements unknown. Provide a local inspection view of the approved payload. Avoid raw prompts and private ticket text in shared logs. Keep validated plans in trusted local storage, revalidate on reuse and rerun tests on every new revision. Never treat a cached plan as a test result.

**Multiple roles later.** An agent here means one bounded job with explicit inputs and outputs. The same local model can perform jobs sequentially with fresh context.

| Role | Inputs | Output | When useful |
| --- | --- | --- | --- |
| Requirement mapper | Ticket and approved interface fields only | Exact clauses, possible matches and unmatched clauses | Several requirements or functions |
| Planner | Ticket and one approved interface | One supported plan or unsupported | First increment |
| Independent reader | Same permitted inputs and proposed interpretation | Specific contradiction or uncertainty | Only if measured false alarms decrease |
| Coordinator and executor | Validated plans, run policy and committed sources | Test observations and coverage accounting | Always ordinary code |

Do not share chat history between jobs. Limit calls, tokens, wall time, concurrent runs and mutations per PR. Start with one local call at a time. Stop with an explicit list of remaining work when a budget runs out. A second opinion from the same model is fallible. Compare it against one call before adopting it. The coding assistants used to build SpecOracle are separate from these runtime roles.

### 5. Grow from one function to a ticket

Maintain two lists. One contains every requirement, including requirements with no changed function. The other contains every changed public function, including changes with no linked requirement. Link them many-to-many. Keep the exact ticket text visible so a reviewer can spot an omitted clause. Start with numbered acceptance criteria. For prose, request confirmation of the proposed breakdown before claiming complete coverage.

A requirement can be exercised, contradicted, ambiguous, unsupported, unmapped or blocked by execution. Show partial coverage explicitly. A missing implementation may leave no changed function to test. An unrelated refactor may be legitimate. Neither should disappear or automatically count as a defect. A local single-target success applies only to its declared scope.

Add exact input/output examples first, then expected exceptions, interval rules and properties such as a nonnegative total. Each requires its own validation, trusted compilation, expected test identities and negative examples. Expand to multiple arguments, strings, collections and methods alongside real cases that need them. Multiple files require preserving package imports inside Docker. Renaming every source to impl.py cannot support that.

### 6. Add temporary regression tests without leaking implementation into ticket planning

Start with deterministic probes using approved input ranges and compatible interfaces. Freeze the inputs and run identical probes in separate clean environments. Compare actual values and exceptions for the same inputs. Do not assume that old behavior is correct.

| Total | Old | Proposed | Interpretation |
| --- | --- | --- | --- |
| 50 | Paid | Paid | No difference, yet the new ticket is violated |
| 51 | Paid | Free | Intended change, so a difference alone would mislead |
| 120 | Free | Free | Agreement for one example |

If 120 became paid, replay it and check the ticket. For an unrelated change without a clear requirement, report a possible regression for human review. Missing old functions, changed signatures, incompatible fixtures and unstable results need separate labels. For old tests run against both versions, passing before and failing after is a lead. Failing on both gives no evidence that this PR introduced it.

Meta also studies generation that sees code changes. That is outside the current project rule. Any future model that reads diffs would require explicit policy approval and a separate experiment with isolated context and cache. Never feed its conclusions into independent ticket planning. Free-form pytest would also require separate review.

### 7. GitHub with a model running on the user's computer

First run the CLI manually against fetched commits. For later automation, a trusted local worker periodically asks GitHub for approved work over an outbound connection. This avoids exposing the model server publicly. The worker must be running. A hosted job's localhost refers to that job's machine.

1. Restrict repositories and eligible jobs. Obtain a maintainer-approved ticket snapshot and commit IDs. Use installed trusted orchestration code. Ignore PR-supplied settings, endpoints, commands and workflows.
2. Fetch Git objects with narrowly scoped access. Pass only selected committed files to disposable execution environments. Run the local model outside the test sandbox. Never grant PR code access to the worker, model, Docker socket or credentials.
3. Publish only a sanitized summary through a separate trusted publisher after checking the current head. Cancel or mark stale reviews when new commits arrive. Deduplicate by repository, revisions, ticket digest and configuration. Keep raw diagnostics local. If the worker is offline, show pending or unavailable where a separate service can observe it. Otherwise no check has been posted.
4. Begin with manual review on trusted repositories. Before accepting arbitrary fork PRs require a separate isolation review and disposable worker environments. [GitHub's runner security guidance](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners) explains the risk of persistent runners.

The current demo workflow and a future local worker serve different purposes. Local inference keeps the model request local only when the selected runtime is configured for local execution. GitHub fetches and publishing still use the network. Require explicit approval for any cloud route. Never fall back silently.

## Failure cases

- Head-supplied ticket or plan in legacy replay → label demo provenance. Do not grant independent review status.
- Model unavailable, malformed response after retries, or context too large → record the actual cause and return incomplete. No remote fallback.
- Conflicting or vague rules → quote the conflict, ask for human interpretation and avoid fabricating an expectation.
- Missing Docker, zero collected tests, skipped expected tests, timeouts, unstable results or a failed baseline → preserve partial evidence and return nonzero. Do not count an infrastructure failure as a caught bug.
- Unsupported required work or exhausted budget → list uncovered requirements and return nonzero. Never average away a gap.
- Multiple findings with one failing example → group duplicates. A repeated mismatch proves the observed behavior under that interpretation. A human decides whether the interpretation is correct.

## Acceptance criteria

For the proposed first increment after approval:

- [ ] Existing replay still works without a model and clearly identifies PR-controlled inputs.
- [ ] A local run uses a maintainer-selected ticket and ignores a conflicting ticket and plan in the PR. Both commit IDs and ticket identity are recorded.
- [ ] A recording test verifies the complete outgoing request against an allowlist. Body and PR-test markers never appear. An unavailable local server causes no external request.
- [ ] A real local model produces a validated plan for the shipping example. The report shows the approved interpretation, explicit boundary input 50 and repeatable mismatch. The corrected implementation passes the same frozen test.
- [ ] A wrong threshold paired with a valid quote cannot become a confirmed finding. Unsupported, unavailable and invalid replies remain distinguishable.
- [ ] Replay and local generation use the same sandbox and mutation checks. Zero tests, incomplete evidence and failed mandatory checks return nonzero.
- [ ] A reviewer can reproduce the run using recorded revisions, approved ticket, saved plan and environment identity without calling the model again.

## How to judge expansion

Preserve T-010 through T-012. Finish the existing method comparison, verify the GitHub demo and write up actual limitations before claiming improvement. Keep the threshold set as a regression suite. Next use 20–30 varied bug/fix pairs with independently labeled requirements, intended changes and ambiguous cases. Keep tuning examples separate from final evaluation.

Compare PR tests, direct model review, code-visible generation in the existing evaluation setting, ticket-only generation and eventually the combined reviewer. State what each method saw, its model and budget, and whether results were live or replayed. Count defective versions correctly flagged, correct versions wrongly flagged, unsupported tickets and incomplete runs with separate denominators. Include missed bugs, review latency and model calls. Report per-family counts. Test the extra model roles against the same cases before adding them. This is a pilot, not a general performance claim.

Only then consider API fixtures, temporary databases, or a Java adapter with its own extractor, compiler and isolated runner. Share the evidence model across languages.

## Approval status

The user approved proceeding with Phase 1 once Phase 0 was complete. The hosted demo gate was verified on 21 December 2026. Start with Ollama and the locally installed `qwen3:4b`, a reviewer-owned ticket outside the evaluated checkout and human-confirmed interpretation. Approval covers the single-function pilot and existing v1 plan. Broader schema, dependency, CI and security changes remain separate. Use the [roadmap](implementation-roadmap.md) for sequence and status.
