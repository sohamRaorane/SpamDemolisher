# P5-02: Trusted GitHub fetch and publisher boundary

- ID: P5-02
- Approved spec: [Phase 5 GitHub review delivery](../specs/p5-github-review-delivery.md)
- Assigned tier: Builder, OpenCode `opencode/hy4-flash-free` (public repository code and fake HTTP tests only)
- Status: implementation integrated locally; fake-HTTP security and publisher tests pass; final GPT-6.2-Sol review found no P1/P2 blockers in reviewed publisher/restart paths; live Phase 5 acceptance remains pending

## Goal

Implement the GitHub adapter boundary for allowlisted PR metadata, stale-result rechecks, bounded sanitized summaries, and a publisher that alone receives minimal write credentials.

## Files allowed to change

- `src/specoracle/delivery/github.py` (new)
- `src/specoracle/delivery/publisher.py` (new)
- `tests/test_delivery_github.py` (new)
- `docs/tasks/p5-02-trusted-github-boundary.md`

## Files to read

- `docs/specs/p5-github-review-delivery.md`
- `docs/tasks/p5-01-job-lifecycle.md`
- `src/specoracle/report.py`
- `.github/workflows/specoracle-demo.yml`

## Constraints

- Fetch and inference/execution paths receive no write token. Credentials are read only by the publisher at invocation time and are never persisted, logged, or passed to Docker.
- Reject fork/unallowlisted jobs before fetch. Recheck exact PR head and ticket digest before publishing.
- Deduplicate and update one summary per job. Sanitize Markdown and enforce byte/line limits.
- Report publish failure separately from review/test failure. Offline or incomplete work cannot claim check success.
- Do not expand workflow permissions or alter branch protection; any required CI permission change needs a separately reviewed, minimal patch.

## Acceptance criteria

- [ ] Tests prove non-publisher stages never receive a write credential.
- [ ] Stale head or ticket changes block publication.
- [ ] Duplicate event updates the same summary identity.
- [ ] Oversized and Markdown-hostile evidence is safely bounded; private fields are excluded.
- [ ] GitHub rejection/permission errors are represented as publish failures without rewriting evidence status.

## Test commands

- `python -m pytest -q tests/test_delivery_github.py`
- `python -m ruff check src/specoracle/delivery tests/test_delivery_github.py`
- `python -m ruff format --check src/specoracle/delivery tests/test_delivery_github.py`

## Dependencies

- P5-01.
