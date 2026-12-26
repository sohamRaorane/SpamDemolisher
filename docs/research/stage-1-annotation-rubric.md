# Stage 1 human annotation rubric

This rubric supports independent human coding of sampled public pull requests for [Stage 1: Proof of need](../specs/stage-1-proof-of-need.md). Use it with the [annotation form](stage-1-human-annotation-form.md). The task defines evidence and coding; no model may label, suggest, or adjudicate values.

## Coding procedure

1. Each reviewer independently reads the linked task source, PR description, and relevant public diff or tests. Do not infer requirements from implementation when the task source is absent.
2. Record the form's objective metadata from the factual study record. Do not turn metadata proxies such as test-file changes into subjective judgments.
3. Code each human judgment using the definitions below and cite public evidence URLs. Do not discuss codes with the other reviewer until both independent forms are complete.
4. If evidence is missing, inaccessible, contradictory, or does not support a code, use `unknown` and explain why. Preserve each reviewer's original values when comparing results; do not use model adjudication.

## Objective metadata versus judgments

Objective metadata includes dates, URLs, linked issue references, changed paths/categories, additions/deletions, merged state, and test references. Copy these from the factual collection record and leave missing values `unknown`. These fields do not establish task clarity, behavior, feasibility, support, or demand.

All fields in the form's Human judgments section are subjective human codes. Reviewers must base them on cited public evidence. Team interest is outside this form and remains `unknown` until actual team feedback is collected.

## Judgment codes

| Field | Codes and observable rule |
| --- | --- |
| Observable behavior stated | `yes` when the task source describes an externally observable result or state change; `no` when a task source exists but states no observable result; `unknown` when no usable task source exists. |
| Requirement clarity | `clear` when the task source identifies expected behavior and enough conditions to distinguish success from failure; `partial` when behavior is stated but a material condition or outcome is underspecified; `unclear` when the expected behavior cannot be determined; `unknown` when source evidence is unavailable. |
| PR changes behavior | `yes` when the public diff changes runtime behavior; `no` when evidence shows only nonbehavioral changes (for example, documentation-only); `unknown` when the diff is unavailable or its effect cannot be determined. |
| Public-interface test feasibility | `feasible` when a test can exercise the stated behavior through a public function, class, CLI, or documented external interface; `not feasible` when behavior requires an internal-only hook or inaccessible external condition and no public route is evidenced; `unknown` when behavior or interface evidence is insufficient. This codes feasibility, not whether a test was added. |
| Setup support | `supported` when every essential setup step is directly documented in the task source or cited repository documentation and all required resources are available; `partially supported` when every essential step can be completed with available resources, but at least one step requires inference or reconstruction; `unsupported` when any essential step cannot be inferred or reconstructed from available repository context or standard tooling, or a required resource is unavailable/inaccessible; `unknown` when evidence cannot establish setup needs or support. Apply this order: if any essential step or resource is unrecoverable, use `unsupported`; otherwise, if any step requires inference, use `partially supported`; otherwise use `supported`. |
| Evidence sufficiency | `sufficient` when cited task and PR evidence together support the preceding judgments; `insufficient` when material evidence is absent or inaccessible; `conflicting` when available sources disagree; `unknown` when evidence was not reviewed. |
| Ambiguity | `low` when reasonable readers can identify one expected outcome from the task source; `material` when multiple plausible outcomes remain; `unknown` when no usable source or evidence exists. |
| Unsupported setup present | `yes` when an essential setup step is unrecoverable from available repository context/standard tooling or depends on an unavailable/inaccessible resource; `no` when every essential step is documented or reconstructable and all required resources are available; `unknown` when setup requirements or resource availability cannot be determined. |

`Unknown` is a substantive missing-evidence state, not a negative label. `Unreviewed` is a workflow state; its judgment fields must remain `unknown`. Do not use `not applicable` for these fields: when a field cannot be assessed, use `unknown` and explain.

## Independence and disagreement

Two reviewers complete separate forms without seeing the other's codes first. Compare codes only after both are complete. Report agreement and field-level disagreements with cited evidence. Keep both original annotations; do not collapse disagreements into a consensus value unless a later, explicitly documented human procedure is authorized. No model-generated code or adjudication is permitted.

## Contrasting consistency examples (illustrative, not sample observations)

These examples describe coding rules only; they are not real PR labels.

1. **Task source missing, implementation available:** task-source-dependent fields such as observable behavior and requirement clarity are `unknown`; do not reverse-engineer the task from the diff.
2. **Task specifies a concrete output and the PR changes it through a documented public API:** observable behavior `yes`, public-interface test feasibility `feasible` if API and setup evidence support it. These codes do not imply a test exists.
3. **Task states a behavior but requires an undocumented service unavailable to reviewers:** setup support `unsupported` if that dependency is evidenced; public-interface test feasibility is separate and may be `unknown` if no accessible route is shown.
