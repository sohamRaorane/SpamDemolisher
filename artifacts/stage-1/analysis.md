# Stage 1 proof-of-need analysis

**Gate recommendation: revise.** The public PR collection met its 50-row target, but this study does not establish task-testability prevalence or product demand. Human annotations were not completed, and team interest remains unknown because outreach was outside the approved scope.

## Method

- Public merged GitHub PRs created from 2025-12-26 through 2026-12-26; data retrieved 2026-12-26.
- Ten purposively selected active Python repositories; GitHub repository search requested the newest 100 results per repository.
- Candidate frame: 765 returned PRs. A stable SHA-256 ranking selected five PRs per repository, for 50 total. See [collection method](../../docs/research/stage-1-collection-method.md) and the captured [candidate frame](candidate-frame.csv).
- Only public metadata and patch file paths were collected. No PR code ran. No model-generated labels or adjudication were used.

## Sample accounting

| Measure | Count | Denominator | Notes |
| --- | ---: | ---: | --- |
| Candidate PRs captured | 765 | 10 repositories | Search was capped at 100 newest results per repository |
| Sampled PRs | 50 | 50 target | Five per repository |
| Repositories represented | 10 | 10 selected | All ten contributed five rows |
| Unique public PR URLs | 50 | 50 sampled | 50/50 URLs match the sampled repository and PR number |
| Merged PRs | 50 | 50 sampled | All have a public merge timestamp |
| Created date within approved window | 50 | 50 sampled | 2026-01-05 through 2026-12-25 in captured frame |
| Explicit issue URLs in PR descriptions | 8 | 50 sampled | 42 rows have no explicit issue URL recorded; this does not prove no task exists |
| Changed paths recorded | 50 | 50 sampled | File paths came from public PR patches |
| Additions and deletions recorded | 50 | 50 sampled | Counts came from public PR metadata |
| Changed test paths recorded | 18 | 50 sampled | 32 rows have no changed test path; that does not establish lack of tests elsewhere |

Changed path categories are multi-label, so their counts do not sum to 50: Python source paths occurred in 24 PRs, test paths in 18, documentation paths in 28, configuration paths in 12, and other paths in 11. Categories are deterministic path-based proxies, not judgments about requirement quality or testability.

## Human annotation

**0 of 50 PRs have human annotations.** All subjective fields remain `unknown`: observable behavior, requirement clarity, behavior change judgment, public-interface test feasibility, setup support, evidence sufficiency, and ambiguity. The annotation [form](../../docs/research/stage-1-human-annotation-form.md) and [rubric](../../docs/research/stage-1-annotation-rubric.md) are ready for two independent reviewers. No labels were inferred from PR titles, descriptions, changed paths, or test-file presence.

## Team interest

**Unknown; no teams were contacted and no feedback was collected.** Public PR activity is not evidence that teams want or would use SpecOracle. Outreach was not authorized in this stage scope.

## Findings and limitations

The candidate frame and sample are reproducible from the committed snapshot and hash-selection script. The frame is bounded: six repositories returned the 100-result cap, so older PRs may be omitted; the captured candidates range from 2026-01-05 to 2026-12-25 even though the query window begins 2025-12-26. The repository set is purposive and does not represent all Python teams or PR types. Hash selection removes manual choice within the captured frame but cannot remove these frame and repository-selection biases.

Objective metadata shows a mix of source, test, documentation, configuration, and other changed paths. These counts do not show that a PR had a clear task, that its behavior could be tested through a public interface, or that teams need the product. The absence of an explicit issue URL or changed test path is not evidence that no requirement or test exists.

## Stage 1 recommendation

**Revise before making a product-need claim.** Preserve this dataset as an exploratory baseline. To address the gate, have two people annotate the sample independently using the provided rubric and separately obtain actual team feedback through a future, explicitly authorized outreach plan. Until then, requirement-testability prevalence and product demand remain unknown; do not claim validated demand or mark the roadmap milestone as passed.
