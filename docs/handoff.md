# Current handoff

## Goal and scope

Follow the [implementation roadmap](specs/implementation-roadmap.md) and [local-first design](specs/local-first-pr-review.md).
Phase 0 and Phase 1 evidence is complete. The integrated local review pipeline through Phase 3 is committed on `feature/phase-3-completion` at `a42afea`. T-010 through T-012 acceptance is recorded complete; automatic `pull_request_target` event triggering remains a repository-policy check outside the manual T-011 acceptance.
The user directed us to use Antigravity for implementation and most routine tasks, with high-effort OpenCode on public or synthetic inputs when quota is exhausted. Reserve Codex for orchestration and independent review. Use Codex gpt-6.2-sol for reviews.

## Verification on 2026-12-21

- `docker info --format '{{.ServerVersion}}'` and `docker ps -q` exited 0. Engine 27.0.3.
- `docker image inspect specoracle-boundary-eligibility:latest --format "{{.Id}}"` exited 0. Image sha256:ded4fc237ebfc0e96a6a116fee027f5fb77b6f936f72f42a74b4ddbd3ccc3956.
- `ollama list` exited 0 and started the local app. qwen3:4b and gemma3:4b are installed. No model inference was tested.
- `python -m pytest -q tests/test_eval_comparison.py` exited 0, 25 passed.
- The following comparison exited 1. Only the output destination changed to preserve the [previous report](../artifacts/baseline-comparison.md).

```powershell
python -c "from pathlib import Path; import evals.compare as c; c._DEFAULT_REPORT=Path('artifacts/baseline-comparison-2026-12-21.md'); raise SystemExit(c.main())" --recordings evals/recordings/t10.json
```

- [Docker rerun](../artifacts/baseline-comparison-2026-12-21.md) completed PR tests and recorded direct review for 20/20 cases each. Visible generation completed 10/20.
- Python JSON equality audit exited 0. Confirmed 14/60 visible-generation plans across 10 cases set minimum equal to threshold. The evaluation prompt permits it and validation rejects it.
- Python Markdown link, template and phase checks and `git diff --check` exited 0. Git warned about line endings in the pre-existing progress log.
- After integration, `python -m pytest -q` exited 0 with 301 passed and 9 skipped. Ruff check, Ruff format check, mypy, compileall and Git diff check exited 0.
- Codex gpt-6-luna independently reviewed the prompt correction before the Astra direction, with no findings and 26 focused tests passed.
- `python -m evals.compare --export-prompts artifacts/t10-prompts-2026-12-21-v2.json` and the hash audit exited 0. All 40 direct-review hashes and all input hashes match the old packet. All 20 visible prompt hashes changed.

## Phase 0 closeout and Phase 1

- The [recording task](tasks/t010-corrected-recordings.md) produced [60 fresh Codex gpt-6-luna responses and 120 unchanged direct-review records](../evals/recordings/t10-2026-12-21-v2.json). The Python recording loader and original-record equality audit exited 0 and found 40 review groups and 20 visible-generation groups.
- Astra independently verified packet and record equality, unique attempt IDs, all 60 plan schemas, and the exact prompt and reply for two sampled source threads. The UTF-8 Python audit exited 0 after an initial default-encoding failure on Windows. No discrepancy was found in the scope reviewed.
- The [first corrected comparison replay](../artifacts/baseline-comparison-2026-12-21-v2.md) exited 1. It used the comparison command above with the v2 input and report paths. Docker preflight exited 125 with HTTP 500. Both Docker context info probes subsequently printed HTTP 500 even though the formatted command exits were 0.
- The [replay after restart](../artifacts/baseline-comparison-2026-12-21-v2-replay.md) exited 0. It used the same comparison command with input `evals/recordings/t10-2026-12-21-v2.json` and report path `artifacts/baseline-comparison-2026-12-21-v2-replay.md`. Each method completed 20/20 cases. The [measured analysis](../artifacts/phase-0-evaluation-analysis.md) records the denominators and explains the missed bugs and coverage limits.
- Astra reviewed the measured results and confirmed that all 120 direct-review records match after reading both files with explicit UTF-8. The equality check exited 0. The initial apparent differences came from default Windows decoding.
- The [successful hosted manual demo](https://github.com/sohamRaorane/SpamDemolisher/actions/runs/50843580629) used base fdfc55f398125a4c9468882cc09e74c36a432dff and PR #8 head c45d389b33fe982e8a06fb304910c5b1519e995e. Run, jobs and job log checks confirmed success, the exact inputs and completed report. The summary step checked the report header before publishing. Run 50356330750 failed at startup, so automatic triggering remains unverified.
- After Docker restarted, the [local demo](../artifacts/t11-demo-local-2026-12-21.md) completed at PR #8 head. The CLI reported WARN, with passing requirement tests and one surviving mutation. The local CLI source matches the base under `src/`. The browser workflow page offered sign-in and no dispatch control. The named-check rerun request returned no check to rerun.
- T-010 and T-012 now have completed replay and analysis artifacts. The 22 December rerun from the Phase 3 integrated branch exited 0 and rewrote the current [baseline comparison](../artifacts/baseline-comparison.md) with all methods complete 20/20.
- OpenCode documents Hy4 Flash Free as free with zero retention and no training. Its live discovery check in a synthetic workspace remains open. See the previous workflow pilot handoff at 9d1ac9b.
- Phase 1 started with the [Ollama adapter](tasks/p1-ollama-adapter.md) and [shipping fixture](tasks/p1-shipping-fixture.md) in separate Antigravity worktrees. The fixture is integrated. Its lint, format, diff and v1 plan checks exited 0. `ollama list` confirmed qwen3:4b is installed. Run live inference and CLI acceptance after integration. The latest formatted Docker info probe printed HTTP 500 despite exit 0.
- The Ollama adapter is integrated. Focused pytest exited 0 with 49 tests. The [CLI integration](tasks/p1-local-check.md) is integrated for review. Full pytest exited 0 with 364 passed and 9 skipped. Ruff check and format, mypy, compileall, CLI help and Git diff check exited 0.
- Astra identified worktree-root and symlink containment, report aliases and legacy provenance as follow-up issues. Antigravity's fixes are integrated. The combined CLI suite exited 0 with 66 passed and 2 skipped. Astra found POSIX traversal and Windows junction edge cases on re-review, both addressed in the parent. The final focused CLI suite exited 0 with 22 passed and 1 platform skip. A separate Ubuntu WSL traversal check exited 0. Ruff check and format, mypy and Git diff check exited 0. Live Docker acceptance is pending.
- The [structured-output trial](tasks/p1-structured-output-trial.md) alone did not produce a reviewer-confirmed plan. [General local prompt guidance](tasks/p1-local-prompt-guidance.md) is integrated. The [live run](../artifacts/phase-1-live-generation.md) accepted qwen3:4b's first response, which quoted the ticket and used 49 through 51 at threshold 50. The [frozen plan](../artifacts/phase-1-shipping-live-plan.json) is available for Docker replay.
- After integrating the local prompt guidance, full pytest exited 0 with 400 passed and 10 skipped. Ruff check and format, mypy, compileall and diff checks exited 0. Astra found no blocking issues in that change.
- After Docker restarted, `docker ps -q` and image inspection exited 0. The [Phase 1 shipping runs](../artifacts/phase-1-shipping-acceptance.md) exited 1 for the reproduced threshold mismatch and 0 for the corrected offline replay. Astra verified the frozen-plan match and observed outcomes. I corrected a misleading replay mode label and reran the corrected check. An initial inline report validation exited 1 because PowerShell interpreted Markdown backticks. The explicit UTF-8 Python check with literal input exited 0.
- The first Phase 2 task is the [verification coordinator](tasks/p2-verification-coordinator.md). Both Antigravity models hit quota limits. The user authorized a separate synthetic lab thread. OpenCode Hy4 Flash Free ran at high effort and passed seven prototype tests. The ordered evidence design is integrated with the existing SpecOracle verifiers. Seven focused coordinator tests, Ruff check and format, and mypy exited 0. The first focused attempt exited 1 at collection because a test fixture omitted required source line fields. The fields were corrected. A new Docker probe exited 1 with HTTP 500.
- Astra independently reviewed the integration. An empty baseline error now correctly marks mutation evidence incomplete. The final coordinator, CLI and report suite exited 0 with 49 passed and one skipped. The preceding full suite exited 0 with 406 passed and 10 skipped. Compileall and Git diff check exited 0. Next Phase 2 work covers context and execution budgets, then replay and cache policy.
- After the Docker restart, `docker ps -q` and image inspection exited 0. The verification coordinator reproduced the buggy result at 50 in the [buggy replay](../artifacts/phase-2-coordinator-buggy.md), which exited 1. The [corrected replay](../artifacts/phase-2-coordinator-corrected.md) exited 0. Each used the same frozen plan without inference. The automated report verification exited 0.
- OpenCode is prototyping [review budgets](tasks/p2-review-budgets.md) and replay/cache policy in the isolated synthetic lab at high effort. The user requested Sol for review going forward.
- The [boundary-witness helper](tasks/p1-boundary-witness.md) and [report integration](tasks/p1-witness-report.md) are integrated. Full pytest exited 0 with 397 passed and 10 skipped before Astra's evidence-retention follow-up. The follow-up preserves observations when a later sandbox invocation raises. The final focused witness suite exited 0 with 20 passed. Ruff check and format, mypy, compileall and Git diff check passed in this iteration. `docker ps -q` exited 1 with HTTP 500.
- OpenCode Hy4 Flash Free supports high effort. A synthetic-only lab was created for a read-only prompt diagnostic. T3 rejected both dispatches to the lab because local child tasks are bound to the current project. OpenCode received no project files or task run.
- The live synthetic smoke harness initially exited 1 because it used `status` instead of `disposition` when printing. The corrected qwen3:4b probe reached Ollama but returned invalid output and exited 1 at the acceptance assertion. A diagnostic run exited 0 and confirmed both the initial reply and format repair echoed the input. An explicit gemma3:4b probe returned the correct threshold but paraphrased the required verbatim quote and sampled negative totals. It was rejected and exited 1 at the acceptance assertion. No live plan has passed validation yet.

## Phase 2 closeout and Phase 3 start

- Review budgets and plan reuse are implemented in the parent checkout. `python -m pytest -q` exited 0 with 449 passed and 10 skipped. `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src` and `python -m compileall -q src` exited 0.
- Phase 2 additions: shared `ReviewBudget` deadlines and allowances across inference, sandbox starts and mutations; budget exhaustion preserves prior evidence and identifies unfinished work; `--plan-cache-dir` (outside the checkout, live local mode only) reuses validated plans with model revision provenance, zero provider calls on hit, ticket-change invalidation, poisoned-entry revalidation and identity-failure handling; reports record compiler identity, image reference, plan digest and generated-test digest. See [plan reuse](tasks/p2-plan-reuse.md) and [review budgets](tasks/p2-review-budgets.md).
- Phase 3 first increment: new `src/specoracle/requirements/` package parses numbered/`R1:` ticket clauses with exact text, validates a strict version 1 reviewer map, and reports per-clause coverage (`executed`, `linked_not_executed`, `partial`, `unmatched`) including unmatched callables, missing links and uncertain links. `--requirement-map` is local-mode only and protected from report aliasing; any coverage gap marks the check incomplete and exits nonzero. The compiler now declares expected test identities and the coordinator consumes them instead of fixed names. See [requirements](tasks/p3-requirements.md).
- Verification deferred: the user asked to wait for Codex/Antigravity quota resets before independent review. Docker Desktop still returns HTTP 500 for engine probes, so fresh sandbox replays and package-staging acceptance remain pending. New plan families still need explicit schema approval.

## This session (Phase 3 gate tests / raises message)

- Fixed `src/specoracle/generate/plan.py` so invalid `raises` values report `raises must name a builtin Exception class` (covers non-identifier values like `os.system`), matching `tests/test_plan.py`.
- Added `tests/test_phase3_gate.py` (mocked, no Docker): package staging/dependency-layout validation/rejection (`validate_package_sources`/`validate_standalone_source`/`module_index`) and a CLI gate with two same-name callables in different package modules (`pkg/a/rules.py`, `pkg/b/rules.py`), a spanning clause (R1), an absent implementation link (R2 missing link preserved), a contradictory/failing buggy implementation (R3 fails), reconciled clause counts (3), and a skipped/missing expected spec test making the review incomplete.
- Verification (exit 0): `python -m pytest -q tests/test_plan.py` (28 passed); `python -m pytest -q tests/test_phase3_gate.py tests/test_plan.py tests/test_requirements.py tests/test_cli_local.py` (90 passed, 2 skipped).
- Not run: Docker-backed replay/gate (not re-verified here), full suite/lint/typecheck in this session. Independent review still required before any milestone pass flag changes.


The local demo command exited 0:

```powershell
python -m specoracle.cli check --base fdfc55f398125a4c9468882cc09e74c36a432dff --head c45d389b33fe982e8a06fb304910c5b1519e995e --case-dir evals/cases/boundary_eligibility --ticket ticket.md --plan spec_plan.json --implementation good_impl.py --tests pr_tests.py --target is_eligible --image specoracle-boundary-eligibility:latest --report artifacts/t11-demo-local-2026-12-21.md
```

## Phase 3 P1 follow-up (2026-12-22)

- Docker CLI was absent from this shell's PATH. Found the running Docker Desktop CLI at `%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin\docker.exe`; `docker version` and `docker ps -q` exited 0. Docker Desktop/Engine 29.10.2 is available. The `specoracle-boundary-eligibility:latest` image is present.
- Addressed the three GPT-6.2-Sol P1 findings: clause evidence now requires the approved plan criterion to appear in that clause; multi-target targets are resolved, package-validated and compiled before any sandbox run and earlier evidence is retained after a later execution failure; all sandbox package destinations and sources are checked before host staging-directory creation.
- `python -m pytest -q` exited 0: 473 passed, 2 skipped. This included Docker integration tests and the new mapped multi-target Docker replay.
- Focused mapped Docker replay: `python -m pytest -q tests/test_phase3_gate.py::test_mapped_multi_target_check_replays_in_docker` exited 0 (1 passed). Docker image inspect exited 0 and returned `sha256:d497f3e5689c500c07dd6c13dee73cd21ed4da604e09ecd99059843c09ab8cd6` for `python:3.12-slim`; Phase 3 replay used `specoracle-boundary-eligibility:latest`.
- Static checks: Ruff check on changed implementation/test files exited 0; Ruff format was applied to those files; `python -m mypy src` and `python -m compileall -q src` exited 0. A repo-wide format check still identifies unrelated/inherited formatting changes in other uncommitted files; no broad formatting was applied.
- Independent review found no actionable findings. No milestone `passes` field was changed during the Phase 3 code closeout.

## T-010 to T-012 closeout (2026-12-22)

- Re-ran `python -m evals.compare --recordings evals/recordings/t10-2026-12-21-v2.json` with the local Docker Desktop CLI. It exited 0 and updated `artifacts/baseline-comparison.md`: PR tests 20/20 cases, direct review 20/20, visible generation 20/20. Bug detections were 0/20, 20/20, 20/20; each baseline had 0/20 false positives; each model baseline was unanimous on 40/40 groups.
- T-010 and T-012 evidence is in the corrected recordings, completed comparison and measured analysis. T-011's manual hosted acceptance is verified in Actions run [50843580629](https://github.com/sohamRaorane/SpamDemolisher/actions/runs/50843580629): `workflow_dispatch`, success, exact head `fdfc55f398125a4c9468882cc09e74c36a432dff`, and successful report publication. The separate automatic event-policy check remains open.
- `.agent/tasks.json` now records T-010, T-011 and T-012 as passing. The Phase 3 code commit is `a42afea`; evaluation data, comparison updates and analysis are a separate uncommitted follow-up to keep the commits scoped.

## Review follow-up (2026-12-22)

- Closed two review findings without changing the cache file schema: plan cache directories are namespaced by the resolved checkout path, and Ollama verifies the installed model digest again after inference before returning a response.
- Verification: `python -m pytest -q tests/test_cli_local.py tests/test_ollama_provider.py` exited 0 (92 passed, 1 skipped); full `python -m pytest -q` with Docker Desktop on PATH exited 0 (475 passed, 2 skipped). Ruff check, mypy, compileall and `git diff --check` exited 0. The first focused run before the formatting pass found two test layout failures; both were corrected and the focused suite then passed.

## Phase 2 audit closeout (2026-12-23)

- Added a real Docker CLI cache-hit replay. It runs a cache miss and then a cache hit against the same checkout and confirms the cached plan still executes through property, mutation and witness stages.
- Added a real Docker timeout integration: generated property tests pass, the PR-test mutation baseline times out, the report remains incomplete/nonzero, the passing property evidence is retained, and the timed-out container is removed.
- The CLI now resolves the requested image to its local immutable Docker image ID once per run, uses that ID for every sandbox, and records both the requested image reference and resolved ID in Markdown. If Docker cannot resolve the ID, the report marks the run incomplete and exits nonzero. Docker Desktop's local executable path is also found when `docker` is not in PATH.
- The coordinator records pending, running, complete and incomplete transitions (or not_applicable for the witness) in the report. The user approved both report additions.
- Verification: full `python -m pytest -q` with Docker Desktop available exited 0 (478 passed, 2 skipped). The real-Docker cache-hit and timeout acceptance tests exited 0 (2 passed). The unresolved-image regression exited 0 (1 passed). Repo-wide Ruff check, touched-file format check, mypy, compileall and `git diff --check` exited 0.
- Independent re-reviews caught the unpinned-image fallback, an insufficiently long timeout-test sleep, and misleading pending stage states when image resolution blocks execution. These are fixed. The unresolved-image path stops before sandbox work, reports pending-to-incomplete for property and mutation, and exits nonzero. The Docker timeout sleeps 60 seconds against a 10-second limit.
