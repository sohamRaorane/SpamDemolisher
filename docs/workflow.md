# Workflow

Start at the repository root with [AGENTS.md](../AGENTS.md). Use [Models](models.md) for routing and [Handoff](handoff.md) for current state.

| Step | Owner | Skill or action |
| --- | --- | --- |
| Define the outcome and failure cases | Lead | [write-spec](../.agents/skills/write-spec/SKILL.md) |
| Approve the spec and scope | User | Record approval in the spec |
| Split the approved spec into testable tasks | Lead | [plan-tasks](../.agents/skills/plan-tasks/SKILL.md) |
| Dispatch a scoped task and state its model | Lead | [delegate-task](../.agents/skills/delegate-task/SKILL.md) |
| Implement and check the acceptance criteria | Builder | [implement-task](../.agents/skills/implement-task/SKILL.md) |
| Investigate a defect when needed | Builder or Lead | [debug-issue](../.agents/skills/debug-issue/SKILL.md) |
| Verify the integrated change | Lead | [verify-change](../.agents/skills/verify-change/SKILL.md) |
| Review the resulting diff in a fresh thread | Independent Lead | [review-pr](../.agents/skills/review-pr/SKILL.md) |
| Record evidence and the next step | Lead | [handoff](../.agents/skills/handoff/SKILL.md), [usage log](usage-log.md) |
| Approve and merge | User | Review the evidence and decide whether to merge |

Keep each parallel worker in an isolated Git worktree with exclusive file ownership. Integrate sequentially and rerun relevant checks after each integration. Use Helper for narrow read-only work or simple drafts. After two Lead failures on one problem, stop and ask before Escalate.

Keep [the milestone tracker](../.agent/tasks.json) and [historical progress log](../.agent/PROGRESS.md) for existing milestones. Record new approved workflow work in its task file. Only an independent evaluator or the user can approve completion.

## Discovery Check (Fresh Sessions)

Run once per provider (Codex, Antigravity, OpenCode) before delegating workflow tasks:

- [ ] **Safe input:** Open a fresh session on a public or synthetic checkout only.
- [ ] **OpenCode terms:** Before using OpenCode, confirm current free-model terms allow the session; stop if billing is required.
- [ ] **Ambient-rule probe:** Ask the session to summarize its active project rules while explicitly forbidding any file reads or shell calls.
- [ ] **Skill probe:** Ask the session to list or invoke its natively registered skills without reading skill files directly, to distinguish native discovery from manual file reads.
- [ ] **Compare discovery:** Check whether expected repository instructions and skills appear automatically, noting any missing or file-read-only items.
- [ ] **Record evidence:** Log provider, model, observed rules, observed skills, and blockers in the task handoff note.
- [ ] **Handle gaps:** Record discovery failures as blockers before relying on that provider for implementation, verification, or review; do not edit config or push fixes out of scope.
