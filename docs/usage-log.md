# Usage log

Add one row per assignment after verification. Record the actual model ID. Use y for acceptance on the first attempt and n when a fix round was needed or the assignment ended without passing. Count revision rounds after the first result.

| Date | Task | Model | Passed first time (y/n) | Fix rounds | Note |
| --- | --- | --- | --- | --- | --- |
| 2026-12-21 | workflow-pilot implementation | gemini-helium (Antigravity, medium) | y | 0 | Checklist accepted in independent review. |
| 2026-12-21 | workflow-pilot review | gpt-6-luna (Codex, medium) | y | 0 | Reviewed the pilot diff and approved with no findings. |
| 2026-12-21 | T-010 prompt correction | gemini-helium (Antigravity, medium) | y | 0 | 26 focused tests passed. Lead formatted one assertion during integration. |
| 2026-12-21 | T-010 prompt correction review | gpt-6-luna (Codex, medium) | y | 0 | No findings. 26 focused tests passed. Reviewed before the user's direction to use Astra. |
| 2026-12-24 | P4-01 regression probe engine | opencode/deepseek-v4.1-flash-free, retry opencode/hy4-flash-free | n | 2 | DeepSeek first dispatch completed without code; Hy4 implementation integrated after parent fixes for JSON repro inputs, signatures and exception normalization. Independent review then found marker-channel, input-order and seed gaps; fixed with focused and Docker regressions. |
| 2026-12-24 | P4-02 evidence renderer | opencode/mimo-v2.6-flash-free | n | 3 | Renderer and tests integrated; parent adapter connects expected-ticket checks. Review found escaped-string comparison and incomplete confirmation gaps; comparison now uses normalized values and requires stable successful replay evidence. |
| 2026-12-24 | P4-03 Docker acceptance and integration | gpt-6-luna (Codex, medium) | n | 2 | Synthetic committed-revision runner and artifact integrated. Review findings for below-boundary coverage and temporary revision reproduction were fixed; final full suite and independent re-review pending. |
| 2026-12-24 | Phase 4 independent security/acceptance review | gpt-6-luna (Codex, medium) | n | 1 | Initial re-review found no P1/P2 issues and one narrow evidence-shape hardening opportunity; strict exception key/alias validation and regression coverage passed follow-up review. |
| 2026-12-24 | P5-01 job lifecycle | opencode/hy4-flash-free | pending | — | Dispatched in isolated worktree after synthetic OpenCode discovery; scope excludes GitHub credentials and publishing. |
