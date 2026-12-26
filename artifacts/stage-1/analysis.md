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
| PR descriptions with explicit issue URLs | 8 | 50 sampled | Two rows point to the same repository/project tracker; six contain external dependency issue links, not treated as task evidence |
| Normalized issue URL references | 83 | 8 PRs | Duplicate links within each PR description were removed; external links remain separate from same-repository links |
| Changed paths recorded | 50 | 50 sampled | File paths came from public PR patches |
| Additions and deletions recorded | 50 | 50 sampled | Counts came from public PR metadata |
| Changed test paths recorded | 18 | 50 sampled | 32 rows have no changed test path; that does not establish lack of tests elsewhere |

Changed path categories are multi-label, so their counts do not sum to 50: Python source paths occurred in 24 PRs, test paths in 18, documentation paths in 28, configuration paths in 14, and other paths in 12. Categories are deterministic path-based proxies, not judgments about requirement quality or testability.

| Repository | Candidates captured | Candidate creation-date range | Sampled |
| --- | ---: | --- | ---: |
| `django/django` | 100 | 2026-10-12 to 2026-12-19 | 5 |
| `encode/httpx` | 7 | 2026-02-22 to 2026-11-26 | 5 |
| `fastapi/fastapi` | 100 | 2026-12-01 to 2026-12-25 | 5 |
| `numpy/numpy` | 100 | 2026-12-05 to 2026-12-25 | 5 |
| `pallets/flask` | 15 | 2026-01-25 to 2026-10-30 | 5 |
| `pandas-dev/pandas` | 100 | 2026-12-04 to 2026-12-24 | 5 |
| `psf/requests` | 99 | 2026-01-30 to 2026-11-02 | 5 |
| `pydantic/pydantic` | 100 | 2026-11-29 to 2026-12-25 | 5 |
| `pytest-dev/pytest` | 100 | 2026-11-08 to 2026-12-23 | 5 |
| `sqlalchemy/sqlalchemy` | 44 | 2026-01-05 to 2026-12-15 | 5 |

## Human annotation

**0 of 50 PRs have human annotations, and the planned three-row rubric calibration has not been performed.** All subjective fields remain `unknown`: observable behavior, requirement clarity, behavior change judgment, public-interface test feasibility, setup support, evidence sufficiency, and ambiguity. The annotation [form](../../docs/research/stage-1-human-annotation-form.md) and [rubric](../../docs/research/stage-1-annotation-rubric.md) are ready for two independent reviewers. No labels were inferred from PR titles, descriptions, changed paths, or test-file presence.

## Team interest

**Unknown; no teams were contacted and no feedback was collected.** Public PR activity is not evidence that teams want or would use SpecOracle. Outreach was not authorized in this stage scope.

## Findings and limitations

The sample is reproducible from the committed candidate snapshot and hash-selection script; the extracted enrichment columns are preserved in the separate committed sample artifact and their public metadata/patch source is documented. Six repositories reached the 100-result cap, so older PRs may be omitted; the captured candidates range from 2026-01-05 to 2026-12-25 even though the query window begins 2025-12-26. FastAPI, NumPy, and pandas contributed 300 candidates that were all created in December, and 36/50 sampled PRs were created in November or December. No rows were excluded after retrieval; 715 captured candidates were not selected by the hash rule. The repository set is purposive and does not represent all Python teams or PR types. Hash selection removes manual choice within the captured frame but cannot remove these frame and repository-selection biases.

Objective metadata shows a mix of source, test, documentation, configuration, and other changed paths. These counts do not show that a PR had a clear task, that its behavior could be tested through a public interface, or that teams need the product. The absence of an explicit issue URL or changed test path is not evidence that no requirement or test exists.

## Stage 1 recommendation

**Revise before making a product-need claim.** Preserve this dataset as an exploratory baseline. To address the gate, have two people annotate the sample independently using the provided rubric and separately obtain actual team feedback through a future, explicitly authorized outreach plan. Until then, requirement-testability prevalence and product demand remain unknown; do not claim validated demand or mark the roadmap milestone as passed.
