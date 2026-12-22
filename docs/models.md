# Model tiers

Use T3 Code to coordinate work. T3 listed these Codex and Antigravity IDs on 2026-12-21. `opencode models` listed the OpenCode IDs below. Check current catalog availability and account entitlement before dispatch. Use the existing ChatGPT subscription and free provider quota. Stop if a provider requires billing, an upgrade or credits.

| Tier | Work | Preferred | Fallback |
| --- | --- | --- | --- |
| Lead | Specs, architecture, task splitting and final review | Codex `gpt-6.2-sol` | Codex `gpt-6-luna` on the existing subscription |
| Escalate | Bug or design the Lead failed on twice | Codex `gpt-6.3-astra` after asking the user | Pause for the user's decision |
| Builder | Defined implementation and tests | Antigravity `gemini-helium` within free quota | Antigravity `gemini-4-hydrogen` within free quota, then Codex `gpt-6-luna` |
| Helper | Search, docs, boilerplate and summaries | Codex `gpt-6-luna` | OpenCode `opencode/hy4-flash-free` for public or synthetic inputs |

The user approved this table on 2026-12-21. It supersedes the model assignments in the [historical engineering decisions](../ENGINEERING_DECISIONS.md#models-and-session-handoff). These tiers govern repository work. SpecOracle's runtime provider is described in [Architecture](architecture.md).

While Codex quota is tight, use Antigravity for implementation, tests and most routine research or documentation, or the approved high-effort OpenCode model on public or synthetic inputs when Antigravity quota is exhausted. Reserve Codex for orchestration and independent review. The user directed on 22 December 2026 that reviews use Codex `gpt-6.2-sol`. Evaluation experiments keep their declared model so the results stay comparable.

## OpenCode data rules

- Check the exact model's current pricing and data terms before each dispatch. Use only free models and send only public or synthetic inputs.
- As of 2026-12-21, the documentation lists `opencode/hy4-flash-free` and `opencode/deepseek-v4.1-flash-free` as temporarily free and describes zero retention and no training. Use Hy4 as the Helper fallback and DeepSeek if Hy4 is unavailable and its terms still qualify.
- Keep secrets, personal data and private source out of OpenCode prompts and workspaces. If free access or terms are unclear, stop or use an eligible Codex tier. A catalog entry alone cannot establish terms or access. [Pricing and privacy](https://opencode.ai/docs/zen)
