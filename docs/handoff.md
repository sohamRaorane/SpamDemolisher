# Current handoff

## Phase 4 status

Phase 4 is complete locally on `feature/phase-4-completion`. The approved scope is [the temporary regression probe spec](specs/p4-temporary-regression-probes.md). All three Phase 4 task files are marked complete. No merge, push, commit, or milestone `passes` update was made; the user owns merge approval.

The probe engine compares committed base/head source in separate restricted Docker executions, validates paths and call signatures before execution, pins one immutable image ID per run, and repeats differences before confirming them. Ticket expectations remain independent of base behavior. A trusted observer and relay isolate request metadata from the evaluator process. The renderer keeps ticket, regression and mutation evidence separate and rejects incomplete or malformed evidence as confirmed.

Run `python -m evals.phase4_regression_probes` to replay temporary synthetic committed revisions and regenerate [the Phase 4 report](../artifacts/phase-4-regression-probes.md). It checks the miss at 50, intended change at 51 and stable regression at 120. The report records the resolved Docker image ID and states that mutation evidence was not run by this command.

## Verification

- `python -m pytest -q`: exit 0, 591 passed, 2 skipped.
- `python -m pytest -q tests/test_phase4_probe_acceptance.py`: exit 0, 3 passed with Docker.
- `python -m evals.phase4_regression_probes`: exit 0; report regenerated.
- `python -m ruff check src tests`: exit 0.
- Touched-file `python -m ruff format --check ...`: exit 0 (4 files).
- `python -m mypy src`: exit 0, 33 files.
- `python -m compileall -q src`: exit 0.
- `git diff --check`: exit 0 (line-ending warnings only in existing handoff/progress docs).
- Repo-wide `python -m ruff format --check src tests`: exit 1 only for inherited `src/specoracle/generate/compiler.py`, `src/specoracle/generate/plan.py`, and `tests/test_plan.py`; all touched Phase 4 files pass.

Independent reviews passed: [Phase 4 security and acceptance review](t3-thread://v2/eac4440d-bce2-49a3-93de-ecee14aa85af/thread:delegated-task:command%3Amcp%3Aaf825d05-68c2-4e53-9462-29c0b9f9a844%3Adelegate-task%3Aec3ac78c-a87c-40a6-8109-8edeaa6770d4) and [final evidence validation recheck](t3-thread://v2/eac4440d-bce2-49a3-93de-ecee14aa85af/thread:delegated-task:command%3Amcp%3Aaf825d05-68c2-4e53-9462-29c0b9f9a844%3Adelegate-task%3Ac409757b-6331-4354-8f64-0eefceb7e09c). The first review identified a low-risk evidence-shape hardening opportunity; it was fixed and covered by a regression test, then passed re-review.

The existing untracked `__pycache__` and egg-info outputs were left untouched. `.agent/tasks.json` milestone flags remain unchanged. See [P4-01](tasks/p4-01-regression-probe-engine.md), [P4-02](tasks/p4-02-regression-report.md), [P4-03](tasks/p4-03-docker-acceptance.md), [the usage log](usage-log.md), and `.agent/PROGRESS.md` for task and review history.
