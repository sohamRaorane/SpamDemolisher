# Stage 1 human annotation form

Use this form once per sampled pull request. Complete objective metadata from the study record without changing it. Then make the human judgments using the linked task source and public PR evidence. Do not use model-generated labels. Link sources instead of copying long text.

## Record

- Sample row ID:
- Reviewer ID:
- Annotation date (UTC):
- Public PR URL:
- Task source URL (issue, specification, or `unknown`):
- Task source type: `issue` / `specification` / `PR description only` / `none` / `unknown`

## Objective metadata (copied from the factual study record)

Keep these facts separate from the judgments below. Use `unknown` when the collection record lacks a value; do not infer it.

- PR created date:
- Merged state: `yes` / `no` / `unknown`
- Changed paths or recorded file categories:
- Additions / deletions:
- Existing test references or paths:
- Retrieval date:

## Human judgments

For each field, select one value from its rubric. Record evidence URLs and a short rationale. Use `unknown` if evidence is missing, inaccessible, or insufficient; use `not applicable` only where explicitly allowed.

| Field | Value | Evidence URL(s) | Brief rationale |
| --- | --- | --- | --- |
| Observable behavior stated |  |  |  |
| Requirement clarity |  |  |  |
| PR changes behavior |  |  |  |
| Public-interface test feasibility |  |  |  |
| Setup support |  |  |  |
| Evidence sufficiency |  |  |  |
| Ambiguity |  |  |  |
| Unsupported setup present |  |  |  |

## Confidence and disagreement

- Overall confidence: `high` / `medium` / `low` / `unknown`
- Fields needing adjudication or independent discussion (list field names; do not overwrite the other reviewer's values):
- Notes on inaccessible or conflicting evidence:

## Review state

- Annotation state: `unreviewed` / `in progress` / `complete`
- Unreviewed or unfinished fields remain `unknown`. Never treat blank cells as negative findings or evidence of absence.

