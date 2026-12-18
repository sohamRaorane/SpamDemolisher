# Progress

## Current focus

T-003 — Build the isolated execution environment.

## Handoff log (append only, newest last)

### 2026-12-18 12:12 · T-001 · partial · parent cb91570

- Changed the operating contract, task list and [architecture decisions](../ENGINEERING_DECISIONS.md). OpenCode owns the first implementation in an isolated checkout.
- Verified Python 3.12.3, pytest 9.1.1, Ruff 0.11.8 and mypy 2.3.1 are available. The baseline fast command found no test file in the original documentation-only commit.
- Next, review the OpenCode diff and run the acceptance checks independently before setting T-001 to passing.
- The user selected GPT-6 Luna medium for coordination and maintenance. Verified the thread setting. Astra medium owns design and evaluation. OpenCode medium owns coding.

## Gotchas

- A deletion-only Git hunk points at a gap. Avoid assigning it to the next function. See [extractor design](../ENGINEERING_DECISIONS.md#extractor-design-and-scaling).

## Backlog

- No unrelated issues recorded.

### 2026-12-18 13:10 · T-001 · done · 53833c3

- Astra reviewed the extractor fixes, including deletion-only edits, renamed files, quoted Unicode paths, safe `None` annotations, bounded docstrings and body-only changes. Review passed after the rename fix.
- Verified `python -m pytest -q` (12 passed), `ruff check src tests`, `ruff format --check src tests`, `python -m mypy src`, and `python -m compileall -q src`.
- Pushed `53833c3` to `origin/main`. The local and remote main refs matched.
- Next, implement T-002's first labeled boundary fixture in an isolated OpenCode checkout.
- Caveat: Python bytecode caches remain untracked in the local worktree.

### 2026-12-18 13:20 · T-002 · done · 8859f99

- Added the boundary eligibility ticket, known-good and off-by-one implementations, weak PR suite and fixture documentation.
- Astra independently verified age 18 is the counterexample and the weak tests pass both implementations. Fixture tests and full suite passed with 16 tests. Ruff, format, mypy and compileall passed.
- Pushed `8859f99` to `origin/main` after Astra review.
- Next, implement the Docker sandbox and timeout acceptance for T-003.
- Caveat: Astra's review environment did not have Docker, so sandbox verification remains for T-003.
